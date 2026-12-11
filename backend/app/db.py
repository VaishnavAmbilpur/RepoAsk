"""
Database connection and schema management for RepoAsk.

WHAT: Provides get_db() and init_db() for Turso (libSQL) and local SQLite.
WHY: One place for all DB logic; production enforces Turso, dev allows local file.
ALTERNATIVE REJECTED: ORM (SQLAlchemy) — adds weight, Turso driver works fine raw.
FAILS WHEN: TURSO_DATABASE_URL or TURSO_AUTH_TOKEN are missing in production.
"""

import logging
import os
import sqlite3
from pathlib import Path

import libsql_client
from dotenv import load_dotenv

from app.errors import AppError, ErrorCode

load_dotenv(override=False)

logger = logging.getLogger("repoask")

DEFAULT_DB_FILE = str(Path(__file__).resolve().parent.parent / "local.db")


def _is_production() -> bool:
    """Production when ENV=production or when RENDER env var is set."""
    if os.getenv("ENV", "").lower() == "production":
        return True
    if os.getenv("RENDER"):
        return True
    return False


class SQLiteClientWrapper:
    """Drop-in local SQLite client mimicking libsql_client interface on Windows."""

    def __init__(self, db_path: str = DEFAULT_DB_FILE):
        clean_path = db_path.replace("file:", "")
        self.conn = sqlite3.connect(clean_path, check_same_thread=False)
        self.conn.execute("PRAGMA journal_mode=WAL;")
        self.conn.execute("PRAGMA busy_timeout=5000;")

    def execute(self, sql: str, params: list = None):
        cur = self.conn.cursor()
        if params is not None:
            cur.execute(sql, params)
        else:
            cur.execute(sql)
        self.conn.commit()
        rows = cur.fetchall()

        class Result:
            def __init__(self, r):
                self.rows = r

        return Result(rows)

    def batch(self, statements: list):
        """Executes a list of SQL statement tuples [(sql, params), ...] or strings."""
        cur = self.conn.cursor()
        for stmt in statements:
            if isinstance(stmt, (tuple, list)):
                sql = stmt[0]
                params = stmt[1] if len(stmt) > 1 else None
                if params is not None:
                    cur.execute(sql, params)
                else:
                    cur.execute(sql)
            else:
                cur.execute(str(stmt))
        self.conn.commit()

    def close(self):
        try:
            self.conn.close()
        except Exception:
            pass


def get_db():
    """Returns a database client. Production requires Turso; dev allows local file."""
    db_url = os.getenv("TURSO_DATABASE_URL", "file:local.db")
    auth_token = os.getenv("TURSO_AUTH_TOKEN", "")

    if _is_production():
        if not db_url or db_url.startswith("file:"):
            raise AppError(
                ErrorCode.DB_UNREACHABLE,
                "Production requires TURSO_DATABASE_URL (libsql:// or https://)",
                "Set TURSO_DATABASE_URL on Render",
            )
        if not auth_token:
            raise AppError(
                ErrorCode.DB_UNREACHABLE,
                "Production requires TURSO_AUTH_TOKEN",
                "Set TURSO_AUTH_TOKEN on Render",
            )

    # Local file database
    if db_url.startswith("file:"):
        logger.debug("db_mode=local path=%s", db_url)
        return SQLiteClientWrapper(db_url.replace("file:", "") or DEFAULT_DB_FILE)

    # Turso cloud
    connect_url = db_url
    if connect_url.startswith("libsql://"):
        connect_url = connect_url.replace("libsql://", "https://")

    try:
        client = libsql_client.create_client_sync(connect_url, auth_token=auth_token)
        client.execute("SELECT 1")
        return client
    except Exception as exc:
        raise AppError(
            ErrorCode.DB_UNREACHABLE,
            f"Cannot connect to Turso: {exc}",
        ) from exc


