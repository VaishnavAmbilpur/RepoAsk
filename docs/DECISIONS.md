# Design Decisions

## Phase 0: Package manager choice

**Chose npm.** `npm ci` succeeded with `package-lock.json`. Deleted `pnpm-lock.yaml` and `pnpm-workspace.yaml` to avoid ambiguity. Vercel will detect npm via the lockfile.
