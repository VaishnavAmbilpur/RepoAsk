# RepoAsk Interview Prep

## Phase 0 & Phase A Notes
- **Diagnosability:** Every error returns `{"error":{"code","message","hint","request_id"}}` with `X-Request-ID` header and structured `key=value` logs.
- **Persistent DB:** Production (`ENV=production` or `RENDER`) fails fast at startup if `TURSO_DATABASE_URL` is not `libsql://` or `https://` or if `TURSO_AUTH_TOKEN` is missing—eliminating silent local-file fallback on Render's ephemeral disk.
- **Deploy:** `render.yaml` uses Native Python 3.12 + `uv sync --locked --no-dev` + `warm_models.py`; frontend uses `npm` and bakes `VITE_BACKEND_URL` at build time with a runtime warning if `localhost` leaks into production.
