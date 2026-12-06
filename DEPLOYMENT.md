# Deploying ResumeAI to Render

> **Status: deployment is prepared, not done.** This repository contains a Render Blueprint (`render.yaml`), an optional Ollama container (`deploy/ollama/`), and environment-variable support in the backend and frontend. Nothing has been deployed to Render from this repository yet, and the steps below have not been run against a live Render account. Read **Security limitations** before exposing the app publicly.

## 1. What gets deployed

| Component | Render service type | Source | Notes |
| --- | --- | --- | --- |
| React frontend | Static site (`resumeai-web`) | `frontend/` | Vite build output in `frontend/dist`. Calls the API at `VITE_API_URL`. |
| FastAPI backend | Web service (`resumeai-api`) | `backend/` | PDF parsing, skill extraction, exact matching, `all-MiniLM-L6-v2` semantic scoring, Ollama client, SQLite history. |
| SQLite history | Persistent disk on the backend | mounted at `/var/data` | Only needed if `HISTORY_ENABLED=true`. |
| Ollama + `deepseek-r1:1.5b` | Optional private service | `deploy/ollama/Dockerfile` | Without it the app still works; recommendations report `unavailable`. |

```text
Browser ──HTTPS──► resumeai-web (static)          (VITE_API_URL baked into the bundle)
   │
   └──HTTPS──► resumeai-api (FastAPI, $PORT) ──► /var/data/resumeai.db (disk)
                     │
                     └──private network──► resumeai-ollama:11434 (optional)
```

## 2. Model and resource requirements

| Model | Used for | Size | Where it comes from |
| --- | --- | --- | --- |
| `sentence-transformers/all-MiniLM-L6-v2` | Semantic similarity score | about 90 MB | Downloaded once during the Render **build** into `backend/.hf-cache` (via `HF_HOME`). The running service loads it from that cache. |
| PyTorch (CPU build) | Runtime for the embedding model | several hundred MB installed | Installed from the PyTorch CPU wheel index in the build command, which avoids pulling the much larger CUDA build. |
| `deepseek-r1:1.5b` (Ollama) | Written recommendations | about 1.1 GB | Pulled by `deploy/ollama/start.sh` on first start of the Ollama service and kept on its disk. |

Sizing guidance:

- **Backend:** PyTorch plus the embedding model do not fit in Render's free 512 MB instance. The Blueprint selects the `standard` plan; use at least 2 GB of RAM. A persistent disk also requires a paid plan.
- **Ollama:** `deepseek-r1:1.5b` needs roughly 2 GB of RAM or more and runs on CPU on Render. On the local development machine a full analysis with recommendations took between about **65 and 130 seconds**, almost all of it in the LLM; when the model's first answer has fewer than 3 usable recommendations, the backend asks again (up to `OLLAMA_MAX_ATTEMPTS`) within the same `OLLAMA_TIMEOUT_SECONDS` budget. Expect similar or slower times on a CPU instance. The frontend waits up to 300 seconds (`ANALYSIS_TIMEOUT_MS`); the backend waits up to `OLLAMA_TIMEOUT_SECONDS`.
- **Frontend:** static files only; the free static-site tier is enough.

## 3. Environment variables

### Backend (`resumeai-api`)

