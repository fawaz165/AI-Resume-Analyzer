# AI Resume Analyzer & Job Matching System (ResumeAI)

A full-stack, privacy-conscious resume analysis and job-matching web application. Upload a PDF resume and paste a target job description to get canonical skill extraction, prioritized job-requirement checks (*must-have*, *nice-to-have*, and *unspecified*), semantic similarity via MiniLM embeddings (`all-MiniLM-L6-v2`), optional grounded recommendations via Ollama (`deepseek-r1:1.5b`), and persistent SQLite/PostgreSQL analytics.

- **Frontend URL (Vercel):** https://ai-resume-analyzer-puce-omega-38.vercel.app/
- **GitHub Repository:** https://github.com/fawaz165/AI-Resume-Analyzer

> **Production Deployment Architecture:**
> The React/Vite frontend on **Vercel** connects directly to the hosted **FastAPI** backend via `VITE_API_URL` (no `ngrok` tunnel or developer laptop required). Analysis History and Career Insights are enabled (`HISTORY_ENABLED=true`) and backed by **PostgreSQL** (`DATABASE_URL`) in production or **SQLite** (`backend/data/resumeai.db`) for local development. Render Blueprint configs ([render.yaml](render.yaml), [DEPLOYMENT.md](DEPLOYMENT.md)) configure `resumeai-api` + `resumeai-db`; see [DEPLOYMENT.md](DEPLOYMENT.md) for deployment and verification steps.

---

## Application Screenshots

All screenshots use synthetic/generic demo data rather than personal candidate resumes.

### 1. Resume Upload & Job Description
![ResumeAI resume upload and job description screen](docs/Images/01-resume-analysis.png)
*Upload a PDF resume (up to `5 MB`) and paste a job description or load the built-in sample role.*

### 2. Analysis Results, Recommendations & Skill Gaps
![ResumeAI overall score, semantic similarity, AI recommendations, and skill gaps](docs/Images/02-analysis-results.png)
*Inspect the `40/60` hybrid score, MiniLM semantic similarity, validated `deepseek-r1:1.5b` recommendations, and must-have vs. nice-to-have gap analysis.*

### 3. Analysis History & Career Insights

| Analysis History (`HISTORY_ENABLED=true`) | Career Insights (`HISTORY_ENABLED=true`) |
| :---: | :---: |
| ![ResumeAI saved analysis history screen](docs/Images/03-analysis-history.png) | ![ResumeAI career insights score trends and skill insights screen](docs/Images/04-career-insights.png) |
| *Browse, refresh, reopen, and delete saved analysis summaries stored in PostgreSQL (production) or SQLite (local).* | *Track score trends, category coverage, and recurring missing skills across saved analyses.* |

---

## Project Overview & Key Features

- **Validated PDF Parsing (`PyMuPDF`):** Checks `.pdf` extension, `5 MB` cap (`413`), `%PDF-` signature (`400`), and encryption (`422`); removes unreadable icon-font glyphs, normalizes Unicode text, and supports optional Tesseract OCR fallback.
- **Canonical Skill & Related-Evidence Extraction:** Detects **`139` canonical skills across `8` categories** (*Programming Languages*, *Frameworks & Libraries*, *AI & Machine Learning*, *Databases*, *Cloud*, *DevOps*, *Networking*, and *Design & UX*), plus adjacent skill evidence mapped separately without inflating exact scores.
- **Structured Requirement Priority Classification:** Evaluates job-description lines into **`mandatory`** (*must-have*), **`nice_to_have`**, or **`unspecified`** priority—handling section headers (`Required Skills`, `Must-have Skills`, `Essential Skills`, `Preferred Skills`, `Nice-to-have Skills`, `Optional Skills`, `Bonus Skills`), inline labels, and multiline lists while reconciling line counts cleanly with extracted requirement counts.
- **Hybrid Scoring (`0.4` Exact + `0.6` Semantic):** Combines deterministic skill coverage (`match_score`) with chunked `sentence-transformers/all-MiniLM-L6-v2` cosine similarity (`semantic_score`). Scores are **project-specific matching indicators, not probabilities of getting hired**.
- **Grounded Local LLM Recommendations (`deepseek-r1:1.5b`):** Runs up to `2` validated attempts in the demo launcher (`OLLAMA_THINK=true`, `OLLAMA_NUM_PREDICT=1024`, `120s` budget) with strict filtering for incomplete lines, `<think>` tags, prompt echoes, missing-skill claims, invented numbers, and duplicates—returning honest partial results (`1–2` items) rather than fabricated filler.
- **Interactive Analytics Dashboard:** Code-split React 18 UI with Recharts visualizations, contact-masked resume text preview, reconciled requirement tallies, and optional local SQLite persistence (`backend/data/resumeai.db`).

---

## Technology Stack

