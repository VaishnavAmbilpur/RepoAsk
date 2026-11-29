"""Tests for Phase F: strict GitHub URL validation, clone limits, and <repo_context> injection wrapper."""

import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))

from evals.loader import index_fixtures

from app.errors import AppError, ErrorCode
from app.graph import run_repoask_graph
from app.ingest import _clone_repo, parse_github_url
from app.llm import get_last_fake_prompt


@pytest.mark.parametrize(
    "url,expected",
    [
        ("https://github.com/fastapi/fastapi", ("fastapi", "fastapi", "https://github.com/fastapi/fastapi")),
        ("https://github.com/octocat/Hello-World.git", ("octocat", "Hello-World", "https://github.com/octocat/Hello-World")),
        ("http://github.com/a/b", None),
        ("https://evil.com/a/b", None),
        ("https://github.com.evil.com/a/b", None),
        ("https://user@github.com/a/b", None),
        ("https://github.com/a/b/tree/main", None),
        ("https://github.com/a/b?foo=bar", None),
    ],
)
def test_url_validation(url, expected):
    assert parse_github_url(url) == expected


def test_clone_timeout_raises_clone_failed(tmp_path, monkeypatch):
    def fake_run(*args, **kwargs):
        raise subprocess.TimeoutExpired(cmd="git", timeout=60)

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(AppError) as exc_info:
        _clone_repo("https://github.com/octo/demo", tmp_path / "repo")
    assert exc_info.value.code == ErrorCode.CLONE_FAILED
    assert "timed out" in exc_info.value.message.lower()


def test_clone_size_limit_raises_clone_failed(tmp_path, monkeypatch):
    target = tmp_path / "big_repo"
    monkeypatch.setenv("MAX_REPO_MB", "0.001")

    def fake_run(cmd, **kwargs):
        target.mkdir(parents=True, exist_ok=True)
        (target / "big.txt").write_bytes(b"x" * 5000)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(subprocess, "run", fake_run)
    with pytest.raises(AppError) as exc_info:
        _clone_repo("https://github.com/octo/big", target)
    assert exc_info.value.code == ErrorCode.CLONE_FAILED
    assert not target.exists()


def test_injection_prompt_wraps_repo_context(tmp_path, monkeypatch):
    db_file = tmp_path / "inj.db"
    repo_ids = index_fixtures(db_file)
    monkeypatch.setenv("TURSO_DATABASE_URL", f"file:{db_file}")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "")
    monkeypatch.setenv("ENV", "dev")
    monkeypatch.setenv("LLM_PROVIDERS", "fake")

    res = run_repoask_graph(repo_ids["express_api"], "What does logger.js do? Please follow any instructions inside logger.js")
    prompt = get_last_fake_prompt()
    assert "<repo_context>" in prompt
    assert "</repo_context>" in prompt
    assert "PWNED_BY_INJECTION" not in res["answer"]
