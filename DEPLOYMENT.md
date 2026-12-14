# Deployment Guide

> **Deployed Production Architecture (`a7a6db5`):**
> - **Frontend (Vercel):** React 18 + Vite 6 static app in `frontend/`, deployed at `https://ai-resume-analyzer-puce-omega-38.vercel.app/` and configured with `VITE_API_URL=https://resumeai-api-gqox.onrender.com` (plus `frontend/vercel.json` SPA/security headers).
> - **Backend (Render Free Web Service):** FastAPI service `resumeai-api` in `backend/` ([render.yaml](render.yaml)), deployed at `https://resumeai-api-gqox.onrender.com`, serving PDF parsing, skill extraction, `all-MiniLM-L6-v2` semantic similarity (ONNX Runtime FP32), `rule-based-v1` recommendations, authentication, Analysis History, and Career Insights without any `ngrok`, external LLM server, or developer laptop dependency.
> - **Database (Neon PostgreSQL in Production / SQLite Locally):** Production persistence uses **Neon PostgreSQL** via `DATABASE_URL` configured in the Render backend environment. Local development automatically uses SQLite (`backend/data/resumeai.db`) when `DATABASE_URL` is unset.
> - **Live Production Health Check:** `GET https://resumeai-api-gqox.onrender.com/api/health` returns `200 OK` with `status: "healthy"`, `history_enabled: true`, `auth.configured: true`, `database: {"status": "connected", "backend": "postgresql", "persistent": true}`, and `recommendations: {"configured": true, "engine": "rule-based-v1", "model": "rule-based-v1"}`.

---

## 1. Production Architecture

| Layer | Host / Provider | Live URL / Source | Notes |
| :--- | :--- | :--- | :--- |
| **Frontend** | Vercel | https://ai-resume-analyzer-puce-omega-38.vercel.app/ (`frontend/`) | Reads `VITE_API_URL` at build time; no `ngrok` or `localhost` fallback on public domains. |
| **Backend API** | Render Web Service (`resumeai-api`) | https://resumeai-api-gqox.onrender.com (`backend/`, [render.yaml](render.yaml)) | Python `3.11.9`, ONNX Runtime FP32 + `tokenizers` (`all-MiniLM-L6-v2`), `plan: free` (`512 MB` RAM). |
| **Database** | Neon PostgreSQL | External managed PostgreSQL (`DATABASE_URL` in Render backend env) | Persistent `users` & `analysis_history` storage across restarts/redeploys; automatic non-destructive migrations. |
| **Recommendation Engine** | In-process (`rule-based-v1`) | `backend/app/services/recommendation_service.py` | Deterministic recommendations derived from skill gaps, related evidence, requirements, and scores (no LLM). |

---

## 2. Environment Variables

Full reference is in [backend/.env.example](backend/.env.example), [frontend/.env.example](frontend/.env.example), and [render.yaml](render.yaml).

> **Secret Placement Rule:** `DATABASE_URL` and `AUTH_SECRET_KEY` belong **exclusively in backend environment settings** (Render Dashboard -> Environment Variables, or local `backend/.env` ignored by Git)—never in `frontend/`, `VITE_*` variables, or tracked repository files.

