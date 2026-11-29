"""Tests for Phase G: route, grade, check, rewrite limit, budget, abstain, strict verify, cache, dim mismatch."""

import json

import pytest
from fastapi.testclient import TestClient

from app.ask import classify_query_intent, search_code
from app.db import get_db, init_db
from app.errors import AppError, ErrorCode
from app.graph import (
    ABSTAIN_ANSWER,
    check_citations_against_context,
    grade_retrieval,
    route_after_grade,
    run_repoask_graph,
    verify_node,
)
from app.llm import reset_circuit_breakers
from app.main import _rate_buckets, app


@pytest.fixture(autouse=True)
def _isolated_db(tmp_path, monkeypatch):
    db_file = tmp_path / "test_g.db"
    monkeypatch.setenv("TURSO_DATABASE_URL", f"file:{db_file}")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "")
    monkeypatch.setenv("ENV", "dev")
    monkeypatch.setenv("LLM_PROVIDERS", "fake")
    monkeypatch.setenv("LLM_DAILY_BUDGET", "40")
    monkeypatch.setenv("ABSTAIN_THRESHOLD", "0.50")
    _rate_buckets.clear()
    reset_circuit_breakers()
    init_db()

    client = get_db()
    client.execute(
        "INSERT INTO repositories (id, owner, name, url, embed_model, embed_dim) VALUES (?, ?, ?, ?, ?, ?)",
        ["rg1", "octo", "demo", "https://github.com/octo/demo", "local:BAAI/bge-small-en-v1.5", 384],
    )
    client.execute(
        "INSERT INTO files (id, repo_id, path, total_lines, content) VALUES (?, ?, ?, ?, ?)",
        ["fg1", "rg1", "app.py", 10, "def auth_check():\n    return True\n"],
    )
    vec = [1.0] + [0.0] * 383
    client.execute(
        "INSERT INTO chunks (id, repo_id, file_id, path, start_line, end_line, content, embedding) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        ["cg1", "rg1", "fg1", "app.py", 1, 2, "def auth_check():\n    return True", json.dumps(vec)],
    )
    client.close()
    yield


def test_route_and_grade_and_check():
    assert classify_query_intent("List all routes")["track"] == "global"
    assert classify_query_intent("How does auth_check work?")["track"] == "local"

    assert grade_retrieval([{"path": "app.py", "content": "def auth_check():", "score": 0.8}], "auth_check") is True
    assert grade_retrieval([{"path": "app.py", "content": "unrelated", "score": 0.3}], "auth_check") is False

    ok, failures = check_citations_against_context(
        "rg1", "See [app.py:1-2] for details.", [{"path": "app.py", "start_line": 1, "end_line": 2}]
    )
    assert ok is True and failures == []

    ok_bad, failures_bad = check_citations_against_context(
        "rg1", "No citations here.", [{"path": "app.py", "start_line": 1, "end_line": 2}]
    )
    assert ok_bad is False and len(failures_bad) == 1


def test_rewrite_limit_enforced():
    assert route_after_grade({"grade_ok": False, "rewrite_count": 0}) == "rewrite"
    assert route_after_grade({"grade_ok": False, "rewrite_count": 1}) == "synthesize"


def test_abstain_path_makes_zero_llm_calls(monkeypatch):
    # Orthogonal query vector and unrelated query -> score < 0.50 -> abstain
    ortho = [0.0] * 383 + [1.0]
    monkeypatch.setattr("app.ask.embed_query", lambda *a, **kw: ortho)
    res = run_repoask_graph("rg1", "kubernetes helm chart deployment")
    assert res["abstain"] is True
    assert res["answer"] == ABSTAIN_ANSWER
    assert res["citations"] == []
    assert res["llm_calls"] == 0


def test_strict_verify_rejects_ungrounded_answer():
    out = verify_node({
        "repo_id": "rg1",
        "raw_answer": "Made up claim without any citation.",
        "retrieved_chunks": [{"path": "app.py", "start_line": 1, "end_line": 2}],
        "abstain": False,
        "degraded": False,
    })
    assert out["clean_answer"] == ABSTAIN_ANSWER
    assert out["citations"] == []
    assert out["abstain"] is True


def test_budget_exceeded_gives_degraded_answer(fixed_embeddings, monkeypatch):
    monkeypatch.setenv("LLM_DAILY_BUDGET", "0")
    res = run_repoask_graph("rg1", "How does auth_check work?")
    assert res["degraded"] is True
    assert res["degraded_reason"] == "LLM_BUDGET"
    assert len(res["citations"]) >= 1


def test_cache_hit_makes_zero_calls(fixed_embeddings):
    tc = TestClient(app)
    r1 = tc.post("/api/v1/repos/rg1/ask", json={"question": "How does auth_check work?"})
    assert r1.status_code == 200
    r2 = tc.post("/api/v1/repos/rg1/ask", json={"question": "How does auth_check work?"})
    assert r2.status_code == 200
    assert '"cached": true' in r2.text


def test_mixed_dims_raise(monkeypatch):
    monkeypatch.setattr("app.ask.embed_query", lambda *a, **kw: [0.1] * 512)
    with pytest.raises(AppError) as exc_info:
        search_code("rg1", "auth_check")
    assert exc_info.value.code == ErrorCode.EMBED_MISMATCH

