# Deployment Guide

> **Architecture Overview:**
> - **Frontend (Vercel):** React 18 + Vite 6 static app in `frontend/`, configured via `VITE_API_URL` (with `frontend/vercel.json` SPA/security headers).
> - **Backend (Render / Cloud Python Host):** FastAPI service in `backend/` ([render.yaml](render.yaml)), serving PDF parsing, skill extraction, `all-MiniLM-L6-v2` semantic similarity, Analysis History, and Career Insights without any dependency on `ngrok`, `localhost`, or a developer laptop.
> - **Database (PostgreSQL in Production / SQLite Locally):** Production persistence uses managed PostgreSQL via `DATABASE_URL` (avoiding ephemeral container filesystems). Local development continues to use SQLite (`backend/data/resumeai.db`) automatically when `DATABASE_URL` is unset.
> - **Optional AI Recommendations (Ollama):** `deepseek-r1:1.5b` requires a separate Ollama host (`deploy/ollama/`). When `OLLAMA_BASE_URL` is unset or unreachable in production, recommendations gracefully return `unavailable` while all other features remain operational.
> - **Note:** Deployment configurations in this repository are prepared for cloud deployment; follow the manual Render and Vercel steps below to deploy and verify them in your hosting accounts.

---

## 1. Production Architecture

| Layer | Host / Provider | Source / Config | Notes |
| :--- | :--- | :--- | :--- |
| **Frontend** | Vercel | `frontend/` | Reads `VITE_API_URL` at build time; no hardcoded `ngrok` or `localhost` fallback on public domains. |
| **Backend API** | Render Web Service (`resumeai-api`) | `backend/`, [render.yaml](render.yaml) | Python `3.11.9`, CPU PyTorch + `all-MiniLM-L6-v2` (`standard` plan, >= 2 GB RAM recommended). |
| **Database** | Managed PostgreSQL (`resumeai-db` / Neon / Supabase) | `DATABASE_URL` | Persistent `analysis_history` storage across restarts and redeployments; automatic non-destructive migrations. |
| **LLM Service *(Optional)*** | Private Docker Service (`resumeai-ollama`) | [deploy/ollama/](deploy/ollama/Dockerfile) | Requires **2–4 GB RAM** + `5 GB` persistent disk at `/root/.ollama` for `deepseek-r1:1.5b`. |

---

## 2. Environment Variables

Full reference is in [backend/.env.example](backend/.env.example), [frontend/.env.example](frontend/.env.example), and [render.yaml](render.yaml).

### Backend (`resumeai-api`)
| Variable | Required in Production | Example / Default | Purpose |
| :--- | :--- | :--- | :--- |
| `PYTHON_VERSION` | Yes (Render) | `3.11.9` | Matches `requirements-torch-cpu.txt` and `requirements-lock.txt`. |
| `CORS_ORIGINS` | **Yes** | `https://ai-resume-analyzer-puce-omega-38.vercel.app` | Comma-separated exact allowed browser origins (no trailing slash, no `*`). |
| `AUTH_SECRET_KEY` | **Yes** | Auto-generated in `render.yaml` (`>= 32` chars) | HMAC-SHA256 signing secret for user session tokens. Fails closed (`503`) if missing/weak in production. |
| `AUTH_TOKEN_TTL_SECONDS` | Optional | `604800` (7 days) | Bearer session token lifetime in seconds. |
| `HISTORY_ENABLED` | Yes | `true` | Enables saving analysis summaries (scoped to `user_id`) and serving `/api/history*`. |
| `DATABASE_URL` | **Yes** | `postgresql://...` (from Render DB) | Persistent PostgreSQL connection string (`postgres://` is normalized automatically). |
| `RATE_LIMIT_WINDOW_SECONDS` | Optional | `60` | Sliding-window interval for API rate limiting. |
| `RATE_LIMIT_AUTH_MAX` / `_PARSE_MAX` / `_HISTORY_MAX` | Optional | `15` / `10` / `60` | Per-client/user request caps per window (`429` + `Retry-After`). |
| `HF_HOME` | Recommended | `/opt/render/project/src/backend/.hf-cache` | Keeps build-time cached `all-MiniLM-L6-v2` weights available at runtime. |
| `MAX_JOB_DESCRIPTION_CHARS` | Optional | `10000` | Maximum characters accepted in `job_description`. |
| `OLLAMA_BASE_URL` | Optional | `""` (empty) or `http://resumeai-ollama:11434` | Leave empty if no Ollama service is deployed; set to an internal/reachable URL if hosting Ollama. |
| `OLLAMA_MODEL` | Optional | `deepseek-r1:1.5b` | Ollama model tag. |
| `OLLAMA_TIMEOUT_SECONDS` | Optional | `240` | Shared request timeout budget across generation attempts. |
| `OLLAMA_THINK` / `OLLAMA_NUM_PREDICT` / `OLLAMA_MAX_ATTEMPTS` | Optional | `true` / `1024` / `3` | Controls DeepSeek reasoning separation, token budget, and quality-check retries. |
| `RESUMEAI_DB_PATH` | Local / Disk only | `backend/data/resumeai.db` | Used only when `DATABASE_URL` is unset (local SQLite development). |

