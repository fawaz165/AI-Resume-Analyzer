# AI Resume Analyzer & Job Matching System (ResumeAI)

A full-stack, privacy-conscious resume analysis and job-matching web application. Upload a PDF resume and paste a target job description to get canonical skill extraction, prioritized job-requirement checks (*must-have*, *nice-to-have*, and *unspecified*), semantic similarity via local MiniLM embeddings (`all-MiniLM-L6-v2`), grounded recommendations via a local Ollama LLM (`deepseek-r1:1.5b`), and optional local SQLite analytics.

- **Live Demo (Vercel Frontend + Local Backend):** https://ai-resume-analyzer-puce-omega-38.vercel.app/
- **GitHub Repository:** https://github.com/fawaz165/AI-Resume-Analyzer

> **Current Deployment Architecture & Status:**
> The React/Vite frontend is live on **Vercel**, connected to the Python/FastAPI backend running locally on the developer's Windows laptop (`127.0.0.1:8000`) through a persistent `ngrok` domain (`negation-cotton-drew.ngrok-free.dev`). **Because the backend and AI models run locally, the developer's laptop must be powered on, awake, and connected to the internet for live public analysis requests to work.** Analysis history is disabled on public/demo launches (`HISTORY_ENABLED=false`, returning HTTP `403` on `/api/history*`). Render Blueprint configs ([render.yaml](render.yaml), [DEPLOYMENT.md](DEPLOYMENT.md)) are **prepared only and not deployed live**.

---

## Application Screenshots

All screenshots use synthetic/generic demo data rather than personal candidate resumes.

### 1. Resume Upload & Job Description
![ResumeAI resume upload and job description screen](docs/Images/01-resume-analysis.png)
*Upload a PDF resume (up to `5 MB`) and paste a job description or load the built-in sample role.*

### 2. Analysis Results, Recommendations & Skill Gaps
![ResumeAI overall score, semantic similarity, AI recommendations, and skill gaps](docs/Images/02-analysis-results.png)
*Inspect the `40/60` hybrid score, MiniLM semantic similarity, validated `deepseek-r1:1.5b` recommendations, and must-have vs. nice-to-have gap analysis.*

### 3. Local History & Career Insights *(Disabled on Public Demo)*

| Analysis History (`HISTORY_ENABLED=true` locally) | Career Insights (`HISTORY_ENABLED=true` locally) |
| :---: | :---: |
| ![ResumeAI saved analysis history screen](docs/Images/03-analysis-history.png) | ![ResumeAI career insights score trends and skill insights screen](docs/Images/04-career-insights.png) |
| *Browse, reopen, and delete saved analysis summaries using synthetic local data. Disabled (`403`) in the public demo because `HISTORY_ENABLED=false`.* | *Track score trends, category coverage, and recurring missing skills locally. Disabled (`403`) in the public demo because `HISTORY_ENABLED=false`.* |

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
| **Backend** | Python 3.11 (`3.11.9` in CI/Render; `3.11.4` tested locally), FastAPI, Uvicorn, Pydantic, PyMuPDF (`fitz`), `sqlite3` |
| **AI & ML** | `sentence-transformers` (`all-MiniLM-L6-v2`), `scikit-learn`, local Ollama (`deepseek-r1:1.5b`) |
| **Live Demo Hosting** | Vercel static frontend, Windows local FastAPI + Ollama, `ngrok` static domain (`negation-cotton-drew.ngrok-free.dev`) |
| **Testing & Tooling** | `pytest`, `httpx2`, `node --test`, GitHub Actions CI, manual Windows launcher (`start_resumeai.bat`) |
| **Prepared Cloud Config** | Render Blueprint ([render.yaml](render.yaml)), Ollama Dockerfile ([deploy/ollama/Dockerfile](deploy/ollama/Dockerfile)) — *not deployed* |

---

## System Architecture & Processing Workflow

