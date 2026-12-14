# Security Audit & Secure Demonstration Plan

> **Security Posture:** ResumeAI implements salted `scrypt` password hashing, custom HMAC-SHA256 (`HS256`) signed bearer tokens, per-user `user_id` database isolation, parameterized SQLite/PostgreSQL queries, sliding-window rate limiting, `/api/*` `no-store`/`nosniff` headers, exact-origin CORS (`allow_credentials=False`), and validated transient PDF parsing. **This application has not undergone an independent third-party security audit or penetration test and should not be treated as enterprise-certified.**

---

## 1. Current Deployed Architecture (`a7a6db5`)

- **Frontend:** React + Vite deployed on **Vercel** (`https://ai-resume-analyzer-puce-omega-38.vercel.app/`).
- **Backend API:** FastAPI on **Render Free (`512 MB`)** (`https://resumeai-api-gqox.onrender.com`), using `ONNX Runtime` FP32 (`all-MiniLM-L6-v2`) and deterministic in-process `rule-based-v1` recommendations (no `ngrok`, Ollama, DeepSeek, or developer laptop dependency).
- **Production Persistence:** **Neon PostgreSQL** (`DATABASE_URL` with `?sslmode=require`) with `HISTORY_ENABLED=true`.
  - **Authenticated requests:** Saved summaries are stored under the caller's `user_id`.
  - **Anonymous requests (`POST /api/resumes/parse` without `Authorization`):** Processed statelessly and **never saved** to `analysis_history` (`analysis_id: null`, `created_at: null`).

---

## 2. Security Controls Implemented (Verified Against Source Code)

- **Password Hashing & Timing Equalization ([auth_service.py](../backend/app/services/auth_service.py)):**
  - Passwords (`8–128` chars) are hashed using `hashlib.scrypt` (`N=16384`, `r=8`, `p=1`, `dklen=32`) with a fresh 16-byte CSPRNG salt and verified with `hmac.compare_digest`.
  - Unknown-email logins execute `_DUMMY_DIGEST` `scrypt` work (`verify_dummy_password`) to reduce user-enumeration timing differences.
- **HMAC-SHA256 Signed Bearer Tokens & Fail-Closed Production Secret ([auth_service.py](../backend/app/services/auth_service.py), [config.py](../backend/app/config.py)):**
  - `create_access_token` issues custom compact `HS256` (`header.payload.signature`) bearer tokens (`sub`, `email`, `name`, `iat`, `exp`, `jti`) verified via Python stdlib `hmac` + `hashlib.sha256` (no cookies; `Authorization: Bearer <token>`).
  - In production (`RESUMEAI_ENV=production`, `RENDER`, `K_SERVICE`, etc.), `AUTH_SECRET_KEY` must be at least `32` characters; if missing or short, auth fails closed (`HTTP 503`) and `/api/health` reports `status: "degraded"`.
- **Per-User History Isolation & Query Parameterization ([history.py](../backend/app/routes/history.py), [history_db.py](../backend/app/database/history_db.py)):**
  - Every `/api/history*` endpoint requires `get_current_user` (`HTTP 401` when unauthenticated) and enforces `HISTORY_ENABLED` (`HTTP 403` when disabled).
  - All SQL queries use `?` (SQLite) or `%s` (`psycopg` PostgreSQL) parameters and filter/delete strictly by `user_id` (legacy rows with `user_id IS NULL` are never returned to any user).
- **Database Data Minimization ([resumes.py](../backend/app/routes/resumes.py), [history_db.py](../backend/app/database/history_db.py)):**
  - `analysis_history` stores only `id`, `user_id`, `created_at`, `filename`, `total_pages`, `character_count`, `skills_json`, `skill_count`, `match_score`, `semantic_score`, `overall_score`, `semantic_status`, `matched_skills_json`, `missing_skills_json`, `job_skills_json`, `matched_skill_count`, `missing_skill_count`, `job_skill_count`, `related_skills_json`, `recommendations_json`, `recommendations_available`, `recommendations_status`, `recommendations_message`, and `recommendation_model`.
  - Raw PDF bytes, `extracted_text`, `job_description`, and JD-quoting `requirements` (`_NOT_SAVED_TO_HISTORY`) are **never** written to `analysis_history`.
