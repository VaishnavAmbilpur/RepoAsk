# RepoAsk rules
Backend: FastAPI in backend/app/. Tests: cd backend && uv run pytest -q -x. Lint: uv run ruff check .
Deploy: Render free NATIVE PYTHON (no Docker; build with uv from backend/uv.lock; 512 MB RAM, ephemeral disk,
sleeps after 15 min idle) + Vercel static frontend. DB: Turso (libSQL). Render PYTHON_VERSION=3.12.
Scarce resource: LLM requests (OpenRouter free: ~50/day, 20/min, account-wide, failed calls count).
Every LLM call goes through app/llm.py (budget guard + counter). Prefer deterministic code over an LLM call.
Free Nemotron model: tools yes, response_format no. Use function-calling structured output with parse-only fallback.
Never mix embedding models inside one repo. Store embed_model and embed_dim per repo.
NEVER fail silently: no bare "except Exception: pass/continue", no silent fallbacks. Every failure raises or returns an
AppError with a code (app/errors.py) and is logged once with request_id and cause.
Every new module starts with a 6-line docstring: WHAT / WHY / ALTERNATIVE REJECTED / FAILS WHEN.
Style: type hints, logging (no print), small functions, minimal diffs, no new dependencies except those a phase names.
Never open lock files, docs/Upgrade_01.md, or frontend/ unless a phase names it. Never invent metrics.
State lives in docs/PROGRESS.md. One commit per phase.
v1 is LIVE and push = deploy: never push, never use production credentials, merge to local main only at the end after verify_all passes. Dev/tests use file: DB only.