| Variable | Default | Purpose |
| --- | --- | --- |
| `PORT` | set by Render | Port the service must listen on. The start command passes it to Uvicorn (`--port $PORT`). |
| `CORS_ORIGINS` | *(unset)* | Comma-separated list of allowed frontend origins, e.g. `https://resumeai-web.onrender.com`. When set, **only** these origins are allowed. When unset (and `FRONTEND_ORIGIN` is unset), only `http://127.0.0.1:5173` and `http://localhost:5173` are allowed. |
| `FRONTEND_ORIGIN` | *(unset)* | Older name for `CORS_ORIGINS`; used only when `CORS_ORIGINS` is not set. |
| `RESUMEAI_DB_PATH` | `backend/data/resumeai.db` | SQLite file path. On Render use a path on the persistent disk, e.g. `/var/data/resumeai.db`. |
| `HISTORY_ENABLED` | `true` | `false` stops saving analyses and makes every `/api/history` endpoint return `403`. **Keep this `false` on a public deployment** until authentication exists. |
| `MAX_JOB_DESCRIPTION_CHARS` | `10000` | Requests with a longer `job_description` are rejected with `422`. The UI already limits input to 5,000 characters. |
| `OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | Ollama endpoint, e.g. `http://resumeai-ollama:11434` for a Render private service. |
| `OLLAMA_MODEL` | `deepseek-r1:1.5b` | Model name sent to Ollama. |
| `OLLAMA_TIMEOUT_SECONDS` | `240` | Total time budget for recommendations, shared by all attempts. |
| `OLLAMA_MAX_ATTEMPTS` | `3` | Real generation attempts used to collect 3 recommendations that pass the quality checks. Set `1` for one call per analysis. |
| `OLLAMA_THINK` | `true` | Ask Ollama to return the model's reasoning separately. Keep it on for `deepseek-r1`: with it off, Ollama 0.33 leaves the reasoning in the answer and the bullets are often cut off. |
| `OLLAMA_KEEP_ALIVE` | `30m` | How long Ollama keeps the model loaded between requests. |
| `OLLAMA_NUM_CTX` / `OLLAMA_NUM_PREDICT` | `4096` / `1024` | Context window and maximum generated tokens (reasoning included). |
| `HF_HOME` | Hugging Face default | Model cache. The Blueprint sets `/opt/render/project/src/backend/.hf-cache` so the build-time download is reused at runtime. |
| `TESSDATA_PREFIX` | *(unset)* | Path to Tesseract language data. If Tesseract is installed and found, PDFs whose text cannot be decoded are re-read with OCR; otherwise the API returns an extraction warning. Render's native Python runtime does not include Tesseract, so OCR there needs a Docker-based service. |
| `DISABLE_MODEL_PRELOAD` | *(unset)* | `1` skips the background warm-up of the embedding model at startup. |
| `PYTHON_VERSION` | — | Render setting; the Blueprint pins `3.11.9`, the version the project is tested with. |

### Frontend (`resumeai-web`)

| Variable | Default | Purpose |
| --- | --- | --- |
| `VITE_API_URL` | `http://127.0.0.1:8000` | Public backend URL, e.g. `https://resumeai-api.onrender.com`. Vite inlines this **at build time**, so redeploy the static site after changing it. |
| `NODE_VERSION` | — | Render setting; the Blueprint pins Node 22 (`npm test` uses `node --test` glob support). |

### Ollama service (optional)

| Variable | Default | Purpose |
| --- | --- | --- |
| `OLLAMA_MODEL` | `deepseek-r1:1.5b` | Model pulled on first start. |
| `OLLAMA_HOST` | `0.0.0.0:11434` | Listen address inside the container. |
| `OLLAMA_KEEP_ALIVE` | `30m` | Keep the model loaded between requests. |

## 4. Before you deploy

1. Read **Security limitations** and decide how you will handle history and access control.
2. Make sure the local checks pass:

   ```powershell
   cd backend
   .\venv\Scripts\python.exe -m pytest -q
   cd ..\frontend
   npm test
   npm run build
   ```

3. Push the repository to GitHub or GitLab (Render deploys from a Git remote).
4. Confirm that no resumes, databases, `.env` files, virtual environments, `node_modules`, or model caches are staged: `git status --short` should list only source and documentation files.

## 5. Deploy with the Blueprint

1. In the Render Dashboard choose **New → Blueprint** and select the repository. Render reads `render.yaml`.
2. Fill in the values Render prompts for:
   - `CORS_ORIGINS` — the static site URL (for example `https://resumeai-web.onrender.com`). If you don't know it yet, enter a placeholder and update it after step 3.
   - `OLLAMA_BASE_URL` — the internal address of your Ollama service (see section 6), or leave a placeholder such as `http://127.0.0.1:11434` to run without recommendations.
   - `VITE_API_URL` — the backend URL (for example `https://resumeai-api.onrender.com`).
