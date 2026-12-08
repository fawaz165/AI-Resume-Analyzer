# Deployment Guide

> **Current Status:**
> - **Live Public Demo:** The React/Vite frontend is live on Vercel at https://ai-resume-analyzer-puce-omega-38.vercel.app/ and connects to the developer's Windows laptop backend via the persistent `ngrok` domain `negation-cotton-drew.ngrok-free.dev` -> `127.0.0.1:8000`.
> - **Render Cloud Blueprint:** [render.yaml](render.yaml) and [deploy/ollama/](deploy/ollama/Dockerfile) are **prepared in the repository, not deployed** to a live Render account.
> - **Demo Security Posture:** Review **Security Warnings** below and [docs/SECURE_DEMO_PLAN.md](docs/SECURE_DEMO_PLAN.md) before opening any deployment to untrusted users. This demo has no authentication or rate limiting and is not production-secure.

---

## 1. Current Live Public Demo (Vercel + Laptop Backend via ngrok)

| Layer | Host / Provider | Address / Entry Point | Notes |
| :--- | :--- | :--- | :--- |
| **Frontend (Public)** | Vercel (Static) | `https://ai-resume-analyzer-puce-omega-38.vercel.app/` | React 18 + Vite 6 static build hosted on Vercel; falls back to the persistent `ngrok` API origin when accessed publicly. |
| **Public Tunnel** | `ngrok` | `negation-cotton-drew.ngrok-free.dev` | Free account-assigned persistent development domain forwarding HTTPS requests to local FastAPI (`127.0.0.1:8000`). |
| **Backend & AI** | Developer Windows Laptop | `http://127.0.0.1:8000` | FastAPI + Uvicorn + PyMuPDF + CPU PyTorch (`all-MiniLM-L6-v2`) + local Ollama (`deepseek-r1:1.5b`). |
| **Frontend (Local)** | Developer Windows Laptop | `http://127.0.0.1:5173/` | Vite dev server launched alongside the backend for local testing. |

### Manual Startup & Runtime Controls

- **Manual Launch Only:** The laptop services start **only** when the developer double-clicks [start_resumeai.bat](start_resumeai.bat), which invokes [resumeai_autostart.ps1](resumeai_autostart.ps1). Nothing starts automatically at Windows boot or logon.
- **Startup Sequence:** Verifies or starts Ollama, launches FastAPI (`127.0.0.1:8000`), starts the Vite frontend (`127.0.0.1:5173`), starts `ngrok http --url=negation-cotton-drew.ngrok-free.dev 8000`, waits for health checks, and opens both `http://127.0.0.1:5173/` and `https://ai-resume-analyzer-puce-omega-38.vercel.app/`.
- **Public Demo Environment Settings:** Sets `HISTORY_ENABLED=false` (SQLite writes disabled; `/api/history*` returns HTTP `403`), restricts `CORS_ORIGINS` to `https://ai-resume-analyzer-puce-omega-38.vercel.app`, `http://127.0.0.1:5173`, and `http://localhost:5173`, and configures Ollama with `OLLAMA_THINK=true`, `OLLAMA_NUM_PREDICT=1024`, `OLLAMA_MAX_ATTEMPTS=2`, and `OLLAMA_TIMEOUT_SECONDS=120`.
- **Availability Requirement:** Public analysis requests depend on the developer's laptop being powered on, awake, online, and running [start_resumeai.bat](start_resumeai.bat). When the laptop is offline or shut down, the Vercel UI remains reachable, while live backend analysis endpoints are unavailable.

---

## 2. Prepared Render Blueprint (Not Deployed)

> **Status: Prepared, not deployed.** This repository includes [render.yaml](render.yaml), environment-variable configuration, and an optional Ollama container ([deploy/ollama/Dockerfile](deploy/ollama/Dockerfile)) for a self-contained cloud deployment. Nothing has been deployed to a live Render account.

### 2.1 Service Sizing

| Service | Render Type | Root / Source | Resource & Notes |
| :--- | :--- | :--- | :--- |
| `resumeai-web` | Static Site | `frontend/` (`dist/`) | Free static tier sufficient. Inlines `VITE_API_URL` at build time; includes SPA rewrite `/* -> /index.html`. |
| `resumeai-api` | Python Web Service | `backend/` | Requires **>= 2 GB RAM** (`standard` plan in `render.yaml`) for CPU PyTorch + `all-MiniLM-L6-v2` (`~90 MB` pre-cached during build). Mounts 1 GB persistent disk at `/var/data` for SQLite history. |
| `resumeai-ollama` *(optional)* | Private Docker Service | `deploy/ollama/` | Requires **2–4 GB RAM** + `/root/.ollama` disk (`5 GB`) for `deepseek-r1:1.5b` (`~1.1 GB`). If omitted, matching and semantic scoring still work and recommendations return `unavailable`. |

---

## 3. Essential Environment Variables

Full reference is in [backend/.env.example](backend/.env.example) and [render.yaml](render.yaml).

