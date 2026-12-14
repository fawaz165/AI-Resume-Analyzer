# Deployment Guide

> **Architecture Overview:**
> - **Frontend (Vercel):** React 18 + Vite 6 static app in `frontend/`, configured via `VITE_API_URL` (with `frontend/vercel.json` SPA/security headers).
> - **Backend (Render / Cloud Python Host):** FastAPI service in `backend/` ([render.yaml](render.yaml)), serving PDF parsing, skill extraction, `all-MiniLM-L6-v2` semantic similarity, Analysis History, and Career Insights without any dependency on `ngrok`, `localhost`, or a developer laptop.
> - **Database (PostgreSQL in Production / SQLite Locally):** Production persistence uses managed PostgreSQL via `DATABASE_URL` (avoiding ephemeral container filesystems). Local development continues to use SQLite (`backend/data/resumeai.db`) automatically when `DATABASE_URL` is unset.
> - **Rule-Based Recommendations (`rule-based-v1`):** Generates grounded actionable recommendations deterministically inside the FastAPI backend from matched/missing skills, related skill evidence, structured JD requirements, and scores—no external LLM server is required.
> - **Note:** Deployment configurations in this repository are prepared for cloud deployment; follow the manual Render and Vercel steps below to deploy and verify them in your hosting accounts.

---

## 1. Production Architecture

| Layer | Host / Provider | Source / Config | Notes |
| :--- | :--- | :--- | :--- |
| **Frontend** | Vercel | `frontend/` | Reads `VITE_API_URL` at build time; no hardcoded `ngrok` or `localhost` fallback on public domains. |
| **Backend API** | Render Web Service (`resumeai-api`) | `backend/`, [render.yaml](render.yaml) | Python `3.11.9`, ONNX Runtime + `tokenizers` (`all-MiniLM-L6-v2` FP32/INT8); fits `512 MB` `free` plan. |
| **Database** | External Neon PostgreSQL | `DATABASE_URL` | Persistent `users` & `analysis_history` storage across restarts/redeploys; automatic non-destructive migrations. |
| **Recommendation Engine** | Built into FastAPI backend (`rule-based-v1`) | `backend/app/services/recommendation_service.py` | Deterministic recommendations derived from skill gaps, related evidence, requirements, and scores. |

---

## 2. Environment Variables

Full reference is in [backend/.env.example](backend/.env.example), [frontend/.env.example](frontend/.env.example), and [render.yaml](render.yaml).

### Backend (`resumeai-api`)
| Variable | Required in Production | Example / Default | Purpose |
| :--- | :--- | :--- | :--- |
| `PYTHON_VERSION` | Yes (Render) | `3.11.9` | Matches `requirements-lock.txt` (`Python 3.11.x`). |
| `CORS_ORIGINS` | **Yes** | `https://ai-resume-analyzer-puce-omega-38.vercel.app` | Comma-separated exact allowed browser origins (no trailing slash, no `*`). |
| `AUTH_SECRET_KEY` | **Yes** | Auto-generated in `render.yaml` (`>= 32` chars) | HMAC-SHA256 signing secret for user session tokens. Fails closed (`503`) if missing/weak in production. |
| `AUTH_TOKEN_TTL_SECONDS` | Optional | `604800` (7 days) | Bearer session token lifetime in seconds. |
| `HISTORY_ENABLED` | Yes | `true` | Enables saving analysis summaries (scoped to `user_id`) and serving `/api/history*`. |
| `DATABASE_URL` | **Yes** | `postgresql://...?sslmode=require` (from Neon) | Persistent Neon PostgreSQL connection string (`postgres://` is normalized automatically). |
| `RATE_LIMIT_WINDOW_SECONDS` | Optional | `60` | Sliding-window interval for API rate limiting. |
| `RATE_LIMIT_AUTH_MAX` / `_PARSE_MAX` / `_HISTORY_MAX` | Optional | `15` / `10` / `60` | Per-client/user request caps per window (`429` + `Retry-After`). |
| `ONNX_MODEL_DIR` | Recommended | `/opt/render/project/src/backend/.onnx-cache/all-MiniLM-L6-v2` | Keeps build-time cached `all-MiniLM-L6-v2` ONNX weights & `tokenizer.json` available at runtime. |
| `SEMANTIC_ONNX_VARIANT` | Optional | `fp32` (`int8` optional) | `fp32` preserves exact PyTorch scores (`275 MB` peak RAM); `int8` reduces peak RAM to `182 MB`. |
| `MAX_JOB_DESCRIPTION_CHARS` | Optional | `10000` | Maximum characters accepted in `job_description`. |
| `RESUMEAI_DB_PATH` | Local / Disk only | `backend/data/resumeai.db` | Used only when `DATABASE_URL` is unset (local SQLite development). |

