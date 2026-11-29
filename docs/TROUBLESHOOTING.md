# Troubleshooting RepoAsk

| Symptom | Likely Cause | Where to Look |
|---|---|---|
| Indexed repos vanish after restart | Database is `file:local.db` on Render's ephemeral disk instead of Turso | Check `GET /readyz` (`db_persistent` check) and startup banner (`db_mode=turso`) |
| "Failed to fetch" in browser | 1. Render free tier is waking up (~60s cold start). 2. `VITE_BACKEND_URL` unset at Vercel build time (defaults to `localhost:8000`). 3. CORS origin mismatch | Check browser DevTools Network tab, Vercel env vars (`VITE_BACKEND_URL`), and Render `FRONTEND_ORIGIN` |
| HTTP 429 Too Many Requests | Either per-IP hourly rate limit (`RATE_LIMITED`, 60/hr) or OpenRouter/site daily LLM budget (`LLM_BUDGET`) | Check `error.code` in JSON response and `X-Request-ID` in Render logs |
| Empty or degraded answer | `LLM_QUOTA`, `LLM_TIMEOUT`, or `LLM_BUDGET` triggered; degraded mode returns top retrieved chunks | Check `degraded_reason` in SSE `done` event and Render logs for `request_id` |
| Render build fails | Wrong Python version or missing `uv.lock` / wheel mismatch | Verify `PYTHON_VERSION=3.12` in `render.yaml` and `backend/uv.lock` is committed |
| `/readyz` returns 503 | One or more readiness checks failed (`db`, `db_persistent`, `git_available`) | Inspect JSON `checks` object returned by `GET /readyz` |

