# Deploying RepoAsk (One-Time Setup, Then Just `git push`)

1. **Turso (Database):**
   - Create a database (or reuse the existing one — `init_db` automatically adds `embed_model`/`embed_dim` columns and purges legacy untracked repos).
   - Copy `TURSO_DATABASE_URL` (`libsql://...`) and `TURSO_AUTH_TOKEN`.

2. **Render (Backend):**
   - Delete the old hand-made Render service if one exists (stops the old live version).
   - Click **New > Blueprint** from your GitHub repo (`render.yaml` configures Native Python 3.12, `uv sync --locked --no-dev`, `warm_models.py`, `/healthz`). `[verify]`
   - Fill the 5 secret env vars (`sync: false`): `OPENROUTER_API_KEY`, `TURSO_DATABASE_URL`, `TURSO_AUTH_TOKEN`, `FRONTEND_ORIGIN` (set after step 3), `ADMIN_TOKEN`.
   - Confirm auto-deploy on push to `main` is enabled. `[verify]`
   - First build takes ~2–4 minutes (downloads `fastembed` model into `./.cache/fastembed`). `GET /readyz` should return `200` with `db`, `db_persistent`, `api_key_present`, and `git_available` all `ok: true`.
   - *Alternative (keeping old hand-made Render service):* Set Root Directory `backend`, Build Command `pip install -r requirements.txt && python scripts/warm_models.py`, Start Command `uvicorn app.main:app --host 0.0.0.0 --port $PORT`, and copy all env vars from `render.yaml`. `[verify]`

3. **Vercel (Frontend):**
   - Root Directory: `frontend`, Framework Preset: `Vite`. `[verify]`
   - Set environment variable `VITE_BACKEND_URL` to your Render URL (`https://<your-app>.onrender.com`) for **both Production and Preview**. `[verify]`
   - Confirm auto-deploy on push to `main` is enabled. `[verify]`

4. **CORS on Render:**
   - Set `FRONTEND_ORIGIN` on Render to your Vercel production URL (comma-separate any extra preview/custom origins) and trigger a redeploy.

5. **GitHub Repository Secrets:**
   - Add `BACKEND_URL` and `FRONTEND_URL` in **Settings > Secrets and variables > Actions** (used by `keep-alive.yml` and `post-deploy-check.yml`). `[verify UI]`

6. **Local Push Safety & First Deploy:**
   ```bash
   git config core.hooksPath .githooks
   python scripts/preflight.py
   git push origin main
   ```
   Watch the **Actions** tab for CI and `Post-deploy check`.

7. **Seed Demo Repos:**
   - Edit `scripts/demo_repos.json` (replace `<your-username>`), then run:
   ```bash
   ADMIN_TOKEN=<your-admin-token> python scripts/seed_demo.py --api https://<your-app>.onrender.com
   ```

8. **If It Breaks:**
   - Open `<backend>/readyz` and check Render startup logs for `request_id` / `db_mode`. See [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md).