### Frontend (Vercel)
| Variable | Required in Production | Example | Purpose |
| :--- | :--- | :--- | :--- |
| `VITE_API_URL` | **Yes** | `https://<your-render-service>.onrender.com` | Public HTTPS base URL of the FastAPI backend (inlined at `npm run build` time). |

---

## 3. Database Configuration & Migrations

- **Production (Neon PostgreSQL):** Set `DATABASE_URL` to your dedicated **Neon PostgreSQL** connection string (`?sslmode=require`) in the Render Dashboard (no Render-managed database is provisioned by [render.yaml](render.yaml)).
  - On startup (`init_db`), the backend creates `users`, `analysis_history`, and indexes (`idx_users_email`, `idx_analysis_history_created_at`, `idx_analysis_history_user_created`) if missing, checks `information_schema.columns`, and applies non-destructive `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` migrations without dropping or modifying existing records.
  - Every saved `analysis_history` row is associated with an authenticated `user_id`. Legacy rows without `user_id` (`NULL`) are preserved in the database and never exposed to any user.
  - Only analysis summaries, timestamps, scores, skill maps, and recommendations are saved—**never** uploaded PDF files, raw resume text, or job description text. Passwords are stored exclusively as per-user salted `scrypt` hashes.
- **Local Development (SQLite):** Leave `DATABASE_URL` unset. The backend uses `RESUMEAI_DB_PATH` or defaults to `backend/data/resumeai.db` with automatic schema migrations.
- **Ephemeral Filesystem Protection:** If `HISTORY_ENABLED=true` in a cloud environment (`RENDER=true`, etc.) without `DATABASE_URL` or a custom `RESUMEAI_DB_PATH`, startup logs a warning and `/api/health` reports `database.persistent: false`.

---

## 4. Deploying the Backend on Render

1. Verify local checks pass before pushing (`python -m pytest -q` in `backend/`, `npm test` and `npm run build` in `frontend/`) and ensure no `.env`, database, or PDF files are committed.
2. Push your changes to GitHub.
3. In the Render Dashboard, click **New -> Blueprint** (or update your existing Blueprint), select this repository, and apply [render.yaml](render.yaml).
   - This creates only the free `resumeai-api` Python web service (`plan: free`, ONNX Runtime FP32) with `HISTORY_ENABLED=true`, auto-generated `AUTH_SECRET_KEY`, and `CORS_ORIGINS=https://ai-resume-analyzer-puce-omega-38.vercel.app`, and prompts you for your existing **Neon** `DATABASE_URL` (`sync: false`) without creating any paid or expiring Render database.
   - *(Manual alternative without Blueprint)*: Create a Render Python Web Service (`Free` tier) with Root Directory `backend`, Build Command:
     `pip install --upgrade pip && pip install -r requirements-lock.txt && python -c "from app.services.job_matcher import ensure_onnx_model_files; ensure_onnx_model_files()"`
     Start Command:
     `uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1 --proxy-headers --forwarded-allow-ips='*'`
     Health Check Path: `/api/health`, and add `DATABASE_URL` (Neon connection string), `AUTH_SECRET_KEY` (`>= 32` chars), `CORS_ORIGINS`, `HISTORY_ENABLED=true`, `ONNX_MODEL_DIR`, and `SEMANTIC_ONNX_VARIANT=fp32` in Environment Variables.
4. Trigger a deploy and note the assigned backend URL (e.g., `https://resumeai-api.onrender.com`).
5. Verify `CORS_ORIGINS` on `resumeai-api` matches your exact Vercel origin(s) (no trailing `/`), e.g. `https://ai-resume-analyzer-puce-omega-38.vercel.app` (comma-separated if you also use a custom domain).

---

## 5. Configuring the Frontend on Vercel

1. Open your Vercel project -> **Settings -> Build and Deployment**:
   - **Root Directory:** `frontend`
   - **Framework Preset:** Vite
   - **Build Command:** `npm run build`
   - **Output Directory:** `dist`
2. Open **Settings -> Environment Variables** and add:
   - `VITE_API_URL` = `https://<your-render-backend-domain>` (no trailing slash) for **Production** (and Preview if desired).
3. Trigger a **Redeploy** in Vercel (Vite bakes `VITE_API_URL` into static JS at build time, so changing the variable requires a rebuild).

---

## 6. AI Model Hosting & Free-Tier Memory Profile

1. **Semantic Embeddings (`all-MiniLM-L6-v2` via ONNX Runtime):**
   - Runs directly inside `resumeai-api` using `onnxruntime` + `tokenizers` + `numpy` (zero PyTorch, `transformers`, `sentence-transformers`, `scipy`, or `scikit-learn` at runtime).
   - **Verified `512 MB` Docker Benchmarks (`--memory 512m --memory-swap 512m`):**
     - **FP32 (`SEMANTIC_ONNX_VARIANT=fp32`, default):** `982 MB` disk image (`324 MB` content), `275.3 MB` peak RAM (`VmHWM`) single-request / `333.6 MB` under 3x concurrent multi-page PDF load, `0.0` score delta vs PyTorch across 6 test samples.
     - **INT8 (`SEMANTIC_ONNX_VARIANT=int8`):** `716 MB` disk image (`192 MB` content), `181.6 MB` peak RAM (`VmHWM`), `±1.8` to `+2.7` score variance vs PyTorch.