3. Apply the Blueprint. Once both services exist, check their real `onrender.com` URLs, correct `CORS_ORIGINS` and `VITE_API_URL` if needed, and redeploy the affected service (the static site must be rebuilt for a new `VITE_API_URL`).
4. `autoDeploy` is off in the Blueprint, so later deploys happen only when you trigger them.

### Deploying the services by hand instead

**Backend web service**

- Root directory: `backend`
- Runtime: Python 3
- Build command:

  ```bash
  pip install --upgrade pip && pip install torch --index-url https://download.pytorch.org/whl/cpu && pip install -r requirements.txt && python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('all-MiniLM-L6-v2')"
  ```

- Start command:

  ```bash
  uvicorn app.main:app --host 0.0.0.0 --port $PORT --proxy-headers --forwarded-allow-ips='*'
  ```

- Health check path: `/api/health`
- Disk (only if history is enabled): mount path `/var/data`, 1 GB, and set `RESUMEAI_DB_PATH=/var/data/resumeai.db`.
- Environment variables: section 3.

**Frontend static site**

- Root directory: `frontend`
- Build command: `npm ci && npm test && npm run build`
- Publish directory: `dist`
- Environment: `VITE_API_URL`, `NODE_VERSION=22`
- Rewrite rule: `/*` → `/index.html`

## 6. Ollama options

The backend only needs an HTTP endpoint that speaks the Ollama `/api/generate` API.

**A. Render private service (keeps Ollama off the public internet)**

1. **New → Private Service**, runtime **Docker**, root directory `deploy/ollama`, Dockerfile `deploy/ollama/Dockerfile`.
2. Choose an instance with at least 2–4 GB RAM.
3. Add a disk mounted at `/root/.ollama` (5 GB is plenty for `deepseek-r1:1.5b`) so the model survives restarts.
4. Deploy. The first start pulls the model, which takes a few minutes.
5. Copy the service's internal address (for example `http://resumeai-ollama:11434`) into the backend's `OLLAMA_BASE_URL` and redeploy the backend.

**B. An Ollama host you run elsewhere.** Point `OLLAMA_BASE_URL` at it. Ollama has no authentication; do not expose port 11434 to the internet without a proxy that adds access control.

**C. No Ollama.** Leave `OLLAMA_BASE_URL` unreachable. Uploads, skill extraction, exact matching, and semantic scoring still work; the recommendations panel shows that the service is unavailable. The app never substitutes mock recommendations.

## 7. Verify a deployment

Replace the hostnames with yours.

```bash
# Backend is up
curl https://resumeai-api.onrender.com/api/health

# CORS allows your frontend origin (expect access-control-allow-origin in the response headers)
curl -i -X OPTIONS https://resumeai-api.onrender.com/api/resumes/parse \
  -H "Origin: https://resumeai-web.onrender.com" \
  -H "Access-Control-Request-Method: POST"

# History is disabled on a public deployment (expect 403)
curl -i https://resumeai-api.onrender.com/api/history
```

Then open the static site, check that the sidebar reports **Connected to backend**, and analyze a test resume that contains no real personal data. In the backend logs, look for `Loaded embedding model all-MiniLM-L6-v2` and the `AI pipeline timings` line.

## 8. Security limitations

Resolve or accept these before the app is reachable by anyone other than you.

