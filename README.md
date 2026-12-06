# AI Resume Analyzer & Job Matching System

AI Resume Analyzer is a resume-analysis and job-matching project. The current version provides a responsive React analytics dashboard and Analysis History view, in-memory PDF text extraction, regex-based technical skill extraction, hybrid skill + semantic similarity matching (`all-MiniLM-L6-v2`), local Ollama LLM recommendations (`deepseek-r1:1.5b`), SQLite history persistence (`backend/data/resumeai.db`), and a FastAPI health service. Render deployment configuration is prepared (see [DEPLOYMENT.md](DEPLOYMENT.md)); the app has not been deployed yet. ATS scoring remains a planned feature.

> **Current status:** PDF text extraction, technical skill extraction, exact skill matching, `all-MiniLM-L6-v2` semantic similarity, local Ollama `deepseek-r1:1.5b` recommendations, Recharts analytics dashboard, and privacy-first SQLite analysis history are implemented and tested. Render deployment is **prepared but not performed**: a Blueprint (`render.yaml`), environment-variable configuration, and deployment guide exist, but nothing has been deployed. The history API has no authentication; read [Security and limitations](#security-and-limitations) before any public deployment. ATS scoring remains planned.

## Problem statement

Job seekers often have to guess how well their resume fits a role, which skills or keywords may be missing, and how to improve their application. ResumeAI is intended to make that comparison clearer and provide useful, role-specific guidance.

## Objectives

- Build a responsive, easy-to-use career intelligence workspace.
- Compare resume content with a target job description.
- Identify matching and missing skills and relevant ATS keywords.
- Offer practical resume recommendations and analysis history.
- Keep the application modular so analysis, storage, and dashboard features can be added incrementally.

## Features

### Available in the current foundation

- Responsive React and Vite workspace with **Resume Analysis** and **Analysis History** views.
- PDF resume selection, drag and drop, removal, and 5 MB file-size validation.
- Job-description text entry, character counter, clear action, and sample description.
- In-memory extraction of selectable text from every page of a PDF, with filename, page count, and character count.
- Regex-based technical skill extraction across programming languages, frameworks, AI/ML, databases, cloud, DevOps, and networking with alias normalization and deduplication.
- Categorized skill chips, hybrid overall score (`0.4 × match_score + 0.6 × semantic_score`), `all-MiniLM-L6-v2` semantic similarity, local Ollama `deepseek-r1:1.5b` recommendations, Recharts visualizations, resume strengths, improvement areas, and expandable extracted-text preview.
- Privacy-first SQLite history (`backend/data/resumeai.db`) storing only timestamps, filenames, scores, matched/missing/detected skill summaries, and AI recommendations—never raw PDFs, full resume text, or full job descriptions.
- Analysis History page to inspect, reopen, and delete saved analysis records via `/api/history`.
- Live backend health check through the FastAPI `/api/health` endpoint.
- Windows launcher with start, stop, and exit options (`start_project.bat`).
- Environment-variable configuration for the port, API URL, CORS origins, SQLite path, Ollama endpoint/model, history on/off switch, and job-description length limit.
- Render deployment preparation: `render.yaml` Blueprint (static frontend + FastAPI web service + persistent disk), optional Ollama container in `deploy/ollama/`, and [DEPLOYMENT.md](DEPLOYMENT.md).
- Recommendation output filtering that removes unfinished sentences, `<think>` reasoning blocks, lines the model copied from the resume or job description, lines that imply experience with a missing skill, lines longer than 2 sentences or 40 words, generic filler ("in a clear and relevant way"), advice about resume skills the target job does not ask for, lines that use your name or refer to you in the third person, numbers or percentages that are not on your resume, and repeats (including a second line about the same requirement in different words). The advice about a gap names one missing skill and tells you to learn it through a small project.
- Up to 3 real generation attempts (`OLLAMA_MAX_ATTEMPTS`, rising temperature 0.3 / 0.5 / 0.7), sharing one `OLLAMA_TIMEOUT_SECONDS` budget, to collect up to 3 distinct recommendations that pass the checks. Each retry tells the model which recommendations are already accepted so it covers other requirements. Retries stop as soon as 3 pass. If fewer pass, the API returns those and says how many and why; it never fills the gap with generated text.
- **Career Insights** page built from SQLite history: average overall, exact and semantic scores, pooled skill coverage, strongest skill categories, recurring missing skills, and a score trend chart (`GET /api/history/insights`).
- **Job-description requirement analysis**: besides catalog skills, the job description is read for years of experience, portfolio, degree, domain background (for example data-rich products, SaaS) and soft skills (communication, collaboration, leadership and others). Each requirement is marked **must-have** or **nice-to-have** from its section heading ("Nice to have", "Bonus", "Preferred") or wording ("is a plus"), and checked against the resume as met, missing or can't verify. Job-description lines that ask for something the analyzer does not understand are listed as **not recognized**, and the dashboard labels the result *Comprehensive*, *Partial* or *Limited*, so a 100% exact match is never presented as a complete assessment when part of the job description could not be checked.
- **Design & UX skills**: Figma, Adobe XD, Photoshop, Framer, product, UX and UI design, UX research, usability testing, prototyping, wireframing, design systems, journey mapping, user flows, information architecture, accessibility (WCAG), A/B testing and more.
- **Related-skill evidence** (for example XGBoost as evidence for Machine Learning), shown separately as "related evidence" and never counted in the exact-match score.
- Explicit match coverage everywhere a score appears ("3 of 7 recognized job skills"), with a low-confidence warning when fewer than 3 job skills were recognized.
- Card 04 "Gaps, strengths & next steps": biggest skill gap, strongest area for the role, related evidence, low-confidence notice, and a learning-focused next step. Card 03 is labelled "AI Insights & Recommendations" and still shows the model name.
- Email addresses and phone numbers are hidden in the extracted-text preview (with a reveal toggle), and contact details and profile links are removed from the text sent to the LLM.
- Safe Unicode clean-up of extracted PDF text (NFC, ligatures, odd spaces, zero-width characters), removal of icon-font glyphs (such as FontAwesome icons that appear as `§`), detection of undecodable text with a visible warning, and an OCR fallback when Tesseract is installed.
- Code-split frontend: the results, history and insights views and the charting library load on demand.

### Planned

- ATS keyword coverage and formatting checks.
- Experience and education relevance scoring.

## Technology stack

| Technology / Area | Technologies |
| --- | --- |
| Frontend | React, Vite, JavaScript, Axios, Lucide React, Recharts, CSS |
| Backend | Python, FastAPI, Uvicorn, Python Multipart, PyMuPDF, SentenceTransformers (`all-MiniLM-L6-v2`), scikit-learn, sqlite3 |
| Local LLM | Ollama (`deepseek-r1:1.5b`) via `http://127.0.0.1:11434/api/generate` |
| Testing | pytest, FastAPI TestClient (`httpx2`), Node.js built-in test runner |
| Deployment (prepared) | Render Blueprint (static site + Python web service + disk), Docker image for optional Ollama service |

## System architecture

The React single-page application collects a resume file and job description in the browser and also provides the Analysis History view. Axios sends uploads to the FastAPI parser, which reads the PDF in memory with PyMuPDF, extracts categorized technical skills with regex patterns, computes exact and semantic (`all-MiniLM-L6-v2`) match scores, requests personalized recommendations from local Ollama (`deepseek-r1:1.5b`), persists privacy-safe summary metadata to `backend/data/resumeai.db`, and returns an `analysis_id` alongside the results. The frontend also calls `/api/history` to list, open, and delete saved records and `/api/health` to check backend status.

```text
Browser (React + Vite)
  ├── Resume selection and job description form
  ├── Analysis History view (list / open / delete)
  ├── Axios PDF + JD upload ────────────┐
  ├── Axios history API ────────────────┤
  └── Axios health check ───────────────┤
                                        ▼
                               FastAPI application
                               ├── GET /
                               ├── GET /api/health
                               ├── GET / DELETE /api/history
                               └── POST /api/resumes/parse
                                      ├── PyMuPDF (in-memory)
                                      ├── Regex skill extractor
                                      ├── Exact + Semantic matcher (all-MiniLM-L6-v2)
                                      ├── Ollama recommendations (deepseek-r1:1.5b)
                                      └── SQLite history (backend/data/resumeai.db)
```

All runtime settings come from environment variables (`backend/app/config.py`, `frontend/.env`), so the same code runs locally and on Render. On Render the frontend is a static site, the backend is a Python web service listening on Render's `$PORT`, the SQLite file lives on a persistent disk, and Ollama can run as an optional private service. See [DEPLOYMENT.md](DEPLOYMENT.md).

## Project structure

```text
AI-Resume-Analyzer/
├── backend/
│   ├── app/
│   │   ├── database/
│   │   │   └── history_db.py  # Built-in sqlite3 privacy-safe persistence
│   │   ├── routes/
│   │   │   ├── health.py
│   │   │   ├── history.py     # Analysis history list/detail/delete endpoints
│   │   │   └── resumes.py     # PDF parsing & analysis endpoint
│   │   ├── services/
│   │   │   ├── job_matcher.py
│   │   │   ├── recommendation_service.py
│   │   │   ├── related_skills.py   # Related-skill evidence map
│   │   │   ├── requirement_extractor.py  # Must-have / nice-to-have requirements and their status
│   │   │   ├── resume_parser.py
│   │   │   └── skill_extractor.py
│   │   ├── utils/             # Shared helpers (privacy.py: contact-detail redaction)
│   │   ├── config.py          # Environment-driven settings (CORS, history, limits)
│   │   └── main.py            # FastAPI app: app.main:app
│   ├── data/
│   │   └── resumeai.db        # Auto-created SQLite history database (gitignored)
│   ├── requirements.txt
│   ├── requirements-dev.txt
│   ├── .env.example
│   └── tests/
│       ├── conftest.py
│       ├── test_deployment_config.py
│       ├── test_quality_fixes.py
│       ├── test_history.py
│       ├── test_job_matcher.py
│       ├── test_pdf_icon_glyphs.py
│       ├── test_recommendation_service.py
│       ├── test_requirements.py
│       ├── test_resume_parser.py
│       ├── test_role_relevance.py
│       └── test_skill_extractor.py
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   ├── pages/
│   │   ├── services/
│   │   ├── App.jsx
│   │   ├── App.css
│   │   ├── index.css
│   │   └── main.jsx
│   ├── tests/                 # Node.js unit tests (npm test)
│   ├── .env.example
│   ├── package.json
│   └── vite.config.js
├── deploy/
│   └── ollama/                # Optional Ollama container (Dockerfile, start.sh)
├── .gitattributes
├── .gitignore
├── DEPLOYMENT.md              # Render deployment guide
├── README.md
├── render.yaml                # Render Blueprint
└── start_project.bat
```

## Requirements

- Python 3.10 or newer.
- Node.js 22 or newer and npm (`npm test` relies on `node --test` glob support).
- Windows 10/11 for the optional batch launcher; the backend and frontend can also be started manually.

## Installation

Clone the repository and change to its directory:

```powershell
git clone https://github.com/fawaz165/AI-Resume-Analyzer.git
cd AI-Resume-Analyzer
```

### Backend setup

Create the required virtual environment and install the backend dependencies:

```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

To run the synthetic PDF API tests, install the separate test dependencies:

```powershell
pip install -r requirements-dev.txt
pytest
```

### AI & LLM model setup

1. **Semantic embedding model (`all-MiniLM-L6-v2`)**: Installed via `sentence-transformers` in `backend/requirements.txt`. On first use, `SentenceTransformer("all-MiniLM-L6-v2")` downloads and caches the model weights locally (or you can pre-cache it once):

```powershell
.\venv\Scripts\python.exe -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('all-MiniLM-L6-v2')"
```

2. **Local LLM (`deepseek-r1:1.5b` via Ollama)**: Install [Ollama](https://ollama.com/), ensure the Ollama service is running (`http://127.0.0.1:11434`), and pull the model:

```powershell
ollama pull deepseek-r1:1.5b
```

Optional environment variables: `OLLAMA_BASE_URL` (default `http://127.0.0.1:11434`), `OLLAMA_MODEL` (default `deepseek-r1:1.5b`), `OLLAMA_TIMEOUT_SECONDS` (default `240`), `OLLAMA_NUM_PREDICT` (default `1024`), `OLLAMA_THINK` (default `true`), and `OLLAMA_MAX_ATTEMPTS` (default `3`). `deepseek-r1` always reasons before answering. With `think` on, Ollama returns that reasoning separately; with it off, Ollama 0.33 leaves the reasoning in the answer and the bullets are often cut off, so keep it on. Reasoning tokens count toward `OLLAMA_NUM_PREDICT`. If Ollama or a model is unavailable, the API degrades gracefully and returns no recommendations rather than fabricated ones.

### Configuration

The backend reads environment variables (it does not load `.env` files itself; `backend/.env.example` lists them). The most important ones:

| Variable | Default | Purpose |
| --- | --- | --- |
| `CORS_ORIGINS` | local Vite origins | Comma-separated allowed frontend origins. When set, only these are allowed. `FRONTEND_ORIGIN` is still accepted as an older name. |
| `RESUMEAI_DB_PATH` | `backend/data/resumeai.db` | SQLite history file. |
| `HISTORY_ENABLED` | `true` | `false` disables saving and all `/api/history` endpoints (`403`). |
| `MAX_JOB_DESCRIPTION_CHARS` | `10000` | Longer job descriptions are rejected with `422`. |
| `OLLAMA_BASE_URL`, `OLLAMA_MODEL`, `OLLAMA_TIMEOUT_SECONDS`, `OLLAMA_NUM_PREDICT`, `OLLAMA_THINK`, `OLLAMA_MAX_ATTEMPTS` | see above | Ollama endpoint, model and generation settings. |
| `VITE_API_URL` (frontend) | `http://127.0.0.1:8000` | Backend URL, inlined at build time. |

The full list, including Render's `PORT`, is in [DEPLOYMENT.md](DEPLOYMENT.md#3-environment-variables).

### Frontend setup

In a second terminal:

```powershell
cd frontend
npm install
Copy-Item .env.example .env
```

The example frontend setting is `VITE_API_URL=http://127.0.0.1:8000`. With no `CORS_ORIGINS` set, the FastAPI application allows the local Vite origins `http://127.0.0.1:5173` and `http://localhost:5173`.

## Run the application

### Windows launcher

From the project root, double-click `start_project.bat` or run it in a terminal. Select **Start the application**. It checks tools and dependencies, starts the backend and frontend in separate terminal windows, waits for startup, checks both URLs, and opens the frontend in your browser. If the batch file creates `backend/venv`, it installs `backend/requirements.txt` automatically. Choose **Stop the application** from the same menu to stop only the process IDs tracked by the launcher.

### Manual startup

Start the backend from `backend/`:

```powershell
.\venv\Scripts\Activate.ps1
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Start the frontend from `frontend/` in another terminal:

```powershell
npm run dev
```

Local URLs:

- Frontend: <http://localhost:5173>
- Backend: <http://localhost:8000>
- Interactive API docs: <http://localhost:8000/docs>
- Health check: <http://localhost:8000/api/health>

## How to use the current application

1. Open the frontend at `http://localhost:5173`.
2. Select or drag a PDF resume (maximum 5 MB) into the resume area.
3. Paste a job description, or load the sample description.
4. Select **Analyze my resume**. The frontend sends the PDF and job description to the parser and shows overall, exact, and semantic similarity scores, AI recommendations, Recharts category visualizations, matched/missing skills, resume strengths, and extracted text.
5. Open **Analysis History** in the sidebar to view, inspect, or delete past saved analysis records.
6. Use the backend status card to check the real API health endpoint.

## PDF parsing & job matching API

`POST /api/resumes/parse` accepts a required multipart form field `file` and an optional `job_description` multipart form field. It returns extracted text, categorized resume technical skills, `skill_count`, and—when `job_description` is provided—`match_score`, `matched_skills`, `missing_skills`, and related counts. If no recognized technical skills are found in `job_description` (or `job_description` is omitted), `match_score` is `null`. The maximum upload size is 5 MB. Only `.pdf` uploads with a PDF signature that PyMuPDF can open are accepted. Empty, corrupt, password-protected, unsupported, and no-text PDFs return a clear error. Scanned or image-only PDFs are not OCR processed; upload a text-based PDF instead.

Example request:

```bash
curl -X POST http://127.0.0.1:8000/api/resumes/parse \
  -F "file=@sample_resume.pdf" \
  -F "job_description=Looking for Python, FastAPI, PostgreSQL, and React."
```

Example success response:

```json
{
  "success": true,
  "analysis_id": "7f3c9b14-2c1d-4d4a-9b81-112233445566",
  "created_at": "2026-12-05T14:00:00+00:00",
  "filename": "sample_resume.pdf",
  "total_pages": 2,
  "character_count": 2500,
  "extracted_text": "Extracted resume content...",
  "skills": {
    "Programming Languages": ["Python", "TypeScript"],
    "Frameworks & Libraries": ["FastAPI", "React"],
    "Databases": ["PostgreSQL"],
    "DevOps": ["Docker"]
  },
  "skill_count": 6,
  "match_score": 100.0,
  "semantic_score": 84.2,
  "overall_score": 90.5,
  "semantic_status": "available",
  "matched_skills": {
    "Programming Languages": ["Python"],
    "Frameworks & Libraries": ["FastAPI", "React"],
    "Databases": ["PostgreSQL"]
  },
  "missing_skills": {},
  "matched_skill_count": 4,
  "missing_skill_count": 0,
  "job_skills": {
    "Programming Languages": ["Python"],
    "Frameworks & Libraries": ["FastAPI", "React"],
    "Databases": ["PostgreSQL"]
  },
  "job_skill_count": 4,
  "recommendations": [
    "Highlight your FastAPI and PostgreSQL architecture metrics in your summary."
  ],
  "recommendations_available": true,
  "recommendations_status": "available",
  "recommendations_message": null,
  "recommendation_model": "deepseek-r1:1.5b",
  "related_skills": {},
  "requirements": {
    "items": [
      {"label": "Figma", "kind": "skill", "category": "Design & UX", "priority": "mandatory",
       "status": "missing", "evidence": [], "note": null},
      {"label": "3+ years of product design experience", "kind": "experience", "category": null,
       "priority": "mandatory", "status": "unverified", "evidence": [],
       "note": "The resume does not state years of experience, so this cannot be checked automatically."},
      {"label": "HTML", "kind": "skill", "category": "Programming Languages", "priority": "nice_to_have",
       "status": "met", "evidence": ["HTML"], "note": null}
    ],
    "summary": {
      "mandatory": {"total": 10, "met": 1, "missing": 7, "unverified": 2},
      "nice_to_have": {"total": 4, "met": 2, "missing": 1, "unverified": 1}
    },
    "line_count": 12,
    "recognized_line_count": 11,
    "unrecognized_lines": ["Turn complex workflows into clear, accessible experiences"],
    "assessment": "partial",
    "assessment_message": "Partial assessment: 1 of 12 requirement lines were not recognized and 2 must-have requirements cannot be verified from the resume text."
  },
  "extraction_warnings": [],
  "ocr_used": false,
  "message": "Resume text extracted successfully."
}
```

Invalid/corrupt PDFs return HTTP 400, files over 5 MB return HTTP 413, and unsupported formats, password-protected files, or PDFs without selectable text return HTTP 422. The parser reads the upload in memory, closes the upload and PDF document after processing, and saves only summary metadata (`analysis_id`, timestamp, `filename`, scores, categorized skills, and AI recommendations; not `requirements`, which quotes job-description lines) into `backend/data/resumeai.db`—never raw PDF files, full extracted resume text, or full job descriptions. When Tesseract (`TESSDATA_PREFIX` / `fitz.get_tessdata()`) is installed on the server, PDFs whose embedded text is missing or undecodable fall back to in-memory OCR (`page.get_textpage_ocr`); otherwise empty scanned PDFs return HTTP 422.

## Analysis History API

- `GET /api/history?limit=50&offset=0`: Returns saved analysis history summaries sorted newest first (`items`, `total`).
- `GET /api/history/insights?limit=200`: Aggregates the most recent saved analyses into averages (with counts), pooled coverage (`matched`/`required`), per-category coverage, recurring missing skills and a chronological score trend.
- `GET /api/history/{analysis_id}`: Retrieves a full saved analysis record (`404` if not found) without `extracted_text`, `job_description`, or PDF data.
- `DELETE /api/history/{analysis_id}`: Permanently deletes a saved analysis record (`404` if not found).

| Status | Meaning |
| --- | --- |
| 200 | Text extracted successfully |
| 400 | Empty, invalid-signature, or corrupt PDF |
| 413 | File exceeds 5 MB |
| 403 | `/api/history` called while `HISTORY_ENABLED=false` |
| 422 | Unsupported format, password protection, no selectable text, or job description longer than `MAX_JOB_DESCRIPTION_CHARS` |

## Matching algorithm overview

The current version extracts normalized technical skills from both the resume and job description using regex patterns and computes:
- **Exact skill match (`match_score`)**: `matched unique job skills / total unique recognized job skills × 100` (`null` when no recognized job skills exist), plus category-grouped `matched_skills` and `missing_skills`.
- **Semantic similarity (`semantic_score`)**: Chunked `all-MiniLM-L6-v2` embeddings with cosine similarity (`0–100`).
- **Overall score (`overall_score`)**: `(0.4 × match_score) + (0.6 × semantic_score)` (`null` when exact skill matching or semantic scoring is unavailable).
- **Related evidence (`related_skills`)**: For each missing job skill, resume skills that are related but not the same (from a curated map in `backend/app/services/related_skills.py`). Reported separately; it never changes `match_score`.
- **Coverage confidence**: An exact-match score based on fewer than 3 recognized job skills is flagged as low-confidence in the dashboard, history and insights.
- **Requirements (`requirements`)**: The job description is split into lines; headings and phrases such as "is a plus" set each line's priority, and a requirement asked for firmly anywhere is a must-have. Skills, years of experience, portfolio, degree, domain and soft skills are extracted and checked against the resume: skills and portfolio are *met* or *missing* (for a design role, detected from the job title or its design skills, a portfolio counts only with design evidence: case studies, a Behance or Dribbble link, a design/UX portfolio, or design skills on the resume; a plain developer portfolio is *missing*); years are compared only when the resume states them, otherwise *can't verify*; soft skills and domain are *met* when the resume names them, otherwise *can't verify* (absence is not proof). The assessment is *limited* when fewer than 3 requirements or under half of the requirement lines are recognized, *partial* when any line is unrecognized or a must-have cannot be verified, and *comprehensive* otherwise. `match_score` is unchanged: it still covers recognized skills only, which the dashboard now says explicitly.
- **LLM recommendations**: Generated by local Ollama (`deepseek-r1:1.5b`) when available. The prompt lists the skills the resume shows separately from the missing ones, and the output is validated: a line naming a missing skill must advise learning it or building a project with it, unless it cites real related evidence. The prompt also lists missing must-haves, missing nice-to-haves and must-haves that cannot be verified, the learning bullet targets a missing must-have before any nice-to-have, and every line must name a requirement of this job (a line about resume skills the job does not ask for is rejected as off target); generic advice is rejected rather than replaced. The prompt names the target role, hides your name in the resume excerpt, and asks for one requirement per bullet.

**ATS keyword scoring remains planned and is not implemented yet.**

## Testing

Backend (from `backend/`, with `requirements-dev.txt` installed):

```powershell
.\venv\Scripts\python.exe -m pytest -q
```

Frontend (from `frontend/`):

```powershell
npm test
npm run build
```

The automated tests replace the embedding model and Ollama with deterministic test doubles so they run offline in seconds. The application itself always uses the real models.

### Latest results (2026-12-06, Windows 11, Python 3.11.4, Node 22.16.0)

| Check | Result |
| --- | --- |
| Backend unit and API tests (`pytest`) | 170 passed, 1 skipped (the skipped test checks a real local resume and runs only when `RESUMEAI_LOCAL_RESUME` points to one) |
| Frontend unit tests (`npm test`) | 34 passed |
| Frontend production build (`npm run build`) | Succeeded with no warnings. Initial JS is about 88 kB plus a 145 kB React chunk; charts (about 433 kB) load only with results, history or insights. |
| Live end-to-end checks against real `all-MiniLM-L6-v2` and real Ollama `deepseek-r1:1.5b` | 60 of 60 passed |

The live end-to-end checks ran separate backend instances on spare ports with temporary databases and covered:

- PDF text extraction, skill extraction, exact matching (58.3%), semantic similarity (78.3%), and overall score for a synthetic resume and job description.
- Real DeepSeek recommendations: in live validation using `RESUMEAI_LOCAL_RESUME` across Product Designer, Machine Learning Engineer, and Python Developer JDs, all 3 runs returned `3` recommendations (`name_leaks=0`), taking `61.96s` on a 1-attempt ML Engineer run and `207.00s`–`229.01s` on 3-attempt runs including cold embedding load (`34.22s`). Multi-attempt filtering occasionally retains imperfect `1.5B` phrasing (e.g., advising to learn an already-matched skill or saying *"leverage your experience"* for missing skills).
- Icon-font glyphs removed from a real local resume with no word, bullet or symbol lost, and no extraction warnings.
- History save, list, detail, and delete, and a scan of the SQLite file confirming that it contains no resume text, job-description text, or PDF bytes.
- Errors for a non-PDF file, missing PDF signature, corrupted PDF, empty file, file over 5 MB, image-only PDF, password-protected PDF, missing file field, and invalid history parameters.
- Server started through a shell `--port $PORT` command, as on Render; CORS preflight accepted for the configured origin and rejected for other origins, including localhost once `CORS_ORIGINS` is set.
- `HISTORY_ENABLED=false`: history endpoints return 403, analysis still works, and no database file is created; a job description over `MAX_JOB_DESCRIPTION_CHARS` returns 422.
- Ollama not running (`unavailable`), model not pulled (`model_missing`), and embedding model unavailable offline (`semantic_status: unavailable`, exact matching still returned).
- Responsive layout at 375 px, 768 px, and desktop widths with no horizontal overflow.

## Security and limitations

- **No authentication.** Every endpoint, including `GET`/`DELETE /api/history`, is open to anyone who can reach the backend. With history enabled, anyone can list all saved analyses (including resume filenames, which often contain names) and delete them. Set `HISTORY_ENABLED=false` for any public deployment until authentication and per-user records exist. Details are in [DEPLOYMENT.md](DEPLOYMENT.md#8-security-limitations).
- **No rate limiting.** One analysis can use minutes of CPU, so a public instance is easy to overload.
- **Recommendation quality is limited by the 1.5B model.** `deepseek-r1:1.5b` is small; its advice is sometimes generic, and on some runs every line is filtered out as incomplete or copied, in which case the UI says recommendations are incomplete and suggests retrying. The stricter checks (role relevance, one requirement per line, no invented numbers) mean fewer than 3 recommendations are sometimes shown; the missing ones are never filled in.
- **Validation is pattern-based.** Relevance means a line names a term from the job description; a line can name one and still be weak advice. Your name is guessed from the first resume line only when it looks like 2 to 4 capitalized words, and common words that are also names (such as Will or Grace) are not checked. Design-role detection uses the job title and design skills, so an unusual title with few catalog design skills is treated as a non-design role.
- **CPU inference is slow.** A full analysis with recommendations took roughly `62–229` seconds on the development machine depending on whether retries (`up to 3 attempts`) and cold embedding loading (`~34s`) occurred.
- **Extraction is catalog- and pattern-based.** Only the 139 skills in `skill_extractor.py`, the soft skills and domains in `requirement_extractor.py`, years of experience, portfolio and degree are recognized. Other requirements are listed as not recognized rather than guessed. Soft skills, domain background and years of experience are often not stated explicitly in a resume, so they are frequently marked *can't verify*; `match_score` counts skills only.
- **No built-in OCR engine unless Tesseract is installed.** When `TESSDATA_PREFIX` / Tesseract is absent (default on native Render Python), scanned or image-only PDFs are rejected with HTTP 422 and undecodable fonts emit a warning.
- **History has no retention limit or encryption** beyond what the disk provides.
- **Dependencies are not pinned**, so future installs may get untested versions.
- **The Render configuration has not been run against a live Render account.**

## Screenshots

Screenshots are not included yet. Add reviewed, privacy-safe product screenshots here as the interface evolves.

```text
![Resume analysis dashboard](docs/screenshots/resume-analysis.png)
```

## Future enhancements

- Authentication, per-user history, rate limiting, and retention settings (required before a public deployment with history).
- ATS keyword coverage, experience, and education analysis.
- Explainable semantic scoring.
- Pinned dependency versions.
- Accessibility review.

## License

No license has been selected for this project yet. Until a license file is added, all rights are reserved by the copyright holder.
