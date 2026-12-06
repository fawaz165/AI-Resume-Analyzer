# Security Audit & Secure Demonstration Plan

> **Security Posture:** ResumeAI includes foundational input validation, PII redaction before LLM inference, parameterized SQLite queries, and a `HISTORY_ENABLED=false` switch for public hosts. **It is not yet hardened for unauthenticated public production traffic.** Nothing has been deployed live from this repository.

---

## 1. Current Security Audit (Verified Against Code)

### 1.1 Controls Already Implemented
- **History Kill-Switch:** `HISTORY_ENABLED=false` (set in [render.yaml](../render.yaml)) skips SQLite writes and forces `/api/history*` routes to return HTTP `403` ([history.py](../backend/app/routes/history.py)).
- **Upload & Input Validation:** [resume_parser.py](../backend/app/services/resume_parser.py) saves no uploads to persistent disk storage (Starlette `SpooledTemporaryFile` keeps uploads in memory up to `1 MB` and may temporarily spool larger uploads up to `5 MB` to an OS temp file until closed), enforces `.pdf` suffix, `5 MB` max size (`413`), `%PDF-` magic bytes (`400`), encrypted PDF rejection (`422`), and generic error messages. [resumes.py](../backend/app/routes/resumes.py) rejects job descriptions over `MAX_JOB_DESCRIPTION_CHARS` (`10000` default -> `422`).
- **Pre-LLM Redaction & Serialization:** [privacy.py](../backend/app/utils/privacy.py) masks emails, phones, profile URLs, and generic URLs; [recommendation_service.py](../backend/app/services/recommendation_service.py) strips heuristic first-line candidate names and serializes Ollama requests via `_ollama_lock`.
- **SQLite Scoping & Parameterization:** [history_db.py](../backend/app/database/history_db.py) uses `?`-parameterized queries and omits PDF bytes, `extracted_text`, `job_description`, and JD-quoting `requirements` (`_NOT_SAVED_TO_HISTORY`).
- **CORS & Static Headers:** [main.py](../backend/app/main.py) disables cross-origin credentials (`allow_credentials=False`) and restricts origins to `CORS_ORIGINS` when set; [render.yaml](../render.yaml) sets `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, and `Referrer-Policy` on the static site.

### 1.2 Actual Security Risks Identified

| Severity | Finding | Code / Config Location | Impact |
| :--- | :--- | :--- | :--- |
| **Critical** *(when history enabled)* | **No authentication or per-user ownership** | [history.py](../backend/app/routes/history.py), [history_db.py](../backend/app/database/history_db.py) | If `HISTORY_ENABLED=true` on a shared host, any caller can list all saved filenames/scores/recommendations and delete any record. |
| **High** | **No rate limiting or concurrency cap** | [resumes.py](../backend/app/routes/resumes.py) | Anyone can submit repeated `POST /api/resumes/parse` calls, exhausting CPU/RAM on MiniLM embeddings and queuing behind `_ollama_lock`. |
| **High** *(if deployed)* | **Unauthenticated Ollama container + `:latest` tag** | [deploy/ollama/Dockerfile](../deploy/ollama/Dockerfile) | `ollama/ollama:latest` is unpinned and Ollama has no auth; exposing port `11434` publicly instead of a private network would grant open LLM access. |
| **Medium** | **Public OpenAPI docs & missing API response headers** | [main.py](../backend/app/main.py), [render.yaml](../render.yaml) | `/docs` and `/openapi.json` are always enabled; `resumeai-api` lacks `Cache-Control: no-store` and `X-Content-Type-Options` headers on API responses. |
| **Medium** | **Unencrypted SQLite & in-memory cache retention** | [history_db.py](../backend/app/database/history_db.py), [resumes.py](../backend/app/routes/resumes.py) | `analysis_history` has no automatic retention expiry or app-level encryption (filenames and recommendations can hold personal info); `_analysis_cache` retains up to `8` payloads for `600s`. |
| **Low** | **CORS does not stop non-browser callers & proxy header trust** | [main.py](../backend/app/main.py), [render.yaml](../render.yaml) | `curl`/scripts bypass CORS, and `--forwarded-allow-ips='*'` trusts forwarded headers if the backend is reachable directly outside Render's proxy. |

---

## 2. Recommended Target Architecture

```mermaid
flowchart TD
    User["User Browser (HTTPS Only)"] --> Static["Static Frontend (Security Headers)"]
    User --> Proxy["API Gateway or Reverse Proxy (Auth and Rate Limit)"]
    Proxy --> API["FastAPI Backend (CORS_ORIGINS and No-Store)"]
    API --> Parser["Transient PDF and Requirement Pipeline"]
    API --> Ollama["Private Ollama Service (Internal Network Only)"]
    API --> DB[("Scoped SQLite DB (owner_id and Retention TTL)")]
