# AI Resume Analyzer (ResumeAI)

A privacy-focused, full-stack resume analysis and job-matching web application. Upload a PDF resume and paste a target job description to get normalized technical & design skill matching, structured requirement checks (*must-have* vs. *nice-to-have*), semantic similarity scoring via local embeddings (`all-MiniLM-L6-v2`), personalized recommendations via a local Ollama LLM (`deepseek-r1:1.5b`), and interactive analytics backed by local SQLite history.

> **Project status:** Core features, automated test suites (`170` backend, `34` frontend), and live local AI validation are complete. Render cloud deployment configs (`render.yaml`, `DEPLOYMENT.md`) are **prepared only and not yet deployed**.

---

## Application Screenshots

### 1. Resume Upload & Job Description
![ResumeAI resume upload and job description screen](docs/Images/01-resume-analysis.png)
*Upload a PDF resume (processed in memory) alongside a target job description.*

### 2. Analysis Results, Recommendations & Skill Gaps
![ResumeAI overall score, semantic similarity, AI recommendations, and skill gaps](docs/Images/02-analysis-results.png)
*Overall score, `all-MiniLM-L6-v2` semantic similarity, Ollama recommendations, skill charts, and requirement coverage.*

### 3. Saved History & Career Insights

| Analysis History | Career Insights |
| :---: | :---: |
| ![ResumeAI saved analysis history screen](docs/Images/03-analysis-history.png) | ![ResumeAI career insights score trends and skill insights screen](docs/Images/04-career-insights.png) |
| *Review, reopen, or delete privacy-safe saved analysis records.* | *Track score trends, category coverage, and recurring skill gaps.* |

---

## Key Features

- **In-Memory PDF Parsing (`PyMuPDF`):** Validates `.pdf` files up to `5 MB` without writing uploads to disk, strips icon-font glyphs, cleans Unicode text, flags undecodable fonts, and supports optional Tesseract OCR fallback.
- **Skill & Requirement Analysis:** Extracts **139 canonical skills across 8 categories** (including Design & UX), maps related-skill evidence separately without inflating scores, and classifies JD lines into *must-have* vs. *nice-to-have* requirements (skills, experience years, portfolio, degree, domain, soft skills).
- **Hybrid Scoring:** Combines exact skill match coverage (`match_score`) with chunked `all-MiniLM-L6-v2` cosine similarity (`semantic_score`) into `overall_score = 0.4 * match_score + 0.6 * semantic_score`.
- **Grounded Local LLM Recommendations (`deepseek-r1:1.5b`):** Runs up to 3 validated generation attempts via Ollama, filtering out incomplete lines, third-person references, candidate names, invented numbers, echoed input, and duplicate points—never substituting fake templates.
- **Interactive Analytics & History:** Code-split React dashboard with Recharts visualizations, privacy-masked extracted text preview, an **Analysis History** manager (list, inspect, delete), and a **Career Insights** trend view powered by local `sqlite3` (`backend/data/resumeai.db`).
- **Privacy by Design:** Redacts emails, phone numbers, and profile/web URLs before calling Ollama, and never saves uploaded PDFs, raw resume text, job descriptions, or quoted JD requirements to SQLite.

---

## Technology Stack & AI Models

| Layer | Technologies |
| :--- | :--- |
| **Frontend** | React 18, Vite 6, Axios, Recharts, Lucide React, CSS3 |
| **Backend** | Python 3.11+, FastAPI, Uvicorn, Pydantic, PyMuPDF (`fitz`), `sqlite3` |
| **AI & ML** | `sentence-transformers` (`all-MiniLM-L6-v2`), `scikit-learn`, local Ollama (`deepseek-r1:1.5b`) |
| **Testing & Tooling** | `pytest`, `httpx2`, `node --test`, Windows launcher (`start_project.bat`) |
| **Deployment (Prepared)** | Render Blueprint (`render.yaml`), Dockerized Ollama (`deploy/ollama/`) |

---

## Architecture Overview

```text
React + Vite SPA (Dashboard / Analysis History / Career Insights)
   │
   ├── GET  /api/health
   ├── POST /api/resumes/parse  ──► PyMuPDF (in-memory)
   │                                  ├── Regex Skill & Requirement Extractors
   │                                  ├── all-MiniLM-L6-v2 Semantic Matcher
   │                                  ├── PII Redaction ──► Ollama (deepseek-r1:1.5b)
   │                                  └── Summary Metadata ──► SQLite (resumeai.db)
   └── GET / DELETE /api/history & /api/history/insights
```

