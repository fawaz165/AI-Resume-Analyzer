# Security Audit & Secure Demonstration Plan

> **Security Posture:** ResumeAI includes foundational input validation, PII redaction before LLM inference, parameterized SQLite queries, exact-origin CORS (`allow_credentials=False`), and `HISTORY_ENABLED=false` for public/demo launches. **The public demo is NOT production-secure**—it lacks user authentication and API rate limiting.

---

## 1. Current Live Demo vs. Prepared Cloud Config

- **Active Public Demo Architecture:**
  - **Frontend:** React + Vite deployed on **Vercel** (`https://ai-resume-analyzer-puce-omega-38.vercel.app/`).
  - **Backend & AI:** Local FastAPI (`127.0.0.1:8000`), MiniLM embeddings (`all-MiniLM-L6-v2`), Ollama (`deepseek-r1:1.5b`), and Vite dev server (`127.0.0.1:5173`) running on the developer's Windows laptop, started manually via [start_resumeai.bat](../start_resumeai.bat) -> [resumeai_autostart.ps1](../resumeai_autostart.ps1) (no automatic Windows startup).
  - **Public Tunnel:** Persistent free `ngrok` static domain `negation-cotton-drew.ngrok-free.dev` forwarding `https://negation-cotton-drew.ngrok-free.dev` -> `http://127.0.0.1:8000`. **The developer's laptop must be powered on, awake, and online for public Vercel requests to succeed.**
  - **Disabled History:** `HISTORY_ENABLED=false` is enforced on manual public demo launches so `/api/history*` returns HTTP `403`.
- **Prepared (Not Deployed) Render Blueprint:** [render.yaml](../render.yaml) and [deploy/ollama/Dockerfile](../deploy/ollama/Dockerfile) define a cloud deployment layout (`HISTORY_ENABLED=false` default) but are **not** deployed live.

---

## 2. Security Audit (Verified Against Code)

### 2.1 Controls Already Implemented
- **History Kill-Switch:** `HISTORY_ENABLED=false` (set in `start_resumeai.bat` / `resumeai_autostart.ps1`, `start_project.bat`, `start_public_demo.bat`, and [render.yaml](../render.yaml)) skips SQLite writes and forces `/api/history*` to return HTTP `403` ([history.py](../backend/app/routes/history.py)).
- **Upload & Input Validation:** [resume_parser.py](../backend/app/services/resume_parser.py) saves no uploads to persistent disk storage (Starlette `SpooledTemporaryFile` keeps uploads in memory up to `1 MB` and may temporarily spool `1–5 MB` uploads to an OS temp file until closed), enforces `.pdf` suffix, `5 MB` max size (`413`), `%PDF-` magic bytes (`400`), encrypted PDF rejection (`422`), and generic error messages. [resumes.py](../backend/app/routes/resumes.py) rejects job descriptions over `MAX_JOB_DESCRIPTION_CHARS` (`10000` default -> `422`).
- **Pre-LLM Redaction & Serialization:** [privacy.py](../backend/app/utils/privacy.py) masks emails, phones, profile URLs, and generic URLs; [recommendation_service.py](../backend/app/services/recommendation_service.py) strips heuristic first-line candidate names and serializes Ollama requests via `_ollama_lock`.
- **SQLite Scoping & Parameterization:** [history_db.py](../backend/app/database/history_db.py) uses `?`-parameterized queries and omits PDF bytes, `extracted_text`, `job_description`, and JD-quoting `requirements` (`_NOT_SAVED_TO_HISTORY`).
- **CORS & Static Headers:** [main.py](../backend/app/main.py) disables cross-origin credentials (`allow_credentials=False`), restricts methods and headers (`Accept`, `Content-Type`, `ngrok-skip-browser-warning`), and enforces exact allowed origins (`CORS_ORIGINS` = Vercel + localhost Vite origins, no `*` wildcard).

### 2.2 Actual Security Risks Identified

