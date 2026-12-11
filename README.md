# RepoAsk — Architecture & Engineering Reference (`AST-STD 100`)

> **Live Demo:** https://frontend-beta-nine-60xyslfzs1.vercel.app/  
> *(Render free tier sleeps after 15 min idle — first request takes ~50–60s to wake.)*

---

## 1.0 Problem & Solution (30-Second Interview Pitch)

- **Problem:** Engineers onboarding to an unfamiliar GitHub repository waste hours grepping files, while generic LLM chats hallucinate file paths, symbol names, and line numbers — and repos without a `README.md` offer zero high-level orientation.
- **Solution:** **RepoAsk** shallow-clones any public GitHub repo (`<= 50 MB`), indexes its code with pinned `384-d` embeddings + `BM25`, and runs **two LangGraph workflows**:
  1. **4-Node Wiki LangGraph (`wiki_graph.py`):** Converts any repo (with or without a `README.md`) into structured multi-page documentation with Mermaid flowcharts and verified `[path:start-end]` citations.
  2. **7-Node Q&A LangGraph (`graph.py`):** Answers plain-English questions via dual-track hybrid retrieval, deterministic citation verification, and SSE streaming.

---

## 2.0 System Architecture

```mermaid
flowchart LR
    U["Browser (Vite + React SPA on Vercel)"] -->|HTTPS + SSE| API["FastAPI Backend (Render Free, 512 MB RAM)"]

    subgraph LangGraph["LangGraph Orchestration"]
        WG["Wiki Graph (wiki_graph.py): ingest -> plan_wiki -> Send(generate_page, max=2) -> save_cache"]
        QG["Q&A Graph (graph.py): route -> retrieve -> grade -> [rewrite] -> synthesize -> check -> [regen] -> verify"]
    end

    API -->|"POST /wiki/tasks & SSE"| WG
    API -->|"POST /api/v1/repos/{id}/ask"| QG

    WG --> IDX["In-Memory 3-Repo LRU (float32 Cosine + BM25)"]
    QG --> IDX

    API -->|"repos, files, chunks, wiki_caches, usage"| DB[("Turso libSQL (Persistent)")]
    WG -->|"app/llm.py (Budget + Circuit Breaker)"| LLM["OpenRouter -> Groq -> Gemini"]
    QG -->|"app/llm.py (Budget + Circuit Breaker)"| LLM
    QG -->|"Verified [path:start-end] citations"| U
```

### 2.1 AI Pipeline (Ingestion, Hybrid RAG & Dual LangGraph)

```mermaid
flowchart TD
    IN["GitHub Repo (depth=1, <=50 MB)"] --> CHK["AST / Language Chunking (<=120 chunks)"]
    CHK --> EMB["fastembed (BAAI/bge-small-en-v1.5, 384-d) + BM25"]
    EMB --> IDX[("Turso chunks + 3-Repo float32 LRU")]

    subgraph Wiki["4-Node Wiki LangGraph (wiki_graph.py)"]
        W1["1. ingest_node"] --> W2["2. plan_wiki_node (4-6 sections)"]
        W2 -->|"Send (max_concurrency=2)"| W3["3. generate_page_node (0.70 Vec + 0.30 BM25 + Mermaid)"]
        W3 --> W4["4. verify_citations -> save_cache_node (Turso + Disk)"]
    end

    subgraph QA["7-Node Q&A LangGraph (graph.py)"]
        Q1["1. route (Global vs Local)"] --> Q2["2. retrieve (0.70 Vec + 0.30 BM25)"]
        Q2 -->|"score < 0.50"| QAB["Abstain (0 LLM calls)"]
        Q2 --> Q3["3. grade"]
        Q3 -->|"weak (max 1)"| Q4["4. rewrite"] --> Q2
        Q3 -->|"ok"| Q5["5. synthesize (<repo_context>)"]
        Q5 --> Q6["6. check"]
        Q6 -->|"fail (max 1)"| Q5
        Q6 --> Q7["7. verify (strict=True) -> Cited Answer"]
    end

    IDX --> W3
    IDX --> Q2
```

---

## 3.0 User Flow

```mermaid
sequenceDiagram
    actor Dev as Developer
    participant UI as React SPA (HomeView / AnswerView)
    participant API as FastAPI + LangGraph
    participant DB as Turso libSQL

    Dev->>UI: 1. Paste GitHub URL & click "Generate Wiki" (or "Quick Ask")
    UI->>API: 2. POST /wiki/tasks (or POST /api/v1/repos)
    API->>DB: 3. Clone (depth=1, 60s/50MB cap), chunk, embed (bge-small-en-v1.5), store
    API-->>UI: 4. Stream SSE progress (queued -> planning -> pages_done/pages_total -> done)
    UI->>API: 5. GET /api/wiki_cache -> render WikiTreeView + Markdown + Mermaid
    Dev->>UI: 6. Switch to "Ask AI" & ask a question
    API-->>UI: 7. Stream SSE node steps (Routing -> Searching -> Synthesizing -> Verifying)
    Dev->>UI: 8. Click [path:start-end] citation -> FileViewerModal + "Open on GitHub"
```

---

## 4.0 Architectural Decisions & Rationale

