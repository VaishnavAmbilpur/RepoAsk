"""Tests for Phase B: embedding pin, LLM budget/circuit breaker, degraded answers, per-IP limits."""

import json

import pytest
from fastapi.testclient import TestClient

from app.ask import search_code
from app.db import get_db, init_db
from app.errors import AppError, ErrorCode
from app.llm import reset_circuit_breakers
from app.main import _rate_buckets, app


@pytest.fixture(autouse=True)
def setup_db(tmp_path, monkeypatch):
    db_file = tmp_path / "test_b.db"
    monkeypatch.setenv("TURSO_DATABASE_URL", f"file:{db_file}")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "")
    monkeypatch.setenv("ENV", "dev")
    monkeypatch.setenv("LLM_PROVIDERS", "fake")
    monkeypatch.setenv("LLM_DAILY_BUDGET", "40")
    monkeypatch.setenv("FRESH_PER_IP_PER_DAY", "5")
    monkeypatch.setenv("REQUESTS_PER_IP_PER_HOUR", "100")
    monkeypatch.delenv("RENDER", raising=False)
    monkeypatch.delenv("FAKE_LLM_FAIL", raising=False)
    _rate_buckets.clear()
    reset_circuit_breakers()
    init_db()

    # Seed a repo with 384-d fake vector
    client = get_db()
    client.execute(
        "INSERT INTO repositories (id, owner, name, url, embed_model, embed_dim) VALUES (?, ?, ?, ?, ?, ?)",
        ["r1", "octo", "demo", "https://github.com/octo/demo", "local:BAAI/bge-small-en-v1.5", 384],
    )
    client.execute(
        "INSERT INTO files (id, repo_id, path, total_lines, content) VALUES (?, ?, ?, ?, ?)",
        ["f1", "r1", "app.py", 10, "def hello():\n    return 'world'\n"],
    )
    vec = [0.1] * 384
    client.execute(
        "INSERT INTO chunks (id, repo_id, file_id, path, start_line, end_line, content, embedding) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        ["c1", "r1", "f1", "app.py", 1, 2, "def hello():\n    return 'world'", json.dumps(vec)],
    )
    client.close()
    yield


def test_forced_llm_failure_gives_degraded_answer(monkeypatch):
    monkeypatch.setenv("FAKE_LLM_FAIL", "1")
    monkeypatch.setattr("app.ask.embed_query", lambda *a, **kw: [0.1] * 384)
    tc = TestClient(app)
    res = tc.post("/api/v1/repos/r1/ask", json={"question": "How does hello work?"})
    assert res.status_code == 200
    assert '"degraded": true' in res.text
    assert '"degraded_reason": "LLM_QUOTA"' in res.text


def test_mixed_dims_raise_embed_mismatch(monkeypatch):
    monkeypatch.setattr("app.ask.embed_query", lambda *a, **kw: [0.1] * 1024)
    with pytest.raises(AppError) as exc_info:
        search_code("r1", "hello")
    assert exc_info.value.code == ErrorCode.EMBED_MISMATCH


def test_per_ip_daily_limit_and_cache_and_admin_bypass(monkeypatch):
    monkeypatch.setattr("app.ask.embed_query", lambda *a, **kw: [0.1] * 384)
    monkeypatch.setenv("FRESH_PER_IP_PER_DAY", "2")
    monkeypatch.setenv("ADMIN_TOKEN", "secret-admin")
    tc = TestClient(app)

    # 2 fresh questions succeed
    r1 = tc.post("/api/v1/repos/r1/ask", json={"question": "question one"})
    assert '"degraded": true' not in r1.text
    r2 = tc.post("/api/v1/repos/r1/ask", json={"question": "question two"})
    assert '"degraded": true' not in r2.text

    # Cached repeat of question one does NOT hit limit and returns cached
    r_cached = tc.post("/api/v1/repos/r1/ask", json={"question": "question one"})
    assert '"cached": true' in r_cached.text

    # 3rd fresh question hits ip_daily
    r3 = tc.post("/api/v1/repos/r1/ask", json={"question": "question three"})
    assert '"limit_reason": "ip_daily"' in r3.text

    # With X-Admin-Token, 3rd fresh question bypasses ip_daily
    r3_admin = tc.post(
        "/api/v1/repos/r1/ask",
        json={"question": "question four"},
        headers={"X-Admin-Token": "secret-admin"},
    )
    assert '"limit_reason"' not in r3_admin.text


def test_exhausted_site_budget_is_degraded(monkeypatch):
    monkeypatch.setattr("app.ask.embed_query", lambda *a, **kw: [0.1] * 384)
    monkeypatch.setenv("LLM_DAILY_BUDGET", "0")
    monkeypatch.setenv("ADMIN_TOKEN", "secret-admin")
    tc = TestClient(app)
    # Even with admin token, site budget is enforced
    res = tc.post(
        "/api/v1/repos/r1/ask",
        json={"question": "budget test"},
        headers={"X-Admin-Token": "secret-admin"},
    )
    assert '"limit_reason": "site_daily"' in res.text
    assert '"degraded": true' in res.text
