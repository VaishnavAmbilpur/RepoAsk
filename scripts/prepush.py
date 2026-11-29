"""
Fast pre-push safety check for RepoAsk.

WHAT: Runs ruff, pytest, Tier A eval, and smoke test with hard timeouts before allowing git push.
WHY: Since push to main auto-deploys to Render and Vercel, broken code must be caught locally.
ALTERNATIVE REJECTED: Relying only on GitHub CI — broken code already triggers a deploy.
FAILS WHEN: Any of ruff, pytest, Tier A, or smoke.py fails or times out.
"""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from verify_all import _run_bounded  # noqa: E402

BACKEND = ROOT / "backend"


def main() -> int:
    py = str(BACKEND / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python"))
    if not Path(py).exists():
        py = sys.executable

    checks = [
        ("ruff", [py, "-m", "ruff", "check", "app", "tests"], BACKEND, 60),
        ("pytest", [py, "-m", "pytest", "-q", "-x"], BACKEND, 180),
        ("tier_a", [py, "evals/run_tier_a.py"], ROOT, 300),
        ("smoke", [py, "scripts/smoke.py"], ROOT, 120),
    ]
    total = len(checks)
    for idx, (name, cmd, cwd, limit) in enumerate(checks, 1):
        print(f"[{idx}/{total}] {name} ... started", flush=True)
        status, tail, secs = _run_bounded(name, cmd, cwd, limit)
        print(f"[{idx}/{total}] {name} {status} in {secs:.1f} s", flush=True)
        if status != "PASS":
            if tail:
                print(tail, flush=True)
            return 1
    print("[prepush] All checks passed", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
