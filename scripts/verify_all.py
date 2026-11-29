"""
Cross-platform verification gate for RepoAsk.

WHAT: Runs ruff, pytest, golden validation, Tier A, secret scan, frontend build/test, and smoke test.
WHY: Single local gate that proves everything passes before committing or merging to main.
ALTERNATIVE REJECTED: Manual checklist of 8 commands — easy to skip a step.
FAILS WHEN: Any linter, test, eval threshold, secret scan, build, or smoke check fails.
"""

import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"


def _run(cmd: list[str], cwd: Path, env: dict | None = None, shell: bool = False) -> tuple[bool, str]:
    proc = subprocess.run(
        cmd,
        cwd=str(cwd),
        env=env or os.environ.copy(),
        capture_output=True,
        text=True,
        shell=shell,
    )
    out = (proc.stdout + "\n" + proc.stderr).strip()
    return proc.returncode == 0, out


def _secret_scan() -> tuple[bool, str]:
    tracked = subprocess.run(
        ["git", "ls-files"], cwd=str(ROOT), capture_output=True, text=True
    ).stdout.splitlines()

    bad_files = [f for f in tracked if f.endswith(".env") or "local.db" in f]
    if bad_files:
        return False, f"Tracked sensitive files: {bad_files}"

    secret_re = re.compile(r"(sk-or-[a-zA-Z0-9_-]{10,}|-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----)")
    hits = []
    for rel in tracked:
        p = ROOT / rel
        if not p.is_file() or p.suffix in {".png", ".jpg", ".ico", ".woff2", ".lock"}:
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if "sk-or-v1-xxxx" in text:
            continue
        if secret_re.search(text):
            hits.append(rel)
    if hits:
        return False, f"Potential secrets found in: {hits}"
    return True, "clean"


def main() -> int:
    py = str(BACKEND / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python"))
    if not Path(py).exists():
        py = sys.executable

    npm_cmd = "npm.cmd" if os.name == "nt" else "npm"

    steps: list[tuple[str, callable]] = [
        ("ruff check", lambda: _run([py, "-m", "ruff", "check", "app", "tests"], BACKEND)),
        ("pytest", lambda: _run([py, "-m", "pytest", "-q", "-x"], BACKEND)),
        ("validate_golden", lambda: _run([py, "evals/validate_golden.py"], ROOT)),
        ("run_tier_a", lambda: _run([py, "evals/run_tier_a.py"], ROOT)),
        ("secret_scan", _secret_scan),
        ("frontend build", lambda: _run(
            [npm_cmd, "run", "build"],
            FRONTEND,
            env={**os.environ, "VITE_BACKEND_URL": "https://example.invalid"},
        )),
        ("frontend test", lambda: _run([npm_cmd, "test"], FRONTEND)),
        ("smoke test", lambda: _run([py, "scripts/smoke.py"], ROOT)),
    ]

    e2e_script = ROOT / "scripts" / "e2e_local.py"
    if e2e_script.exists():
        steps.append(("e2e_local", lambda: _run([py, "scripts/e2e_local.py"], ROOT)))

    failed = 0
    for name, fn in steps:
        ok, out = fn()
        status = "PASS" if ok else "FAIL"
        print(f"[{status}] {name}")
        if not ok:
            failed += 1
            tail = "\n".join(out.splitlines()[-15:])
            print(tail)

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())

