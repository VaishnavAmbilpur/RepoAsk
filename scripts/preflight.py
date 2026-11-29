"""
Pre-flight environment and dependency check for RepoAsk.

WHAT: Checks required env vars, Turso URL shape, git, Python version, and fastembed.
WHY: Catches misconfigurations before deploying or pushing to main.
ALTERNATIVE REJECTED: Discovering missing env vars after a 5-minute Render build.
FAILS WHEN: Any required production variable or runtime dependency is missing.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

from dotenv import load_dotenv


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    env_file = root / "backend" / ".env"
    if env_file.exists():
        load_dotenv(env_file, override=False)

    checks: list[tuple[str, bool, str]] = []

    py_ok = sys.version_info >= (3, 11)
    checks.append(("python >= 3.11", py_ok, f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"))

    git_path = shutil.which("git")
    git_detail = "missing"
    if git_path:
        res = subprocess.run(["git", "--version"], capture_output=True, text=True)
        git_detail = res.stdout.strip() if res.returncode == 0 else "error"
    checks.append(("git available", bool(git_path), git_detail))

    try:
        import fastembed  # noqa: F401
        fe_ok = True
        fe_detail = "importable"
    except Exception as exc:
        fe_ok = False
        fe_detail = str(exc)
    checks.append(("fastembed importable", fe_ok, fe_detail))

    db_url = os.getenv("TURSO_DATABASE_URL", "")
    token = os.getenv("TURSO_AUTH_TOKEN", "")
    is_prod = os.getenv("ENV", "").lower() == "production" or bool(os.getenv("RENDER"))

    if is_prod:
        url_ok = db_url.startswith(("libsql://", "https://"))
        checks.append(("TURSO_DATABASE_URL (prod)", url_ok, "valid shape" if url_ok else "must start with libsql:// or https://"))
        checks.append(("TURSO_AUTH_TOKEN (prod)", bool(token), "set" if token else "missing"))
        checks.append(("FRONTEND_ORIGIN (prod)", bool(os.getenv("FRONTEND_ORIGIN")), "set" if os.getenv("FRONTEND_ORIGIN") else "missing"))
    else:
        checks.append(("TURSO_DATABASE_URL (dev)", True, db_url or "file:local.db (default)"))

    has_key = bool(os.getenv("OPENROUTER_API_KEY"))
    checks.append(("OPENROUTER_API_KEY", has_key, "set" if has_key else "missing"))

    if db_url.startswith(("libsql://", "https://")) and token:
        try:
            import libsql_client
            connect_url = db_url.replace("libsql://", "https://") if db_url.startswith("libsql://") else db_url
            client = libsql_client.create_client_sync(connect_url, auth_token=token)
            client.execute("SELECT 1")
            client.close()
            checks.append(("Turso SELECT 1", True, "ok"))
        except Exception as exc:
            checks.append(("Turso SELECT 1", False, str(exc)))

    failed = 0
    for name, ok, detail in checks:
        status = "PASS" if ok else "FAIL"
        if not ok:
            failed += 1
        print(f"[{status}] {name}: {detail}")

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