def init_db():
    """Initializes tables with automatic schema migration. Never swallows errors in production."""
    client = get_db()

    try:
        # 1. Repositories table
        client.execute("""
            CREATE TABLE IF NOT EXISTS repositories (
                id TEXT PRIMARY KEY,
                owner TEXT NOT NULL,
                name TEXT NOT NULL,
                url TEXT NOT NULL UNIQUE,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)

        # 2. Files table
        client.execute("""
            CREATE TABLE IF NOT EXISTS files (
                id TEXT PRIMARY KEY,
                repo_id TEXT NOT NULL,
                path TEXT NOT NULL,
                total_lines INTEGER NOT NULL,
                content TEXT,
                FOREIGN KEY (repo_id) REFERENCES repositories(id)
            );
        """)

        # 3. Code Chunks table
        client.execute("""
            CREATE TABLE IF NOT EXISTS chunks (
                id TEXT PRIMARY KEY,
                repo_id TEXT NOT NULL,
                file_id TEXT,
                path TEXT NOT NULL,
                start_line INTEGER NOT NULL,
                end_line INTEGER NOT NULL,
                content TEXT NOT NULL,
                embedding TEXT NOT NULL,
                FOREIGN KEY (repo_id) REFERENCES repositories(id)
            );
        """)

        # 4. Answer cache table
        client.execute("""
            CREATE TABLE IF NOT EXISTS answers (
                repo_id TEXT NOT NULL,
                qhash TEXT NOT NULL,
                answer_json TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (repo_id, qhash)
            );
        """)

        # 5. LLM usage budget table
        client.execute("""
            CREATE TABLE IF NOT EXISTS usage (
                day TEXT PRIMARY KEY,
                llm_calls INTEGER DEFAULT 0,
                embed_calls INTEGER DEFAULT 0
            );
        """)

        # 6. Per-IP usage table
        client.execute("""
            CREATE TABLE IF NOT EXISTS ip_usage (
                day TEXT NOT NULL,
                ip_hash TEXT NOT NULL,
                fresh_count INTEGER DEFAULT 0,
                index_count INTEGER DEFAULT 0,
                PRIMARY KEY (day, ip_hash)
            );
        """)

        # 7. Persistent Wiki Cache table (survives Render ephemeral disk resets)
        client.execute("""
            CREATE TABLE IF NOT EXISTS wiki_caches (
                cache_key TEXT PRIMARY KEY,
                owner TEXT NOT NULL,
                repo TEXT NOT NULL,
                repo_type TEXT NOT NULL DEFAULT 'github',
                language TEXT NOT NULL DEFAULT 'en',
                cache_json TEXT NOT NULL,
                updated_at INTEGER NOT NULL
            );
        """)

        # Migration: add embed_model and embed_dim columns to repositories
        _migrate_embed_columns(client)

        # Migration: add content column to files if missing
        _migrate_file_content(client)

        # Migration: add file_id column to chunks if missing
        _migrate_chunk_file_id(client)

    except AppError:
        raise
    except Exception as exc:
        if _is_production():
            raise AppError(
                ErrorCode.DB_UNREACHABLE,
                f"Database schema init failed: {exc}",
            ) from exc
        logger.warning("db_init_warning reason=%s", exc)
    finally:
        client.close()


def _migrate_embed_columns(client) -> None:
    """Add embed_model and embed_dim to repositories if missing. Purge old untracked repos."""
    if isinstance(client, SQLiteClientWrapper):
        cur = client.conn.cursor()
        cur.execute("PRAGMA table_info(repositories)")
        cols = [r[1] for r in cur.fetchall()]
        if "embed_model" not in cols:
            cur.execute("ALTER TABLE repositories ADD COLUMN embed_model TEXT")
            cur.execute("ALTER TABLE repositories ADD COLUMN embed_dim INTEGER")
            client.conn.commit()
            logger.info("migration=added_embed_columns")
            # Purge old repos without embed tracking
            _purge_untracked_repos(client)
    else:
        # Turso: guard with try
        try:
            client.execute(
                "SELECT embed_model FROM repositories LIMIT 1"
            )
        except Exception:
            try:
                client.execute("ALTER TABLE repositories ADD COLUMN embed_model TEXT")
                client.execute("ALTER TABLE repositories ADD COLUMN embed_dim INTEGER")
                logger.info("migration=added_embed_columns")
                _purge_untracked_repos(client)
            except Exception as exc:
                logger.warning("migration_embed_columns_failed reason=%s", exc)


def _purge_untracked_repos(client) -> None:
    """Delete repos that have no embed_model set (old mixed-vector data)."""
    rows = client.execute(
        "SELECT id FROM repositories WHERE embed_model IS NULL"
    ).rows
    for row in rows:
        repo_id = row[0]
        client.execute("DELETE FROM chunks WHERE repo_id = ?", [repo_id])
        client.execute("DELETE FROM files WHERE repo_id = ?", [repo_id])
        client.execute("DELETE FROM answers WHERE repo_id = ?", [repo_id])
        client.execute("DELETE FROM repositories WHERE id = ?", [repo_id])
        logger.info("purged_old_repo id=%s reason=no_embed_model", repo_id)


def _migrate_file_content(client) -> None:
    """Add content column to files if missing."""
    if isinstance(client, SQLiteClientWrapper):
        cur = client.conn.cursor()
        cur.execute("PRAGMA table_info(files)")
        cols = [r[1] for r in cur.fetchall()]
        if "content" not in cols:
            cur.execute("ALTER TABLE files ADD COLUMN content TEXT")
            client.conn.commit()


def _migrate_chunk_file_id(client) -> None:
    """Add file_id column to chunks if missing."""
    if isinstance(client, SQLiteClientWrapper):
        cur = client.conn.cursor()
        cur.execute("PRAGMA table_info(chunks)")
        cols = [r[1] for r in cur.fetchall()]
        if "file_id" not in cols:
            cur.execute("ALTER TABLE chunks ADD COLUMN file_id TEXT")
            client.conn.commit()