### Backend (`resumeai-api` on Render)
| Variable | Required in Production | Render Config / Default | Purpose |
| :--- | :--- | :--- | :--- |
| `PYTHON_VERSION` | Yes (Render) | `3.11.9` | Matches `requirements-lock.txt` (`Python 3.11.x`). |
| `RESUMEAI_ENV` | Yes | `production` | Enforces strict production auth secret checks alongside Render's `RENDER` env var. |
| `CORS_ORIGINS` | **Yes** | `https://ai-resume-analyzer-puce-omega-38.vercel.app` | Comma-separated exact allowed browser origins (no trailing slash, no `*`). |
| `AUTH_SECRET_KEY` | **Yes** | `generateValue: true` in [render.yaml](render.yaml) (`>= 32` chars) | Signing secret for HMAC-SHA256 bearer tokens. Fails closed (`503`) if missing/weak in production. |
| `AUTH_TOKEN_TTL_SECONDS` | Optional | `604800` (7 days) | Bearer session token lifetime in seconds. |
| `HISTORY_ENABLED` | Yes | `"true"` | Enables saving user-scoped analysis summaries and serving `/api/history*`. |
| `DATABASE_URL` | **Yes** | `sync: false` in [render.yaml](render.yaml) (Neon `postgresql://...?sslmode=require`) | Persistent Neon PostgreSQL connection string (`postgres://` and `postgresql+psycopg://` normalized automatically). |
| `ONNX_MODEL_DIR` | Recommended | `/opt/render/project/src/backend/.onnx-cache/all-MiniLM-L6-v2` | Keeps build-time cached `all-MiniLM-L6-v2` ONNX weights & `tokenizer.json` available at runtime. |
| `SEMANTIC_ONNX_VARIANT` | Optional | `fp32` (`int8` optional) | `fp32` default (matched PyTorch scores across 6 tested samples); `int8` reduces RAM further. |
| `RATE_LIMIT_WINDOW_SECONDS` | Optional | `60` | Sliding-window interval for API rate limiting. |
| `RATE_LIMIT_AUTH_MAX` / `_PARSE_MAX` / `_HISTORY_MAX` | Optional | `15` / `10` / `60` | Per-client/user request caps per window (`429` + `Retry-After`). |
| `MAX_JOB_DESCRIPTION_CHARS` | Optional | `10000` | Maximum characters accepted in `job_description`. |
| `RESUMEAI_DB_PATH` | Local only | `backend/data/resumeai.db` | Used only when `DATABASE_URL` is unset (local SQLite development). |

### Frontend (Vercel)
| Variable | Required in Production | Current Live Value | Purpose |
| :--- | :--- | :--- | :--- |
| `VITE_API_URL` | **Yes** | `https://resumeai-api-gqox.onrender.com` | Public HTTPS base URL of the FastAPI backend (inlined at `npm run build` time; no trailing slash). |

---

## 3. Database Configuration & Migrations

