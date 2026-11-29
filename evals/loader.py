"""
Fixture loader for offline RepoAsk evaluations and e2e tests.

WHAT: Indexes local synthetic fixture directories into a SQLite DB using local embeddings.
WHY: Enables deterministic, zero-network testing and Tier A evaluation.
ALTERNATIVE REJECTED: Cloning real GitHub repos in tests — requires network and breaks determinism.
FAILS WHEN: Fixture directory is missing or local FastEmbed model is not cached/available.
"""

import json
import os
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from langchain_text_splitters import RecursiveCharacterTextSplitter  # noqa: E402
from app.ask import invalidate_repo_cache  # noqa: E402
from app.db import get_db, init_db  # noqa: E402
from app.embeddings import embed_texts, get_embed_spec  # noqa: E402
from app.ingest import LANGUAGE_MAP  # noqa: E402

FIXTURES_DIR = ROOT / "evals" / "fixtures"


def index_fixtures(db_path: str | Path) -> dict[str, str]:
    """Index all fixture repos into db_path and return {fixture_name: repo_id}."""
    os.environ["TURSO_DATABASE_URL"] = f"file:{db_path}"
    os.environ["TURSO_AUTH_TOKEN"] = ""
    os.environ["EMBED_PROVIDER"] = "local"
    init_db()

    model_name, dim = get_embed_spec("local")
    repo_ids: dict[str, str] = {}
    client = get_db()

    try:
        for repo_dir in sorted(FIXTURES_DIR.iterdir()):
            if not repo_dir.is_dir():
                continue
            name = repo_dir.name
            repo_id = f"fix_{name}"
            invalidate_repo_cache(repo_id)
            url = f"https://github.com/fixtures/{name}"

            client.execute("DELETE FROM chunks WHERE repo_id = ?", [repo_id])
            client.execute("DELETE FROM files WHERE repo_id = ?", [repo_id])
            client.execute("DELETE FROM answers WHERE repo_id = ?", [repo_id])
            client.execute("DELETE FROM repositories WHERE id = ?", [repo_id])
            client.execute(
                "INSERT INTO repositories (id, owner, name, url, embed_model, embed_dim) VALUES (?, ?, ?, ?, ?, ?)",
                [repo_id, "fixtures", name, url, f"local:{model_name}", dim],
            )

            chunks_to_insert = []
            for file_path in sorted(repo_dir.rglob("*")):
                if not file_path.is_file():
                    continue
                rel_path = str(file_path.relative_to(repo_dir)).replace("\\", "/")
                content = file_path.read_text(encoding="utf-8", errors="ignore")
                lines = content.splitlines()
                if not lines:
                    continue

                file_id = str(uuid.uuid4())[:8]
                client.execute(
                    "INSERT INTO files (id, repo_id, path, total_lines, content) VALUES (?, ?, ?, ?, ?)",
                    [file_id, repo_id, rel_path, len(lines), content],
                )

                ext = file_path.suffix.lower()
                lang = LANGUAGE_MAP.get(ext)
                if lang:
                    splitter = RecursiveCharacterTextSplitter.from_language(
                        language=lang, chunk_size=900, chunk_overlap=120
                    )
                else:
                    splitter = RecursiveCharacterTextSplitter(
                        chunk_size=900, chunk_overlap=120
                    )
                for chunk_text in splitter.split_text(content):
                    if not chunk_text.strip():
                        continue
                    idx = content.find(chunk_text[:40])
                    start_line = content[:idx].count("\n") + 1 if idx != -1 else 1
                    end_line = start_line + chunk_text.count("\n")
                    chunks_to_insert.append({
                        "id": str(uuid.uuid4())[:8],
                        "repo_id": repo_id,
                        "file_id": file_id,
                        "path": rel_path,
                        "start_line": start_line,
                        "end_line": end_line,
                        "content": chunk_text,
                    })

            if chunks_to_insert:
                vecs = embed_texts(
                    [c["content"] for c in chunks_to_insert],
                    provider="local",
                    model_name=model_name,
                )
                for c, vec in zip(chunks_to_insert, vecs):
                    client.execute(
                        "INSERT INTO chunks (id, repo_id, file_id, path, start_line, end_line, content, embedding) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        [c["id"], c["repo_id"], c["file_id"], c["path"], c["start_line"], c["end_line"], c["content"], json.dumps(vec)],
                    )
            repo_ids[name] = repo_id
    finally:
        client.close()

    return repo_ids
