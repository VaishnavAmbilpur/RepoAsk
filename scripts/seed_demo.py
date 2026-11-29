"""
Seed demo repositories and warm answer cache against a deployed RepoAsk API.

WHAT: Reads scripts/demo_repos.json, indexes each repo, and asks 1 sample question using X-Admin-Token.
WHY: Populates pre-indexed demo repos and cached answers so visitors spend zero LLM quota.
ALTERNATIVE REJECTED: Manually pasting URLs in the UI after every DB reset.
FAILS WHEN: API is unreachable or ADMIN_TOKEN is missing/invalid.
"""

import argparse
import json
import os
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
DEMO_FILE = ROOT / "scripts" / "demo_repos.json"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--api", required=True, help="Backend base URL, e.g. https://repoask-api.onrender.com")
    args = parser.parse_args()

    api = args.api.rstrip("/")
    admin_token = os.getenv("ADMIN_TOKEN", "")
    headers = {"X-Admin-Token": admin_token} if admin_token else {}

    repos = json.loads(DEMO_FILE.read_text(encoding="utf-8"))
    for entry in repos:
        url = entry["url"]
        if "<" in url:
            print(f"[SKIP] Placeholder URL: {url}")
            continue
        print(f"Indexing {url} ...")
        r = httpx.post(f"{api}/api/v1/repos", json={"url": url}, headers=headers, timeout=120.0)
        if r.status_code != 200:
            print(f"[FAIL] {url}: {r.status_code} {r.text[:200]}")
            continue
        repo_id = r.json()["data"]["repo_id"]
        print(f"[OK] Indexed {url} -> repo_id={repo_id}")

        q = entry.get("sample_question")
        if q:
            ra = httpx.post(
                f"{api}/api/v1/repos/{repo_id}/ask",
                json={"question": q},
                headers=headers,
                timeout=60.0,
            )
            print(f"  Asked '{q}' -> HTTP {ra.status_code}")

    return 0


if __name__ == "__main__":
    sys.exit(main())