```mermaid
flowchart TD
    User["User Browser"] --> Vercel["Vercel Static Frontend (React and Vite)"]
    User --> LocalUI["Local Frontend (127.0.0.1:5173)"]
    Vercel --> Ngrok["ngrok Static Domain (negation-cotton-drew.ngrok-free.dev)"]
    LocalUI --> API["Local FastAPI Backend (127.0.0.1:8000)"]
    Ngrok --> API
    API --> PDF["PyMuPDF PDF Extraction"]
    API --> NLP["Skills and Requirement Classifier"]
    API --> MiniLM["MiniLM Embeddings (all-MiniLM-L6-v2)"]
    API --> LLM["Local Ollama (deepseek-r1:1.5b)"]
    API --> DB[("Local SQLite (disabled on public demo)")]
```

### Resume Processing Workflow (`POST /api/resumes/parse`)
1. **Upload & Spooling:** Client sends a PDF (`<= 5 MB`) and optional job description (`<= 5,000` chars UI / `10,000` API cap) via Axios (`300s` timeout, `ngrok-skip-browser-warning: true` header). Starlette's `SpooledTemporaryFile` holds uploads `<= 1 MB` in memory and may spool `1–5 MB` uploads to a temp OS file until closed.
2. **PDF Text Extraction:** `PyMuPDF` decodes pages from an in-memory buffer, removes icon glyphs, normalizes Unicode, optionally runs Tesseract OCR if available, and closes all handles without writing uploads to persistent storage.
3. **Skill & Requirement Extraction:** Identifies resume and job skills (`139` catalog terms), related-skill evidence, and structured JD requirements (`mandatory`, `nice_to_have`, `unspecified`) along with unrecognized lines (which are excluded from scoring).
4. **Hybrid Scoring:** Computes `match_score`, chunked `all-MiniLM-L6-v2` `semantic_score` (`160`-word chunks, `30`-word overlap), and weighted `overall_score = 0.4 * match_score + 0.6 * semantic_score`.
5. **PII Redaction & Recommendations:** Masks emails, phone numbers, URLs, profile links, and heuristic first-line names before calling local Ollama (`deepseek-r1:1.5b`), then filters generated bullets for grounding and factual consistency.
6. **Response & History:** Returns analysis JSON to React. When `HISTORY_ENABLED=false` (public demo and manual launcher default), nothing is written to SQLite.

---

## API Endpoint Summary

| Endpoint | Purpose |
| :--- | :--- |
| `GET /` & `GET /api/health` | Backend readiness and liveness status (`200 OK`) |
| `POST /api/resumes/parse` | Analyzes uploaded PDF + optional JD; returns skills, scores, requirements, and filtered recommendations |
| `GET /api/history` | Lists saved analysis summaries (`403` when `HISTORY_ENABLED=false`) |
| `GET /api/history/{id}` | Retrieves one saved summary without raw PDF/text/JD (`403` when disabled) |
| `DELETE /api/history/{id}` | Deletes a saved record (`403` when disabled) |
| `GET /api/history/insights` | Aggregates averages, category coverage, and recurring gaps (`403` when disabled) |

---

## Local Setup & Manual Startup (`start_resumeai.bat`)

### Manual Startup on Windows (Configured Workflow)
Automatic Windows logon startup is **disabled** (`0` scheduled tasks or Startup folder entries). When you want to run ResumeAI locally or serve the Vercel public demo:

1. Double-click **[start_resumeai.bat](start_resumeai.bat)** in `D:\AI Resume Analyzer` (or run `.\start_resumeai.bat`).
2. It executes [resumeai_autostart.ps1](resumeai_autostart.ps1), which:
   - Starts or verifies **Ollama** (`127.0.0.1:11434`, `deepseek-r1:1.5b`), **FastAPI** (`127.0.0.1:8000` with `HISTORY_ENABLED=false`, exact `CORS_ORIGINS`, and optimized `OLLAMA_*` settings), **Vite** (`127.0.0.1:5173`), and **`ngrok`** (`negation-cotton-drew.ngrok-free.dev`).
   - Waits for health checks without launching duplicate processes.
   - Opens both **http://127.0.0.1:5173/** (local) and **https://ai-resume-analyzer-puce-omega-38.vercel.app/** (public).
