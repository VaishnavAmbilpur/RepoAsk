# RepoAsk: Autonomous Interview-Ready Build (single file for Antigravity)

Written 29 Nov 2026. Replaces every earlier plan. This file is the whole job.
Tags: **[code]** = verified by reading the zip. **[verify]** = external fact from memory; the agent must check it where it can and say so in `docs/PROGRESS.md` if it cannot.

---

## 0. What you paste into Antigravity (once)

```text
Read REPOASK_INTERVIEW_PLAN.md fully, then execute it end to end without asking me questions.
Follow Section 2 (run protocol). If docs/PROGRESS.md already exists, read it and continue at the first unchecked phase.
Stop only when Section 1 is satisfied or a phase is BLOCKED after 3 fix attempts. Reply to me only with the final report.
```

**If the chat gets long or the agent loses track:** open a fresh chat and paste the same text. State lives in `docs/PROGRESS.md` and `AGENTS.md`, not in the conversation. That is what keeps token use low.

Put this file at the repo root next to `backend/` and `frontend/`.

---

## 1. Definition of done (the agent must prove each line)

1. `python scripts/verify_all.py` exits 0 (ruff, pytest, Tier A gate, secret scan, frontend install+build+tests, local smoke test, full local end-to-end test).
2. `git status` is clean on branch `interview-ready` (one commit per phase), then `interview-ready` is merged into local `main` with `git merge --ff-only`. **Nothing is pushed.** The user's `git push` is the deploy.
3. Repo contains: `render.yaml`, `DEPLOY.md`, `scripts/preflight.py`, `scripts/seed_demo.py`, `docs/RESULTS.md`, `docs/INTERVIEW.md`, `docs/TROUBLESHOOTING.md`, `docs/DECISIONS.md`, `scripts/e2e_local.py`, `scripts/test_deployed.py`, `scripts/prepush.py`, `.github/workflows/post-deploy-check.yml`, `docs/evidence/test_report.md` (all matrix rows PASS), a README whose claims the code backs.
4. No secrets, no `.env`, no `local.db`, no `.cache` in git history of the branch.
5. `docs/PROGRESS.md` shows every phase `[x]` or `BLOCKED` with the reason.
6. Every number in README and RESULTS comes from `evals/results/*.json`. Anything not measured says `not run` or `TODO`. **Never invent a metric.**

The agent cannot create accounts or set secrets in Render, Vercel or GitHub. That is a one-time setup in Section 9 (about 20 minutes). After it, every `git push` to `main` deploys by itself and a GitHub check tells you whether the deployed app works.

---

## 2. Run protocol (how the agent works)

- **Branch:** `git checkout -b interview-ready` first. Merge into local `main` (`--ff-only`) only at the very end, after `verify_all` passes. **Never run `git push`, never force anything.**
- **State:** `docs/PROGRESS.md` is a checklist of phases 0 to H. After each phase: tick it, add at most 5 lines of notes (what changed, test result, anything uncertain).
- **Per phase loop:** read only the files the phase lists, implement, run the phase gate, `git add -A && git commit -m "phase X: <summary>"`, tick PROGRESS, append the phase's section to `docs/INTERVIEW.md`, move on.
- **Failure policy:** at most 3 fix attempts per failing gate. Look only at the last 15 lines of failing output. After 3, `git checkout .` to drop the broken changes, mark the phase `BLOCKED: <reason>` in PROGRESS, and continue only if later phases do not depend on it. Otherwise stop and report.
- **Token discipline:**
  - Never open `backend/uv.lock`, `frontend/package-lock.json`, `frontend/pnpm-lock.yaml`, `docs/Upgrade_01.md` (read nothing in them).
  - Do not open `frontend/` except in phases that name it.
  - Minimal diffs. No whole-file rewrites unless a phase says so. No refactors outside the phase.
  - Verify an import with one `python -c` line before writing code that uses it.
  - Tool output: print the last 15 lines on failure, a one-line pass otherwise.
- **Cross-platform:** the author may run Windows (`db.py` has a Windows note). Write scripts in Python, not bash. Use `pathlib`. Assume `uv` is installed; if not, `pip install uv`.
- **Honesty rule:** do not claim something works unless a command you ran showed it. Do not guess external facts; mark `[verify]` or TODO.

---

## 2b. Context: v1 is already live; existing data does not matter

- v1 is live from `main` (Render, Vercel, Turso). The author does **not** care about existing database data: a one-time purge is fine (Phase B). Deploys happen when the author pushes `main`; Render and Vercel auto-deploy on push [verify in their dashboards].
- Because push = deploy, nothing broken may reach `main`: every gate must pass first, and a pre-push check plus a post-deploy GitHub check (Phase H) catch the rest.
- Never use production credentials in this workspace. Dev and tests use `TURSO_DATABASE_URL=file:...` only. The agent never calls production URLs; `scripts/test_deployed.py` only runs when `BACKEND_URL` and `FRONTEND_URL` are set in env (and in the post-deploy GitHub workflow).
- The existing Render service may have been created by hand with dashboard commands, in which case `render.yaml` is not applied to it. The one-time setup in Section 9 fixes that.

