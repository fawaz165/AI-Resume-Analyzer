# AI Resume Analyzer & Job Matching System (ResumeAI)

A full-stack, privacy-conscious resume analysis and job-matching web application. Upload a PDF resume and paste a target job description to get canonical skill extraction, prioritized job-requirement checks (*must-have*, *nice-to-have*, and *unspecified*), semantic AI similarity via MiniLM embeddings (`all-MiniLM-L6-v2` on ONNX Runtime FP32), deterministic grounded recommendations (`rule-based-v1`), and persistent PostgreSQL/SQLite analytics.

- **Frontend URL (Vercel):** https://ai-resume-analyzer-puce-omega-38.vercel.app/
- **Backend API URL (Render Free):** https://resumeai-api-gqox.onrender.com
- **Health Endpoint:** https://resumeai-api-gqox.onrender.com/api/health
- **GitHub Repository:** https://github.com/fawaz165/AI-Resume-Analyzer

> **Current Deployed Production Architecture (`a7a6db5`):**
> The React/Vite frontend on **Vercel** connects directly to the hosted **FastAPI** backend on **Render Free (`512 MB`)** via `VITE_API_URL` (no `ngrok` tunnel, external LLM server, Ollama/DeepSeek dependency, or developer laptop required). Authentication (`scrypt` + HMAC-SHA256 bearer tokens), Analysis History, and Career Insights are enabled (`HISTORY_ENABLED=true`) and backed by **Neon PostgreSQL** (`DATABASE_URL`) in production or **SQLite** (`backend/data/resumeai.db`) for local development. Production `/api/health` reports `healthy`, `auth.configured: true`, `database.status: "connected"`, `database.persistent: true`, and `recommendations.engine: "rule-based-v1"`.

---

## Application Screenshots

> **Synthetic Demo Data:** All screenshots were captured from the live deployment using a fictional demo account (`Demo User`, `resumeai.demo@example.com`) and three synthetic, fictional resumes (`Synthetic_FullStack_Resume.pdf`, `Synthetic_Python_Resume.pdf`, `Synthetic_Backend_Resume.pdf`) analyzed against synthetic Full-Stack Developer (strong match), Python Developer (partial match), and Product Designer (weak match) job descriptions. All scores shown are unedited outputs produced by the application. No real candidate data appears.

### 1. Resume Upload & Job Description
![ResumeAI resume upload and job description screen](docs/Images/01-resume-analysis.png)
*Upload a PDF resume (up to `5 MB`) and paste a job description or load the built-in sample role.*

### 2. Analysis Results, Recommendations & Skill Gaps
![ResumeAI overall score, semantic similarity, AI recommendations, and skill gaps](docs/Images/02-analysis-results.png)
*Inspect the `40/60` hybrid score, MiniLM semantic similarity, deterministic `rule-based-v1` recommendations, and must-have vs. nice-to-have gap analysis.*

### 3. Analysis History & Career Insights

| Analysis History (`HISTORY_ENABLED=true`) | Career Insights (`HISTORY_ENABLED=true`) |
| :---: | :---: |
| ![ResumeAI saved analysis history screen](docs/Images/03-analysis-history.png) | ![ResumeAI career insights score trends and skill insights screen](docs/Images/04-career-insights.png) |
| *Browse, refresh, reopen, and delete user-scoped analysis summaries stored in Neon PostgreSQL (production) or SQLite (local).* | *Track score trends, category coverage, and recurring missing skills across saved analyses.* |

---

## Project Overview & Key Features