- **Upload Validation, Transient Spooling & Short-TTL In-Memory Cache ([resume_parser.py](../backend/app/services/resume_parser.py), [resumes.py](../backend/app/routes/resumes.py)):**
  - Rejects non-`.pdf` files (`400`), files over `5 MB` (`413`), missing `%PDF-` header (`400`), and encrypted PDFs (`422`); caps `job_description` at `MAX_JOB_DESCRIPTION_CHARS` (`10,000` default -> `422`).
  - Starlette's `UploadFile` (`SpooledTemporaryFile`) keeps uploads `<= 1 MB` in memory and may briefly spool `1–5 MB` uploads to an OS temp file until `await file.close()` runs in `finally:`; `PyMuPDF` reads bytes in memory without saving PDFs to persistent application storage.
  - `_analysis_cache` retains up to `8` completed payloads in memory for `600s` (`10` minutes), keyed by SHA-256 of `(user_id, extracted_text, normalized_jd)`.
- **Rate Limiting, Security Headers & Exact-Origin CORS ([rate_limit.py](../backend/app/utils/rate_limit.py), [main.py](../backend/app/main.py)):**
  - Sliding-window limits (`HTTP 429` + `Retry-After`) default to `15`/min (`auth`, per IP), `10`/min (`parse`, per `user_id` or IP), and `60`/min (`history`, per `user_id`).
  - Middleware adds `Cache-Control: no-store`, `Pragma: no-cache`, and `X-Content-Type-Options: nosniff` to every `/api/*` response.
  - `CORSMiddleware` restricts `allow_origins` to exact configured origins (no `*`), sets `allow_credentials=False`, and allows only `GET, POST, DELETE, OPTIONS` with headers `Accept, Content-Type, Cache-Control, Authorization`.
- **Contact Redaction ([privacy.py](../backend/app/utils/privacy.py)):** `redact_contact_info()` masks emails, phone numbers, profile links, and URLs in text previews.

---

## 3. Historical Findings Resolved vs. Genuine Remaining Risks

### 3.1 Previously Identified Findings Now Resolved
- ~~Unauthenticated `/api/history*` access~~ → **Resolved:** `/api/history*` requires `Bearer` authentication (`401`) and enforces strict `user_id` ownership; anonymous `/api/resumes/parse` calls never persist to the database.
- ~~No API rate limiting~~ → **Resolved:** `rate_limit.py` enforces per-scope sliding-window limits (`15` auth / `10` parse / `60` history per `60s`) with `429` + `Retry-After`.
- ~~Missing API `no-store` / `nosniff` headers~~ → **Resolved:** `add_api_security_headers` middleware sets `Cache-Control: no-store`, `Pragma: no-cache`, and `X-Content-Type-Options: nosniff` on `/api/*`.
- ~~Laptop / `ngrok` tunnel / external LLM exposure~~ → **Resolved:** Hosted on Render Free + Neon PostgreSQL (`?sslmode=require`), with deterministic in-process `rule-based-v1` recommendations and local ONNX FP32 embeddings.

### 3.2 Remaining Security Risks & Operational Limitations

