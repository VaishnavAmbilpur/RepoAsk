"""
Post-deploy smoke & contract verification against live Render + Vercel URLs.

WHAT: Checks /healthz, /readyz, CORS, /repos, error envelopes, and optional cached /ask.
WHY: Catches deploy regressions (missing env vars, CORS mismatch, cold start) after push.
ALTERNATIVE REJECTED: Manual browser clicking after every push — slow and error-prone.
FAILS WHEN: Any deployed endpoint fails or returns an unexpected status/shape.
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
OUT_FILE = ROOT / "docs" / "evidence" / "deployed_check.json"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--api", default=os.getenv("BACKEND_URL", ""))
    parser.add_argument("--frontend", default=os.getenv("FRONTEND_URL", ""))
    parser.add_argument("--admin-token", default=os.getenv("ADMIN_TOKEN", ""))
    args = parser.parse_args()

    api = args.api.rstrip("/")
    frontend = args.frontend.rstrip("/")
    if not api or not frontend:
        print("[SKIP] BACKEND_URL or FRONTEND_URL not set")
        return 0

    results: dict[str, dict] = {}
    failed = 0

    def record(name: str, ok: bool, detail: str) -> None:
        nonlocal failed
        if not ok:
            failed += 1
        results[name] = {"ok": ok, "detail": detail}
        print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")

    # 1. Wait up to 90s for /healthz (cold start)
    deadline = time.time() + 90
    healthy = False
    while time.time() < deadline:
        try:
            r = httpx.get(f"{api}/healthz", timeout=10.0)
            if r.status_code == 200:
                healthy = True
                break
        except Exception:
            pass
        time.sleep(3)
    record("healthz", healthy, "200 ok" if healthy else "timed out after 90s")

    # 2. /readyz
    try:
        r = httpx.get(f"{api}/readyz", timeout=15.0)
        data = r.json()
        bad = [k for k, v in data.get("checks", {}).items() if not v.get("ok")]
        record("readyz", r.status_code == 200 and not bad, f"status={r.status_code} failed_checks={bad}")
    except Exception as exc:
        record("readyz", False, str(exc))

    # 3. CORS
    try:
        r_ok = httpx.options(f"{api}/api/v1/repos", headers={"Origin": frontend, "Access-Control-Request-Method": "GET"}, timeout=10.0)
        r_bad = httpx.options(f"{api}/api/v1/repos", headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "GET"}, timeout=10.0)
        cors_ok = r_ok.headers.get("access-control-allow-origin") == frontend and "access-control-allow-origin" not in r_bad.headers
        record("cors", cors_ok, f"allowed={r_ok.headers.get('access-control-allow-origin')}")
    except Exception as exc:
        record("cors", False, str(exc))

    # 4. List repos
    repos = []
    try:
        r = httpx.get(f"{api}/api/v1/repos", timeout=15.0)
        repos = r.json().get("repositories", [])
        record("list_repos", r.status_code == 200, f"count={len(repos)}")
    except Exception as exc:
        record("list_repos", False, str(exc))

    # 5. 404 error envelope
    try:
        r = httpx.get(f"{api}/api/v1/repos/nonexistent_check_999", timeout=10.0)
        err = r.json().get("error", {})
        record("error_envelope", r.status_code == 404 and err.get("code") == "REPO_NOT_FOUND", f"code={err.get('code')}")
    except Exception as exc:
        record("error_envelope", False, str(exc))

    # 6. URL_INVALID
    try:
        r = httpx.post(f"{api}/api/v1/repos", json={"url": "https://evil.com/a/b"}, timeout=10.0)
        err = r.json().get("error", {})
        record("url_invalid", r.status_code == 400 and err.get("code") == "URL_INVALID", f"code={err.get('code')}")
    except Exception as exc:
        record("url_invalid", False, str(exc))

    # 7. Cached sample question if demo_repos.json matches an indexed repo
    demo_file = ROOT / "scripts" / "demo_repos.json"
    if demo_file.exists() and repos:
        demos = json.loads(demo_file.read_text(encoding="utf-8"))
        repo_by_url = {rp["url"]: rp["id"] for rp in repos}
        for d in demos:
            if d["url"] in repo_by_url and d.get("sample_question"):
                rid = repo_by_url[d["url"]]
                r = httpx.post(f"{api}/api/v1/repos/{rid}/ask", json={"question": d["sample_question"]}, timeout=20.0)
                is_cached = '"cached": true' in r.text
                record("cached_ask", is_cached, f"repo={rid} cached={is_cached}")
                break

    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUT_FILE.write_text(json.dumps(results, indent=2), encoding="utf-8")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