| Decision | Choice Made | Alternative Rejected | Why |
| :--- | :--- | :--- | :--- |
| **Retrieval Engine** | In-memory 3-repo LRU (`0.70` `float32` cosine + `0.30` `BM25`) | External Vector DB (Pinecone / Qdrant) | Zero extra infra cost; brute-force `float32` over `<= 120` chunks/repo runs in milliseconds and stays inside Render's `512 MB` RAM. |
| **Wiki Generation** | 4-node LangGraph with `Send` (`max_concurrency=2`) | Single monolithic prompt | Avoids token truncation, streams per-page progress over SSE, and prevents OpenRouter `429` bursts. |
| **Q&A Grounding** | Deterministic `check` + `verify_citations(strict=True)` | Stream raw LLM tokens directly | Guarantees no hallucinated file paths or line ranges are ever shown to the user; falls back to `"I could not find this in the repository."` |
| **Vector Pinning** | Store `embed_model` + `embed_dim` per repo (`EMBED_MISMATCH` on mismatch) | Silent cloud-to-local embedding fallback | Mixing `1024-d` and `384-d` vectors inside one repo silently corrupts cosine similarity. |
| **Persistence** | Turso `libSQL` (`wiki_caches`, `answers`, `usage`, `chunks`) | Local disk JSON / SQLite only | Render free tier wipes ephemeral disk on every sleep/restart; Turso keeps wikis, chunks, and budgets durable. |
| **LLM Resilience** | `app/llm.py` gateway (`OpenRouter -> Groq -> Gemini`, circuit breaker, daily budget) | Direct `ChatOpenAI` calls | Prevents single-provider `429` outages from breaking the app; degrades gracefully to deterministic summary + Mermaid diagram + verified snippets. |

---

## 5.0 What Went Wrong (Real Bugs Fixed)

1. **Silent DB & Embedding Fallbacks (v1 Production Bug):** `get_db()` silently fell back to `local.db` when Turso hiccuped (wiping repos on Render restarts), and embeddings silently mixed dimensions. **Fix:** Fail fast in production (`ENV=production` / `RENDER`) if Turso credentials are missing, and pin `embed_model`/`embed_dim` per repo.
2. **Ephemeral Disk Wiped Generated Wikis:** Render free tier sleeps after 15 minutes and resets disk, erasing `backend/wiki_cache/*.json`. **Fix:** Added a `wiki_caches` table in Turso (`db.py` + `wiki_graph.py`) so wikis survive restarts.
3. **Parallel `Send` Race on `usage.day`:** LangGraph `Send` fanned out `generate_page` threads concurrently, racing on the first-of-day `INSERT INTO usage (day, ...)` and raising `sqlite3.IntegrityError: UNIQUE constraint failed`. **Fix:** Serialized `_check_and_increment_budget()` with `_budget_lock` + `INSERT OR IGNORE`.
4. **Q&A Abstention Threshold Starved Wiki Pages:** `search_code()` returned `[]` whenever a broad wiki section title scored `< 0.50` (`ABSTAIN_THRESHOLD`), producing empty `"No matching chunks retrieved"` pages. **Fix:** Added `allow_abstain=False` for `wiki_graph.py`, direct `relevant_files` chunk lookup, `files` table fallback, and `verify_citations()` stripping.
5. **Indentation & Metadata Bugs Caught Live:**
   - `ingest.py` had `client.close(); raise ValueError(...)` outside `if total_files == 0:`, rejecting every repo on Render.
   - `FileViewerModal` built GitHub links with the 8-char `repoId` hash instead of `repoInfo.url`, and `AnswerView` doubled `owner/` in headers and `wiki_cache` queries.

---

## 6.0 How to Scale in the Future (System Design)

To scale from a single-instance free-tier prototype to **10,000+ concurrent users and large monorepos**:

1. **Distributed Rate Limiting & Cache (Redis):** Move in-memory `_rate_buckets` and the 3-repo LRU index cache into **Redis** so multiple horizontal API replicas share state.
2. **Dedicated Vector Database (Qdrant / pgvector):** Replace per-repo in-memory `float32` matrices with **pgvector** or **Qdrant** filtered by `repo_id` when repositories exceed `50,000+` chunks or require cross-repo search.
3. **Asynchronous Worker Queue (Celery / ARQ / Temporal):** Decouple `git clone`, AST chunking, embedding, and LangGraph `wiki_graph` execution from FastAPI web workers into autoscaling background workers with dead-letter queues.
4. **Incremental Re-Indexing (`git diff`):** Store the indexed `commit_sha` per repo and re-chunk/re-embed only changed files on webhook/push instead of full `depth=1` re-clones.
5. **Edge Caching & Streaming:** Cache completed `WikiCacheData` payloads at a **CDN edge** (Cloudflare / Vercel) by `(owner, repo, commit_sha)` so repeat visitors pay **0 ms** backend latency and **0 LLM tokens**.

---

## 7.0 Measured Results

### Tier A Offline Evaluation (`28` Golden Rows, `0` LLM Calls)

| Config | Recall@5 | MRR | Route Acc | Abstain Prec | Abstain Rec |
|---|---:|---:|---:|---:|---:|
| Baseline (`0.6/0.4`, README boost) | `0.9167` | `0.6958` | `1.0000` | `1.0000` | `0.0000` |
| Tuned (`0.7/0.3`, no boost, abstain `0.50`) | `0.9167` | `0.7479` | `1.0000` | `1.0000` | `0.7500` |

- **Automated Verification:** `47` backend `pytest` tests + `5` frontend `vitest` tests + `ruff` + `smoke.py` + `e2e_local.py` (T1–T21).
- **Concurrency Sanity (T21):** 20 concurrent cached asks, `0` 5xx errors, `p95 = 1496.1 ms` (local fake LLM, not production).

---

## 8.0 Quickstart (Local Dev)

```powershell
# 1. Backend (uses local SQLite file:local.db)
cd backend
uv sync
uv run uvicorn app.main:app --reload --port 8000

# 2. Frontend (Vite + React)
cd frontend
npm ci
npm run dev
```

See [DEPLOY.md](DEPLOY.md) for Render, Vercel, and Turso setup.