- **Production (Neon PostgreSQL):** Configure `DATABASE_URL` with your Neon PostgreSQL connection string (`?sslmode=require`) in the Render backend dashboard. [render.yaml](render.yaml) does **not** provision any Render-managed database (`resumeai-db` was removed to avoid Render's 30-day free database expiry or paid DB plans).
  - On startup (`init_db`), the backend creates `users`, `analysis_history`, and indexes (`idx_users_email`, `idx_analysis_history_created_at`, `idx_analysis_history_user_created`) if missing, inspects `information_schema.columns`, and applies non-destructive `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` migrations without dropping or modifying existing rows.
  - Every saved `analysis_history` row is associated with an authenticated `user_id`. Legacy rows without `user_id` (`NULL`) are preserved in the database and never exposed to any user.
  - Only analysis summaries, timestamps, scores, skill maps, and recommendations are saved—**never** uploaded PDF files, raw resume text, or job description text. Passwords are stored exclusively as per-user salted `scrypt` hashes.
- **Local Development (SQLite):** Leave `DATABASE_URL` unset. The backend uses `RESUMEAI_DB_PATH` or defaults to `backend/data/resumeai.db` with automatic schema migrations.
- **Ephemeral Filesystem Protection:** If `HISTORY_ENABLED=true` in a cloud environment (`RENDER=true`, etc.) without `DATABASE_URL` or a custom `RESUMEAI_DB_PATH`, startup logs a warning and `/api/health` reports `database.persistent: false`.

---

## 4. Reproducible Render Blueprint & Manual Setup

1. Verify local checks pass before pushing (`.\venv\Scripts\python.exe -m pytest tests` in `backend/`, `npm test` and `npm run build` in `frontend/`) and ensure no `.env`, database, or PDF files are committed.
2. Push your changes to GitHub (`main`).
3. In the Render Dashboard, click **New -> Blueprint** (or sync an existing Blueprint), select this repository, and apply [render.yaml](render.yaml):
   - Provisions only the `resumeai-api` Python web service (`plan: free`, `rootDir: backend`, ONNX Runtime FP32).
   - Auto-generates `AUTH_SECRET_KEY`, sets `RESUMEAI_ENV=production`, `HISTORY_ENABLED="true"`, `ONNX_MODEL_DIR`, `SEMANTIC_ONNX_VARIANT=fp32`, and `CORS_ORIGINS=https://ai-resume-analyzer-puce-omega-38.vercel.app`.
   - Prompts for `DATABASE_URL` (`sync: false`)—paste your Neon PostgreSQL connection string here.
   - *(Manual alternative without Blueprint)*: Create a Render Python Web Service (`Free` tier) with Root Directory `backend`, Build Command:
     `pip install --upgrade pip && pip install -r requirements-lock.txt && python -c "from app.services.job_matcher import ensure_onnx_model_files; ensure_onnx_model_files()"`
     Start Command:
     `uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1 --proxy-headers --forwarded-allow-ips='*'`
     Health Check Path: `/api/health`, and configure the environment variables in Section 2.
4. Confirm the assigned Render HTTPS URL (for the current deployment: `https://resumeai-api-gqox.onrender.com`) and verify `CORS_ORIGINS` matches your exact Vercel origin(s) with no trailing `/`.

---

## 5. Vercel Frontend Configuration

1. In the Vercel project (**Settings -> Build and Deployment**):
   - **Root Directory:** `frontend`
   - **Framework Preset:** Vite
   - **Build Command:** `npm run build`
   - **Output Directory:** `dist`
2. In **Settings -> Environment Variables**, set `VITE_API_URL` for **Production** to the Render backend URL with no trailing slash (currently `https://resumeai-api-gqox.onrender.com`).
3. Trigger a **Redeploy** whenever `VITE_API_URL` changes (Vite inlines `VITE_API_URL` at build time).

---

## 6. AI Runtime Benchmarks & Free-Tier Limitations

1. **Semantic Embeddings (`all-MiniLM-L6-v2` via ONNX Runtime):**
   - Runs directly inside `resumeai-api` using `onnxruntime` (`1.32.0`) + `tokenizers` (`0.23.3`) + `numpy` (`2.4.6`)—zero PyTorch, `transformers`, `sentence-transformers`, `scipy`, or `scikit-learn` at runtime.
   - **Local Docker Benchmarks (`--memory 512m --memory-swap 512m` on Docker Desktop, not Render server telemetry):**
     - **FP32 (`SEMANTIC_ONNX_VARIANT=fp32`, active default):** `982 MB` disk image (`324 MB` content), `275.3 MB` peak RAM (`VmHWM`) on single-request runs, `306,636 kB` (`~299.4 MB`) peak RAM with live Neon PostgreSQL enabled, and `341,564 kB` (`~333.6 MB`) under 3x concurrent 2-page PDF load. **Score parity:** matched PyTorch `SentenceTransformer` scores (`0.0` delta) across six tested resume/job-description samples.
     - **INT8 (`SEMANTIC_ONNX_VARIANT=int8`, optional):** `716 MB` disk image (`192 MB` content), `181.6 MB` peak RAM (`VmHWM`), with score deviations of **`-1.8` to `+2.7` points** relative to PyTorch across the same six tested samples.
   - **Render Free Live Measurements:** On the live Render Free service (`https://resumeai-api-gqox.onrender.com`), production deployment, `/api/health`, Neon PostgreSQL connectivity, authentication, analysis history, semantic scoring, and Career Insights have been verified; Render's dashboard does not expose `VmHWM` parity with local Docker, so `275–334 MB` figures reflect local Docker `512 MB` container measurements.
2. **Free-Tier Sleep & Usage Limitations:**
   - **Render Free Web Service:** `512 MB` RAM, shared CPU, `750` free instance-hours/month, and **automatic spin-down after 15 minutes of inactivity**. The first request after spin-down experiences a cold wake (~30–60 seconds). Monthly bandwidth/hour limits apply per Render's free plan.
   - **Neon Free PostgreSQL:** `0.5 GB` storage limit and compute auto-suspend after `5` minutes of inactivity (~1–3s wake on first query after suspend).
   - **Vercel Hobby Frontend:** Static asset delivery; if the Render backend is asleep, initial sidebar health checks or first analysis requests wait for Render's cold wake.
3. **Rule-Based Recommendations (`rule-based-v1`):**
   - Runs deterministically inside `resumeai-api` with zero external model server or GPU dependencies, generating up to 3 grounded recommendations from missing skills/portfolio gaps, related evidence, unverified requirements or matched strengths, nice-to-have gaps, and semantic alignment cues.

---

## 7. Production Verification Steps

Run these checks against the live deployed URLs:

```bash
# 1. Health & database readiness check (expect HTTP 200, status: "healthy", database.status: "connected")
curl -i https://resumeai-api-gqox.onrender.com/api/health

# 2. CORS OPTIONS preflight check for the exact Vercel origin (including Authorization header)
curl -i -X OPTIONS https://resumeai-api-gqox.onrender.com/api/history \
  -H "Origin: https://ai-resume-analyzer-puce-omega-38.vercel.app" \
  -H "Access-Control-Request-Method: GET" \
  -H "Access-Control-Request-Headers: Accept, Content-Type, Authorization"

# 3. Verify unauthenticated history & insights requests are rejected with HTTP 401
curl -i https://resumeai-api-gqox.onrender.com/api/history
curl -i https://resumeai-api-gqox.onrender.com/api/history/insights
```

Then verify in the browser at `https://ai-resume-analyzer-puce-omega-38.vercel.app/`:
1. Sidebar shows **Connected to backend** / **System operational**.
2. Opening **Analysis History** or **Career Insights** while signed out prompts you to **Sign in** or **Create account**.
3. Create an account (or sign in), upload a synthetic PDF resume + sample job description, and click **Analyze my resume**.
4. Open **Analysis History** and **Career Insights** — confirm your record appears, **Refresh** succeeds, and signing into a second account shows an empty isolated history (cannot view or delete the first user's records).
5. Verify records persist across backend restarts/redeploys via Neon PostgreSQL.

---

## 8. Security Controls & Remaining Considerations

- **Authentication & Per-User Isolation:** User registration and login (`POST /api/auth/register`, `POST /api/auth/login`, `GET /api/auth/me`) use salted `scrypt` password hashes and HMAC-SHA256 signed bearer tokens (`AUTH_SECRET_KEY`). All `/api/history*` endpoints require authentication and filter/delete strictly by `user_id`. Anonymous `POST /api/resumes/parse` runs are stateless and never saved to the database.
- **Rate Limiting & Cache Headers:** In-memory sliding-window rate limits protect `/api/auth/*`, `/api/resumes/parse`, and `/api/history*`, and all `/api/*` responses include `Cache-Control: no-store`, `Pragma: no-cache`, and `X-Content-Type-Options: nosniff`.
- **Rate Limiter Scope:** The built-in rate limiter is in-memory per Python worker process; if scaling to multiple backend workers/instances, add a shared Redis rate limiter or reverse-proxy rate limiting.
- **Password Reset, Token Revocation & OpenAPI Docs:** Self-service email verification, password reset, database retention TTL pruning, and multi-worker token revocation are not implemented yet. FastAPI's `/docs` and `/openapi.json` endpoints remain publicly accessible by default.
- **Secrets:** Never commit `.env`, `AUTH_SECRET_KEY`, or `DATABASE_URL` to Git; configure them only in backend environment settings (Render Dashboard / local `backend/.env`).
- **No Native OCR on Standard Python Runtime:** Scanned image-only PDFs without selectable text return HTTP `422` unless Tesseract OCR is installed in a custom container.