3. You can shut down the laptop normally when finished; nothing auto-launches on next boot.

### First-Time Local CLI Installation
Prerequisites: **Python 3.11** (`3.11.4` tested locally; `3.11.9` pinned in CI/Render and backend lockfiles), **Node.js 22+**, **[Ollama](https://ollama.com/)**, and **[ngrok](https://ngrok.com/)** (authtoken configured via `ngrok config add-authtoken <TOKEN>`).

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
| **Backend Suite (`pytest`)** | `.\venv\Scripts\python.exe -m pytest -q` (in `backend/`) | **187 passed, 1 skipped** (optional `RESUMEAI_LOCAL_RESUME` test skipped when unset) |
| **Frontend Unit Tests** | `npm test` (in `frontend/`) | **35 passed, 0 failed** |
| **Frontend Production Build** | `npm run build` (in `frontend/`) | **Passed** (`vite build`, `2060` modules, zero errors) |
| **GitHub Actions CI (`main`)** | `.github/workflows/ci.yml` (`ubuntu-24.04`, Node `22`) | **Passed** on pushed commit `d9258f8` |

---

## Privacy & Security Considerations

- **Transient Upload Handling vs. Persistent Storage:** Uploaded PDFs are read by `PyMuPDF` from memory streams and never saved to persistent application storage or SQLite. Because FastAPI/Starlette uses `SpooledTemporaryFile` (`1 MB` threshold), uploads between `1 MB` and `5 MB` may briefly spool to an OS temp file during request parsing before being closed and deleted.
- **History & SQLite:** `analysis_history` never stores uploaded PDF bytes, extracted resume text, full JDs, or quoted JD lines—only filenames, timestamps, counts, scores, skill maps, and recommendations. Because filenames and recommendations may contain personal identifiers, `HISTORY_ENABLED=false` is configured in the Windows launchers (`resumeai_autostart.ps1` invoked by `start_resumeai.bat`, `start_project.bat`, and `start_public_demo.bat`) and in `render.yaml`.
- **Pre-LLM Redaction:** Emails, phone numbers, URLs, profile links, and heuristic first-line candidate names are masked before text is sent to local Ollama.
- **Public Demo Security Limits:** The `/api/history` and `/api/resumes/parse` endpoints have **no user authentication or API rate limiting**; see [docs/SECURE_DEMO_PLAN.md](docs/SECURE_DEMO_PLAN.md) before any production rollout.

---

## Known Limitations & Planned Improvements

- **Local Laptop Availability:** Public requests via Vercel + `ngrok` depend on the developer's Windows laptop remaining powered on, awake, and online.
- **Local Small-Model Latency & Output Limits:** `deepseek-r1:1.5b` executes locally; depending on CPU/GPU load and retries, recommendations can take tens of seconds to ~2 minutes (`OLLAMA_TIMEOUT_SECONDS=120`) or return `1–2` partial / `incomplete` results if quality checks reject lines.
- **No Auth or Rate Limiting:** Public production deployment requires user authentication, per-user history scoping (`owner_id`), rate limiting, and API cache-control headers.
- **OCR & Matching Bounds:** Scanned image-only PDFs return HTTP `422` unless Tesseract OCR is installed locally; scoring is a matching heuristic based on the `139`-skill catalog and MiniLM cosine similarity, not a hiring prediction.

---

## Detailed Documentation

- [Technical Project Documentation](docs/PROJECT_DOCUMENTATION.md) — module map, scoring formulas, priority classifier, and test coverage
- [Deployment Guide](DEPLOYMENT.md) — live Vercel + local `ngrok` setup vs. prepared Render Blueprint (`render.yaml`)
- [Security Audit & Secure Demo Plan](docs/SECURE_DEMO_PLAN.md) — threat audit, synthetic demo plan, and mandatory production controls

## License

All rights reserved by the repository author until a license file is added.