- **Validated PDF Parsing (`PyMuPDF`):** Checks `.pdf` extension, `5 MB` cap (`413`), `%PDF-` signature (`400`), and encryption (`422`); removes unreadable icon-font glyphs, normalizes Unicode text, and supports optional Tesseract OCR fallback.
- **Canonical Skill & Related-Evidence Extraction:** Detects **`139` canonical skills across `8` categories** (*Programming Languages*, *Frameworks & Libraries*, *AI & Machine Learning*, *Databases*, *Cloud*, *DevOps*, *Networking*, and *Design & UX*), plus adjacent skill evidence mapped separately without inflating exact scores.
- **Structured Requirement Priority Classification:** Evaluates job-description lines into **`mandatory`** (*must-have*), **`nice_to_have`**, or **`unspecified`** priority—handling section headers (`Required Skills`, `Must-have Skills`, `Essential Skills`, `Preferred Skills`, `Nice-to-have Skills`, `Optional Skills`, `Bonus Skills`), inline labels, and multiline lists while reconciling line counts cleanly with extracted requirement counts.
- **Semantic AI Matching vs. Deterministic Recommendations:**
  - **Semantic AI Matching (`all-MiniLM-L6-v2` on ONNX Runtime FP32):** Computes chunked neural text embeddings (`160`-word chunks, `30`-word overlap, `max_seq_length=256`, mean-pooled and L2-normalized) and cosine similarity (`semantic_score`), combined into `overall_score = 0.4 * match_score + 0.6 * semantic_score`. Scores are **project-specific matching indicators, not probabilities of getting hired**.
  - **Deterministic Recommendations (`rule-based-v1`):** Separate from the embedding model, generates up to `3` grounded, non-LLM action items deterministically from matched/missing skills, transferable related-skill evidence, unverified mandatory requirements, semantic alignment cues, and role-appropriate portfolio checks—without inventing skills, numbers, or calling external LLM APIs.
- **Interactive Analytics Dashboard:** Code-split React 18 UI with Recharts visualizations, contact-masked resume text preview, reconciled requirement tallies, and authenticated History / Career Insights pages.

---

## Technology Stack

| Layer | Technologies & Verified Versions |
| :--- | :--- |
| **Frontend** | React `18.3.1`, Vite `6.0.7`, Axios `1.7.9`, Recharts `2.15.0`, Lucide React `0.468.0`, CSS3 |
| **Backend** | Python `3.11` (`3.11.9` in CI/Render; `3.11.4` tested locally), FastAPI `0.165.0`, Uvicorn `0.55.0`, Pydantic `2.14.4`, PyMuPDF (`fitz`) `1.28.2`, `sqlite3` (local), `psycopg[binary]` `3.3.10` / PostgreSQL (production) |
| **Semantic AI & Recommendations** | `onnxruntime` `1.32.0`, `tokenizers` `0.23.3`, `numpy` `2.4.6` (`all-MiniLM-L6-v2` ONNX FP32), deterministic recommendation engine (`rule-based-v1`) |
| **Cloud Hosting** | Vercel static frontend (`VITE_API_URL`), Render Free web service (`resumeai-api`), Neon PostgreSQL (`DATABASE_URL`) |
| **Testing & Tooling** | `pytest` `9.2.0`, `node --test` (Node `22`), GitHub Actions CI |
| **Deployment Config** | Render Blueprint ([render.yaml](render.yaml)), Vercel config ([frontend/vercel.json](frontend/vercel.json)), optional Docker ([Dockerfile](Dockerfile)) |

---

## System Architecture & Processing Workflow

```mermaid
flowchart TD
    User["User Browser"] --> Vercel["Vercel Static Frontend (ai-resume-analyzer-puce-omega-38.vercel.app)"]
    User --> LocalUI["Local Frontend (127.0.0.1:5173)"]
    Vercel --> CloudAPI["Render Free FastAPI Backend (resumeai-api-gqox.onrender.com)"]
    LocalUI --> LocalAPI["Local FastAPI Backend (127.0.0.1:8000)"]
    CloudAPI --> PDF["PyMuPDF PDF Extraction"]
    CloudAPI --> NLP["Skills and Requirement Classifier"]
    CloudAPI --> MiniLM["ONNX FP32 MiniLM Embeddings (all-MiniLM-L6-v2)"]
    CloudAPI --> Rules["Rule-Based Recommendations (rule-based-v1)"]
    CloudAPI --> PG[("Neon PostgreSQL (DATABASE_URL)")]
    LocalAPI --> SQLite[("Local SQLite (backend/data/resumeai.db)")]
```