| Severity | Finding | Code / Config Location | Impact & Practical Note |
| :--- | :--- | :--- | :--- |
| **Medium** | **Public OpenAPI / Swagger endpoints enabled** | [main.py](../backend/app/main.py), live `https://resumeai-api-gqox.onrender.com` | Verified live: `GET /docs` and `GET /openapi.json` return `HTTP 200` publicly, exposing endpoint schemas. |
| **Medium** | **No retention TTL pruning or account/bulk deletion** | [history_db.py](../backend/app/database/history_db.py), [auth.py](../backend/app/routes/auth.py) | Saved `analysis_history` rows (including filenames, which can contain a user's name) persist indefinitely until deleted individually (`DELETE /api/history/{id}`); no account-deletion endpoint exists. |
| **Medium** | **No password reset, email verification, or token revocation** | [auth.py](../backend/app/routes/auth.py), [auth_service.py](../backend/app/services/auth_service.py) | Any synthetic/test email format passes registration; issued `HS256` tokens stay valid until `exp` (`7` days default) even after client-side logout. |
| **Medium** | **Frontend bearer token stored in `localStorage`** | [api.js](../frontend/src/services/api.js) | `resumeai_auth_token` in `window.localStorage` would be readable by scripts if an XSS vulnerability were ever introduced (unlike `HttpOnly` cookies). |
| **Low–Medium** | **In-memory single-worker rate limiting & proxy header trust** | [rate_limit.py](../backend/app/utils/rate_limit.py), [render.yaml](../render.yaml) | Rate-limit counters reset on container restart/cold wake and are not shared across multiple workers; `--forwarded-allow-ips='*'` trusts `X-Forwarded-For` from Render's proxy (unsafe if exposed directly without a trusted proxy). |
| **Low** | **CORS does not restrict non-browser clients & no app-level DB encryption** | [main.py](../backend/app/main.py), [history_db.py](../backend/app/database/history_db.py) | `curl`/scripts bypass CORS; DB values rely on Neon transport TLS (`sslmode=require`) and provider storage encryption rather than application-layer column encryption. |

---

## 4. Synthetic Live Website Demonstration Checklist

Use **only synthetic PDF resumes and generic job descriptions** during public or recorded demonstrations—never upload personal candidate resumes.

1. **Verify live backend health:**
   ```bash
   curl -i https://resumeai-api-gqox.onrender.com/api/health
   ```
   Confirm `HTTP 200`, `"status": "healthy"`, `"auth": {"configured": true}`, `"database": {"status": "connected", "backend": "postgresql", "persistent": true}`, and `"recommendations": {"engine": "rule-based-v1"}` *(allow ~30–60s if Render Free was sleeping after 15 min idle)*.
2. **Verify unauthenticated history protection:**
   ```bash
   curl -i https://resumeai-api-gqox.onrender.com/api/history
   ```
   Confirm `HTTP 401`.
3. **Open the live Vercel frontend:** `https://ai-resume-analyzer-puce-omega-38.vercel.app/`
   - Confirm the sidebar reports **Connected to backend** / **System operational**.
4. **Test stateless anonymous parse:** Upload a synthetic PDF + sample JD while signed out; confirm scores and `rule-based-v1` recommendations render without creating any history entry.
5. **Test authenticated history & isolation:** Sign in with a demo account, run an analysis, confirm it appears in **Analysis History** and **Career Insights**, and optionally verify in a private window that a second demo account cannot view or delete the first account's record. Clean up any demo history items via **Delete** afterward.

---

## 5. Future Hardening Recommendations (Not Yet Implemented)

1. **Disable Public OpenAPI in Production:** Set `docs_url=None`, `redoc_url=None`, `openapi_url=None` when `is_production_env()` is `True`.
2. **Account Lifecycle & Data Retention:** Add email verification, password reset, a user delete-account / delete-all-history endpoint, and scheduled retention pruning on `analysis_history`.
3. **Token Revocation / `HttpOnly` Cookies:** Add server-side session/revocation tracking (or `HttpOnly; Secure; SameSite` cookies with CSRF protection) if moving beyond `localStorage` bearer tokens.
4. **Shared Rate Limiting & Structured Logging Redaction:** Move rate-limit counters to Redis if scaling beyond `--workers 1`, and enforce log filters so filenames and request inputs never enter log sinks.
