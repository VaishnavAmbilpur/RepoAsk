"""Tests for Phase A: errors, request-id, production DB check, CORS, /readyz, answer cache."""

import importlib
import json
import pytest
from fastapi.testclient import TestClient

from app.db import get_db, init_db
from app.errors import AppError, ErrorCode
from app.main import app, _rate_buckets


@pytest.fixture(autouse=True)
def clean_env_and_db(tmp_path, monkeypatch):
    db_file = tmp_path / "test_a.db"
    monkeypatch.setenv("TURSO_DATABASE_URL", f"file:{db_file}")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "")
    monkeypatch.setenv("ENV", "dev")
    monkeypatch.delenv("RENDER", raising=False)
    _rate_buckets.clear()
    init_db()
    yield


def test_error_envelope_and_request_id():
    client = TestClient(app)
    res = client.get("/api/v1/repos/missing_repo_999")
    assert res.status_code == 404
    assert "x-request-id" in res.headers
    body = res.json()
    assert "error" in body
    err = body["error"]
    assert err["code"] == "REPO_NOT_FOUND"
    assert err["request_id"] == res.headers["x-request-id"]
    assert "message" in err and "hint" in err


def test_production_without_turso_fails_at_get_db(monkeypatch):
    monkeypatch.setenv("ENV", "production")
    monkeypatch.setenv("TURSO_DATABASE_URL", "file:local.db")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "")
    with pytest.raises(AppError) as exc_info:
        get_db()
    assert exc_info.value.code == ErrorCode.DB_UNREACHABLE


def test_cors_rejects_unlisted_origin_in_production(monkeypatch):
    monkeypatch.setenv("ENV", "production")
    monkeypatch.setenv("FRONTEND_ORIGIN", "https://allowed.vercel.app")
    import app.main as m
    origins = m._get_cors_origins()
    assert "*" not in origins
    assert "https://allowed.vercel.app" in origins


def test_readyz_lists_all_checks():
    client = TestClient(app)
    res = client.get("/readyz")
    data = res.json()
    assert "checks" in data
    for key in ("db", "db_persistent", "api_key_present", "git_available"):
        assert key in data["checks"]
        assert "ok" in data["checks"][key]
        assert "detail" in data["checks"][key]


def test_repeated_identical_ask_returns_cached(monkeypatch):
    client = get_db()
    client.execute(
        "INSERT OR REPLACE INTO repositories (id, owner, name, url) VALUES (?, ?, ?, ?)",
        ["r1", "octo", "demo", "https://github.com/octo/demo"],
    )
    client.execute(
        "INSERT OR REPLACE INTO files (id, repo_id, path, total_lines, content) VALUES (?, ?, ?, ?, ?)",
        ["f1", "r1", "README.md", 5, "# Demo\nHello world"],
    )
    client.close()

    calls = {"n": 0}

    def fake_ask(repo_id, question, conv_id=None):
        calls["n"] += 1
        return {
            "answer": "Demo answer [README.md:1-2]",
            "citations": [{"path": "README.md", "start_line": 1, "end_line": 2}],
            "retrieved_chunks": [{"path": "README.md", "lines": "1-2"}],
            "verified_files_count": 1,
        }

    import app.ask as ask_mod
    monkeypatch.setattr(ask_mod, "ask_repo", fake_ask)

    tc = TestClient(app)
    # First ask
    r1 = tc.post("/api/v1/repos/r1/ask", json={"question": "What is this?"})
    assert r1.status_code == 200
    assert calls["n"] == 1

    # Second identical ask (normalized: lowercase, no trailing ?)
    r2 = tc.post("/api/v1/repos/r1/ask", json={"question": "  what   is this  "})
    assert r2.status_code == 200
    assert calls["n"] == 1  # Not called again!
    assert '"cached": true' in r2.text