```

- **Keep `HISTORY_ENABLED=false`** until authentication and per-user `owner_id` filtering are implemented.
- **Keep Ollama private** (`127.0.0.1:11434` locally or Render Private Service with firewall isolation; never assign a public URL).

---

## 3. Minimal Synthetic Demo Plan (Safe Local / Controlled Demo)

Run demonstrations solely with **synthetic PDFs and generic job descriptions**—never with personal resumes or your local `backend/data/resumeai.db`.

### Demo Setup Steps (Stateless Mode)
1. **Create a temporary directory** outside the repository for demo DB isolation (never write demo data to `backend/data/resumeai.db`):
   ```powershell
   $env:HISTORY_ENABLED = "false"
   $env:DISABLE_MODEL_PRELOAD = "0"
   $env:CORS_ORIGINS = "http://127.0.0.1:5173"
   $env:OLLAMA_BASE_URL = "http://127.0.0.1:11434"
   ```
2. **Start backend and frontend locally** on loopback interfaces (`127.0.0.1:8000` and `127.0.0.1:5173`) using the locked dependencies (`backend/requirements-torch-cpu.txt` + `backend/requirements-lock.txt`).
3. **Prepare synthetic test inputs:** Generate a small synthetic PDF (e.g., `"Alex Sample — Python, FastAPI, PostgreSQL, Docker"`) and use the built-in `"Try a sample"` Product Designer JD or synthetic developer JDs.
4. **If demonstrating History & Insights:** Enable `HISTORY_ENABLED="true"` **only** with `RESUMEAI_DB_PATH` pointed to a disposable temporary path (for example `$env:TEMP\demo_resumeai.db`), pre-seeded strictly with fictional filenames (`Sample_Resume.pdf`), and delete the temp file immediately afterward.

### Pre-Demo Security Verification Checklist
- `GET /api/health` returns `200` (`"status": "healthy"`).
- `GET /api/history` returns `403` (`"Analysis history is disabled on this server."`) when `HISTORY_ENABLED=false`.
- `POST /api/resumes/parse` rejects JDs exceeding `10,000` chars (`422`) and files over `5 MB` (`413`).
- Uploaded synthetic PDFs leave zero files in `backend/data/` when `HISTORY_ENABLED=false`.
- Confirm `ollama` listens only on `127.0.0.1:11434` (`ollama ps`) and is not exposed on `0.0.0.0` outside a private container network.

---

## 4. Production Hardening Roadmap

### 4.1 Mandatory Before Any Public Production Deployment
1. **Authentication & Session Control:** Require verified user tokens (OAuth/OIDC or JWT via reverse proxy/gateway) on `/api/resumes/parse` and `/api/history*` (keeping `HISTORY_ENABLED=false` until complete).
2. **Per-User History Isolation:** Add an `owner_id` column and index to `analysis_history`, scoping `list`, `insights`, `get`, and `delete` queries to the authenticated caller.
3. **API Rate Limiting & Queue Bounds:** Enforce per-IP/per-user limits (e.g., max `5–10` analysis requests per minute at Nginx/Cloudflare/SlowAPI) and bound concurrent requests waiting on `_ollama_lock` so callers fail fast with `429`/`503` instead of exhausting memory.
4. **Data Retention & Deletion:** Add scheduled pruning (e.g., 30-day TTL on `analysis_history` rows) plus a `"Delete all my history"` endpoint and clear privacy disclosure.
5. **Private Ollama & Pinned Container Image:** Pin `deploy/ollama/Dockerfile` to a specific Ollama version tag/digest instead of `:latest` and deploy strictly on an isolated private network.
6. **API Security Headers & Cache Control:** Return `Cache-Control: no-store` and `X-Content-Type-Options: nosniff` on API responses carrying `extracted_text` or analysis summaries, and disable `/docs` / `/openapi.json` in production (`docs_url=None, redoc_url=None`).

### 4.2 Optional Improvements
- **Structured Logging Guardrails:** Enforce a logging formatter/filter guaranteeing request bodies, `extracted_text`, `job_description`, and filenames are never emitted to application logs (`resumeai.timing` already logs metrics only).
- **Proxy Header Restriction:** Replace `--forwarded-allow-ips='*'` with trusted internal proxy CIDR ranges if running behind a self-managed reverse proxy.
- **Database Volume Encryption:** Use encrypted-at-rest managed disk volumes (Render Persistent Disks provide provider-level volume encryption) or SQLCipher if compliance requires application-layer encryption.

---

## 5. Proposed Code Changes (Not Applied)

No application source code was modified in preparing this plan. Before moving past local/controlled demos to public production, apply:

1. **`backend/app/main.py`:** Add security-header middleware (`Cache-Control: no-store`, `X-Content-Type-Options: nosniff`), gate OpenAPI docs behind an `ENABLE_API_DOCS` flag, and add rate-limiting middleware (e.g., `slowapi` or ASGI token-bucket limiter on `/api/resumes/parse`).
2. **`backend/app/database/history_db.py` & `backend/app/routes/history.py`:** Add `owner_id TEXT NOT NULL`, migration/constraint logic, retention purge helper (`delete_expired_records`), and an auth dependency inspecting the verified user identity.
3. **`deploy/ollama/Dockerfile`:** Pin `FROM ollama/ollama:<specific-version>` instead of `latest`.
