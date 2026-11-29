"""
Local smoke test for RepoAsk backend.

WHAT: Starts uvicorn in dev mode with a temp local DB, checks /healthz and /readyz, then stops.
WHY: Verifies the app boots cleanly and readiness checks respond as expected.
ALTERNATIVE REJECTED: Only testing via FastAPI TestClient — misses uvicorn/lifespan issues.
FAILS WHEN: Server fails to boot within 30s or /healthz or /readyz return unexpected responses.
"""

import os
import signal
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


def _kill_tree(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    else:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except OSError:
            proc.kill()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass


def _print_tail(log_path: Path, n: int = 30) -> None:
    if not log_path.exists():
        return
    lines = log_path.read_text(encoding="utf-8", errors="ignore").splitlines()
    if lines:
        print(f"--- Server log tail (last {min(n, len(lines))} lines) ---", flush=True)
        for line in lines[-n:]:
            print(line, flush=True)


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    backend_dir = root / "backend"
    port = _free_port()

    with tempfile.TemporaryDirectory() as tmp:
        db_path = Path(tmp) / "smoke.db"
        log_path = Path(tmp) / "smoke_server.log"
        env = os.environ.copy()
        env["ENV"] = "dev"
        env["TURSO_DATABASE_URL"] = f"file:{db_path}"
        env["TURSO_AUTH_TOKEN"] = ""
        env.pop("RENDER", None)

        log_fh = open(log_path, "w", encoding="utf-8")
        popen_kwargs: dict = {}
        if os.name != "nt":
            popen_kwargs["start_new_session"] = True
        proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
            cwd=str(backend_dir),
            env=env,
            stdout=log_fh,
            stderr=subprocess.STDOUT,
            **popen_kwargs,
        )
        try:
            base = f"http://127.0.0.1:{port}"
            deadline = time.time() + 30
            healthy = False
            while time.time() < deadline:
                if proc.poll() is not None:
                    break
                try:
                    r = httpx.get(f"{base}/healthz", timeout=2.0)
                    if r.status_code == 200 and r.json().get("status") == "ok":
                        healthy = True
                        break
                except Exception:
                    pass
                time.sleep(0.5)

            if not healthy:
                print("[FAIL] /healthz did not become healthy within 30s", flush=True)
                log_fh.flush()
                _print_tail(log_path)
                return 1
            print("[PASS] /healthz returned 200 ok", flush=True)

            r = httpx.get(f"{base}/readyz", timeout=5.0)
            data = r.json()
            checks = data.get("checks", {})
            expected = {"db", "db_persistent", "api_key_present", "git_available"}
            missing = expected - set(checks.keys())
            if missing:
                print(f"[FAIL] /readyz missing checks: {missing}", flush=True)
                return 1
            print(f"[PASS] /readyz returned status={r.status_code} checks={list(checks.keys())}", flush=True)
            return 0
        finally:
            _kill_tree(proc)
            log_fh.close()


if __name__ == "__main__":
    sys.exit(main())
