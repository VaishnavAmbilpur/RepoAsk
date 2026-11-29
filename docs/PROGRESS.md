# RepoAsk Build Progress

- [x] Phase 0: Bootstrap
  - Created branch `interview-ready`, `AGENTS.md`, `docs/PROGRESS.md`, `docs/DECISIONS.md`.
  - Chose npm (`npm ci` succeeded); deleted `pnpm-lock.yaml` and `pnpm-workspace.yaml`.
  - Baseline pytest: 15 passed, 14 failed (old `test_api_endpoints.py` targets live Turso/removed `/tour` + old `/healthz` field).
- [x] Phase A: Diagnosability and deploy files
  - Added `app/errors.py`, request-id middleware, CORS from `FRONTEND_ORIGIN`, IP rate limiting, answer cache, `/readyz`.
  - Enforced Turso in production (`ENV=production` or `RENDER`); added `render.yaml`, `warm_models.py`, `preflight.py`, `smoke.py`, `TROUBLESHOOTING.md`.
  - Frontend: `ApiError`, waking banner (>5s), localhost-in-prod banner. Gate: 7 passed, `smoke.py` PASS.
- [ ] Phase B: Embedding pin and one LLM layer
- [ ] Phase C: Evals (free first)
- [ ] Phase D: Retrieval, proven by Tier A
- [ ] Phase E: Simplified orchestrator
- [ ] Phase F: Security-lite
- [ ] Phase G: Tests, CI and the verify script
- [ ] Phase T: Test everything (automated, offline)
- [ ] Phase H: Showcase, deploy handoff, final report
