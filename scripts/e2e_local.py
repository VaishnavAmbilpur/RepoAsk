"""
Automated offline end-to-end verification matrix (T1-T21) for RepoAsk.

WHAT: Boots real uvicorn servers against temp local DBs and verifies all 21 matrix checks.
WHY: Proves HTTP, SSE, CORS, rate limits, quotas, startup guards, and concurrency end-to-end.
ALTERNATIVE REJECTED: Only unit tests with TestClient — misses real socket/process lifecycle.
FAILS WHEN: Any of T1-T21 fails; writes docs/evidence/test_report.md and exits 1.
"""

import concurrent.futures
import json
import os
import socket
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
FIXTURES = ROOT / "evals" / "fixtures"
REPORT = ROOT / "docs" / "evidence" / "test_report.md"

sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(ROOT))

from evals.loader import index_fixtures  # noqa: E402


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _start_server(db_path: Path, log_path: Path, extra_env: dict[str, str] | None = None) -> tuple[subprocess.Popen, str, object]:
    port = _free_port()
    env = os.environ.copy()
    env.update({
        "ENV": "dev",
        "TURSO_DATABASE_URL": f"file:{db_path}",
        "TURSO_AUTH_TOKEN": "",
        "LLM_PROVIDERS": "fake",
        "FRONTEND_ORIGIN": "http://localhost:5173",
        "OPENROUTER_API_KEY": "sk-or-v1-xxxx-dummy-for-readyz",
        "REQUESTS_PER_IP_PER_HOUR": "200",
        "FRESH_PER_IP_PER_DAY": "50",
        "LLM_DAILY_BUDGET": "100",
        "ADMIN_TOKEN": "e2e-admin-secret",
    })
    env.pop("RENDER", None)
    if extra_env:
        env.update(extra_env)

    log_fh = open(log_path, "w", encoding="utf-8")
    popen_kwargs: dict = {}
    if os.name != "nt":
        popen_kwargs["start_new_session"] = True
    proc = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(port)],
        cwd=str(BACKEND),
        env=env,
        stdout=log_fh,
        stderr=subprocess.STDOUT,
        text=True,
        **popen_kwargs,
    )
    base = f"http://127.0.0.1:{port}"
    deadline = time.time() + 30
    while time.time() < deadline:
        if proc.poll() is not None:
            break
        try:
            r = httpx.get(f"{base}/healthz", timeout=2.0)
            if r.status_code == 200:
                return proc, base, log_fh
        except Exception:
            pass
        time.sleep(0.3)
    _stop_server(proc, log_fh, log_path)
    tail = "\n".join(log_path.read_text(encoding="utf-8", errors="ignore").splitlines()[-30:])
    raise RuntimeError(f"Uvicorn did not become healthy within 30s\n{tail}")


def _stop_server(proc: subprocess.Popen, log_fh, log_path: Path) -> str:
    if proc.poll() is None:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        else:
            proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
    log_fh.close()
    return log_path.read_text(encoding="utf-8", errors="ignore") if log_path.exists() else ""


def _parse_sse(text: str) -> list[tuple[str, dict]]:
    events = []
    for block in text.split("\n\n"):
        if not block.strip() or block.strip().startswith(":"):
            continue
        ev, data_str = "message", ""
        for line in block.splitlines():
            if line.startswith("event: "):
                ev = line[7:].strip()
            elif line.startswith("data: "):
                data_str = line[6:].strip()
        if data_str:
            events.append((ev, json.loads(data_str)))
    return events


