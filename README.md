# HOPn DataTrust

Step 1: a local Next.js static-export homepage and FastAPI health endpoint.
CSV analysis, the remaining pages, contact submission and deployment are not implemented yet.

## Local setup (Windows PowerShell)

Backend, from the repository root:

```powershell
python -m venv backend/.venv
backend/.venv/Scripts/python -m pip install -r backend/requirements.txt
cd backend
.venv/Scripts/python -m uvicorn app.main:app --reload --port 8000
```

Frontend, in a second terminal:

```powershell
cd frontend
npm.cmd ci
Copy-Item .env.example .env.local
npm.cmd run dev
```

Open http://localhost:3000. The connection status calls http://localhost:8000/health.
On macOS/Linux, use `.venv/bin/python` and `npm` instead.
Environment examples are templates; the API reads process environment variables, not `.env` files automatically.
Set `$env:ALLOWED_ORIGINS` before starting the API if changing the frontend origin.

## Build and later deployment

Run `npm.cmd run build` in `frontend`; static output is `frontend/out`.
Static export follows https://nextjs.org/docs/app/guides/static-exports.
Render Static Site: root `frontend`, build `npm ci && npm run build`, publish `out`.
Set `NEXT_PUBLIC_API_URL` before building; changing it requires a rebuild.
Render API: Docker service with root `backend`, health path `/health`.
Set `ALLOWED_ORIGINS` to the exact frontend origin (plus localhost if needed), comma-separated.
Docker uses `PORT`, defaulting to 8000. Nothing has been pushed or deployed.

## Scope and design

One restrained, responsive homepage establishes Find / Fix / Keep fixed. System fonts avoid a network font dependency.
The health request runs once on mount and times out after 15 seconds. It checks connectivity; it does not guarantee uptime.
No database, credentials, uploads or contact data are used in this skeleton.
Quality rules and their tests will be added together in the next step.

## Step 1 verification

- Production build and `npm.cmd run typecheck`: passed.
- Exported homepage: HTTP 200 with expected content.
- Running API: health JSON, `Cache-Control: no-store`, allowed-origin CORS header and absent CORS permission for an untrusted origin: passed.
- `pip check`: passed. Installed Python dependencies are pinned in `requirements.txt`; npm dependencies are pinned with `package-lock.json`.
- Docker build was not run because the local Docker engine was unavailable. Visual browser checks remain outstanding.