### Backend (`resumeai-api` / local FastAPI)
- `PYTHON_VERSION`: Pinned to `3.11.9` in `render.yaml` to match the backend lockfiles.
- `CORS_ORIGINS`: Exact comma-separated frontend URLs (e.g., `https://ai-resume-analyzer-puce-omega-38.vercel.app,http://127.0.0.1:5173,http://localhost:5173`). Restricts browser origins to this list when set.
- `HISTORY_ENABLED`: Set **`false`** on public deployments (live demo launchers and `render.yaml` default) until authentication exists; disables DB writes and returns `403` on `/api/history/*`.
- `RESUMEAI_DB_PATH`: SQLite path on persistent disk when history is enabled (e.g., `/var/data/resumeai.db`).
- `OLLAMA_BASE_URL`: Ollama endpoint (`http://127.0.0.1:11434` locally, or private service URL such as `http://resumeai-ollama:11434` on Render).
- `OLLAMA_MODEL` / `OLLAMA_TIMEOUT_SECONDS` / `OLLAMA_MAX_ATTEMPTS`: Defaults `deepseek-r1:1.5b`, `240`, `3` (live laptop demo overrides timeout/attempts to `120` / `2`).
- `OLLAMA_THINK` / `OLLAMA_NUM_PREDICT` / `OLLAMA_KEEP_ALIVE`: Defaults `true`, `1024`, `30m`. Keep `OLLAMA_THINK=true` so reasoning tokens stay separate from recommendations.
- `MAX_JOB_DESCRIPTION_CHARS`: Maximum JD length accepted (`10000` default).
- `HF_HOME`: Optional Hugging Face cache path (set to `/opt/render/project/src/backend/.hf-cache` in `render.yaml` so build-time `all-MiniLM-L6-v2` weights persist at runtime).

### Frontend (`resumeai-web` / Vercel)
- `VITE_API_URL`: Public backend base URL (baked into static JS during `npm run build`).
- `NODE_VERSION`: `22` (required for `npm test` test runner glob support).

---

## 4. Deploying with `render.yaml` (Optional Cloud Target)

1. Verify local checks pass before pushing (`python -m pytest -q` with `backend/requirements-dev-lock.txt`, `npm test`, `npm run build`) and ensure no local `.env`, database, or PDF files are staged.
2. Push to your Git repository, then in Render select **New -> Blueprint** and choose this repo.
3. Supply prompted values (`CORS_ORIGINS`, `OLLAMA_BASE_URL`, `VITE_API_URL`) and apply the Blueprint (`autoDeploy` is `false`).
4. Once Render assigns real `onrender.com` URLs, update `CORS_ORIGINS` on `resumeai-api` and `VITE_API_URL` on `resumeai-web`, then rebuild the static site.

<details>
<summary>Manual Render Build & Start Commands (without Blueprint)</summary>

- **Backend Build:**
  `pip install --upgrade pip && pip install --index-url https://download.pytorch.org/whl/cpu -r requirements-torch-cpu.txt && pip install -r requirements-lock.txt && python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('all-MiniLM-L6-v2')"`
- **Backend Start:**
  `uvicorn app.main:app --host 0.0.0.0 --port $PORT --proxy-headers`
  *(Omit `--forwarded-allow-ips='*'` unless Uvicorn is reachable only through a trusted reverse proxy whose IPs are not static/known. The prepared [render.yaml](render.yaml) sets `--forwarded-allow-ips='*'` because Render proxy IPs are not specified in this repository; if your reverse proxy uses fixed IPs/CIDRs, pass `--forwarded-allow-ips='<TRUSTED_PROXY_CIDR>'` instead.)*
- **Backend Health Check:** `/api/health`
- **Frontend Build:** `npm ci && npm test && npm run build` (Publish directory: `dist`)

</details>

### Post-Deploy Smoke Checks
```bash
curl https://<backend-host>/api/health
curl -i https://<backend-host>/api/history   # Expect 403 when HISTORY_ENABLED=false
```

---

## 5. Security Warnings

Resolve these before opening any deployment as a production multi-user service:

1. **No Authentication on API or History:** If `HISTORY_ENABLED=true`, anyone reaching the API can list saved filenames, scores, and skills or delete records. Keep `HISTORY_ENABLED=false` until user authentication and per-user row scoping are implemented.
2. **No Rate Limiting:** `POST /api/resumes/parse` runs CPU-heavy embeddings and serialized Ollama calls; add reverse-proxy or app-level rate limiting to prevent resource exhaustion.
3. **Keep Ollama Private:** Ollama has no built-in authentication—bind it locally (`127.0.0.1:11434`) or host it only on a private network (`deploy/ollama/`) and never expose port `11434` publicly.
4. **No Native OCR on Standard Python Runtime:** Tesseract (`TESSDATA_PREFIX`) is not included in standard Render Python runtimes; scanned PDFs without selectable text return HTTP `422`.
5. **Data Retention, Encryption & Container Tags:** Backend Python packages are pinned for Python `3.11` in [requirements-torch-cpu.txt](backend/requirements-torch-cpu.txt) and [requirements-lock.txt](backend/requirements-lock.txt), whereas [deploy/ollama/Dockerfile](deploy/ollama/Dockerfile) still uses `ollama/ollama:latest` and should be pinned before production. Local SQLite (`resumeai.db`) also lacks automatic retention expiry or application-level encryption at rest.
6. **Trusted Proxy Headers:** `render.yaml` configures `uvicorn ... --proxy-headers --forwarded-allow-ips='*'`. Trusting forwarded headers from `*` is safe only when the backend cannot be reached except via a trusted reverse proxy; outside that setup, omit `--forwarded-allow-ips='*'` (keeping Uvicorn's `127.0.0.1` default) or restrict `--forwarded-allow-ips` to known trusted proxy IPs/CIDRs.

For the full security audit, synthetic demo instructions, and mandatory vs. optional production fixes, see [docs/SECURE_DEMO_PLAN.md](docs/SECURE_DEMO_PLAN.md).
