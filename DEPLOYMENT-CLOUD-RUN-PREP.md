# Optional Google Cloud Run Deployment Reference (Undeployed Alternative)

> **Important Status Note:** **Google Cloud Run is NOT part of the current active deployment.** The active production deployment uses **Render Free (`512 MB`)** at `https://resumeai-api-gqox.onrender.com`, paired with **Vercel** (`https://ai-resume-analyzer-puce-omega-38.vercel.app/`) and **Neon PostgreSQL**. Because Google Cloud Run requires a **Google Cloud Billing Account and credit card** (even for its Always Free tier), this document is retained strictly as an **optional, undeployed container deployment reference** (see [DEPLOYMENT.md](DEPLOYMENT.md) for the active Render Free deployment).

Architecture covered by this optional container target:
- **Frontend:** Existing Vercel deployment (`https://ai-resume-analyzer-puce-omega-38.vercel.app/`)
- **Optional Backend Alternative (Not Deployed):** Google Cloud Run (`Dockerfile`, `.dockerignore`, FastAPI + Uvicorn)
- **Database:** Existing Neon PostgreSQL (`DATABASE_URL` via `psycopg[binary]`)
- **AI Semantic Matching:** ONNX Runtime (`1.32.0`) + `tokenizers` (`0.23.3`) + `numpy` (`2.4.6`) running `all-MiniLM-L6-v2` FP32 weights pre-cached in the Docker image (zero PyTorch/SciPy/scikit-learn at runtime)
- **AI Recommendations:** Deterministic rule-based recommendation engine (`rule-based-v1`) grounded in matched/missing skills, related skill evidence, structured JD requirements, and scores (zero external LLM server required)

---

## Validation Status Breakdown

### 1. Verified and Tested (Locally & on Active Render + Neon Stack)
- **Cloud Run Production Environment Detection:** `backend/app/config.py` detects Cloud Run via `K_SERVICE`, `K_REVISION`, `CLOUD_RUN_JOB` (as well as `RENDER` and `RESUMEAI_ENV=production`), failing closed (`503`) when `AUTH_SECRET_KEY` is missing or `< 32` characters.
- **Core Backend & Frontend Suites (`a7a6db5`):**
  - Backend `pytest`: **159 passed, 1 skipped** (user registration with salted `scrypt`, HMAC-SHA256 signed bearer token auth, PDF parsing, `139`-skill catalog, JD requirement classification, ONNX/hybrid scoring, `rule-based-v1` recommendations, per-user history isolation, Career Insights, and CORS).
  - Frontend: **38 passed** (`npm test`) and `vite build` succeeded; GitHub Actions CI Run #15 (`49351374639`) completed with `success`.
- **Docker Container Build & 512 MB Runtime (`Dockerfile`, `.dockerignore`):**
  - `resumeai-api:latest` (`ONNX FP32`) built at `982 MB` disk (`324 MB` content) and passed live local Docker tests under `--memory 512m --memory-swap 512m` (`275.3 MB` peak `VmHWM` single-request; `306,636 kB` / `~299.4 MB` peak with live Neon PostgreSQL; `341,564 kB` / `~333.6 MB` peak under 3x concurrent multi-page PDF requests).
- **Live Neon PostgreSQL Integration (`psycopg[binary]`):** Verified end-to-end against live Neon PostgreSQL (schema initialization, registration, login, resume analysis persistence, Career Insights, restart persistence, and per-user data isolation) as well as on the active Render Free service.

### 2. Not Executed (Optional Alternative Only)
- **Live Google Cloud Run Service & Artifact Registry / Secret Manager:** No GCP project, billing account, Secret Manager secrets, or Cloud Run service were created or deployed.

---

## 1. Prerequisites (If Choosing Cloud Run Later)

