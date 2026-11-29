# Design Decisions

## Phase 0: Package manager choice

**Chose npm.** `npm ci` succeeded with `package-lock.json`. Deleted `pnpm-lock.yaml` and `pnpm-workspace.yaml` to avoid ambiguity. Vercel will detect npm via the lockfile.

## Phase E: Simplified Orchestrator Plan
- **Nodes (7):** `route` (0 LLM) -> `retrieve` (0 LLM) -> `grade` (0 LLM) -> `rewrite` (1 LLM, max 1) -> `synthesize` (1 LLM) -> `check` (0 LLM) -> `verify` (0 LLM).
- **Edges:** `START -> route -> retrieve -> (abstain? -> END | grade)`. `grade -> (weak & rewrite_count<1 & budget? -> rewrite -> retrieve | synthesize)`. `synthesize -> check -> (failed & regen_count<1 & budget? -> synthesize | verify) -> END`.
- **Loop limits:** `MAX_REWRITES=1`, `MAX_REGEN=1`, hard max 4 LLM calls. Typical 1–2 calls.
- **Strict verification:** No valid citation -> "I could not find this in the repository." with `citations=[]` (no top-chunk fallback).
- **Streaming:** `graph.stream(stream_mode="updates")` emits real node status updates; answer tokens stream only after `verify`.