For module-level architecture, data-flow diagrams, and scoring formulas, see [docs/PROJECT_DOCUMENTATION.md](docs/PROJECT_DOCUMENTATION.md).

---

## Quick Start (Local Development)

### Prerequisites
- **Python 3.10+** (`3.11.4` tested) and **Node.js 22+** (`npm test` uses `node --test` globs)
- **[Ollama](https://ollama.com/)** installed locally for AI recommendations (optional; matching and semantic scoring work without it)

### 1. Backend Setup
```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
# Optional: pull local LLM and pre-cache embedding model
ollama pull deepseek-r1:1.5b
.\venv\Scripts\python.exe -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('all-MiniLM-L6-v2')"
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

### 2. Frontend Setup
```powershell
cd frontend
npm install
Copy-Item .env.example .env
npm run dev
```

Open **<http://localhost:5173>** (API docs at **<http://127.0.0.1:8000/docs>**). On Windows, you can also run `start_project.bat` from the repository root.

### Key API Endpoints

| Endpoint | Purpose |
| :--- | :--- |
| `GET /api/health` | Backend liveness check |
| `POST /api/resumes/parse` | Accepts multipart `file` (`.pdf`, <= 5 MB) and optional `job_description`; returns extracted text, skills, scores, requirements, recommendations, and `analysis_id` |
| `GET /api/history` | Lists saved privacy-safe analysis summaries (`403` when `HISTORY_ENABLED=false`) |
| `GET /api/history/{id}` | Retrieves a saved analysis detail without raw PDF/text/JD |
| `DELETE /api/history/{id}` | Deletes a saved analysis record |
| `GET /api/history/insights` | Aggregates averages, category coverage, recurring gaps, and score trends |

---

## Verified Testing Results

Automated tests run offline with deterministic model doubles and isolated temporary SQLite databases:

| Verification Check | Command | Result |
| :--- | :--- | :--- |
| **Backend Suite** | `.\venv\Scripts\python.exe -m pytest -q` (with `requirements-dev.txt`) | **170 passed, 1 skipped** (optional `RESUMEAI_LOCAL_RESUME` check; passes `5/5` when set) |
| **Frontend Unit Tests** | `npm test` | **34 passed, 0 failed** |
| **Frontend Production Build** | `npm run build` | **Passed** (`vite build`, code-split chunks with no warnings) |
| **Live Integration Validation** | Real resume PDF (`RESUMEAI_LOCAL_RESUME`) + `all-MiniLM-L6-v2` + `deepseek-r1:1.5b` across 3 roles (Product Designer, ML Engineer, Python Developer) | Verified icon-glyph cleanup, contact redaction (`0` email/name leaks), semantic discrimination (`37.5%` / `51.5%` / `55.7%`), and `62s`–`229s` CPU latency |

---

## Known Limitations

- **No Auth or Rate Limiting:** Public deployments should set `HISTORY_ENABLED=false` (default in `render.yaml`) and add authentication plus rate limiting before exposing endpoints publicly.
- **CPU Inference Latency:** Multi-attempt `deepseek-r1:1.5b` generations on CPU typically take `62–229` seconds depending on retries and cold model loading.
- **Small-Model Output Constraints:** Because quality filters reject incomplete, copied, or ungrounded lines rather than padding output, runs can occasionally return fewer than 3 recommendations or keep minor `1.5B` phrasing quirks.
- **Catalog & OCR Scope:** Recognition is bounded to the `139`-skill catalog and pattern extractors; scanned/image-only PDFs return HTTP `422` unless Tesseract OCR (`TESSDATA_PREFIX`) is installed on the host.
- **Deployment Status:** Render Blueprint and Docker artifacts in [DEPLOYMENT.md](DEPLOYMENT.md) and [render.yaml](render.yaml) are prepared and tested structurally, not yet deployed live.

---

## Documentation

- [Technical Project Documentation](docs/PROJECT_DOCUMENTATION.md) — system architecture, modules, scoring methodology, and validation metrics
- [Deployment Guide](DEPLOYMENT.md) — Render setup, environment variables, and security checklist

## License

All rights reserved by the repository author until a license file is added.
