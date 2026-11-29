"""
Local smoke test for RepoAsk backend.

WHAT: Starts uvicorn in dev mode with a temp local DB, checks /healthz and /readyz, then stops.
WHY: Verifies the app boots cleanly and readiness checks respond as expected.
ALTERNATIVE REJECTED: Only testing via FastAPI TestClient — misses uvicorn/lifespan issues.
FAILS WHEN: Server fails to boot within 30s or /healthz or /readyz return unexpected responses.
"""

import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    backend_dir = root / "backend"
    port = _free_port()

    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "smoke.db"
        env = os.environ.copy()
        env["ENV"] = "dev"
        env["TURSO_DATABASE_URL"] = f"file:{db_path}"
        env["TURSO_AUTH_TOKEN"] = ""
        env.pop("RENDER", None)

        proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
            cwd=str(backend_dir),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        try:
            base = f"http://127.0.0.1:{port}"
            deadline = time.time() + 30
            healthy = False
            while time.time() < deadline:
                try:
                    r = httpx.get(f"{base}/healthz", timeout=2.0)
                    if r.status_code == 200 and r.json().get("status") == "ok":
                        healthy = True
                        break
                except Exception:
                    pass
                time.sleep(0.5)

            if not healthy:
                print("[FAIL] /healthz did not become healthy within 30s")
                return 1
            print("[PASS] /healthz returned 200 ok")

            r = httpx.get(f"{base}/readyz", timeout=5.0)
            data = r.json()
            checks = data.get("checks", {})
            expected = {"db", "db_persistent", "api_key_present", "git_available"}
            missing = expected - set(checks.keys())
            if missing:
                print(f"[FAIL] /readyz missing checks: {missing}")
                return 1
            print(f"[PASS] /readyz returned status={r.status_code} checks={list(checks.keys())}")
            return 0
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    sys.exit(main())

