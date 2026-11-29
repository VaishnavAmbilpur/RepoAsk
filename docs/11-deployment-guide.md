# Deployment Guide

RepoAsk deploys as:
- **Backend:** Render Free Web Service (Native Python 3.12, `uv`, configured via `render.yaml`)
- **Frontend:** Vercel Static Vite SPA (`frontend/`)
- **Database:** Turso (libSQL)

See [DEPLOY.md](../DEPLOY.md) for the complete step-by-step setup and push-to-deploy workflow.

## Notes
- Render Free sleeps after 15 minutes of inactivity (~60s cold start). The frontend pings `/healthz` on load and shows a waking banner if it takes >5s.
- Render Free has an ephemeral disk, so `ENV=production` enforces a Turso database (`libsql://` or `https://`) and refuses to start with `file:local.db`.
- `VITE_BACKEND_URL` is baked into the frontend bundle at build time on Vercel.
