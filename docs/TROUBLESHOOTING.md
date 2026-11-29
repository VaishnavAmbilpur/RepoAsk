# Troubleshooting RepoAsk

| Symptom | Likely Cause | Where to Look |
|---|---|---|
| Indexed repos vanish after restart | Database is `file:local.db` on Render's ephemeral disk instead of Turso | Check `GET /readyz` (`db_persistent` check) and startup banner (`db_mode=turso`) |
| "Failed to fetch" in browser | 1. Render free tier is waking up (~60s cold start). 2. `VITE_BACKEND_URL` unset at Vercel build time (defaults to `localhost:8000`). 3. CORS origin mismatch | Check browser DevTools Network tab, Vercel env vars (`VITE_BACKEND_URL`), and Render `FRONTEND_ORIGIN` |
| HTTP 429 Too Many Requests | Either per-IP hourly rate limit (`RATE_LIMITED`, 60/hr) or OpenRouter/site daily LLM budget (`LLM_BUDGET`) | Check `error.code` in JSON response and `X-Request-ID` in Render logs |
| Empty or degraded answer | `LLM_QUOTA`, `LLM_TIMEOUT`, or `LLM_BUDGET` triggered; degraded mode returns top retrieved chunks | Check `degraded_reason` in SSE `done` event and Render logs for `request_id` |
| Render build fails | Wrong Python version or missing `uv.lock` / wheel mismatch | Verify `PYTHON_VERSION=3.12` in `render.yaml` and `backend/uv.lock` is committed |
| `/readyz` returns 503 | One or more readiness checks failed (`db`, `db_persistent`, `git_available`) | Inspect JSON `checks` object returned by `GET /readyz` |

## If a test hangs

`scripts/verify_all.py` enforces hard per-step timeouts, kills the full process tree on `TIMEOUT`, prints a 30s heartbeat, and saves progress after each step to `docs/evidence/verify_last.json`.

- Run a single step: `python scripts/verify_all.py --only pytest` (or `--from smoke`, `--skip-frontend`)
- Resume from the last incomplete/failed step: `python scripts/verify_all.py --resume`
- Step limits: `ruff` (60s), `pytest` (180s), `validate_golden` (30s), `run_tier_a` (300s), `secret_scan` (30s), `frontend_build` (300s), `frontend_test` (180s), `smoke` (120s), `e2e_local` (600s).
- On Windows, if a previous run was killed mid-flight, check Task Manager for stray `python`, `uvicorn`, or `node` processes holding ports.

