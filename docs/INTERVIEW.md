# RepoAsk — Interview Preparation

## 1. 60-Second Pitch
- **Problem:** Developers onboarding to an unfamiliar GitHub repo waste hours grepping files, while generic LLM chats hallucinate file paths and line numbers.
- **What it does:** RepoAsk shallow-clones a public GitHub repo, chunks it by language, indexes embeddings in Turso, and answers questions with verified `[path:start-end]` citations.
- **Measured number:** On our 28-row offline golden eval (Tier A), tuned hybrid retrieval achieves **0.9167 recall@5**, **0.7479 MRR**, and **1.0000 abstain precision** with zero LLM calls.
- **Real bug fixed:** Production previously fell back silently to `local.db` on Render's ephemeral disk when Turso hiccuped, wiping indexed repos on restart; and embedding fallback silently mixed 1024-d cloud vectors with 384-d local vectors. Both now fail fast or raise explicit `AppError` codes.

## 2. 2-Minute Architecture Walk
```mermaid
flowchart LR
    Q[Question] --> R[route: keyword intent]
    R --> RET[retrieve: float32 cosine + BM25]
    RET -->|score < 0.50| AB[Abstain: 0 LLM calls]
    RET --> G[grade: deterministic]
    G -->|weak & rw < 1| RW[rewrite: 1 LLM call] --> RET
    G -->|ok| SYN[synthesize: 1 LLM call]
    SYN --> CHK[check: paths & lines in context]
    CHK -->|fail & regen < 1| SYN
    CHK --> VER[verify: strict citation gate]
```
1. **Clone & Chunk:** `ingest.py` validates `https://github.com/owner/repo`, clones with a 60s timeout and 50 MB cap, splits by AST/language (`RecursiveCharacterTextSplitter`).
2. **Embed & Store:** Embeds with pinned `BAAI/bge-small-en-v1.5` (384-d) and stores `embed_model`/`embed_dim` on the repo row in Turso.
3. **Hybrid Search:** Caches normalized `float32` matrix + `BM25Okapi` in a 3-repo LRU cache (`0.70` cosine + `0.30` BM25).
4. **Orchestrate & Verify:** 7-node LangGraph (`route -> retrieve -> grade -> [rewrite] -> synthesize -> check -> [regen] -> verify`), streaming real node updates over SSE and releasing tokens only after `verify` confirms citations.

## 3. Six Core Concepts
1. **Ingestion & Chunking:** Language-aware `RecursiveCharacterTextSplitter` (900 chars, 120 overlap), capped at 120 chunks/repo for 512 MB RAM. *Alternative rejected:* fixed-size character splitting (breaks mid-function). *Failure:* files >500 KB or repos >50 MB are skipped/rejected (`CLONE_FAILED`).
2. **Hybrid Retrieval:** `0.70 * cosine + 0.30 * BM25` with a 3-repo `float32` LRU cache. *Alternative rejected:* vector DB (unnecessary for ~120–450 chunks/repo). *Measured:* `0.9167` recall@5, `0.7479` MRR (disabling README boost improved MRR from `0.6958`).
3. **LangGraph Flow:** Deterministic routing/grading/checking around 1–2 LLM calls (`MAX_REWRITES=1`, `MAX_REGEN=1`). *Alternative rejected:* open-ended tool-calling agent (burns scarce free quota).
4. **Reliability Under Scarce Quota:** `app/llm.py` enforces `LLM_DAILY_BUDGET=40`, per-IP daily limits (`FRESH_PER_IP_PER_DAY=5`), circuit breaker (2 failures -> 10m cooldown), answer cache, and degraded chunk-only mode.
5. **Evaluation:** Two-tier evals — Tier A (28 golden rows, 0 LLM calls, CI gate) and Tier B (resumable cache, `--max-calls`). Tier B live faithfulness is `TODO` (no key in offline env).
6. **Input Security:** Strict URL parser (`URL_INVALID`), 60s/50 MB clone guard (`CLONE_FAILED`), `<repo_context>` isolation, and production CORS allowlist.

## 4. Likely Interview Questions
- **Why cosine + BM25 and why 0.70/0.30?** Semantic vectors match concepts; BM25 catches exact symbol names. Tier A ablations showed `0.70/0.30` preserved `1.0000` abstain precision at threshold `0.50`, whereas `0.60/0.40` dropped precision to `0.60`.
- **Why no vector DB and when add one?** Brute-force `float32` matrix multiply over <=450 chunks takes milliseconds in memory. Would add pgvector/Qdrant above ~50k chunks or multi-repo cross-search.
- **How are hallucinated citations stopped?** `check` verifies cited paths were in retrieved context; `verify` validates paths/line ranges against the `files` table (`strict=True`) and falls back to `"I could not find this in the repository."` with `citations=[]`.
- **Why verify before streaming tokens?** Showing unverified tokens breaks trust if `verify` later strips citations. Streaming real node `status` events gives live feedback while keeping output strictly grounded.
- **What happens when quota runs out?** Pre-graph checks (`ip_daily`, `site_daily`) and `BudgetExceeded` / `AppError` handlers return degraded mode: top 5 matching chunks with citations and `degraded=true`, 0 LLM calls.
- **Hardest bug fixed?** Silent DB fallback (`_USE_LOCAL_FALLBACK` sticky flag) + silent embedding fallback mixing vector dimensions. Both masked root causes in production until Turso/OpenRouter failed.
- **How is non-deterministic output tested?** `LLM_PROVIDERS=fake` provides a deterministic offline provider for unit/e2e tests (`T1–T21`), while Tier A measures retrieval/routing with 0 LLM calls.
- **Prompt injection from repo files?** Untrusted repo chunks are wrapped in `<repo_context>` tags with explicit system instructions to ignore embedded directives; verified in `T19` against the `logger.js` injection fixture.
- **What breaks at 100 concurrent users?** Single-process in-memory rate-limit buckets, 3-repo LRU RAM cap (512 MB), and OpenRouter's 20 req/min account limit. Scale by moving rate limits to Redis, caching answers in Turso, and upgrading LLM tier.
- **Why SSE not WebSockets, why `asyncio.to_thread`?** Ask is unidirectional request->stream over standard HTTP (works cleanly through Render/Vercel proxies with `: ping` heartbeats). `asyncio.to_thread` keeps FastAPI's event loop responsive while running sync `libsql_client`/LangGraph calls.
- **What would you do with another month?** Run Tier B live judge evals, add incremental git-diff re-indexing, and move rate-limiting/LRU to Redis for multi-worker scaling.

## 5. Known Limitations
- In-memory rate limiting and 3-repo LRU cache reset on container restart.
- Render free tier sleeps after 15 min idle (~60s cold start).
- Tier B live LLM faithfulness/citation-validity metrics are `TODO` until run with an `OPENROUTER_API_KEY`.

## 6. Demo Script
1. Open the Vercel URL (note the `"Waking the free server..."` banner if cold-starting).
2. Click 1 of the 3 pre-indexed demo repos.
3. Ask a cached sample question -> show live node status steps, grounded answer, and clickable `[path:start-end]` citation modal.
4. Ask a new question (or show degraded mode if quota is exhausted) -> highlight `X-Request-ID` and `/readyz`.