### Resume Processing Workflow (`POST /api/resumes/parse`)
1. **Upload & Spooling:** Client sends a PDF (`<= 5 MB`) and optional job description (`<= 5,000` chars UI / `10,000` API cap) via Axios (`300s` timeout). Starlette's `SpooledTemporaryFile` holds uploads `<= 1 MB` in memory and may spool `1–5 MB` uploads to an OS temp file until closed.
2. **PDF Text Extraction:** `PyMuPDF` decodes pages from an in-memory buffer, removes icon glyphs, normalizes Unicode, optionally runs Tesseract OCR if available, and closes all handles without writing uploads to persistent storage.
3. **Skill & Requirement Extraction:** Identifies resume and job skills (`139` catalog terms across `8` categories), related-skill evidence, and structured JD requirements (`mandatory`, `nice_to_have`, `unspecified`) along with unrecognized lines (which are excluded from scoring).
4. **Hybrid Scoring (ONNX MiniLM FP32):** Computes exact skill `match_score`, chunked `all-MiniLM-L6-v2` `semantic_score` (`160`-word chunks, `30`-word overlap), and weighted `overall_score = 0.4 * match_score + 0.6 * semantic_score`.
5. **Deterministic Recommendations (`rule-based-v1`):** Builds up to `3` grounded action items purely in-process from missing requirements/skills, related evidence, unverified bullets, and semantic score—with zero external LLM calls.
6. **Response & History:** Returns analysis JSON to React and saves user-scoped summary metadata (timestamps, scores, skill maps, recommendations—never raw PDFs, `extracted_text`, `job_description`, or `requirements`) to Neon PostgreSQL (or local SQLite) when `HISTORY_ENABLED=true` and the request is authenticated.

---

## API Endpoint Summary

| Endpoint | Purpose |
| :--- | :--- |
| `GET /` & `GET /api/health` | Backend readiness, auth config status, database persistence, and recommendation engine status (`200 OK`) |
| `POST /api/auth/register` & `POST /api/auth/login` | Account registration and sign-in issuing HMAC-SHA256 signed bearer tokens (rate-limited) |
| `GET /api/auth/me` | Returns authenticated user profile (`401` when unauthenticated) |
| `POST /api/resumes/parse` | Analyzes uploaded PDF + optional JD; saves summary under authenticated `user_id` when signed in |
| `GET /api/history` | Lists the authenticated user's saved analysis summaries (`401` unauthenticated, `403` when disabled) |
| `GET /api/history/{id}` | Retrieves one saved summary owned by the authenticated user (`404` otherwise) |
| `DELETE /api/history/{id}` | Deletes a saved record owned by the authenticated user (`404` otherwise) |
| `GET /api/history/insights` | Aggregates averages, category coverage, and recurring gaps for the authenticated user |

---

## Local Setup & Startup

Prerequisites: **Python 3.11** (`3.11.4` tested locally; `3.11.9` pinned in CI/Render) and **Node.js 22+**.

### 1. Install Dependencies & Pre-Cache ONNX Model
```powershell
# Backend (from repository root)
cd backend
python -m venv venv
.\venv\Scripts\python.exe -m pip install --upgrade pip
.\venv\Scripts\python.exe -m pip install -r requirements-lock.txt
# Optional test dependencies (pytest):
.\venv\Scripts\python.exe -m pip install -r requirements-dev-lock.txt
# Pre-cache all-MiniLM-L6-v2 ONNX FP32 weights + tokenizer.json into backend/.onnx-cache/
.\venv\Scripts\python.exe -c "from app.services.job_matcher import ensure_onnx_model_files; ensure_onnx_model_files()"

# Frontend (from repository root)
cd ..\frontend
npm install
Copy-Item .env.example .env
```

### 2. Run Locally (Two Terminals)
```powershell
# Terminal 1 — FastAPI backend (uses local SQLite backend/data/resumeai.db when DATABASE_URL is unset)
cd backend
.\venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# Terminal 2 — Vite dev server (http://127.0.0.1:5173)
cd frontend
npm run dev
```

