"""
Validate golden evaluation dataset against actual fixture files.

WHAT: Verifies every expected_files path in golden.jsonl exists in its fixture directory.
WHY: Prevents broken eval datasets where questions reference nonexistent files.
ALTERNATIVE REJECTED: Discovering typos at eval runtime — wastes time and skews metrics.
FAILS WHEN: Any expected_files path is missing from evals/fixtures/<repo>/.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GOLDEN = ROOT / "evals" / "datasets" / "golden.jsonl"
FIXTURES = ROOT / "evals" / "fixtures"


def main() -> int:
    if not GOLDEN.exists():
        print(f"[FAIL] Missing {GOLDEN}")
        return 1

    errors = 0
    rows = 0
    for lineno, line in enumerate(GOLDEN.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        rows += 1
        row = json.loads(line)
        repo = row["repo"]
        repo_dir = FIXTURES / repo
        if not repo_dir.is_dir():
            print(f"[FAIL] Line {lineno}: unknown repo '{repo}'")
            errors += 1
            continue
        for fpath in row.get("expected_files", []):
            if not (repo_dir / fpath).is_file():
                print(f"[FAIL] Line {lineno} ({row['id']}): missing file '{fpath}' in {repo}")
                errors += 1

    if errors:
        return 1
    print(f"[PASS] Validated {rows} golden rows against fixtures")
    return 0


if __name__ == "__main__":
    sys.exit(main())

