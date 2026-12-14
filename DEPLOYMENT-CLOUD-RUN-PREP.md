# Google Cloud Run Deployment Preparation Guide

This document prepares **ResumeAI** for 24/7 production hosting with:

- **Frontend:** Existing Vercel deployment (`https://ai-resume-analyzer-puce-omega-38.vercel.app`)
- **Backend:** Google Cloud Run (`Dockerfile`, `.dockerignore`, FastAPI + Uvicorn)
- **Database:** Neon PostgreSQL (`DATABASE_URL` via `psycopg[binary]`)
- **AI Semantic Matching:** ONNX Runtime + `tokenizers` (`all-MiniLM-L6-v2` ONNX weights pre-cached in the Docker image; zero PyTorch/SciPy/scikit-learn at runtime)
- **AI Recommendations:** Deterministic rule-based recommendation engine (`rule-based-v1`) grounded in matched/missing skills, related skill evidence, structured JD requirements, and scores (zero external LLM server required)

---

## Validation Status Breakdown

### 1. Verified and Tested (Locally)
- **Cloud Run Production Environment Detection:** `backend/app/config.py` detects Cloud Run via `K_SERVICE`, `K_REVISION`, `CLOUD_RUN_JOB` (and `RESUMEAI_ENV=production`), failing closed when `AUTH_SECRET_KEY` is missing or `< 32` characters.
- **Core Backend Flows (`pytest` with mocked embedding double & temp SQLite):**
  - User registration (`scrypt` salted password hashes), login, JWT bearer verification, and fail-closed missing production secrets.
  - PDF upload/parsing (`PyMuPDF`), canonical skill extraction, JD requirement classification, hybrid/semantic scoring, and deterministic `rule-based-v1` recommendations.
  - Per-user isolated Analysis History (save, list, retrieve, delete) and Career Insights aggregations.
  - CORS exact-origin enforcement and `OPTIONS` preflight (including `Authorization` header).
- **PostgreSQL Adapter Logic:** Tested against an in-memory SQLite-backed fake `psycopg` driver covering table creation, non-destructive `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` migrations, `ORDER BY created_at DESC, id DESC`, and per-user filtering.
- **Frontend (`npm test` & `npm run build`):** Unit tests and Vite production bundle verified, including `VITE_API_URL` resolution (local fallback on `localhost`/`127.0.0.1`, explicit error when unset on public origins).
- **Python Syntax / Import Compilation:** Verified via `python -m compileall app`.

### 2. Prepared but Not Tested Live
- **Docker Image Build & Container Runtime (`Dockerfile`, `.dockerignore`):** Docker CLI (`29.9.3`) is installed locally, but the Docker Desktop daemon (`docker_engine`) was not running during validation, so `docker build` and `docker run` remain **untested** locally.
- **Live Neon PostgreSQL Connection (`psycopg[binary]`):** `psycopg[binary]` is specified in `backend/requirements.txt` and `backend/requirements-lock.txt` for the Docker/Linux image, not installed in the local Windows `venv`, and no live Neon database was connected during preparation.
- **Live Google Cloud Run Service & Live Vercel Reconnect:** No GCP resources, secrets, or Vercel environment variable updates were created or executed.