### Frontend (Vercel)
| Variable | Required in Production | Example | Purpose |
| :--- | :--- | :--- | :--- |
| `VITE_API_URL` | **Yes** | `https://<your-render-service>.onrender.com` | Public HTTPS base URL of the FastAPI backend (inlined at `npm run build` time). |

---

## 3. Database Configuration & Migrations

- **Production (PostgreSQL):** Set `DATABASE_URL` (for example via the `resumeai-db` database in [render.yaml](render.yaml), or an external managed PostgreSQL database such as Neon or Supabase).
  - On startup (`init_db`), the backend creates `users`, `analysis_history`, and indexes (`idx_users_email`, `idx_analysis_history_created_at`, `idx_analysis_history_user_created`) if missing, checks `information_schema.columns`, and applies non-destructive `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` migrations without dropping or modifying existing records.
  - Every saved `analysis_history` row is associated with an authenticated `user_id`. Legacy rows without `user_id` (`NULL`) are preserved in the database and never exposed to any user.
  - Only analysis summaries, timestamps, scores, skill maps, and recommendations are saved—**never** uploaded PDF files, raw resume text, or job description text. Passwords are stored exclusively as per-user salted `scrypt` hashes.
  - **Render Free DB Note:** Render's `free` PostgreSQL plan expires after 30 days. For long-term retention, use a paid Render PostgreSQL plan (`basic-256mb` or higher) or an external persistent PostgreSQL provider.
- **Local Development (SQLite):** Leave `DATABASE_URL` unset. The backend uses `RESUMEAI_DB_PATH` or defaults to `backend/data/resumeai.db` with automatic schema migrations.
- **Ephemeral Filesystem Protection:** If `HISTORY_ENABLED=true` in a cloud environment (`RENDER=true`, etc.) without `DATABASE_URL` or a custom `RESUMEAI_DB_PATH`, startup logs a warning and `/api/health` reports `database.persistent: false`.

---

## 4. Deploying the Backend on Render

1. Verify local checks pass before pushing (`python -m pytest -q` in `backend/`, `npm test` and `npm run build` in `frontend/`) and ensure no `.env`, database, or PDF files are committed.
2. Push your changes to GitHub.
3. In the Render Dashboard, click **New -> Blueprint** (or update your existing Blueprint), select this repository, and apply [render.yaml](render.yaml).
   - This provisions `resumeai-db` (PostgreSQL) and `resumeai-api` (Python web service) with `HISTORY_ENABLED=true`, `DATABASE_URL` wired from `resumeai-db`, and `CORS_ORIGINS=https://ai-resume-analyzer-puce-omega-38.vercel.app`.
   - *(Manual alternative without Blueprint)*: Create a Render PostgreSQL database and a Python Web Service with Root Directory `backend`, Build Command:
     `pip install --upgrade pip && pip install --index-url https://download.pytorch.org/whl/cpu -r requirements-torch-cpu.txt && pip install -r requirements-lock.txt && python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('all-MiniLM-L6-v2')"`
     Start Command:
     `uvicorn app.main:app --host 0.0.0.0 --port $PORT --proxy-headers --forwarded-allow-ips='*'`
     Health Check Path: `/api/health`.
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

## 6. AI Model Hosting Requirements

1. **Semantic Embeddings (`all-MiniLM-L6-v2`):**
   - Runs directly inside `resumeai-api` using CPU PyTorch (`~90 MB` model weights cached during build via `HF_HOME`).
   - Requires `>= 2 GB` RAM (`standard` plan in `render.yaml`) to load and run reliably alongside FastAPI and PyMuPDF.
2. **LLM Recommendations (`deepseek-r1:1.5b` via Ollama):**
   - **Not included in `resumeai-api` or Vercel.** Local `127.0.0.1:11434` is not reachable from a cloud backend.
   - To enable AI recommendations in production, deploy [deploy/ollama/Dockerfile](deploy/ollama/Dockerfile) as a **private** service (never expose port `11434` publicly; Ollama has no built-in auth) with **2–4 GB RAM** and a **5 GB** disk at `/root/.ollama`, then set `OLLAMA_BASE_URL=http://resumeai-ollama:11434` (or your private service URL) on `resumeai-api`.
   - When `OLLAMA_BASE_URL` is left empty or Ollama is unreachable, `/api/resumes/parse` still completes (`200 OK`) with exact matching, semantic scoring, requirements analysis, and history persistence, while returning `recommendations_available: false` (`status: "unavailable"`).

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
