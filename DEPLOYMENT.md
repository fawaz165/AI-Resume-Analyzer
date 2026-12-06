# Deployment Guide (Render Blueprint)

> **Status: Prepared, not deployed.** This repository includes [render.yaml](render.yaml), environment-variable configuration, and an optional Ollama container ([deploy/ollama/](deploy/ollama/Dockerfile)). Nothing has been deployed to a live Render account yet. Review **Security Warnings** and [docs/SECURE_DEMO_PLAN.md](docs/SECURE_DEMO_PLAN.md) before exposing this application publicly.

---

## 1. Deployment Architecture & Sizing

| Service | Render Type | Root / Source | Resource & Notes |
| :--- | :--- | :--- | :--- |
| `resumeai-web` | Static Site | `frontend/` (`dist/`) | Free static tier sufficient. Inlines `VITE_API_URL` at build time; includes SPA rewrite `/* -> /index.html`. |
| `resumeai-api` | Python Web Service | `backend/` | Requires **>= 2 GB RAM** (`standard` plan in `render.yaml`) for CPU PyTorch + `all-MiniLM-L6-v2` (`~90 MB` pre-cached during build). Mounts 1 GB persistent disk at `/var/data` for SQLite history. |
| `resumeai-ollama` *(optional)* | Private Docker Service | `deploy/ollama/` | Requires **2–4 GB RAM** + `/root/.ollama` disk (`5 GB`) for `deepseek-r1:1.5b` (`~1.1 GB`). If omitted, matching and semantic scoring still work and recommendations return `unavailable`. |

---

## 2. Essential Environment Variables

Full reference is in [backend/.env.example](backend/.env.example) and [render.yaml](render.yaml).

### Backend (`resumeai-api`)
- `PYTHON_VERSION`: Pinned to `3.11.9` in `render.yaml` to match the backend lockfiles.
- `CORS_ORIGINS`: Exact comma-separated frontend URLs (e.g., `https://resumeai-web.onrender.com`). Restricts browser origins to this list when set.
- `HISTORY_ENABLED`: Set **`false`** (Blueprint default) on public deployments until authentication exists; disables DB writes and returns `403` on `/api/history/*`.
- `RESUMEAI_DB_PATH`: SQLite path on persistent disk when history is enabled (e.g., `/var/data/resumeai.db`).
- `OLLAMA_BASE_URL`: Private Ollama endpoint (e.g., `http://resumeai-ollama:11434`).
- `OLLAMA_MODEL` / `OLLAMA_TIMEOUT_SECONDS` / `OLLAMA_MAX_ATTEMPTS`: Defaults `deepseek-r1:1.5b`, `240`, `3`.
- `OLLAMA_THINK` / `OLLAMA_NUM_PREDICT` / `OLLAMA_KEEP_ALIVE`: Defaults `true`, `1024`, `30m`. Keep `OLLAMA_THINK=true` so reasoning tokens stay separate from recommendations.
- `MAX_JOB_DESCRIPTION_CHARS`: Maximum JD length accepted (`10000` default).
- `HF_HOME`: Set to `/opt/render/project/src/backend/.hf-cache` in `render.yaml` so build-time `all-MiniLM-L6-v2` weights persist at runtime.

### Frontend (`resumeai-web`)
- `VITE_API_URL`: Public backend base URL (baked into static JS during `npm run build`).
- `NODE_VERSION`: `22` (required for `npm test` test runner glob support).

---

## 3. Deploying with `render.yaml`

1. Verify local checks pass before pushing (`python -m pytest -q` with `backend/requirements-dev-lock.txt`, `npm test`, `npm run build`) and ensure no local `.env`, database, or PDF files are staged.
2. Push to your Git repository, then in Render select **New -> Blueprint** and choose this repo.
3. Supply prompted values (`CORS_ORIGINS`, `OLLAMA_BASE_URL`, `VITE_API_URL`) and apply the Blueprint (`autoDeploy` is `false`).
4. Once Render assigns real `onrender.com` URLs, update `CORS_ORIGINS` on `resumeai-api` and `VITE_API_URL` on `resumeai-web`, then rebuild the static site.

<details>
<summary>Manual Render Build & Start Commands (without Blueprint)</summary>

- **Backend Build:**
  `pip install --upgrade pip && pip install --index-url https://download.pytorch.org/whl/cpu -r requirements-torch-cpu.txt && pip install -r requirements-lock.txt && python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('all-MiniLM-L6-v2')"`
- **Backend Start:**
  `uvicorn app.main:app --host 0.0.0.0 --port $PORT --proxy-headers --forwarded-allow-ips='*'`
- **Backend Health Check:** `/api/health`
- **Frontend Build:** `npm ci && npm test && npm run build` (Publish directory: `dist`)

</details>

### Post-Deploy Smoke Checks
```bash
curl https://<backend-host>/api/health
curl -i https://<backend-host>/api/history   # Expect 403 when HISTORY_ENABLED=false
```

---

## 4. Security Warnings

Resolve these before opening the deployment to untrusted users:

1. **No Authentication on API or History:** If `HISTORY_ENABLED=true`, anyone reaching the API can list saved filenames, scores, and skills or delete records. Keep `HISTORY_ENABLED=false` until user authentication and per-user row scoping are implemented.
2. **No Rate Limiting:** `POST /api/resumes/parse` runs CPU-heavy embeddings and serialized Ollama calls; add reverse-proxy or app-level rate limiting to prevent resource exhaustion.
3. **Keep Ollama Private:** Ollama has no built-in authentication—host it only on Render's private network (`deploy/ollama/`) and never expose port `11434` publicly.
4. **No Native OCR on Standard Python Runtime:** Tesseract (`TESSDATA_PREFIX`) is not included in Render's Python runtime; scanned PDFs without selectable text return HTTP `422`.
5. **Data Retention, Encryption & Container Tags:** Backend Python packages are pinned in [requirements-torch-cpu.txt](backend/requirements-torch-cpu.txt) and [requirements-lock.txt](backend/requirements-lock.txt), whereas [deploy/ollama/Dockerfile](deploy/ollama/Dockerfile) still uses `ollama/ollama:latest` and should be pinned before production. Local SQLite (`resumeai.db`) also lacks automatic retention expiry or application-level encryption at rest.

For the full security audit, synthetic demo instructions, and mandatory vs. optional production fixes, see [docs/SECURE_DEMO_PLAN.md](docs/SECURE_DEMO_PLAN.md).
