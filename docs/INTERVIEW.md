# RepoAsk Interview Prep

## Phase 0 & Phase A Notes
- **Diagnosability:** Every error returns `{"error":{"code","message","hint","request_id"}}` with `X-Request-ID` header and structured `key=value` logs.
- **Persistent DB:** Production (`ENV=production` or `RENDER`) fails fast at startup if `TURSO_DATABASE_URL` is not `libsql://` or `https://` or if `TURSO_AUTH_TOKEN` is missing—eliminating silent local-file fallback on Render's ephemeral disk.
- **Deploy:** `render.yaml` uses Native Python 3.12 + `uv sync --locked --no-dev` + `warm_models.py`; frontend uses `npm` and bakes `VITE_BACKEND_URL` at build time with a runtime warning if `localhost` leaks into production.

## Phase B Notes
- **Embedding Pinning:** Removed silent cloud-to-local fallback. Each repo stores `embed_model` and `embed_dim`; dimension mismatch raises `EMBED_MISMATCH`, and unavailable embedding providers fall back to BM25-only.
- **Unified LLM Gateway (`app/llm.py`):** Enforces `LLM_DAILY_BUDGET` (default 40), per-model circuit breaker (2 failures -> 10m cooldown), retries only on 429/5xx/timeouts, and a deterministic `fake` provider for offline testing.
- **Graceful Degradation & Quotas:** Exhausted IP daily quota (`ip_daily`), site budget (`site_daily`), or LLM failures return top retrieved chunks with citations and `degraded=true` instead of 500s.

## Phase C Notes
- **Offline Evaluation Harness:** Built 2 synthetic repos (`fastapi_service`, `express_api`) and a 28-row `golden.jsonl` (lookup, explain, cross_file, catalog, unanswerable, injection) validated against actual fixture paths.
- **Tier A Gate (Zero LLM Calls):** Baseline achieved `recall@5=0.9167`, `MRR=0.6958`, `route_accuracy=1.0000`, `abstain_recall=0.0000` (before abstention threshold).

## Phase D Notes
- **LRU Index Cache:** Avoids re-parsing JSON embeddings and rebuilding BM25 on every query by caching a normalized `float32` numpy matrix + `BM25Okapi` for up to 3 repos, invalidated on re-index.
- **Ablation-Driven Tuning:** Switched default weights to `0.70/0.30`, disabled `README_BOOST` (`0.6958` -> `0.7479` MRR), and set `ABSTAIN_THRESHOLD=0.50` (`abstain_precision=1.00`, `abstain_recall=0.75`).

## Phase E Notes
- **Simplified 7-Node Orchestrator:** `route (0) -> retrieve (0) -> grade (0) -> [rewrite (1)] -> synthesize (1) -> check (0) -> [regen (1)] -> verify (0)`. Typical 1–2 LLM calls, hard max 4.
- **Honest Streaming:** Uses `graph.stream(stream_mode="updates")` so SSE `status` events reflect real node completions, and tokens stream only after `verify` confirms citations.
- **Injection Defense:** Untrusted repo chunks are wrapped in `<repo_context>` tags with explicit system instructions to ignore directives inside them.

## Phase F Notes
- **Input & Clone Security:** `parse_github_url` rejects non-HTTPS, non-`github.com` hosts, userinfo (`@`), ports, queries, and extra path segments (`URL_INVALID`). `_clone_repo` enforces `CLONE_TIMEOUT_SEC=60` and `MAX_REPO_MB=50` (`CLONE_FAILED`) with `finally: safe_rmtree`.
- **Prompt Injection Defense:** Tested with the injection fixture (`logger.js`): `<repo_context>` tags wrap all retrieved code and `PWNED_BY_INJECTION` is blocked.

## Phase G Notes
- **Verification Gate (`scripts/verify_all.py`):** Runs ruff, offline pytest (with `FakeLLM` & `fixed_embeddings`), golden validation, Tier A eval, secret scan, frontend Vite build (`VITE_BACKEND_URL=https://example.invalid`), Vitest, and `smoke.py`.
- **CI (`.github/workflows/ci.yml`):** Mirrors the offline gate on push/PR (Tier B is never run in CI).

## Phase T Notes
- **Full Offline E2E Matrix (`scripts/e2e_local.py`):** Verified T1–T21 against real `uvicorn` processes with temp SQLite DBs and `LLM_PROVIDERS=fake`. All 21 checks passed (`docs/evidence/test_report.md`).
- **Concurrency Sanity (T21):** 20 concurrent cached asks succeeded with 0 5xx errors and `p95=1496.1ms` (local, fake LLM, not production).