1. **The history API has no authentication.** `GET /api/history`, `GET /api/history/insights`, `GET /api/history/{id}` and `DELETE /api/history/{id}` are open to anyone who can reach the backend. With history enabled, any visitor can list every saved analysis (resume filenames, which often contain the candidate's name, plus scores, skills and recommendations) and delete any record. There are no user accounts, so records are not separated by user. The record IDs are random UUIDs, but the list endpoint returns all of them. **Mitigation in this repository:** set `HISTORY_ENABLED=false` (the Blueprint default), which stops saving analyses and returns `403` from every history endpoint, including Career Insights (so that page shows "Analysis history is disabled on this server"). **Proper fix (not implemented):** add authentication, store an owner ID on each record, and scope list, read and delete to that owner.
2. **The analysis endpoint has no authentication or rate limiting.** `POST /api/resumes/parse` runs the embedding model and, if configured, the LLM. Each call can take minutes of CPU, so a handful of concurrent requests can exhaust the instance. Ollama calls are serialized by a lock, which protects Ollama but means requests queue. Add rate limiting (at a proxy or in the app) and/or authentication before a public launch.
3. **Ollama has no authentication.** Keep it on a private network (option A) and never set `OLLAMA_BASE_URL` to a host that serves Ollama publicly.
4. **Data handled in memory.** Uploaded PDFs, extracted resume text and job descriptions are not written to disk or the database, but the API response returns the full extracted text to the browser, and the backend keeps a short-lived in-memory cache (up to 8 analyses for 10 minutes) to avoid repeating AI inference on retries.
5. **What the database stores** when history is enabled: timestamp, the uploaded filename, page and character counts, extracted skill lists, scores and the generated recommendations. Filenames and recommendations can contain personal details. There is no automatic retention limit, and the SQLite file is not encrypted at rest beyond whatever the disk provides.
6. **CORS is not access control.** It only stops other websites' scripts from reading responses in a browser; `curl` and scripts can call the API directly.
7. **Interactive API docs are public.** FastAPI serves `/docs` and `/openapi.json`. This exposes no data but documents every endpoint.
8. **Dependencies are not pinned.** `requirements.txt` and `package.json` use open or caret version ranges, so a future build can pull newer versions than the ones tested. Pin versions (for example with a lock file) for reproducible deployments.

### Still required before enabling history on a public deployment

These are not implemented in this repository:

- User authentication (for example OAuth/OIDC or a hosted auth provider) in front of both the frontend and the API.
- An owner ID on every `analysis_history` row, with list, insights, read and delete scoped to the signed-in user.
- Rate limiting on `POST /api/resumes/parse` and the history endpoints.
- A retention policy (automatic deletion after N days) and a "delete all my data" action.
- Ollama reachable only on a private network (option A above), never through a public URL.
- HTTPS only (Render provides it) and `CORS_ORIGINS` limited to the real frontend origin.

## 9. Troubleshooting

| Symptom | Likely cause |
| --- | --- |
| Sidebar shows **Backend is unavailable** | `VITE_API_URL` wrong or not set when the static site was built, backend still starting, or CORS rejecting the origin (check the browser console for a CORS error and compare it with `CORS_ORIGINS`, including `https://` and no trailing slash). |
| Build fails with out-of-memory or very large downloads | The CUDA build of PyTorch was installed; make sure `torch` is installed from the CPU index before `requirements.txt`. |
| `semantic_status` is `unavailable` | The embedding model could not load: build-time download failed, `HF_HOME` differs between build and runtime, or the instance ran out of memory. |
| `recommendations_status` is `unavailable` | Backend cannot reach `OLLAMA_BASE_URL`. |
| `recommendations_status` is `model_missing` | Ollama is running but `OLLAMA_MODEL` has not been pulled. |
| `recommendations_status` is `timeout` | CPU inference exceeded `OLLAMA_TIMEOUT_SECONDS`; raise it or use a larger instance. |
| `recommendations_status` is `incomplete`, or fewer than 3 recommendations | The model's lines failed quality checks or it ran out of tokens while reasoning; `recommendations_message` says which and how many attempts were made. Check that `OLLAMA_THINK` is `true` and `OLLAMA_NUM_PREDICT` is at least `1024`. |
| History disappears after a deploy | `RESUMEAI_DB_PATH` is not on a persistent disk. |
| History page says history is disabled | `HISTORY_ENABLED=false`, which is intended for a public deployment. |