| Layer | Technologies |
| :--- | :--- |
| **Frontend** | React 18, Vite 6, Axios, Recharts, Lucide React, CSS3 |
| **Backend** | Python 3.11 (`3.11.9` in CI/Render; `3.11.4` tested locally), FastAPI, Uvicorn, Pydantic, PyMuPDF (`fitz`), `sqlite3` (local), `psycopg` / PostgreSQL (production) |
| **AI & ML** | `sentence-transformers` (`all-MiniLM-L6-v2`), `scikit-learn`, optional Ollama (`deepseek-r1:1.5b`) |
| **Cloud Hosting** | Vercel static frontend (`VITE_API_URL`), Render FastAPI web service (`resumeai-api`) + Managed PostgreSQL (`resumeai-db`) |
| **Testing & Tooling** | `pytest`, `httpx2`, `node --test`, GitHub Actions CI |
| **Deployment Config** | Render Blueprint ([render.yaml](render.yaml)), Vercel config ([frontend/vercel.json](frontend/vercel.json)), Ollama Dockerfile ([deploy/ollama/Dockerfile](deploy/ollama/Dockerfile)) |

---

## System Architecture & Processing Workflow

```mermaid
flowchart TD
    User["User Browser"] --> Vercel["Vercel Static Frontend (VITE_API_URL)"]
    User --> LocalUI["Local Frontend (127.0.0.1:5173)"]
    Vercel --> CloudAPI["Hosted FastAPI Backend (Render)"]
    LocalUI --> LocalAPI["Local FastAPI Backend (127.0.0.1:8000)"]
    CloudAPI --> PDF["PyMuPDF PDF Extraction"]
    CloudAPI --> NLP["Skills and Requirement Classifier"]
    CloudAPI --> MiniLM["MiniLM Embeddings (all-MiniLM-L6-v2)"]
    CloudAPI --> LLM["Optional Ollama Service (OLLAMA_BASE_URL)"]
    CloudAPI --> PG[("Managed PostgreSQL (DATABASE_URL)")]
    LocalAPI --> SQLite[("Local SQLite (backend/data/resumeai.db)")]
```

### Resume Processing Workflow (`POST /api/resumes/parse`)
1. **Upload & Spooling:** Client sends a PDF (`<= 5 MB`) and optional job description (`<= 5,000` chars UI / `10,000` API cap) via Axios (`300s` timeout). Starlette's `SpooledTemporaryFile` holds uploads `<= 1 MB` in memory and may spool `1–5 MB` uploads to a temp OS file until closed.
2. **PDF Text Extraction:** `PyMuPDF` decodes pages from an in-memory buffer, removes icon glyphs, normalizes Unicode, optionally runs Tesseract OCR if available, and closes all handles without writing uploads to persistent storage.
3. **Skill & Requirement Extraction:** Identifies resume and job skills (`139` catalog terms), related-skill evidence, and structured JD requirements (`mandatory`, `nice_to_have`, `unspecified`) along with unrecognized lines (which are excluded from scoring).
4. **Hybrid Scoring:** Computes `match_score`, chunked `all-MiniLM-L6-v2` `semantic_score` (`160`-word chunks, `30`-word overlap), and weighted `overall_score = 0.4 * match_score + 0.6 * semantic_score`.
5. **PII Redaction & Recommendations:** Masks emails, phone numbers, URLs, profile links, and heuristic first-line names before calling Ollama (`OLLAMA_BASE_URL`, when configured), then filters generated bullets for grounding and factual consistency. When Ollama is unconfigured or unavailable, recommendations degrade gracefully (`available: false`).
6. **Response & History:** Returns analysis JSON to React and saves summary metadata (timestamps, scores, skill maps, recommendations—never raw PDFs or resume/JD text) to PostgreSQL or SQLite when `HISTORY_ENABLED=true`.

---

## API Endpoint Summary

| Endpoint | Purpose |
| :--- | :--- |
| `GET /` & `GET /api/health` | Backend readiness, auth config status, database persistence, and AI config status (`200 OK`) |
| `POST /api/auth/register` & `POST /api/auth/login` | Account registration and sign-in issuing HMAC-SHA256 bearer tokens (rate-limited) |
| `GET /api/auth/me` | Returns authenticated user profile (`401` when unauthenticated) |
| `POST /api/resumes/parse` | Analyzes uploaded PDF + optional JD; saves summary under authenticated `user_id` when signed in |
| `GET /api/history` | Lists the authenticated user's saved analysis summaries (`401` unauthenticated, `403` when disabled) |
| `GET /api/history/{id}` | Retrieves one saved summary owned by the authenticated user (`404` otherwise) |
| `DELETE /api/history/{id}` | Deletes a saved record owned by the authenticated user (`404` otherwise) |
| `GET /api/history/insights` | Aggregates averages, category coverage, and recurring gaps for the authenticated user |

---

## Local Setup & Cloud Deployment

For production deployment to **Render (FastAPI + PostgreSQL)** and **Vercel (React/Vite)**—including required environment variables, database configuration, Ollama hosting requirements, and smoke-test verification—see **[DEPLOYMENT.md](DEPLOYMENT.md)**.