*(Windows convenience launcher: [start_project.bat](start_project.bat) at the repository root provides a menu to start/stop both local servers without any tunnel; see [docs/PROJECT_DOCUMENTATION.md](docs/PROJECT_DOCUMENTATION.md#13-local-development-launcher).)*

For production deployment configuration on **Render Free + Neon PostgreSQL + Vercel**, see **[DEPLOYMENT.md](DEPLOYMENT.md)** (and **[DEPLOYMENT-CLOUD-RUN-PREP.md](DEPLOYMENT-CLOUD-RUN-PREP.md)** for the optional undeployed Google Cloud Run Docker reference).

---

## Automated Testing & CI Results

Automated tests run offline with deterministic embedding test doubles and isolated temporary SQLite / mocked PostgreSQL adapters:

| Verification Check | Command | Latest Verified Result |
| :--- | :--- | :--- |
| **Backend Suite (`pytest`)** | `.\venv\Scripts\python.exe -m pytest tests` (in `backend/`) | **159 passed, 1 skipped** (`RESUMEAI_LOCAL_RESUME` test skipped when unset) |
| **Frontend Unit Tests** | `npm test` (in `frontend/`) | **38 passed, 0 failed** |
| **Frontend Production Build** | `npm run build` (in `frontend/`) | **Passed** (`vite build`, `2061` modules, zero errors) |
| **GitHub Actions CI (`main`)** | `.github/workflows/ci.yml` (`ubuntu-24.04`, Node `22`) | **Success** — Run #15 (`49351374639`) on commit `a7a6db5` (`Backend Tests` + `Frontend Tests and Build`) |

---

## Privacy, Security & Hosting Limitations

- **Transient Upload Handling vs. Persistent Storage:** Uploaded PDFs are read by `PyMuPDF` from memory streams and never saved to persistent application storage or SQLite/PostgreSQL. Because FastAPI/Starlette uses `SpooledTemporaryFile` (`1 MB` threshold), uploads between `1 MB` and `5 MB` may briefly spool to an OS temp file during request parsing before being closed and deleted.
- **Authentication & Per-User Data Isolation:** User accounts authenticate via salted `scrypt` password hashes and custom HMAC-SHA256 signed bearer tokens (`AUTH_SECRET_KEY`, minimum `32` chars in production). All `/api/history*` endpoints require authentication (`401` otherwise) and filter/delete strictly by `user_id`. Anonymous resume parses run statelessly and never write to the database.
- **Rate Limiting & Security Headers:** Sliding-window rate limits (`RATE_LIMIT_AUTH_MAX`, `RATE_LIMIT_PARSE_MAX`, `RATE_LIMIT_HISTORY_MAX`) return `429` with `Retry-After` when exceeded, and `/api/*` responses include `Cache-Control: no-store`, `Pragma: no-cache`, and `X-Content-Type-Options: nosniff`.
- **History & Database Persistence:** `analysis_history` never stores uploaded PDF bytes, `extracted_text`, `job_description`, or `_NOT_SAVED_TO_HISTORY` (`requirements`)—only user-scoped filenames, timestamps, counts, scores, skill maps, and recommendations. Production uses **Neon PostgreSQL** (`DATABASE_URL`); local development defaults to SQLite (`backend/data/resumeai.db`).
- **Contact Redaction Utility:** [privacy.py](backend/app/utils/privacy.py) (`redact_contact_info`) masks emails, phone numbers, URLs, and profile links in preview/helper contexts.
- **Render Free Cold-Start & Free-Tier Limits:** Render's `free` web service (`512 MB` RAM, shared CPU, `750` free instance-hours/month) **spins down after 15 minutes of inactivity**. The first request after idle triggers a cold wake (~30–60 seconds on Render's shared infrastructure, plus ~1–3s if Neon auto-suspended after 5 minutes idle).
- **Single-Worker In-Memory Rate Limiter & Auth Scope:** Rate limiting is enforced in-memory per Python worker process (`--workers 1`), and self-service password reset, email verification, and database retention TTLs are not yet implemented.
- **OCR & Matching Bounds:** Scanned image-only PDFs return HTTP `422` unless Tesseract OCR is installed; scoring is a matching heuristic based on the `139`-skill catalog and MiniLM cosine similarity, not a hiring prediction.

---

## Detailed Documentation

- [Technical Project Documentation](docs/PROJECT_DOCUMENTATION.md) — module map, ONNX pipeline, scoring formulas, priority classifier, and test coverage
- [Deployment Guide](DEPLOYMENT.md) — live Vercel + Render Free + Neon PostgreSQL deployment, benchmarks, and verification steps
- [Security Audit & Secure Demo Plan](docs/SECURE_DEMO_PLAN.md) — current security posture, implemented controls, remaining risks, and synthetic demo checklist
- [Cloud Run Alternative Prep (Undeployed)](DEPLOYMENT-CLOUD-RUN-PREP.md) — optional Docker / Google Cloud Run reference (requires GCP billing account; not active)

## License

All rights reserved by the repository author until a license file is added.
