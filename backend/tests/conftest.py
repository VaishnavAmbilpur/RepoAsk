"""Shared pytest fixtures for fast offline RepoAsk tests."""

import os

import pytest


@pytest.fixture(autouse=True)
def _default_offline_env(tmp_path, monkeypatch):
    """Ensure every test defaults to an isolated file: DB and fake LLM (never production)."""
    if not os.environ.get("TURSO_DATABASE_URL", "").startswith("file:"):
        monkeypatch.setenv("TURSO_DATABASE_URL", f"file:{tmp_path / 'default.db'}")
    monkeypatch.setenv("TURSO_AUTH_TOKEN", "")
    monkeypatch.setenv("ENV", "dev")
    monkeypatch.delenv("RENDER", raising=False)


class FakeLLM:
    """Deterministic canned LLM for unit tests."""

    def __init__(self, reply: str = "# Answer\n\nSee [app.py:1-2]."):
        self.reply = reply
        self.calls = 0

    def __call__(self, *args, **kwargs):
        self.calls += 1
        return self.reply


@pytest.fixture
def fake_llm():
    return FakeLLM()


@pytest.fixture
def fixed_embeddings(monkeypatch):
    """Monkeypatch embedding calls to return fixed 384-d unit vectors."""
    vec = [1.0] + [0.0] * 383
    monkeypatch.setattr("app.embeddings.embed_query", lambda *a, **kw: vec)
    monkeypatch.setattr("app.ask.embed_query", lambda *a, **kw: vec)
    monkeypatch.setattr("app.embeddings.embed_texts", lambda texts, **kw: [vec for _ in texts])
    return vec

