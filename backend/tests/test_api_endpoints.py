"""Offline API endpoint tests for RepoAsk (seeded local SQLite DB, fake LLM)."""

import json

import pytest
from fastapi.testclient import TestClient

from app.db import get_db, init_db
from app.main import _rate_buckets, app

KNOWN_REPO_ID = "4233d148"
KNOWN_REPO_FILE = "README.md"


@pytest.fixture(autouse=True)
def _seed_api_db(tmp_path, monkeypatch):
    db_file = tmp_path / "api_test.db"
    monkeypatch.setenv("TURSO_DATABASE_URL", f"file:{db_file}")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "")
    monkeypatch.setenv("ENV", "dev")
    monkeypatch.setenv("LLM_PROVIDERS", "fake")
    _rate_buckets.clear()
    init_db()

    client = get_db()
    client.execute(
        "INSERT INTO repositories (id, owner, name, url, embed_model, embed_dim) VALUES (?, ?, ?, ?, ?, ?)",
        [KNOWN_REPO_ID, "octocat", "Hello-World", "https://github.com/octocat/Hello-World", "local:BAAI/bge-small-en-v1.5", 384],
    )
    client.execute(
        "INSERT INTO files (id, repo_id, path, total_lines, content) VALUES (?, ?, ?, ?, ?)",
        ["f1", KNOWN_REPO_ID, KNOWN_REPO_FILE, 3, "# Hello World\nMy first repository on GitHub."],
    )
    vec = [1.0] + [0.0] * 383
    client.execute(
        "INSERT INTO chunks (id, repo_id, file_id, path, start_line, end_line, content, embedding) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        ["c1", KNOWN_REPO_ID, "f1", KNOWN_REPO_FILE, 1, 2, "# Hello World\nMy first repository on GitHub.", json.dumps(vec)],
    )
    client.close()
    yield


client = TestClient(app)


class TestHealth:
    def test_healthz_returns_ok(self):
        res = client.get("/healthz")
        assert res.status_code == 200
        assert res.json()["status"] == "ok"

    def test_root_returns_info(self):
        res = client.get("/")
        assert res.status_code == 200
        assert "RepoAsk" in res.json()["message"]


class TestListRepos:
    def test_list_repos_returns_200(self):
        res = client.get("/api/v1/repos")
        assert res.status_code == 200
        repos = res.json()["repositories"]
        assert any(r["id"] == KNOWN_REPO_ID for r in repos)


class TestIndexRepo:
    def test_index_invalid_url_returns_400(self):
        res = client.post("/api/v1/repos", json={"url": "https://gitlab.com/foo/bar"})
        assert res.status_code == 400
        assert res.json()["error"]["code"] == "URL_INVALID"

    def test_index_empty_url_returns_422(self):
        res = client.post("/api/v1/repos", json={})
        assert res.status_code == 422


class TestFileViewer:
    def test_get_file_content(self):
        res = client.get(f"/api/v1/repos/{KNOWN_REPO_ID}/file", params={"path": KNOWN_REPO_FILE})
        assert res.status_code == 200
        body = res.json()
        assert body["path"] == KNOWN_REPO_FILE
        assert len(body["lines"]) >= 1

    def test_get_file_not_found(self):
        res = client.get(f"/api/v1/repos/{KNOWN_REPO_ID}/file", params={"path": "nonexistent.py"})
        assert res.status_code == 404
        assert "error" in res.json()


class TestCORS:
    def test_cors_allows_localhost_5173(self):
        res = client.options(
            "/api/v1/repos",
            headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"},
        )
        assert res.status_code == 200
        assert res.headers.get("access-control-allow-origin") == "http://localhost:5173"


class TestCitationVerification:
    def test_verify_strips_bad_citation(self):
        from app.ask import verify_citations
        clean, cites = verify_citations(KNOWN_REPO_ID, "Check [fake_file.py:L1-L99] for details.", strict=True)
        assert "fake_file.py" not in clean
        assert len(cites) == 0

    def test_verify_keeps_valid_citation(self):
        from app.ask import verify_citations
        clean, cites = verify_citations(KNOWN_REPO_ID, f"See [{KNOWN_REPO_FILE}:L1-L1] for the intro.", strict=True)
        assert KNOWN_REPO_FILE in clean
        assert any(c["path"] == KNOWN_REPO_FILE for c in cites)


class TestCosineSimilarity:
    def test_identical_vectors_return_1(self):
        from app.ask import cosine_similarity
        v = [0.1, 0.2, 0.3, 0.4]
        assert abs(cosine_similarity(v, v) - 1.0) < 1e-6

    def test_orthogonal_vectors_return_0(self):
        from app.ask import cosine_similarity
        assert abs(cosine_similarity([1, 0], [0, 1])) < 1e-6

    def test_zero_vector_returns_0(self):
        from app.ask import cosine_similarity
        assert cosine_similarity([0, 0], [1, 1]) == 0.0