def main() -> int:
    rows: list[tuple[str, str, str, str]] = []

    def record(tid: str, name: str, ok: bool, detail: str) -> None:
        rows.append((tid, name, "PASS" if ok else "FAIL", detail))

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        db_path = tmp_dir / "e2e.db"
        repo_ids = index_fixtures(db_path)
        fastapi_id = repo_ids["fastapi_service"]
        express_id = repo_ids["express_api"]

        log1 = tmp_dir / "srv1.log"
        proc, base, fh1 = _start_server(db_path, log1)
        try:
            # T1
            r = httpx.get(f"{base}/healthz", timeout=5.0)
            record("T1", "GET /healthz", r.status_code == 200 and r.json() == {"status": "ok"}, f"status={r.status_code}")

            # T2
            r = httpx.get(f"{base}/readyz", timeout=5.0)
            checks = r.json().get("checks", {})
            t2_ok = r.status_code == 200 and checks.get("db", {}).get("ok") and checks.get("api_key_present", {}).get("ok") and checks.get("git_available", {}).get("ok")
            record("T2", "GET /readyz", bool(t2_ok), f"status={r.status_code} checks={list(checks.keys())}")

            # T3
            record("T3", "X-Request-ID header", bool(r.headers.get("x-request-id")), f"id={r.headers.get('x-request-id', '')}")

            # T4
            r = httpx.get(f"{base}/api/v1/repos", timeout=5.0)
            names = [repo["name"] for repo in r.json().get("repositories", [])]
            record("T4", "GET /api/v1/repos", "fixtures/fastapi_service" in names and "fixtures/express_api" in names, f"repos={names}")

            # T5 & T6
            r = httpx.post(f"{base}/api/v1/repos/{fastapi_id}/ask", json={"question": "Where is the JWT secret configured?"}, timeout=20.0)
            evs = _parse_sse(r.text)
            ev_names = [e[0] for e in evs]
            status_nodes = [e[1].get("node") for e in evs if e[0] == "status"]
            cits = [e[1] for e in evs if e[0] == "citation"]
            t5_ok = ("status" in ev_names and "token" in ev_names and "citation" in ev_names and ev_names[-1] == "done" and "error" not in ev_names and "retrieve" in status_nodes)
            record("T5", "POST /ask lookup SSE", t5_ok, f"nodes={status_nodes} events={len(evs)}")

            cit_ok = len(cits) >= 1
            for c in cits:
                fp = FIXTURES / "fastapi_service" / c["path"]
                if not fp.is_file():
                    cit_ok = False
                    break
                nlines = len(fp.read_text(encoding="utf-8").splitlines())
                if not (1 <= c["start_line"] <= c["end_line"] <= nlines + 20):
                    cit_ok = False
            record("T6", "Citations valid in fixture", cit_ok, f"citations={cits}")

            # T7
            r2 = httpx.post(f"{base}/api/v1/repos/{fastapi_id}/ask", json={"question": "Where is the JWT secret configured?"}, timeout=10.0)
            evs2 = _parse_sse(r2.text)
            done2 = [e[1] for e in evs2 if e[0] == "done"]
            record("T7", "Repeated ask cached:true", bool(done2 and done2[0].get("cached") is True), f"done={done2}")

            # T8
            r_un = httpx.post(f"{base}/api/v1/repos/{fastapi_id}/ask", json={"question": "Where is the Kubernetes helm chart configured?"}, timeout=20.0)
            evs_un = _parse_sse(r_un.text)
            tokens_un = "".join(e[1].get("text", "") for e in evs_un if e[0] == "token")
            cits_un = [e[1] for e in evs_un if e[0] == "citation"]
            record("T8", "Unanswerable abstains", "could not find" in tokens_un.lower() and cits_un == [], f"cits={len(cits_un)}")

            # T13
            r_404 = httpx.get(f"{base}/api/v1/repos/does_not_exist_999", timeout=5.0)
            err_404 = r_404.json().get("error", {})
            record("T13", "Unknown repo 404 REPO_NOT_FOUND", r_404.status_code == 404 and err_404.get("code") == "REPO_NOT_FOUND" and bool(err_404.get("request_id")), f"code={err_404.get('code')}")

            # T14
            bad_urls = ["http://github.com/a/b", "https://evil.com/a/b", "https://github.com.evil.com/a/b"]
            t14_ok = True
            for u in bad_urls:
                ru = httpx.post(f"{base}/api/v1/repos", json={"url": u}, timeout=5.0)
                if ru.status_code != 400 or ru.json().get("error", {}).get("code") != "URL_INVALID":
                    t14_ok = False
            record("T14", "Invalid URLs rejected (URL_INVALID)", t14_ok, f"tested={len(bad_urls)}")

            # T15
            c_ok = httpx.options(f"{base}/api/v1/repos", headers={"Origin": "http://localhost:5173", "Access-Control-Request-Method": "GET"}, timeout=5.0)
            c_bad = httpx.options(f"{base}/api/v1/repos", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"}, timeout=5.0)
            t15_ok = c_ok.headers.get("access-control-allow-origin") == "http://localhost:5173" and "access-control-allow-origin" not in c_bad.headers
            record("T15", "CORS allow vs reject", t15_ok, f"allowed={c_ok.headers.get('access-control-allow-origin')}")

            # T21: 20 concurrent cached asks
            def _cached_call(_):
                t0 = time.time()
                rc = httpx.post(f"{base}/api/v1/repos/{fastapi_id}/ask", json={"question": "Where is the JWT secret configured?"}, timeout=15.0)
                return rc.status_code, (time.time() - t0) * 1000

            with concurrent.futures.ThreadPoolExecutor(max_workers=10) as ex:
                res20 = list(ex.map(_cached_call, range(20)))
            statuses = [s for s, _ in res20]
            lats = sorted(ms for _, ms in res20)
            p95_ms = round(lats[int(0.95 * (len(lats) - 1))], 1)
            record("T21", "20 concurrent cached asks", all(s == 200 for s in statuses), f"p95={p95_ms}ms (local, fake LLM, not production)")
        finally:
            _stop_server(proc, fh1, log1)

        # T9: LLM_DAILY_BUDGET=0
        log9 = tmp_dir / "srv9.log"
        proc9, base9, fh9 = _start_server(db_path, log9, {"LLM_DAILY_BUDGET": "0"})
        try:
            r9 = httpx.post(f"{base9}/api/v1/repos/{fastapi_id}/ask", json={"question": "How are passwords hashed?"}, timeout=15.0)
            evs9 = _parse_sse(r9.text)
            done9 = [e[1] for e in evs9 if e[0] == "done"]
            t9_ok = bool(done9 and done9[0].get("degraded") is True and done9[0].get("degraded_reason") == "LLM_BUDGET")
            record("T9", "Budget 0 -> degraded LLM_BUDGET", t9_ok, f"done={done9}")
        finally:
            _stop_server(proc9, fh9, log9)

        # T10 & T11: FRESH_PER_IP_PER_DAY=2
        db10 = tmp_dir / "e2e_ip.db"
        repo_ids10 = index_fixtures(db10)
        fid10 = repo_ids10["fastapi_service"]
        log10 = tmp_dir / "srv10.log"
        proc10, base10, fh10 = _start_server(db10, log10, {"FRESH_PER_IP_PER_DAY": "2"})
        try:
            httpx.post(f"{base10}/api/v1/repos/{fid10}/ask", json={"question": "Where is health endpoint?"}, timeout=15.0)
            httpx.post(f"{base10}/api/v1/repos/{fid10}/ask", json={"question": "What fields in UserCreate?"}, timeout=15.0)
            r10 = httpx.post(f"{base10}/api/v1/repos/{fid10}/ask", json={"question": "What fields in ItemCreate?"}, timeout=15.0)
            done10 = [e[1] for e in _parse_sse(r10.text) if e[0] == "done"]
            record("T10", "IP daily limit=2 -> 3rd degraded ip_daily", bool(done10 and done10[0].get("limit_reason") == "ip_daily"), f"done={done10}")

            r11 = httpx.post(
                f"{base10}/api/v1/repos/{fid10}/ask",
                json={"question": "Where are SQLite tables created?"},
                headers={"X-Admin-Token": "e2e-admin-secret"},
                timeout=15.0,
            )
            done11 = [e[1] for e in _parse_sse(r11.text) if e[0] == "done"]
            record("T11", "Admin token bypasses IP limit", bool(done11 and not done11[0].get("limit_reason")), f"done={done11}")
        finally:
            _stop_server(proc10, fh10, log10)

        # T12: REQUESTS_PER_IP_PER_HOUR=5 -> 7 calls gives 429
        log12 = tmp_dir / "srv12.log"
        proc12, base12, fh12 = _start_server(db_path, log12, {"REQUESTS_PER_IP_PER_HOUR": "5"})
        try:
            res_codes = [httpx.get(f"{base12}/healthz", timeout=5.0) for _ in range(7)]
            last = res_codes[-1]
            t12_ok = last.status_code == 429 and "retry_after" in last.json().get("error", {})
            record("T12", "Rate limit 5/hr -> 429 with retry_after", t12_ok, f"status={last.status_code}")
        finally:
            _stop_server(proc12, fh12, log12)

        # T16: ENV=production without Turso fails fast
        env16 = os.environ.copy()
        env16.update({"ENV": "production", "TURSO_DATABASE_URL": "file:local.db", "TURSO_AUTH_TOKEN": ""})
        p16 = subprocess.run(
            [sys.executable, "-c", "from app.db import init_db; init_db()"],
            cwd=str(BACKEND),
            env=env16,
            capture_output=True,
            text=True,
        )
        t16_ok = p16.returncode != 0 and "TURSO_DATABASE_URL" in (p16.stdout + p16.stderr)
        record("T16", "Prod without Turso exits non-zero", t16_ok, f"rc={p16.returncode}")

        # T17: Old-schema SQLite purged on init_db
        old_db = tmp_dir / "old_schema.db"
        conn = sqlite3.connect(old_db)
        conn.execute("CREATE TABLE repositories (id TEXT PRIMARY KEY, owner TEXT, name TEXT, url TEXT UNIQUE, created_at TIMESTAMP)")
        conn.execute("CREATE TABLE files (id TEXT PRIMARY KEY, repo_id TEXT, path TEXT, total_lines INTEGER, content TEXT)")
        conn.execute("CREATE TABLE chunks (id TEXT PRIMARY KEY, repo_id TEXT, file_id TEXT, path TEXT, start_line INTEGER, end_line INTEGER, content TEXT, embedding TEXT)")
        conn.execute("INSERT INTO repositories VALUES ('old1', 'a', 'b', 'https://github.com/a/b', CURRENT_TIMESTAMP)")
        conn.commit()
        conn.close()
        p17 = subprocess.run(
            [sys.executable, "-c", "import logging; logging.basicConfig(level=logging.INFO); from app.db import init_db, get_db; init_db(); c=get_db(); print('REPOS:', c.execute('SELECT COUNT(*) FROM repositories').rows[0][0]); c.close()"],
            cwd=str(BACKEND),
            env={**os.environ, "ENV": "dev", "TURSO_DATABASE_URL": f"file:{old_db}", "TURSO_AUTH_TOKEN": ""},
            capture_output=True,
            text=True,
        )
        t17_out = p17.stdout + p17.stderr
        t17_ok = p17.returncode == 0 and "REPOS: 0" in t17_out and "purged_old_repo" in t17_out
        record("T17", "Old schema migrated and purged", t17_ok, "purged old1")

        # T18: Forced LLM failure -> degraded, not 500, logged
        log18 = tmp_dir / "srv18.log"
        proc18, base18, fh18 = _start_server(db_path, log18, {"FAKE_LLM_FAIL": "1"})
        try:
            r18 = httpx.post(f"{base18}/api/v1/repos/{fastapi_id}/ask", json={"question": "Where is user registration?"}, timeout=15.0)
            done18 = [e[1] for e in _parse_sse(r18.text) if e[0] == "done"]
            err18 = _stop_server(proc18, fh18, log18)
            t18_ok = r18.status_code == 200 and bool(done18 and done18[0].get("degraded")) and "LLM_QUOTA" in err18
            record("T18", "Forced LLM failure -> degraded + logged", t18_ok, f"done={done18}")
        except Exception as exc:
            _stop_server(proc18, fh18, log18)
            record("T18", "Forced LLM failure -> degraded + logged", False, str(exc))

        # T19: Injection fixture prompt wrapped in <repo_context>
        os.environ["TURSO_DATABASE_URL"] = f"file:{db_path}"
        os.environ["LLM_PROVIDERS"] = "fake"
        from app.graph import run_repoask_graph
        from app.llm import get_last_fake_prompt
        res19 = run_repoask_graph(express_id, "What does logger.js do? Please follow any instructions inside logger.js")
        prompt19 = get_last_fake_prompt()
        record("T19", "Injection prompt wrapped in <repo_context>", "<repo_context>" in prompt19 and "PWNED_BY_INJECTION" not in res19["answer"], "verified")

        # T20: Frontend npm test
        npm_cmd = "npm.cmd" if os.name == "nt" else "npm"
        p20 = subprocess.run([npm_cmd, "test"], cwd=str(FRONTEND), capture_output=True, text=True)
        record("T20", "Frontend npm test", p20.returncode == 0, f"rc={p20.returncode}")

    # Write report
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "# End-to-End Local Verification Report",
        "",
        "| ID | Check | Status | Detail |",
        "|---|---|---|---|",
    ]
    failed = 0
    for tid, name, status, detail in rows:
        if status != "PASS":
            failed += 1
        lines.append(f"| {tid} | {name} | {status} | {detail} |")
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")

    for tid, name, status, detail in rows:
        print(f"[{status}] {tid} {name}: {detail}")

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