- **Google Cloud Account, Billing & CLI:** Active billing-enabled GCP project (**credit card / billing account required by Google Cloud even within Always Free quotas**), with [Google Cloud CLI (`gcloud`)](https://cloud.google.com/sdk/docs/install) authenticated (`gcloud auth login` and `gcloud config set project <YOUR_GCP_PROJECT_ID>`).
- **Neon PostgreSQL:** Existing or dedicated [Neon](https://neon.tech/) database (`?sslmode=require`).
- **Vercel Access:** Access to the Vercel project hosting `https://ai-resume-analyzer-puce-omega-38.vercel.app/`.
- **Docker Desktop *(optional, for local container testing)*:** Running `docker_engine` daemon.

---

## 2. Neon PostgreSQL Compatibility

- Neon PostgreSQL is already verified with the application's schema initialization (`init_db()` in `backend/app/main.py` / `backend/app/database/history_db.py`).
- On startup, FastAPI executes `CREATE TABLE IF NOT EXISTS` for `users` and `analysis_history`, creates indexes (`idx_users_email`, `idx_analysis_history_created_at`, `idx_analysis_history_user_created`), and applies idempotent `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` migrations without discarding existing rows.
- Keep `?sslmode=require` intact in `DATABASE_URL` (`postgres://` and `postgresql+psycopg://` prefixes are normalized automatically by `backend/app/config.py`).

---

## 3. Recommended Google Cloud Run Settings & Environment Variables

### Reconciled Cloud Run Service Settings

| Setting | Recommended Value | Reason |
| :--- | :--- | :--- |
| **Container Port** | `8080` (`PORT` injected automatically) | Matches `EXPOSE 8080` and `${PORT:-8080}` in `Dockerfile`. |
| **Memory** | **`1 GiB`** (`--memory 1Gi`; `512Mi` minimum) | Local Docker FP32 peaks at `~275–334 MB` under 1–3x load; `1 GiB` safely supports `--concurrency 10` (use `--concurrency 3`–`5` if choosing `--memory 512Mi`). |
| **CPU** | `1` or `2` vCPU (`--cpu 2`) | Faster cold startup and concurrent request handling. |
| **Workers** | `1` (`--workers 1` in `Dockerfile`) | Prevents duplicating ONNX/MiniLM memory across processes and keeps in-memory rate limits consistent. |
| **Concurrency** | `10` (`--concurrency 10` with `1Gi`) | Prevents simultaneous PDF + MiniLM spikes from exhausting container RAM. |
| **Request Timeout** | `300s` (`--timeout 300`) | Matches frontend `ANALYSIS_TIMEOUT_MS` (`300000`). |
| **Min / Max Instances** | `0` / `3` (`--min-instances 0 --max-instances 3`) | Scales to zero when idle while bounding unexpected bursts. |
| **Execution Environment** | `gen2` (`--execution-environment gen2`) | Recommended Linux runtime compatibility. |
| **Authentication** | `--allow-unauthenticated` | Public API access for the Vercel browser frontend (user auth is enforced via `Authorization: Bearer` tokens). |

### Required & Optional Environment Variables

| Variable | Storage | Value / Format | Notes |
| :--- | :--- | :--- | :--- |
| `DATABASE_URL` | Secret Manager *(recommended)* | `postgresql://...?sslmode=require` | Dedicated Neon PostgreSQL connection string (backend only). |
| `AUTH_SECRET_KEY` | Secret Manager *(recommended)* | Random string **≥ 32 characters** | Signing key for HMAC-SHA256 bearer tokens (`HS256` compact format). App fails closed (`503`) if missing/short. |
| `CORS_ORIGINS` | Env Var | `https://ai-resume-analyzer-puce-omega-38.vercel.app` | Exact Vercel origin (comma-separated if adding custom domains; no trailing `/`, never `*`). |
| `HISTORY_ENABLED` | Env Var | `true` | Enables user-scoped Analysis History & Career Insights. |
| `RESUMEAI_ENV` | Env Var | `production` | Set in `Dockerfile` (Cloud Run also injects `K_SERVICE`). |
| `ONNX_MODEL_DIR` | Env Var | `/app/.onnx-cache/all-MiniLM-L6-v2` | Set in `Dockerfile`; points to build-cached ONNX weights & `tokenizer.json`. |
| `SEMANTIC_ONNX_VARIANT` | Env Var *(optional)* | `fp32` (or `int8`) | `fp32` default; `int8` lowers peak RAM further if needed. |
| `AUTH_TOKEN_TTL_SECONDS` | Env Var *(optional)* | `604800` | 7-day bearer token lifetime. |
| `MAX_JOB_DESCRIPTION_CHARS` | Env Var *(optional)* | `10000` | Maximum characters accepted in `job_description`. |
| `RATE_LIMIT_WINDOW_SECONDS` / `_AUTH_MAX` / `_PARSE_MAX` / `_HISTORY_MAX` | Env Var *(optional)* | `60` / `15` / `10` / `60` | Per-instance sliding-window rate limits. |

---

## 4. Local Docker Build & Test Commands

Run from the repository root (`AI Resume Analyzer/`) with Docker Desktop running. Pass `DATABASE_URL` via a gitignored `--env-file` (`backend/.env`) rather than inline CLI flags so credentials never enter shell history:

```powershell
# 1. Build the production image (installs locked deps + ONNX Runtime + pre-caches MiniLM ONNX weights)
docker build -t resumeai-api .

# 2. Run locally under a 512 MB cap using backend/.env (never commit real secrets)
$env:LOCAL_AUTH_SECRET = python -c "import secrets; print(secrets.token_urlsafe(48))"
docker run --rm -p 8080:8080 `
  --memory 512m --memory-swap 512m `
  --env-file backend/.env `
  -e PORT=8080 `
  -e RESUMEAI_ENV=production `
  -e HISTORY_ENABLED=true `
  -e AUTH_SECRET_KEY="$env:LOCAL_AUTH_SECRET" `
  -e CORS_ORIGINS="http://127.0.0.1:5173,https://ai-resume-analyzer-puce-omega-38.vercel.app" `
  resumeai-api

# 3. Verify health in another terminal
curl -i http://127.0.0.1:8080/api/health
```

---

## 5. Optional Google Cloud Run Deployment Commands (Not Active)

1. **Enable required Google Cloud APIs (once per billing-enabled project):**
   ```bash
   gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com
   ```

2. **Store secrets in Secret Manager without exposing credentials in shell command arguments:**
   ```bash
   # Generate and store AUTH_SECRET_KEY directly from Python stdout
   python -c "import secrets; print(secrets.token_urlsafe(48), end='')" | \
     gcloud secrets create resumeai-auth-secret --data-file=-

   # Read Neon DATABASE_URL silently from stdin (prevents shell history capture)
   IFS= read -rs NEON_DB_URL && printf '%s' "$NEON_DB_URL" | \
     gcloud secrets create resumeai-database-url --data-file=- && unset NEON_DB_URL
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

4. **Build and deploy from repository root (reconciled with `--memory 1Gi --concurrency 10`):**
   ```bash
   gcloud run deploy resumeai-api \
     --source . \
     --region us-central1 \
     --platform managed \
     --execution-environment gen2 \
     --allow-unauthenticated \
     --port 8080 \
     --cpu 2 \
     --memory 1Gi \
     --concurrency 10 \
     --timeout 300 \
     --min-instances 0 \
     --max-instances 3 \
     --set-env-vars "RESUMEAI_ENV=production,HISTORY_ENABLED=true,CORS_ORIGINS=https://ai-resume-analyzer-puce-omega-38.vercel.app,MAX_JOB_DESCRIPTION_CHARS=10000" \
     --set-secrets "AUTH_SECRET_KEY=resumeai-auth-secret:latest,DATABASE_URL=resumeai-database-url:latest"
   ```

5. If switching an existing frontend from Render to Cloud Run, update `VITE_API_URL` in Vercel to the Cloud Run HTTPS URL and trigger a Vercel **Redeploy**.

---

## 6. Post-Deploy Verification Steps (If Deploying to Cloud Run)

```bash
CLOUD_RUN_URL="https://<your-cloud-run-service-url>"
VERCEL_ORIGIN="https://ai-resume-analyzer-puce-omega-38.vercel.app"

# 1. Health check (expect HTTP 200, status: "healthy", auth.configured: true, database.status: "connected")
curl -i "${CLOUD_RUN_URL}/api/health"

# 2. CORS OPTIONS preflight check
curl -i -X OPTIONS "${CLOUD_RUN_URL}/api/history" \
  -H "Origin: ${VERCEL_ORIGIN}" \
  -H "Access-Control-Request-Method: GET" \
  -H "Access-Control-Request-Headers: Accept, Content-Type, Authorization"

# 3. Verify unauthenticated protection (expect HTTP 401)
curl -i "${CLOUD_RUN_URL}/api/history"
curl -i "${CLOUD_RUN_URL}/api/history/insights"
```

---

## 7. Troubleshooting

| Symptom | Likely Cause | Fix |
| :--- | :--- | :--- |
| `/api/health` returns `status: "degraded"` and `auth.configured: false` | `AUTH_SECRET_KEY` missing or `< 32` chars | Update Secret Manager `resumeai-auth-secret` with a `>= 32` char secret and redeploy/update Cloud Run revision. |
| `/api/health` returns `database.status: "error"` | Invalid `DATABASE_URL`, missing `?sslmode=require`, or Neon network/credential mismatch | Verify Neon connection string in Secret Manager and ensure Cloud Run service account has `secretAccessor`. |
| Browser blocks requests with CORS error | `CORS_ORIGINS` doesn't match exact Vercel origin (or has a trailing `/`) | Set `CORS_ORIGINS=https://ai-resume-analyzer-puce-omega-38.vercel.app` (no trailing `/`). |
| Frontend displays `Backend API URL is not configured` | `VITE_API_URL` missing or not rebuilt on Vercel | Set `VITE_API_URL` in Vercel **Production** env vars and trigger a **Redeploy**. |
| Container crashes with `Memory limit exceeded` | Cloud Run memory too low or multiple workers enabled | Set `--memory 1Gi` (or `512Mi` with lower `--concurrency`) and keep `--workers 1`. |

---

## 8. Expected Memory & Billing Profile (Optional Cloud Run)

- **Local Docker Memory Footprint:** Python + FastAPI + PyMuPDF + ONNX Runtime + `all-MiniLM-L6-v2` FP32 peaks at **`275.3 MB` (`VmHWM`)** on single requests, **`306,636 kB` (`~299.4 MB`)** with live Neon PostgreSQL, and **`341,564 kB` (`~333.6 MB`)** under 3x concurrent 2-page PDF load (`181.6 MB` with `SEMANTIC_ONNX_VARIANT=int8`).
- **Docker Image Footprint:** `982 MB` disk (`324 MB` content) with ONNX FP32, or `716 MB` disk (`192 MB` content) with INT8.
- **Google Cloud Billing Requirement:** Cloud Run requires an active **Google Cloud Billing Account / credit card** even when monthly usage stays within Always Free quotas (`180,000` vCPU-seconds, `360,000` GiB-seconds, `2 million` requests/month, plus Artifact Registry image storage). Cold starts after scale-to-zero vary by CPU allocation.
- **Active Alternative Without a Credit Card:** Render Free (`https://resumeai-api-gqox.onrender.com`) + Neon PostgreSQL + Vercel is the currently deployed, credit-card-free stack.
