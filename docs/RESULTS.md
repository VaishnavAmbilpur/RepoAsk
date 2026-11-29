# Evaluation Results

| config | recall@5 | MRR | citation validity | route acc | faithfulness | avg calls | p50/p95 latency |
|---|---:|---:|---:|---:|---:|---:|---:|
| baseline (0.6/0.4 + readme) | 0.9167 | 0.6958 | not run | 1.0000 | not run | not run | not run |
| ablation: 0.5/0.5 + readme | 0.9167 | 0.6750 | not run | 1.0000 | not run | not run | not run |
| ablation: 0.7/0.3 + readme | 0.9167 | 0.6958 | not run | 1.0000 | not run | not run | not run |
| ablation: 0.6/0.4 no-readme | 0.9167 | 0.7479 | not run | 1.0000 | not run | not run | not run |
| + retrieval tuning (0.7/0.3, no-readme, abstain=0.50) | 0.9167 | 0.7479 | not run | 1.0000 | not run | not run | not run |
| keyword router (Phase E) | 0.9167 | 0.7479 | not run | 1.0000 | not run | not run | not run |
| orchestrator (Phase E) | 0.9167 | 0.7479 | not run | 1.0000 | not run | not run | not run |
| load sanity (T21: 20 concurrent cached asks, local, fake LLM, not production) | - | - | - | - | - | 0 (cached) | p95=1496.1ms |

## Design decisions and what failed

- **Silent DB fallback (F1/F2):** `get_db()` previously fell back to `local.db` on any Turso failure, causing indexed repos to vanish on Render's ephemeral disk. Production (`ENV=production` or `RENDER`) now fails fast at startup if Turso credentials are missing.
- **Embedding-space mismatch (F3):** Silent OpenRouter-to-FastEmbed fallback mixed incompatible vector dimensions in one repo. Fixed by pinning `embed_model` and `embed_dim` per repository, purging untracked legacy rows on startup, and raising `EMBED_MISMATCH` on dimension mismatch.
- **Scarce free-tier quota (F9):** OpenRouter `:free` allows ~50 req/day. Added a DB-backed daily budget guard (`LLM_DAILY_BUDGET=40`), per-IP daily limits (`FRESH_PER_IP_PER_DAY=5`), answer caching, and degraded mode (top retrieved chunks with citations, 0 LLM calls).
- **Cold starts & build-time env vars (F7):** Render free sleeps after 15 min (~60s cold start); Vite bakes `VITE_BACKEND_URL` at build time. Frontend now pings `/healthz` on load (showing a waking banner after 5s) and warns if `localhost` leaks into a production build.
- **Retrieval ablations (Phase D):** `0.5/0.5` hurt MRR (`0.6750`), and `README_BOOST` hurt MRR (`0.6958` vs `0.7479`). Kept `0.70/0.30` with `README_BOOST=0` and `ABSTAIN_THRESHOLD=0.50` (`abstain_precision=1.0000`, `abstain_recall=0.7500`).
- **Semantic router (Phase E):** Skipped because the deterministic keyword router already achieved `1.0000` route accuracy on Tier A.
- **Tier B live evals:** `not run` (no `OPENROUTER_API_KEY` configured in offline workspace).