2. **No-Credit-Card Free Hosting Tradeoffs:**
   - **Render Free Web Service (Recommended card-free option):** `512 MB` RAM, 750 free instance-hours/month, no credit card required. Sleeps after 15 minutes of inactivity (~30–60s cold wake). Pair with **Neon PostgreSQL** (`DATABASE_URL`) rather than Render's free PostgreSQL (which expires after 30 days).
   - **Hugging Face Spaces / Koyeb / Railway / Fly.io / Cloud Run:** Cloud Run and Fly.io require a billing account / credit card; Koyeb frequently prompts for anti-abuse card authorization holds; Railway's free tier is a finite trial/credit ($1–$5); Hugging Face Spaces restricts free personal accounts on custom CPU Docker Spaces (often requiring PRO) and exposes Spaces publicly.
3. **Rule-Based Recommendations (`rule-based-v1`):**
   - Runs deterministically inside `resumeai-api` with zero external model server or GPU dependencies.
   - Generates up to 3 prioritized, grounded recommendations covering missing skills/portfolio gaps, transferable related-skill evidence, unverified requirements or matched strengths, nice-to-have gaps, and semantic alignment cues.

---

## 7. Production Verification Steps

Run these checks against your live deployed URLs after deploying both Render and Vercel:

```bash
# 1. Health & database readiness check (expect HTTP 200, status: "healthy", database.status: "connected")
curl -i https://<your-render-backend-domain>/api/health

# 2. CORS OPTIONS preflight check for the exact Vercel origin (including Authorization header)
curl -i -X OPTIONS https://<your-render-backend-domain>/api/history \
  -H "Origin: https://ai-resume-analyzer-puce-omega-38.vercel.app" \
  -H "Access-Control-Request-Method: GET" \
  -H "Access-Control-Request-Headers: Accept, Content-Type, Authorization"

# 3. Verify unauthenticated history & insights requests are rejected with HTTP 401
curl -i https://<your-render-backend-domain>/api/history
curl -i https://<your-render-backend-domain>/api/history/insights

# 4. Register a user and verify authenticated history access
curl -i -X POST https://<your-render-backend-domain>/api/auth/register \
  -H "Content-Type: application/json" \
  -d '{"email":"demo@example.com","password":"StrongPassword123"}'
```

Then verify in the browser at `https://ai-resume-analyzer-puce-omega-38.vercel.app/`:
1. Sidebar shows **Connected to backend** / **System operational**.
2. Opening **Analysis History** or **Career Insights** while signed out prompts you to **Sign in** or **Create account**.
3. Create an account (or sign in), upload a synthetic PDF resume + sample job description, and click **Analyze my resume**.
4. Open **Analysis History** and **Career Insights** — confirm your record appears, **Refresh** succeeds, and signing into a second account shows an empty isolated history (cannot view or delete the first user's records).
5. Restart/redeploy `resumeai-api` in Render, then refresh **Analysis History** and **Career Insights** to confirm PostgreSQL persistence across restarts.

---

## 8. Security Controls & Remaining Considerations

- **Authentication & Per-User Isolation:** User registration and login (`POST /api/auth/register`, `POST /api/auth/login`, `GET /api/auth/me`) use salted `scrypt` password hashes and HMAC-SHA256 bearer tokens (`AUTH_SECRET_KEY`). All `/api/history*` endpoints require authentication and filter/delete strictly by `user_id`. Anonymous `POST /api/resumes/parse` runs are stateless and never saved to the database.
- **Rate Limiting & Cache Headers:** In-memory sliding-window rate limits protect `/api/auth/*`, `/api/resumes/parse`, and `/api/history*`, and all `/api/*` responses include `Cache-Control: no-store`, `Pragma: no-cache`, and `X-Content-Type-Options: nosniff`.
- **Rate Limiter Scope:** The built-in rate limiter is in-memory per Python worker process; if scaling to multiple backend workers/instances, add a shared Redis rate limiter or reverse-proxy rate limiting.
- **Password Reset & Multi-Worker Token Revocation:** Self-service email verification / password reset and shared token revocation lists are not implemented yet.
- **Secrets:** Never commit `.env`, `AUTH_SECRET_KEY`, or `DATABASE_URL` to Git; configure them only in Render and Vercel dashboards.
- **No Native OCR on Standard Python Runtime:** Scanned image-only PDFs without selectable text return HTTP `422` unless Tesseract OCR is installed in a custom container.