### Local Development CLI Setup
Prerequisites: **Python 3.11** (`3.11.4` tested locally; `3.11.9` pinned in CI/Render), **Node.js 22+**, and optionally **[Ollama](https://ollama.com/)** for local LLM recommendations.

```powershell
# Backend (from repository root)
cd backend
python -m venv venv
.\venv\Scripts\python.exe -m pip install --upgrade pip
.\venv\Scripts\pip install --index-url https://download.pytorch.org/whl/cpu -r requirements-torch-cpu.txt
.\venv\Scripts\pip install -r requirements-lock.txt
# Optional test deps: .\venv\Scripts\pip install -r requirements-dev-lock.txt
ollama pull deepseek-r1:1.5b
.\venv\Scripts\python.exe -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('all-MiniLM-L6-v2')"

# Frontend (from repository root)
cd ..\frontend
npm install
Copy-Item .env.example .env
```

---

## Automated Testing Results

Automated tests run offline with deterministic model doubles and isolated temporary databases:

| Verification Check | Command | Latest Verified Result |
| :--- | :--- | :--- |
| **Backend Suite (`pytest`)** | `.\venv\Scripts\python.exe -m pytest -q` (in `backend/`) | **202 passed, 1 skipped** (optional `RESUMEAI_LOCAL_RESUME` test skipped when unset) |
| **Frontend Unit Tests** | `npm test` (in `frontend/`) | **38 passed, 0 failed** |
| **Frontend Production Build** | `npm run build` (in `frontend/`) | **Passed** (`vite build`, `2061` modules, zero errors) |
| **GitHub Actions CI (`main`)** | `.github/workflows/ci.yml` (`ubuntu-24.04`, Node `22`) | Runs backend `pytest`, frontend `npm test`, and `npm run build` |

---

## Privacy & Security Considerations

- **Transient Upload Handling vs. Persistent Storage:** Uploaded PDFs are read by `PyMuPDF` from memory streams and never saved to persistent application storage or SQLite. Because FastAPI/Starlette uses `SpooledTemporaryFile` (`1 MB` threshold), uploads between `1 MB` and `5 MB` may briefly spool to an OS temp file during request parsing before being closed and deleted.
- **Authentication & Per-User Data Isolation:** User accounts authenticate via salted `scrypt` password hashes and HMAC-SHA256 bearer tokens (`AUTH_SECRET_KEY`, minimum 32 chars in production). All `/api/history*` endpoints require authentication (`401` otherwise) and filter/delete strictly by `user_id`. Anonymous resume parses run statelessly and never write to the database.
- **Rate Limiting & Security Headers:** Sliding-window rate limits (`RATE_LIMIT_AUTH_MAX`, `RATE_LIMIT_PARSE_MAX`, `RATE_LIMIT_HISTORY_MAX`) return `429` with `Retry-After` when exceeded, and `/api/*` responses include `Cache-Control: no-store`, `Pragma: no-cache`, and `X-Content-Type-Options: nosniff`.
- **History & Database Persistence:** `analysis_history` never stores uploaded PDF bytes, extracted resume text, full JDs, or quoted JD lines—only user-scoped filenames, timestamps, counts, scores, skill maps, and recommendations. Production deployments use PostgreSQL (`DATABASE_URL`) with `HISTORY_ENABLED=true`; local development defaults to SQLite (`backend/data/resumeai.db`).
- **Pre-LLM Redaction:** Emails, phone numbers, URLs, profile links, and heuristic first-line candidate names are masked before text is sent to Ollama.

---

## Known Limitations & Planned Improvements

- **Optional Cloud LLM Hosting:** `deepseek-r1:1.5b` requires a separate Ollama host (`deploy/ollama/`, 2–4 GB RAM + 5 GB disk). When `OLLAMA_BASE_URL` is unconfigured or unavailable, recommendations degrade gracefully (`available: false`) without affecting matching, scoring, or history.
- **Single-Worker In-Memory Rate Limiter & Auth Scope:** Rate limiting is enforced in-memory per process; multi-worker deployments should add Redis-backed rate limiting or reverse-proxy throttling. Self-service password reset and email verification are not yet included.
- **OCR & Matching Bounds:** Scanned image-only PDFs return HTTP `422` unless Tesseract OCR is installed; scoring is a matching heuristic based on the `139`-skill catalog and MiniLM cosine similarity, not a hiring prediction.

---

## Detailed Documentation

- [Technical Project Documentation](docs/PROJECT_DOCUMENTATION.md) — module map, scoring formulas, priority classifier, and test coverage
- [Deployment Guide](DEPLOYMENT.md) — Render FastAPI + PostgreSQL deployment, Vercel frontend config, Ollama hosting requirements, and verification steps
- [Security Audit & Secure Demo Plan](docs/SECURE_DEMO_PLAN.md) — threat audit, synthetic demo plan, and mandatory production controls

## License

All rights reserved by the repository author until a license file is added.