### 3. Requires Your Manual Action
1. Start Docker Desktop (if building/testing locally) and test `docker build` / `docker run`.
2. Create a dedicated **Neon PostgreSQL** database for ResumeAI (do not reuse any separate project's database).
3. Enable Cloud Run / Artifact Registry / Secret Manager APIs in your GCP project and store `DATABASE_URL` and `AUTH_SECRET_KEY`.
4. Deploy `resumeai-api` to Google Cloud Run.
5. Update `VITE_API_URL` in Vercel to the new Cloud Run service URL and trigger a Vercel redeploy.
6. Run the post-deploy `curl` and browser verification checks below.

---

## 1. Prerequisites

- **Google Cloud Account & CLI:** [Google Cloud CLI (`gcloud`)](https://cloud.google.com/sdk/docs/install) authenticated (`gcloud auth login`) with an active billing-enabled project (`gcloud config set project <YOUR_GCP_PROJECT_ID>`).
- **Neon PostgreSQL:** Free or paid [Neon](https://neon.tech/) account with a dedicated database for ResumeAI.
- **Vercel Access:** Access to the existing Vercel project hosting `https://ai-resume-analyzer-puce-omega-38.vercel.app`.
- **Docker Desktop *(optional, for local container test)*:** Running `docker_engine` daemon.

---

## 2. Neon PostgreSQL Setup

1. Create a **new dedicated Neon project** (e.g., `resumeai-prod`) and database (e.g., `resumeai`).
2. Copy the **Connection String** (pooled or direct) from the Neon dashboard:
   ```text
   postgresql://<user>:<password>@<endpoint-host>/<dbname>?sslmode=require
   ```
3. Keep `?sslmode=require` intact. `postgres://` prefixes are also normalized automatically by `backend/app/config.py`.
4. **Schema Initialization:** No manual SQL migration tool is required. On container startup (`init_db()` in `backend/app/main.py`), FastAPI safely executes `CREATE TABLE IF NOT EXISTS` for `users` and `analysis_history`, creates indexes, and applies idempotent `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` migrations without discarding existing rows.

---

## 3. Google Cloud Run Configuration & Required Environment Variables

### Recommended Cloud Run Service Settings

| Setting | Recommended Value | Reason |
| :--- | :--- | :--- |
| **Container Port** | `8080` (`PORT` injected automatically) | Matches `EXPOSE 8080` and `${PORT:-8080}` in `Dockerfile`. |
| **Memory** | **`512 MiB`–`1 GiB`** (`--memory 512Mi` or `1Gi`) | ONNX Runtime + `all-MiniLM-L6-v2` FP32 + PyMuPDF peaks at ~`275 MB` (`334 MB` under 3x concurrent multi-page load); INT8 peaks at ~`182 MB`. |
| **CPU** | `1` or `2` vCPU (`--cpu 2`) | Faster cold startup and concurrent request handling. |
| **Workers** | `1` (`--workers 1` in `Dockerfile`) | Prevents duplicating ONNX/MiniLM memory in RAM and keeps per-instance rate limits consistent. |
| **Concurrency** | `10` (`--concurrency 10`) | Safe with `1 GiB` (use `3`–`5` if constrained to `512 MiB`). |
| **Request Timeout** | `300s` (`--timeout 300`) | Matches frontend `ANALYSIS_TIMEOUT_MS` (`300000`). |
| **Min / Max Instances** | `0` / `3` (`--min-instances 0 --max-instances 3`) | Keeps idle cost near zero while bounding unexpected bursts. |
| **Execution Environment** | `gen2` (`--execution-environment gen2`) | Recommended Linux runtime compatibility. |
| **Authentication** | `--allow-unauthenticated` | Public API access for the Vercel browser frontend (user auth is enforced via `Authorization: Bearer` tokens). |

### Required & Optional Environment Variables

| Variable | Storage | Value / Format | Notes |
| :--- | :--- | :--- | :--- |
| `DATABASE_URL` | Secret Manager *(recommended)* | `postgresql://...?sslmode=require` | Dedicated Neon PostgreSQL connection string. |
| `AUTH_SECRET_KEY` | Secret Manager *(recommended)* | Random string **≥ 32 characters** | Generate with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. App fails closed (`503`) if missing/short. |
| `CORS_ORIGINS` | Env Var | `https://ai-resume-analyzer-puce-omega-38.vercel.app` | Exact Vercel origin (comma-separated if adding custom domains; no trailing `/`, never `*`). |
| `HISTORY_ENABLED` | Env Var | `true` | Enables user-scoped Analysis History & Career Insights. |
| `RESUMEAI_ENV` | Env Var | `production` | Set in `Dockerfile` (Cloud Run also injects `K_SERVICE`). |
| `AUTH_TOKEN_TTL_SECONDS` | Env Var *(optional)* | `604800` | 7-day JWT session lifetime. |
| `MAX_JOB_DESCRIPTION_CHARS` | Env Var *(optional)* | `10000` | Maximum characters accepted in `job_description`. |
| `RATE_LIMIT_WINDOW_SECONDS` / `_AUTH_MAX` / `_PARSE_MAX` / `_HISTORY_MAX` | Env Var *(optional)* | `60` / `15` / `10` / `60` | Per-instance sliding-window rate limits. |

---

## 4. Docker Build & Local Container Test Commands

Run from the repository root (`AI Resume Analyzer/`) once Docker Desktop is running:

```powershell
# 1. Build the production image (installs locked deps + ONNX Runtime + pre-caches MiniLM ONNX weights)
docker build -t resumeai-api .

# 2. Run locally against port 8080 (replace placeholder values; never commit real secrets)
docker run --rm -p 8080:8080 `
  -e PORT=8080 `
  -e RESUMEAI_ENV=production `
  -e HISTORY_ENABLED=true `
  -e AUTH_SECRET_KEY="replace-with-32-plus-char-random-secret-key" `
  -e DATABASE_URL="postgresql://user:pass@host/neondb?sslmode=require" `
  -e CORS_ORIGINS="http://127.0.0.1:5173,https://ai-resume-analyzer-puce-omega-38.vercel.app" `
  resumeai-api

# 3. Verify health in another terminal
curl -i http://127.0.0.1:8080/api/health
```

---

## 5. Google Cloud Run Deployment Commands

1. **Enable required Google Cloud APIs (once per project):**
   ```bash
   gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com
   ```

2. **Store secrets in Secret Manager (never pass raw secrets into source files):**
   ```bash
   # Generate and store AUTH_SECRET_KEY
   python -c "import secrets; print(secrets.token_urlsafe(48), end='')" | \
     gcloud secrets create resumeai-auth-secret --data-file=-

   # Store Neon DATABASE_URL (paste your Neon connection string without trailing newline)
   printf '%s' 'postgresql://<user>:<password>@<neon-host>/<dbname>?sslmode=require' | \
     gcloud secrets create resumeai-database-url --data-file=-
   ```

3. **Grant the Cloud Run runtime service account access to both secrets:**
   ```bash
   PROJECT_NUMBER=$(gcloud projects describe $(gcloud config get-value project) --format='value(projectNumber)')
   SERVICE_ACCOUNT="${PROJECT_NUMBER}-compute@developer.gserviceaccount.com"

   gcloud secrets add-iam-policy-binding resumeai-auth-secret \
     --member="serviceAccount:${SERVICE_ACCOUNT}" --role="roles/secretmanager.secretAccessor"
   gcloud secrets add-iam-policy-binding resumeai-database-url \
     --member="serviceAccount:${SERVICE_ACCOUNT}" --role="roles/secretmanager.secretAccessor"
   ```

4. **Build and deploy from repository root:**
   ```bash
   gcloud run deploy resumeai-api \
     --source . \
     --region us-central1 \
     --platform managed \
     --execution-environment gen2 \
     --allow-unauthenticated \
     --port 8080 \
     --cpu 2 \
     --memory 2Gi \
     --concurrency 10 \
     --timeout 300 \
     --min-instances 0 \
     --max-instances 3 \
     --set-env-vars "RESUMEAI_ENV=production,HISTORY_ENABLED=true,CORS_ORIGINS=https://ai-resume-analyzer-puce-omega-38.vercel.app,MAX_JOB_DESCRIPTION_CHARS=10000" \
     --set-secrets "AUTH_SECRET_KEY=resumeai-auth-secret:latest,DATABASE_URL=resumeai-database-url:latest"
   ```

5. Note the deployed Cloud Run HTTPS URL printed at the end (e.g., `https://resumeai-api-xxxxxxxxxx-uc.a.run.app`).

---

## 6. Vercel `VITE_API_URL` Configuration

1. Open your Vercel project (`ai-resume-analyzer`) → **Settings → Environment Variables**.
2. Set `VITE_API_URL` for **Production** (and Preview if desired) to your exact Cloud Run URL with **no trailing slash**:
   ```text
   https://resumeai-api-xxxxxxxxxx-uc.a.run.app
   ```
3. Go to **Deployments → Redeploy** (Vite inlines `VITE_API_URL` at build time, so changing the variable requires a rebuild).
4. Do not modify `CORS_ORIGINS` unless you add another Vercel/custom domain; if you do, append it comma-separated on Cloud Run and redeploy/update revision.

---

## 7. Health-Check & Production Verification Steps

```bash
CLOUD_RUN_URL="https://<your-cloud-run-service-url>"
VERCEL_ORIGIN="https://ai-resume-analyzer-puce-omega-38.vercel.app"

# 1. Health check (expect HTTP 200, status: "healthy", auth.configured: true, database.status: "connected")
curl -i "${CLOUD_RUN_URL}/api/health"

# 2. CORS OPTIONS preflight check (expect Access-Control-Allow-Origin: https://ai-resume-analyzer-puce-omega-38.vercel.app)
curl -i -X OPTIONS "${CLOUD_RUN_URL}/api/history" \
  -H "Origin: ${VERCEL_ORIGIN}" \
  -H "Access-Control-Request-Method: GET" \
  -H "Access-Control-Request-Headers: Accept, Content-Type, Authorization"

# 3. Verify unauthenticated protection (expect HTTP 401)
curl -i "${CLOUD_RUN_URL}/api/history"
curl -i "${CLOUD_RUN_URL}/api/history/insights"
```

In the live Vercel browser app (`https://ai-resume-analyzer-puce-omega-38.vercel.app`):
1. Confirm the sidebar connection card shows **Connected to backend** (`System operational`).
2. Create an account under **Analysis History**, upload a synthetic PDF + sample JD, and run **Analyze my resume**.
3. Confirm skills, match scores, semantic score, requirements, and Card 03 (`rule-based-v1`) recommendations render cleanly.
4. Open **Analysis History** and **Career Insights** and click **Refresh**; then open a second account in a private window to confirm strict isolation.

---

## 8. Troubleshooting

| Symptom | Likely Cause | Fix |
| :--- | :--- | :--- |
| `/api/health` returns `status: "degraded"` and `auth.configured: false` | `AUTH_SECRET_KEY` missing or `< 32` chars | Update Secret Manager `resumeai-auth-secret` with a `>= 32` char secret and redeploy/update Cloud Run revision. |
| `/api/health` returns `database.status: "error"` | Invalid `DATABASE_URL`, missing `?sslmode=require`, or Neon network/credential mismatch | Verify Neon connection string in Secret Manager and ensure Cloud Run service account has `secretAccessor`. |
| Browser blocks requests with CORS error | `CORS_ORIGINS` doesn't match exact Vercel origin (or has a trailing `/`) | Set `CORS_ORIGINS=https://ai-resume-analyzer-puce-omega-38.vercel.app` (no trailing `/`). |
| Frontend displays `Backend API URL is not configured` | `VITE_API_URL` missing or not rebuilt on Vercel | Set `VITE_API_URL` in Vercel **Production** env vars and trigger a **Redeploy**. |
| Container crashes with `Memory limit exceeded` | Cloud Run memory too low or multiple workers enabled | Set `--memory 512Mi` (or `1Gi` for higher concurrency) and keep `--workers 1`. |

---

## 9. Expected Memory & Cost Profile

- **Memory Footprint:** Python + FastAPI + PyMuPDF + ONNX Runtime + `all-MiniLM-L6-v2` FP32 peaks at **`275.3 MB` (`VmHWM`)** on single requests and **`~334 MB`** under 3x concurrent multi-page PDF load (`181.6 MB` with `SEMANTIC_ONNX_VARIANT=int8`), comfortably fitting within a **`512 MiB`** limit (`1 GiB` recommended on Cloud Run for high concurrency).
- **Docker Image Footprint:** Reduced from `2.6 GB` (`661 MB` content) with PyTorch to **`982 MB` (`324 MB` content)** with ONNX FP32 (or **`716 MB` / `192 MB` content** with INT8).
- **Google Cloud Run Costs & Card Requirement:** Cloud Run requires a Google Cloud Billing Account / credit card even for its Always Free tier (`180,000` vCPU-seconds, `360,000` GiB-seconds, ~2M requests/month). If you need **zero credit card** hosting, deploy the same `512 MB`-compatible backend on **Render Free Tier** paired with **Neon PostgreSQL** (note Render's 15-minute inactivity spin-down and ~30–60s cold wake).
- **Neon PostgreSQL Costs:** Neon's free tier includes **0.5 GB storage** and auto-suspends compute after 5 minutes of inactivity (first query after idle takes ~1–3s to wake).
- **Vercel Frontend:** Existing Hobby/free tier static hosting remains unchanged.
