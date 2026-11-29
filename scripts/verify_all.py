"""
Cross-platform bounded and observable verification gate for RepoAsk.

WHAT: Runs ruff, pytest, golden validation, Tier A, secret scan, frontend build/test, smoke, and e2e_local.
WHY: Single local gate with hard per-step timeouts, heartbeats, and resume support.
ALTERNATIVE REJECTED: Unbounded subprocess.run() — a single hang stalls silently forever.
FAILS WHEN: Any step fails or exceeds its hard timeout.
"""

import argparse
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
LAST_JSON = ROOT / "docs" / "evidence" / "verify_last.json"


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


def _run_bounded(
    step_name: str,
    cmd: list[str],
    cwd: Path,
    timeout_s: int,
    env: dict[str, str] | None = None,
) -> tuple[str, str, float]:
    """Run cmd with hard timeout, 30s heartbeats, and process-tree cleanup. Returns (status, tail, seconds)."""
    start = time.monotonic()
    next_hb = start + 30.0
    popen_kwargs: dict = {}
    if os.name != "nt":
        popen_kwargs["start_new_session"] = True

    with tempfile.NamedTemporaryFile(mode="w+", encoding="utf-8", suffix=".log", delete=False) as tf:
        log_path = Path(tf.name)

    log_fh = open(log_path, "w", encoding="utf-8")
    proc = subprocess.Popen(
        cmd,
        cwd=str(cwd),
        env=env or os.environ.copy(),
        stdout=log_fh,
        stderr=subprocess.STDOUT,
        **popen_kwargs,
    )
    status = "FAIL"
    try:
        while True:
            rc = proc.poll()
            now = time.monotonic()
            elapsed = now - start
            if rc is not None:
                status = "PASS" if rc == 0 else "FAIL"
                break
            if elapsed >= timeout_s:
                _kill_tree(proc)
                status = "TIMEOUT"
                break
            if now >= next_hb:
                print(f"  still running: {step_name}, {int(elapsed)} s", flush=True)
                next_hb = now + 30.0
            time.sleep(0.5)
    except KeyboardInterrupt:
        _kill_tree(proc)
        log_fh.close()
        log_path.unlink(missing_ok=True)
        raise
    finally:
        if not log_fh.closed:
            log_fh.close()

    elapsed = time.monotonic() - start
    text = log_path.read_text(encoding="utf-8", errors="ignore") if log_path.exists() else ""
    log_path.unlink(missing_ok=True)
    tail = "\n".join(text.splitlines()[-30:])
    return status, tail, elapsed


def _secret_scan() -> tuple[str, str, float]:
    start = time.monotonic()
    tracked = subprocess.run(
        ["git", "ls-files"], cwd=str(ROOT), capture_output=True, text=True
    ).stdout.splitlines()

    bad_files = [f for f in tracked if f.endswith(".env") or "local.db" in f]
    if bad_files:
        return "FAIL", f"Tracked sensitive files: {bad_files}", time.monotonic() - start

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
        return "FAIL", f"Potential secrets found in: {hits}", time.monotonic() - start
    return "PASS", "clean", time.monotonic() - start


def _write_last(records: list[dict]) -> None:
    LAST_JSON.parent.mkdir(parents=True, exist_ok=True)
    LAST_JSON.write_text(json.dumps(records, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Bounded verification gate for RepoAsk")
    parser.add_argument("--only", help="Run only the named step")
    parser.add_argument("--from", dest="from_step", help="Start from the named step")
    parser.add_argument("--skip-frontend", action="store_true", help="Skip frontend_build and frontend_test")
    parser.add_argument("--resume", action="store_true", help="Run only steps not PASS in verify_last.json")
    args = parser.parse_args()

    py = str(BACKEND / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python"))
    if not Path(py).exists():
        py = sys.executable

    npm_cmd = "npm.cmd" if os.name == "nt" else "npm"

    steps: list[tuple[str, int, callable]] = [
        ("ruff", 60, lambda: _run_bounded("ruff", [py, "-m", "ruff", "check", "app", "tests"], BACKEND, 60)),
        ("pytest", 180, lambda: _run_bounded("pytest", [py, "-m", "pytest", "-q", "-x"], BACKEND, 180)),
        ("validate_golden", 30, lambda: _run_bounded("validate_golden", [py, "evals/validate_golden.py"], ROOT, 30)),
        ("run_tier_a", 300, lambda: _run_bounded("run_tier_a", [py, "evals/run_tier_a.py"], ROOT, 300)),
        ("secret_scan", 30, _secret_scan),
        (
            "frontend_build",
            300,
            lambda: _run_bounded(
                "frontend_build",
                [npm_cmd, "run", "build"],
                FRONTEND,
                300,
                env={**os.environ, "VITE_BACKEND_URL": "https://example.invalid"},
            ),
        ),
        (
            "frontend_test",
            180,
            lambda: _run_bounded(
                "frontend_test",
                [npm_cmd, "test"],
                FRONTEND,
                180,
                env={**os.environ, "CI": "true"},
            ),
        ),
        ("smoke", 120, lambda: _run_bounded("smoke", [py, "scripts/smoke.py"], ROOT, 120)),
    ]
    if (ROOT / "scripts" / "e2e_local.py").exists():
        steps.append(("e2e_local", 600, lambda: _run_bounded("e2e_local", [py, "scripts/e2e_local.py"], ROOT, 600)))

    all_names = [s[0] for s in steps]
    if args.only and args.only not in all_names:
        print(f"Unknown step '{args.only}'. Valid steps: {', '.join(all_names)}", flush=True)
        return 2
    if args.from_step and args.from_step not in all_names:
        print(f"Unknown step '{args.from_step}'. Valid steps: {', '.join(all_names)}", flush=True)
        return 2

    prev_map: dict[str, dict] = {}
    if args.resume and LAST_JSON.exists():
        try:
            for item in json.loads(LAST_JSON.read_text(encoding="utf-8")):
                prev_map[item["step"]] = item
        except Exception:
            prev_map = {}

    selected: list[tuple[str, int, callable]] = []
    started_from = args.from_step is None
    for name, limit, fn in steps:
        if name == args.from_step:
            started_from = True
        if not started_from:
            continue
        if args.only and name != args.only:
            continue
        if args.skip_frontend and name in {"frontend_build", "frontend_test"}:
            continue
        if args.resume and prev_map.get(name, {}).get("status") == "PASS":
            continue
        selected.append((name, limit, fn))

    if args.resume and not selected:
        print("Nothing left to run: all steps already PASS in docs/evidence/verify_last.json.", flush=True)
        return 0

    records_by_step: dict[str, dict] = dict(prev_map) if args.resume else {}
    total = len(selected)
    failed = 0
    for idx, (name, _limit, fn) in enumerate(selected, 1):
        print(f"[{idx}/{total}] {name} ... started", flush=True)
        status, tail, secs = fn()
        print(f"[{idx}/{total}] {name} {status} in {secs:.1f} s", flush=True)
        records_by_step[name] = {"step": name, "status": status, "seconds": round(secs, 2)}
        ordered = [records_by_step[n] for n in all_names if n in records_by_step]
        _write_last(ordered)
        if status != "PASS":
            failed += 1
            if tail:
                print(tail, flush=True)

    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
