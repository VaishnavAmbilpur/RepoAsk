# RepoAsk

> Paste any public GitHub URL. Ask questions in plain English. Get grounded answers with verified file-and-line citations.

**Live Demo:** `https://frontend-beta-nine-60xyslfzs1.vercel.app/` *(Render free tier sleeps after 15 min idle — first request may take ~60s to wake.)*

## Architecture

```mermaid
flowchart LR
    U[Browser / React SPA] -->|HTTPS + SSE| API[FastAPI on Render]
    API -->|POST /wiki/tasks| WG["Wiki LangGraph: ingest -> plan_wiki -> Send(generate_page) -> save_cache"]
    API -->|POST /ask & /chat/completions/stream| QG["Q&A LangGraph: route -> retrieve -> grade -> [rewrite] -> synthesize -> check -> [regen] -> verify"]
    WG --> IDX[(In-Memory LRU: float32 + BM25)]
    QG --> IDX
    API -->|cache / usage / chunks| DB[(Turso libSQL)]
    API -->|budget-guarded call| LLM[OpenRouter / LLM Gateway]
    QG -->|verify citations| U
```

## Measured Results (Tier A Offline Eval, 28 Golden Rows)

| Config | Recall@5 | MRR | Route Acc | Abstain Prec | Abstain Rec | Citation Validity | Faithfulness |
|---|---:|---:|---:|---:|---:|---:|---:|
| Baseline (`0.6/0.4`, README boost) | 0.9167 | 0.6958 | 1.0000 | 1.0000 | 0.0000 | not run | not run |
| Tuned (`0.7/0.3`, no boost, abstain `0.50`) | 0.9167 | 0.7479 | 1.0000 | 1.0000 | 0.7500 | not run | not run |

*(Tier B live LLM evals: `not run` without `OPENROUTER_API_KEY`. Concurrency sanity T21: 20 concurrent cached asks, 0 5xx, `p95=1496.1ms` local fake LLM, not production.)*

## What This Demonstrates

- **Zero silent failures:** Structured `AppError` envelope (`code`, `message`, `hint`, `request_id`) across REST and SSE, plus `/readyz` per-dependency checks.
- **Pinned vector spaces:** `embed_model` and `embed_dim` stored per repository; no silent cloud-to-local embedding fallback.
- **Quota resilience:** DB-backed daily LLM budget, per-IP daily limits, normalized answer cache, circuit breaker, and degraded chunk-only fallback.
- **Honest verification & streaming:** 7-node LangGraph (`route -> retrieve -> grade -> [rewrite] -> synthesize -> check -> [regen] -> verify`); streams real node updates and verifies citations before sending tokens.
- **Input & clone security:** Strict `https://github.com/owner/repo` validation, 60s clone timeout, `50 MB` repo cap, and `<repo_context>` prompt-injection isolation.

## Known Limitations

- Single-process in-memory rate limits and 3-repo LRU index cache (resets on Render restart).
- Brute-force `float32` cosine + BM25 in memory (fast for <=500 chunks/repo; would need pgvector/Qdrant for large monorepos).
- Tokens stream after `verify` completes (not raw token-by-token from the provider) so unverified citations are never shown.
- Tier B live LLM faithfulness and citation-validity numbers are `TODO` (run `python evals/run_tier_b.py` with a key).

## Quickstart (Local Dev)

```bash
# 1. Backend (uses local SQLite file:local.db)
cd backend
uv sync
uv run uvicorn app.main:app --reload --port 8000

# 2. Frontend
cd frontend
npm ci
npm run dev
```

See [DEPLOY.md](DEPLOY.md) for production setup on Render, Vercel, and Turso, and [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) for common issues.