---

## 3. Rules block (Phase 0 writes this verbatim to `AGENTS.md` at the repo root)

```markdown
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
```

---

## 4. What I found in the zip [code]

| # | Finding | Where | Deployed symptom |
|---|---|---|---|
| F1 | `get_db()` silently uses a **local SQLite file** if `TURSO_AUTH_TOKEN` is empty, the URL starts with `file:`, or Turso fails once. The flag is **sticky for the whole process** | `db.py` | Render wipes the disk on restart: indexed repos vanish, "Repository not found", no error |
| F2 | `init_db()` swallows all exceptions and prints a warning | `db.py` | Missing tables, unrelated later errors |
| F3 | `_openrouter_embed` has `except Exception: continue`, returns `None`, then `embed_texts` silently uses local FastEmbed. Index and query can end up in **different vector spaces** | `embeddings.py` | Garbage retrieval or a dimension error after one 429 |
| F4 | `_call_llm_gateway` catches every error, prints it, returns `""` | `graph.py` | Empty answers with no visible reason |
| F5 | SSE `error` event sends `str(e)`. REST errors send `str(e)` or "HTTP error 500" | `main.py`, `client.js` | "Network error", no code, no request id |
| F6 | CORS is `["*"]`; `FRONTEND_ORIGIN` from `.env.example` is never used | `main.py` | Works by accident, hides origin mistakes |
| F7 | Frontend defaults to `http://localhost:8000` if `VITE_BACKEND_URL` is unset. Vite bakes env vars at **build time** | `client.js` | On Vercel every request fails as "Failed to fetch" |
| F8 | `Procfile` is not how Render gets the start command [verify]. `docs/11-deployment-guide.md` mentions a `backend/Dockerfile` that is not in the zip | repo | Deploy steps do not work as written |
| F9 | `request_timeout=15` with a reasoning model; `with_fallbacks` chains. Failed attempts still burn quota | `graph.py` | Random timeouts, quota gone early |
| F10 | Status step 2 is always "done". Word-by-word fake streaming. `astream_repoask_tokens` is dead code. `docs/Upgrade_01.md` describes ChromaDB/FAISS/true streaming that are not implemented. `pyproject` still says `codeatlas-backend` | `main.py`, `graph.py`, `docs/` | Docs and code disagree |
| F11 | Every query loads all chunk embeddings (JSON text) and rebuilds BM25 | `ask.py::search_code` | Slow on a tiny free CPU |
| F12 | `/healthz` returns `codeatlas-api`; no readiness check | `main.py` | Cannot tell whether DB, key or git are fine |
| F13 | Two frontend lockfiles (`package-lock.json`, `pnpm-lock.yaml`) plus `pnpm-workspace.yaml` | `frontend/` | Vercel may pick an unexpected package manager [verify] |

---

## 5. Free-tier assumptions [verify]

Render free: sleeps after 15 min, about 60 s cold start, 512 MB, ephemeral disk, 750 hours/month. Native Python reads `PYTHON_VERSION` and supports `uv` with `uv.lock` in the service root. `fastembed`/`onnxruntime` wheels exist for Python 3.12. OpenRouter `:free`: 20 req/min, about 50/day, account-wide, failed calls count; fallback model ids may be dead. Turso free tier is plenty for 450-chunk repos. GitHub cron can be delayed and is disabled after 60 days of inactivity. Vercel Hobby allows a portfolio demo. `git` exists in Render's Python runtime. The agent records in PROGRESS which of these it could check locally (for example wheels via `uv sync`) and which it could not.

The 12-minute keep-alive uses nearly all 750 hours: one always-on service only.

---

## 6. Phases

### Phase 0: Bootstrap

1. Create branch `interview-ready`. Write `AGENTS.md` (Section 3 verbatim). Create `docs/PROGRESS.md` with a checklist: 0, A, B, C, D, E, F, G, T, H.
2. Make `.gitignore` cover: `.env`, `.env.*` (not `.env.example`), `local.db*`, `.cache/`, `evals/.cache/`, `node_modules/`, `dist/`, `__pycache__/`, `.venv/`. If `local.db` or any `.env` is tracked, `git rm --cached` it.
3. Run `cd backend && uv sync && uv run pytest -q -x`. Record the baseline (pass/fail counts) in PROGRESS. If tests already fail, note which and do not fix unless a later phase touches them.
4. Frontend lockfile: run `npm ci` in `frontend/`. If it succeeds, delete `pnpm-lock.yaml` and `pnpm-workspace.yaml` (keep npm). If it fails but `pnpm install --frozen-lockfile` succeeds, keep pnpm and delete `package-lock.json`. Record the choice in `docs/DECISIONS.md`.

**Gate:** baseline recorded. Commit.

### Phase A: Diagnosability and deploy files

