"""Tests for Mini-DeepWiki LangGraph wiki generation and API endpoints (offline, fake LLM)."""

import json
import time

import pytest
from fastapi.testclient import TestClient

from app import wiki_graph
from app.db import get_db, init_db
from app.main import _rate_buckets, app

REPO_ID = "wiki_test_1"
REPO_URL = "https://github.com/octocat/Hello-World"


@pytest.fixture(autouse=True)
def _seed_wiki_db(tmp_path, monkeypatch):
    db_file = tmp_path / "wiki_test.db"
    monkeypatch.setenv("TURSO_DATABASE_URL", f"file:{db_file}")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "")
    monkeypatch.setenv("ENV", "dev")
    monkeypatch.setenv("LLM_PROVIDERS", "fake")
    monkeypatch.setattr(wiki_graph, "WIKI_CACHE_DIR", tmp_path / "wiki_cache")
    with wiki_graph._tasks_lock:
        wiki_graph._wiki_tasks.clear()
    _rate_buckets.clear()
    init_db()

    client = get_db()
    client.execute(
        "INSERT INTO repositories (id, owner, name, url, embed_model, embed_dim) VALUES (?, ?, ?, ?, ?, ?)",
        [REPO_ID, "octocat", "Hello-World", REPO_URL, "local:BAAI/bge-small-en-v1.5", 384],
    )
    client.execute(
        "INSERT INTO files (id, repo_id, path, total_lines, content) VALUES (?, ?, ?, ?, ?)",
        ["wf1", REPO_ID, "README.md", 4, "# Hello World\nSample repo for wiki generation."],
    )
    vec = [1.0] + [0.0] * 383
    client.execute(
        "INSERT INTO chunks (id, repo_id, file_id, path, start_line, end_line, content, embedding) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        ["wc1", REPO_ID, "wf1", "README.md", 1, 2, "# Hello World\nSample repo for wiki generation.", json.dumps(vec)],
    )
    client.close()
    yield


def test_models_and_lang_config():
    tc = TestClient(app)
    r_models = tc.get("/models/config")
    assert r_models.status_code == 200
    assert r_models.json()["defaultProvider"] == "openrouter"

    r_lang = tc.get("/lang/config")
    assert r_lang.status_code == 200
    assert "en" in r_lang.json()["supported_languages"]


def test_wiki_task_generation_and_cache(fixed_embeddings):
    tc = TestClient(app)
    r_sub = tc.post("/wiki/tasks", json={"repo_url": REPO_URL})
    assert r_sub.status_code == 200
    task_id = r_sub.json()["task_id"]

    # Wait for background wiki_graph thread to finish (offline fake LLM is fast)
    deadline = time.time() + 15
    status_data = None
    while time.time() < deadline:
        r_st = tc.get(f"/wiki/tasks/{task_id}")
        assert r_st.status_code == 200
        status_data = r_st.json()
        if status_data["status"] in ("completed", "failed"):
            break
        time.sleep(0.1)

    assert status_data is not None
    assert status_data["status"] == "completed"
    assert status_data["pages_done"] == status_data["pages_total"]
    assert status_data["pages_total"] >= 4

    r_cache = tc.get("/api/wiki_cache", params={"owner": "octocat", "repo": "Hello-World"})
    assert r_cache.status_code == 200
    cache_json = r_cache.json()
    assert cache_json is not None
    assert len(cache_json["wiki_structure"]["pages"]) >= 4

    r_proj = tc.get("/api/processed_projects")
    assert r_proj.status_code == 200
    assert any(p["name"] == "octocat/Hello-World" for p in r_proj.json())

    r_exp = tc.post(
        "/export/wiki",
        json={"repo_url": REPO_URL, "pages": cache_json["wiki_structure"]["pages"], "format": "markdown"},
    )
    assert r_exp.status_code == 200
    assert "# https://github.com/octocat/Hello-World" in r_exp.text


def test_chat_completions_stream(fixed_embeddings):
    tc = TestClient(app)
    res = tc.post(
        "/chat/completions/stream",
        json={
            "repo_url": REPO_URL,
            "messages": [{"role": "user", "content": "What is in README.md?"}],
        },
    )
    assert res.status_code == 200
    assert len(res.text.strip()) > 0


def test_wiki_generate_page_strips_hallucinated_citations(fixed_embeddings, monkeypatch):
    monkeypatch.setattr(
        wiki_graph,
        "call_llm",
        lambda *a, **kw: "See [README.md:1-2] and [fake/missing.py:1-10].",
    )
    out = wiki_graph.generate_page_node({
        "task_id": "t1",
        "repo_id": REPO_ID,
        "owner": "octocat",
        "repo": "Hello-World",
        "section": {"id": "overview", "title": "Overview", "description": "Summary", "relevant_files": ["README.md"]},
    })
    page = out["pages"][0]
    assert "fake/missing.py" not in page["filePaths"]
    assert "[fake/missing.py:1-10]" not in page["content"]
    assert "README.md" in page["filePaths"]