| Severity | Finding | Code / Config Location | Impact |
| :--- | :--- | :--- | :--- |
| **Critical** *(if history enabled)* | **No authentication or per-user ownership** | [history.py](../backend/app/routes/history.py), [history_db.py](../backend/app/database/history_db.py) | If `HISTORY_ENABLED=true` on a shared host, any caller can list saved filenames/scores/recommendations and delete records. Must remain `false` publicly. |
| **High** | **No rate limiting or concurrency cap** | [resumes.py](../backend/app/routes/resumes.py) | Unthrottled `POST /api/resumes/parse` calls can saturate CPU/RAM via MiniLM and queue behind `_ollama_lock` across the `ngrok` tunnel. |
| **High** *(if containerized Ollama deployed)* | **Unauthenticated Ollama container + `:latest` tag** | [deploy/ollama/Dockerfile](../deploy/ollama/Dockerfile) | `ollama/ollama:latest` is unpinned and Ollama has no built-in auth; port `11434` must never be exposed publicly. |
| **Medium** | **Public OpenAPI docs & missing API response headers** | [main.py](../backend/app/main.py), [render.yaml](../render.yaml) | `/docs` and `/openapi.json` remain enabled; API responses lack `Cache-Control: no-store` and `X-Content-Type-Options: nosniff`. |
| **Medium** | **Unencrypted SQLite & in-memory cache retention** | [history_db.py](../backend/app/database/history_db.py), [resumes.py](../backend/app/routes/resumes.py) | Local `analysis_history` has no TTL expiry or app-level encryption (filenames and recommendations can hold personal info); `_analysis_cache` retains up to `8` payloads for `600s`. |
| **Low** | **CORS does not stop non-browser callers & proxy header trust** | [main.py](../backend/app/main.py), [render.yaml](../render.yaml) | `curl`/scripts bypass CORS, and `--forwarded-allow-ips='*'` trusts forwarded headers if deployed outside a trusted proxy. |

---

## 3. Recommended Target Production Architecture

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
- **Keep Ollama private** (`127.0.0.1:11434` locally or Render Private Service with firewall isolation; never expose port `11434` publicly).

---

## 4. Minimal Synthetic Demo Checklist

Run public or recorded demonstrations solely with **synthetic PDFs and generic job descriptions**—never with personal resumes or your local `backend/data/resumeai.db`.

1. Launch manually via **[start_resumeai.bat](../start_resumeai.bat)** (`HISTORY_ENABLED=false`, `127.0.0.1:8000` + `127.0.0.1:5173` + `ngrok` domain `negation-cotton-drew.ngrok-free.dev`).
2. Verify `GET /api/health` returns `200` (`"status": "healthy"`).
3. Verify `GET /api/history` returns `403` (`"Analysis history is disabled on this server."`).
4. Verify uploaded synthetic PDFs leave zero files in `backend/data/` while `HISTORY_ENABLED=false`.
5. Keep Ollama bound to loopback (`127.0.0.1:11434`), and close/shut down normally after demos.

---

## 5. Production Hardening Roadmap (Not Applied)

### 5.1 Mandatory Before Public Production Deployment
1. **Authentication & Session Control:** Require verified user tokens (OAuth/OIDC or JWT via reverse proxy/gateway) on `/api/resumes/parse` and `/api/history*`.
2. **Per-User History Isolation:** Add an `owner_id` column and index to `analysis_history`, scoping `list`, `insights`, `get`, and `delete` queries to the caller.
3. **API Rate Limiting & Queue Bounds:** Enforce per-IP/per-user limits (e.g., `5–10` parse calls/min) and bound waiting requests on `_ollama_lock` (`429`/`503`).
4. **Data Retention & Deletion:** Add scheduled pruning (e.g., 30-day TTL on `analysis_history`) and a user delete-all endpoint.
5. **Private Ollama & Pinned Container Image:** Pin [deploy/ollama/Dockerfile](../deploy/ollama/Dockerfile) to a specific version tag/digest instead of `:latest`.
6. **API Security Headers & Cache Control:** Add `Cache-Control: no-store` and `X-Content-Type-Options: nosniff` to API responses and disable `/docs` / `/openapi.json` in production.

### 5.2 Optional Improvements
- **Structured Logging Guardrails:** Enforce a logging filter ensuring request bodies, filenames, `extracted_text`, and `job_description` never enter logs.
- **Proxy Header Restriction:** [render.yaml](../render.yaml) uses `--forwarded-allow-ips='*'` because Render proxy IPs are not specified in this repository. Only use `'*'` when the backend is reachable exclusively through a trusted reverse proxy; otherwise restrict `--forwarded-allow-ips` to known trusted proxy CIDRs or omit it so Uvicorn keeps its `127.0.0.1` default.
- **Database Encryption at Rest:** Use encrypted-at-rest volumes or SQLCipher if compliance requires application-layer encryption.