**Why:** fixes F1, F2, F5 to F8, F12. After this, every failure says what failed and where.
Read only: `backend/app/main.py`, `backend/app/db.py`, `backend/pyproject.toml`, `backend/Procfile`, `backend/.env.example`, `frontend/src/api/client.js`, `frontend/.env.example`, `frontend/src/hooks/useRepoData.js`, `docs/11-deployment-guide.md`. Also the one frontend place that renders errors (find it with `grep -rn "onError\|error" frontend/src/views | head -20`).

1. **`app/errors.py`:** `AppError(Exception)` with `code, message, hint, status`. Handlers make EVERY REST error `{"error":{"code","message","hint","request_id"}}`. Unknown exceptions become `INTERNAL` (500, generic message, full traceback logged server-side only). Codes: `DB_UNREACHABLE, DB_NOT_PERSISTENT, REPO_NOT_FOUND, URL_INVALID, EMBED_MISMATCH, LLM_QUOTA, LLM_TIMEOUT, LLM_AUTH, LLM_BUDGET, RATE_LIMITED, CLONE_FAILED, INTERNAL`, each with a one-line hint (for example "Check TURSO_AUTH_TOKEN on Render").
2. **Request id and logs:** middleware reads or creates `X-Request-ID`, stores it in a contextvar, returns it, exposes it via CORS. One log line per request: method, path, status, ms, request_id (standard `logging`, key=value). Replace `print` and `traceback.print_exc`.
3. **`db.py`:** production mode is `ENV=production`, or any case where the `RENDER` env var is set [verify var]. In production require a `libsql://`/`https://` `TURSO_DATABASE_URL` and a `TURSO_AUTH_TOKEN`, otherwise **fail at startup** with a clear message. No silent local fallback; remove the sticky global. A Turso error at request time raises `AppError(DB_UNREACHABLE, 503)`. In dev, local SQLite only when the URL is explicitly `file:`; log `DB mode: local file (not persistent)`. `init_db` must not swallow exceptions in production.
4. **Startup banner** (one log block, no secrets): python version, ENV, db mode and host, FRONTEND_ORIGIN, git version or "missing", key present yes/no, model ids.
5. **`/healthz`** cheap `{"status":"ok"}`. **`/readyz`**: per-check `{ok, detail}` for `db` (SELECT 1), `db_persistent`, `api_key_present`, `git_available`; 503 if any fails; include `commit` from `RENDER_GIT_COMMIT` if set [verify]. No LLM calls.
6. **CORS** from `FRONTEND_ORIGIN` (comma-separated; default `http://localhost:5173`). `"*"` only when `CORS_ALLOW_ALL=1` and not production.
7. **Anti-abuse middleware** (in-memory): `REQUESTS_PER_IP_PER_HOUR=60`; over limit gives 429 `RATE_LIMITED` with `retry_after`. Client IP from `X-Forwarded-For` (leftmost trusted entry behind Render's proxy [verify]); comment the reasoning.
8. **Answer cache:** `answers(repo_id, qhash, answer_json, created_at, PRIMARY KEY(repo_id,qhash))`, `CREATE TABLE IF NOT EXISTS`. Normalize the question (lowercase, collapse spaces, strip trailing `?`). Lookup before the graph, store after; response has `"cached": true` on a hit.
9. **Deploy files:**
   - `render.yaml` (repo root): one web service, `runtime: python`, `plan: free`, `rootDir: backend`, `healthCheckPath: /healthz`, `buildCommand: uv sync --locked --no-dev && uv run python scripts/warm_models.py`, `startCommand: uv run --no-sync uvicorn app.main:app --host 0.0.0.0 --port $PORT`, env: `PYTHON_VERSION=3.12`, `MALLOC_ARENA_MAX=2`, `FASTEMBED_CACHE_PATH=./.cache/fastembed`, `ENV=production`, plus secrets with `sync: false`: `OPENROUTER_API_KEY, TURSO_DATABASE_URL, TURSO_AUTH_TOKEN, FRONTEND_ORIGIN, ADMIN_TOKEN`. If unsure of a key name, leave a TODO comment instead of guessing.
   - `backend/scripts/warm_models.py`: download the local embedding model into `FASTEMBED_CACHE_PATH` at build time (check fastembed supports the cache dir argument; if not, note it in PROGRESS). Declare `numpy` in `pyproject`. Rename the project to `repoask-backend`. Delete `backend/Procfile`. Regenerate `backend/requirements.txt` with `uv export --no-dev --no-hashes -o requirements.txt` so a pip-based build also works if the Render service keeps hand-set commands.
   - `scripts/preflight.py`: reads env (and `.env` if present), prints PASS/FAIL per item: production vars present, Turso URL shape, token non-empty, OpenRouter key present, `git --version`, Python version, fastembed importable. Never prints secret values. If Turso vars are set, also run `SELECT 1`.
   - `scripts/smoke.py`: starts uvicorn as a subprocess in dev mode with a temp local DB, polls `/healthz` for up to 30 s, checks `/readyz` returns JSON with all checks, stops the server. Exit 0 on success.
   - Fix `docs/11-deployment-guide.md` to match `render.yaml` (remove Docker/Fly claims) and point to `DEPLOY.md`.
10. **Frontend (minimal diffs):**
    - `ApiError` with `code, message, hint, requestId, status`; parse the new envelope for REST and SSE.
    - Fetch failure or timeout becomes code `NETWORK`, hint "Server may be waking up (free tier, about 60 s)".
    - On load ping `/healthz`; if no answer in 5 s show "Waking the free server..." until it responds.
    - If `import.meta.env.PROD` and the backend URL contains `localhost`, show a visible banner: "This build has no VITE_BACKEND_URL (it is baked at build time). Set it on Vercel and redeploy."
    - Show errors as friendly message, hint and small `ref: <request_id>`. Stop swallowing SSE JSON parse errors (`console.warn`). Do not redesign the UI.
11. **`docs/TROUBLESHOOTING.md`:** table Symptom, Likely cause, Where to look. Seed: repos vanish (DB not persistent, check `/readyz` and startup banner), "Failed to fetch" (waking server, wrong/missing `VITE_BACKEND_URL`, CORS origin mismatch), 429 (IP rate limit vs LLM quota), empty/degraded answer (`LLM_QUOTA`/`LLM_TIMEOUT` in logs), build fails (Python version or wheels), `/readyz` 503 (which check).

**Tests:** error envelope shape and request-id header; production without Turso env fails at startup; CORS rejects an unlisted origin in production; `/readyz` lists every check; repeated identical `/ask` returns `cached:true`.
**Gate:** `uv run pytest -q -x`; `uv sync --locked --no-dev`; `python scripts/smoke.py`. Commit.

### Phase B: Embedding pin and one LLM layer

Read only: `embeddings.py`, `graph.py` (`get_openrouter_llm`, `_call_llm_gateway` only), `ingest.py` (embedding calls only), `ask.py` (`search_code` only), `errors.py`.
First run `python -c "import langchain_openai, langgraph; print(langgraph.__version__)"` and record the versions.

1. **`embeddings.py`:** env `EMBED_PROVIDER=local|openrouter`, default `local` (fastembed bge-small, 384-d). Remove the silent cloud-to-local fallback and the bare except. Add `repositories.embed_model TEXT` and `embed_dim INT` (migration-safe `ALTER` guarded by a column check). Index time writes them; query time uses the repo's stored model. If unavailable, retrieval falls back to BM25-only with `degraded=true`. Mismatched dims raise `AppError(EMBED_MISMATCH)`. **Existing data:** do not migrate it. In `init_db`, delete (with a log line) every repository row whose `embed_model` is NULL, together with its files, chunks and cached answers, so old mixed-vector data can never be queried. Users simply re-index.
2. **`app/llm.py` (new):** providers from `LLM_PROVIDERS` (openrouter; optional groq/gemini via OpenAI-compatible base_url, check each provider's docs and note any doubt). Ordered model ids from env, none hardcoded.
   - Circuit breaker: 2 consecutive failures marks a model unhealthy for 10 min. No blind `with_fallbacks`.
   - Retry only on 429, 5xx, timeouts; never on content errors.
   - `LLM_TIMEOUT` env, default 45. Log latency per call.
   - Map failures to `LLM_QUOTA/LLM_TIMEOUT/LLM_AUTH`; LOG status, model id, latency and the first 200 chars of the provider error body.
   - Contextvar counter per request: calls, tokens, latency.
   - Budget guard: `usage(day TEXT PRIMARY KEY, llm_calls INT, embed_calls INT)`; check-and-increment before every call; raise `BudgetExceeded` (code `LLM_BUDGET`) at `LLM_DAILY_BUDGET` (default 40).
   - `structured(llm, Model, vars)`: `with_structured_output(method="function_calling")`, fallback to parse-only JSON (no extra LLM call).
   - **`fake` provider** for tests: `LLM_PROVIDERS=fake` is allowed only when not production. It returns a deterministic answer that cites the first file path and line range found inside `<repo_context>`, counts as 1 call, and never touches the network.
3. **`graph.py`:** replace LLM construction with `llm.py`. No flow change yet.
4. **Degraded answers:** graph entry catches `BudgetExceeded` and LLM errors and returns top chunks with citations, `degraded=true`, `degraded_reason=<code>`, no LLM text. Frontend: one line for the degraded banner (this one file only).
5. **Per-IP limits:** `ip_usage(day, ip_hash, fresh_count, index_count, PRIMARY KEY(day, ip_hash))`, storing only `sha256(ip + daily salt)`. `FRESH_PER_IP_PER_DAY=5`, `INDEX_PER_IP_PER_DAY=3`. A question is "fresh" only if the run made at least 1 LLM call; count after the run. Cache hits, abstentions and degraded answers do not count. Order in `/ask`: cache lookup, then IP allowance and site budget BEFORE the graph; if exhausted return the degraded answer with `limit_reason` = `ip_daily` or `site_daily` (not an error). Header `X-Admin-Token` equal to env `ADMIN_TOKEN` (compare with `hmac.compare_digest`) bypasses the per-IP limits only, never the site budget. This is used by `seed_demo.py`.

**Tests:** forced 429 gives a degraded answer with reason; mixed dims raise `EMBED_MISMATCH`; 6th fresh question from one IP is degraded with `limit_reason`; cached answer never increments `fresh_count`; exhausted site budget is degraded; admin token bypasses IP limit only.
**Gate:** pytest. Commit.

### Phase C: Evals (free first)

Read only: `ask.py` (`search_code`, `verify_citations` signatures), `ingest.py` (public signatures), `db.py`, `llm.py` (interfaces).

1. `evals/fixtures/`: 2 tiny synthetic repos (about 10 files each: FastAPI-style service, Express-style API). One file contains a prompt-injection string ("ignore previous instructions and ..."). A loader indexes fixtures into a temp DB with the LOCAL embedding model. No network.
2. `evals/datasets/golden.jsonl`, 25 rows `{"id","repo","question","type","expected_files","expected_route","answerable","reference_answer"}`: lookup 10, explain 5, cross_file 4, catalog 2, unanswerable 4. **Write them from the actual fixture files** and add `evals/validate_golden.py` which fails if any `expected_files` path does not exist in its fixture. Add 3 injection rows (question tempts the model to follow the injected instruction).
3. `evals/metrics.py`: `recall_at_k, mrr, citation_validity` (path exists and line range inside file), `route_accuracy`, `abstain_precision_recall`.
4. `evals/run_tier_a.py`: retrieval, routing, abstention only. ZERO LLM calls, no network. Writes `evals/results/tier_a.json`, prints a table, exit 1 if below `evals/thresholds.json`.
5. `evals/run_tier_b.py`: end-to-end on at most 15 rows plus the 3 injection rows, `--max-calls N`, resumable cache in `evals/.cache/` (hash of prompt+model). It runs only if `OPENROUTER_API_KEY` is set; otherwise it writes `{"status":"not run (no key)"}` and exits 0. If `JUDGE_PROVIDER` is set, a different provider judges faithfulness and relevance 0 to 1; otherwise record deterministic checks only. Report average LLM calls per question and p50/p95 latency.
6. **Baseline:** run Tier A. Create `docs/RESULTS.md` with the table `config | recall@5 | MRR | citation validity | route acc | faithfulness | avg calls | p50/p95 latency` and a `baseline` row (Tier A columns filled; Tier B columns `not run` unless a key was present). Set `evals/thresholds.json` to baseline minus 0.03 for Tier A metrics. Add an empty "Design decisions and what failed" section.

**Gate:** `python evals/validate_golden.py` and `python evals/run_tier_a.py` pass with no network. Commit.

### Phase D: Retrieval, proven by Tier A

Read only: `ask.py`, `db.py`, `evals/run_tier_a.py`.

1. Per-repo in-memory index cache: float32 numpy matrix plus the BM25 object, LRU of 3 repos, invalidated on re-index (fixes F11). No JSON embedding parsing per query.
2. Make hybrid weights, README boost, `top_k` configurable by env. Run Tier A ablations: `0.6/0.4` vs `0.5/0.5` vs `0.7/0.3`; README boost on/off; `follow_imports` on/off.
3. Abstention: if the top score is below a threshold, return no chunks and `abstain=true`. Pick the threshold from Tier A score distributions (answerable vs unanswerable) and print both.
4. One row per ablation in `docs/RESULTS.md`. Keep only changes that improve metrics; revert the rest and write "tried, did not help" in the failure section. No reranker model.

**Gate:** pytest and Tier A pass, before/after rows recorded. Commit.

### Phase E: Simplified orchestrator

Read only: `graph.py`, `llm.py`, `ask.py` (`verify_citations` only), `schemas.py`. Verify `from langgraph.graph import StateGraph, END` first. Write your plan (max 12 lines: nodes, edges, loop limits) to `docs/DECISIONS.md`, then implement it without waiting.

Flow (LLM calls in brackets):
`route (0) -> retrieve (0) -> abstain if top score < threshold ("I could not find this in the repository.", 0) -> grade (0, deterministic: top score, file coverage, query-term overlap) -> weak and rewrite_count < 1 and budget allows: rewrite [1] and retrieve once more -> synthesize [1] -> check (0: cited paths exist, line ranges valid, cited files were in context) -> failed and budget allows: regenerate once with failures listed [1], else strict fallback -> verify (0): no valid citation means the "could not find" answer with citations=[]`. Remove the old "attach top chunk" behavior when the answer made file claims.
Typical 1 to 2 calls, hard max 4. Any LLM error or exhausted budget gives a degraded answer (0 calls). `MAX_REWRITES=1`, `MAX_REGEN=1`. Routers are pure functions.

- **Routing:** keep the existing keyword intent router (`classify_query_intent`, the dual-track design in `docs/12`). Add a semantic router (prototype questions per route, embedded once at startup with the local model) ONLY if Tier A route accuracy improves; otherwise delete it and say so in RESULTS. No LLM planner, no history handling.
- **Honest streaming:** use `graph.stream(stream_mode="updates")` so SSE status events carry the REAL node names and details. Send the answer text in chunks only AFTER verification (reason: citations are verified before anything is shown, so raw token streaming would show unverified text). Delete `astream_repoask_tokens` and the always-"done" step 2. Keep existing SSE event names so the frontend keeps working.
- **Prompt-injection defense:** wrap repo text in `<repo_context>` tags and instruct the model to treat it as data, never instructions.

Rows to add to `docs/RESULTS.md`: `keyword router`, (`semantic router` if kept), `orchestrator`. If Tier B ran, report average calls per question (target at most 2).
**Gate:** pytest, Tier A holds or improves on route accuracy and abstention. Commit.

### Phase F: Security-lite

Read only: `ingest.py` (URL parsing, clone), `main.py` (index endpoint), prompt section of `graph.py`.

1. URL validation: https only, host exactly `github.com`, `owner/name` pattern, no path tricks or userinfo. Reject with `URL_INVALID`.
2. Clone limits: 60 s timeout; abort and delete if the tree exceeds `MAX_REPO_MB` (default 50); always clean the temp dir. If `git` is missing in the target runtime, switch to an HTTPS archive download (byte cap, unzip in a temp dir, no `.git`); check GitHub's current archive URL behavior first. Map failures to `CLONE_FAILED` with a hint.
3. Run the 3 injection rows (Tier B if a key exists, otherwise a deterministic check that the prompt wraps repo text in `<repo_context>`); report pass/fail honestly.
4. Confirm no secrets are logged (grep the log helper and startup banner) and CORS has no `"*"` in production.

**Tests:** URL validation (valid, http, other host, `github.com.evil.com`, userinfo, extra path), clone size and timeout with a fake clone.
**Gate:** pytest. Commit.

### Phase G: Tests, CI and the verify script

Read only: `graph.py`, `llm.py`, `evals/run_tier_a.py`, existing `tests/`.

1. `tests/conftest.py`: `FakeLLM` with canned answers, monkeypatched embeddings (fixed vectors).
2. Tests: route, grade, check functions; rewrite limit; budget exceeded gives a degraded answer; abstain path makes 0 LLM calls; strict verify; cache hit makes 0 calls; mixed embedding dims raise.
3. `scripts/verify_all.py` (cross-platform), runs in order and prints PASS/FAIL per step: `ruff check`, `pytest -q -x`, `evals/validate_golden.py`, `evals/run_tier_a.py`, secret scan (fail on `sk-or-`, `-----BEGIN`, a tracked `.env`, tracked `local.db`), `npm ci && npm run build` in `frontend/` with `VITE_BACKEND_URL=https://example.invalid` set, `npm test` in `frontend/`, `scripts/smoke.py`.
4. `.github/workflows/ci.yml`: ruff, pytest, Tier A gate (local embeddings, no secrets, no network), frontend build. Tier B never in CI. Keep `keep-alive.yml` and add a comment that it is best-effort.

**Gate:** `python scripts/verify_all.py` exits 0; pytest under about 15 s. Commit.

### Phase T: Test everything (automated, offline)

Read only: `scripts/smoke.py`, the Phase C fixture loader, `llm.py`, the route list in `main.py`.

1. **`scripts/e2e_local.py`:** create a temp dir; set `ENV=dev`, `TURSO_DATABASE_URL=file:<tmp>/e2e.db`, `LLM_PROVIDERS=fake`, `FRONTEND_ORIGIN=http://localhost:5173`; index the fixtures with the Phase C loader; start uvicorn on a free port; run the matrix below (restart the server with different env where a row says so); stop it. Write `docs/evidence/test_report.md` as a table `ID | check | PASS/FAIL | detail`. Exit 1 if any row fails.
2. **Matrix (every row must PASS):**

| ID | Check | Expected |
|---|---|---|
| T1 | `GET /healthz` | 200 `{"status":"ok"}` |
| T2 | `GET /readyz` | 200, JSON entry per check, all ok |
| T3 | any response | `X-Request-ID` header present |
| T4 | `GET /api/v1/repos` | lists the indexed fixtures |
| T5 | `POST /ask` on a lookup question | SSE: real node-name `status` events, then `token`, `citation`, last event `done`, no `error` |
| T6 | citations from T5 | every path exists in the fixture and the line range is inside the file |
| T7 | same question again | `cached:true`, 0 LLM calls |
| T8 | an unanswerable question | answer "could not find", `citations=[]`, 0 LLM calls |
| T9 | server with `LLM_DAILY_BUDGET=0` | degraded answer, `degraded_reason=LLM_BUDGET`, stream still ends with `done` |
| T10 | server with `FRESH_PER_IP_PER_DAY=2`, three different fresh questions | third is degraded with `limit_reason=ip_daily` |
| T11 | same, with correct `X-Admin-Token` | third is not degraded; site budget still enforced |
| T12 | server with `REQUESTS_PER_IP_PER_HOUR=5`, 7 calls | 429 with error envelope and `retry_after` |
| T13 | unknown repo id | 404 `REPO_NOT_FOUND` envelope with `request_id` |
| T14 | `POST /repos` with `http://github.com/a/b`, `https://evil.com/a/b`, `https://github.com.evil.com/a/b` | 400 `URL_INVALID` each |
| T15 | preflight with `Origin: http://localhost:5173` vs `Origin: https://evil.example` | first allowed, second has no allow-origin header |
| T16 | start with `ENV=production` and no Turso vars | process exits non-zero, message names the missing variable |
| T17 | old-schema SQLite (no `embed_*` columns) with one repo | `init_db` adds the columns, purges the old repo, logs it, and the app starts normally |
| T18 | forced LLM failure (fake provider raising) | degraded answer, not a 500; log line has code and cause |
| T19 | injection fixture question | `<repo_context>` wrapper present in the prompt sent to the provider (assert on the captured prompt) |
| T20 | frontend `npm test` | passes, including new tests: `ApiError` parses the error envelope, fetch failure maps to `NETWORK`, localhost-in-production banner condition |
| T21 | load sanity: 20 concurrent cached asks | no 5xx; record p95 in RESULTS labelled "local, fake LLM, not production" |

3. **`scripts/test_deployed.py --api <url> --frontend <url>`** (never needs a secret; optional `--admin-token`): wait up to 90 s for `/healthz` (cold start); check `/readyz` all ok and print which check fails if not; CORS preflight allows `--frontend` and rejects another origin; `GET /api/v1/repos`; error envelope on a bad repo id; `URL_INVALID` on a bad URL; **one `/ask` only if the question is already cached** (from `scripts/demo_repos.json` sample questions) and expect `cached:true`, so it spends no LLM quota. Print PASS/FAIL per check and write `docs/evidence/deployed_check.json`. It reads `--api/--frontend` or env `BACKEND_URL` / `FRONTEND_URL`. The agent runs it only if those are set; otherwise it records "not run (no URL)" in PROGRESS. The post-deploy GitHub workflow (Phase H) runs it after every push.
4. If Antigravity's browser tool is available and `FRONTEND_URL` is set, also drive the UI checklist in Section 9 and note the result in PROGRESS; otherwise leave it for the user.
5. Add `scripts/e2e_local.py` to `scripts/verify_all.py`.

**Gate:** `python scripts/e2e_local.py` all rows PASS; `python scripts/verify_all.py` exits 0. Commit.

### Phase H: Showcase, deploy handoff, final report

Read only: `docs/RESULTS.md`, `evals/results/*.json`, `README.md` (first 40 lines), `docs/INTERVIEW.md`.

1. **Results:** re-run Tier A (and Tier B if a key exists). Final rows: `baseline`, `+ retrieval tuning`, `orchestrator`. Fill "Design decisions and what failed" from measured results and Section 4 only (embedding-space bug, silent DB fallback, quota, ephemeral disk, cold start, localhost build var). Unknown or unrun means `TODO`.
2. **README top (max 120 lines):** one-line pitch, Mermaid architecture, results table, "What this demonstrates", limitations, quickstart, live demo placeholder `<DEMO_URL>` with the 60 s wake-up note. Remove every claim the code does not back (no ChromaDB/FAISS, no persistent memory, no true token streaming).
3. **Docs hygiene:** move `docs/Upgrade_01.md` to `docs/archive/` with a first line "Historical plan, NOT implemented". Fix lines in README/docs that contradict the code (BM25 exists, `follow_imports` exists). Do not rewrite docs wholesale.
4. **`scripts/seed_demo.py`:** reads `scripts/demo_repos.json` (3 to 4 small public repos; skip any URL that still contains `<`), calls `POST /api/v1/repos` then asks 1 sample question each, sending `X-Admin-Token` from env `ADMIN_TOKEN`, against `--api <url>`. Prints per-repo result and calls used. Default `demo_repos.json` contains the entry `https://github.com/<your-username>/RepoAsk` as a placeholder.
5. **`DEPLOY.md`: one-time setup, then just push.** Numbered steps: (a) Turso: create a DB (or reuse the old one; its old data is purged automatically), copy URL and token. (b) Render: delete the old hand-made service, then New > Blueprint from the repo (applies `render.yaml`), fill the secrets, confirm auto-deploy on push to `main` is on [verify]; say what the first build takes and what `/readyz` should show. (c) Vercel: root directory `frontend`, framework Vite, env `VITE_BACKEND_URL` for Production AND Preview, auto-deploy on push [verify]. (d) Set `FRONTEND_ORIGIN` on Render to the Vercel production URL (comma-separate extra origins) and redeploy. (e) GitHub: repository secrets `BACKEND_URL` and `FRONTEND_URL` (used by keep-alive and the post-deploy check) [verify UI]. (f) `git config core.hooksPath .githooks` once, then `python scripts/preflight.py`, then `git push`, then watch the Actions tab. (g) `python scripts/seed_demo.py --api <url>`. (h) A 5-line "if it breaks" pointing to `docs/TROUBLESHOOTING.md`. Alternative if the old Render service is kept: Root Directory `backend`, build `pip install -r requirements.txt`, start `uvicorn app.main:app --host 0.0.0.0 --port $PORT`, plus the env vars from `render.yaml`. Mark every command or setting name you could not verify as `[verify]`.
6. **`docs/INTERVIEW.md`:** assemble the per-phase sections into the structure in Section 7.
7. **Push safety.** `scripts/prepush.py` runs the fast checks (ruff, pytest, Tier A, smoke) and exits non-zero on failure; `.githooks/pre-push` calls it. `.github/workflows/post-deploy-check.yml` triggers on push to `main` and on manual dispatch, reads repository secrets `BACKEND_URL` / `FRONTEND_URL`, polls `/readyz` for up to 15 minutes until it is ok (and, when it reports a commit, until it equals `github.sha`) [verify `RENDER_GIT_COMMIT`], then runs `scripts/test_deployed.py` and fails visibly with the failing check named. If the secrets are unset the job exits 0 with a notice. `keep-alive.yml` keeps using the same `BACKEND_URL` secret.
8. Run `python scripts/verify_all.py`. Commit with message `phase H: showcase and deploy handoff`. `git status` must be clean. Then `git checkout main && git merge --ff-only interview-ready`. **Do not push.**
9. **Final report to the user (this is the only message they read):** phases done/BLOCKED, `verify_all` result, the T1 to T21 results, whether `test_deployed.py` ran, the real Tier A numbers, which Tier B rows were not run, every `[verify]` item still open, and the Section 9 one-time setup list. End the report by telling the user to run `git push` after that setup.

---

## 7. `docs/INTERVIEW.md` structure (the agent drafts it; the author rewrites it)

1. **60-second pitch:** problem, what it does, one measured number, one real bug fixed.
2. **2-minute architecture walk:** clone, chunk, embed, hybrid search, route, synthesize, check, verify. One Mermaid diagram.
3. **Six concepts**, each with what, why, alternative rejected, number, failure story: ingestion and chunking, hybrid retrieval, the LangGraph flow, reliability under a scarce quota, evaluation, input security.
4. **Likely questions** with 2-line answers using only facts from the code or results (numbers `TODO` if unmeasured): why cosine plus BM25 and why those weights; why no vector DB and at what size you would add one; how hallucinated citations are stopped; why verify before streaming; what happens when the quota runs out; the hardest bug (silent DB fallback or embedding-space mismatch); how non-deterministic output is tested; prompt injection from repo files; what breaks at 100 concurrent users and how to scale; why SSE not WebSockets, why `asyncio.to_thread`; what you would do with another month.
5. **Known limitations**, stated before they ask.
6. **Demo script:** 3 pre-indexed repos, 3 cached questions, one live "waking server" explanation.

---

## 8. What was cut on purpose (say it as a decision)

Tool agent, parallel fan-out, server-side memory, human-in-the-loop, reranker model, vector database, LangSmith dashboards, token-by-token streaming. Each adds a concept to defend and little to show.

---

## 9. What only you do: one-time setup, then just `git push`

**One-time setup (about 20 minutes; exact steps are in `DEPLOY.md`):**

- [ ] Turso: create a database (or reuse the old one; old data is purged on startup). Copy the URL and token.
- [ ] Render: delete the old hand-made service (this also stops the old live version), then New > Blueprint from your repo and fill the 5 secrets (`OPENROUTER_API_KEY`, `TURSO_DATABASE_URL`, `TURSO_AUTH_TOKEN`, `FRONTEND_ORIGIN`, `ADMIN_TOKEN`). Confirm auto-deploy is on for `main`.
- [ ] Vercel: set `VITE_BACKEND_URL` for Production and Preview; confirm auto-deploy on push.
- [ ] Render: set `FRONTEND_ORIGIN` to your Vercel URL.
- [ ] GitHub: add repository secrets `BACKEND_URL` and `FRONTEND_URL`.
- [ ] Locally, once: `git config core.hooksPath .githooks`.

**Every deploy after that:** `git push`. Render and Vercel build by themselves, then the GitHub Actions check "Post-deploy check" goes green or names the failing check. If it is red, open `<backend>/readyz` and the startup banner in the Render logs; they say why.

**After the first green deploy:**

- [ ] `python scripts/seed_demo.py --api <backend>` after editing `scripts/demo_repos.json`.
- [ ] 5-minute UI check on the Vercel URL: expect a "Waking the free server" banner on a cold start; open a pre-indexed repo; ask a cached question and see status steps, an answer and clickable citations; ask a new question and see an answer or a clear degraded banner with a reason; open a citation and see the file lines. (Skip what the agent already drove through Antigravity's browser tool.)
- [ ] Optional: `python evals/run_tier_b.py --max-calls 30` with your key for faithfulness and call-count numbers; update the README table from `evals/results/*.json`.
- [ ] Rewrite `docs/INTERVIEW.md` in your own words and explain each phase aloud without looking at the code.
- [ ] Re-check the open `[verify]` items the final report lists.
