# AI Resume Analyzer — Technical Documentation

Technical reference for **ResumeAI** (`main`), covering system architecture, core modules, matching and LLM pipelines, privacy design, verified test results, and known limitations.

> **Status:** Local application features, automated test suites, and live AI validation are complete. Render deployment files ([render.yaml](../render.yaml), [DEPLOYMENT.md](../DEPLOYMENT.md), [deploy/ollama/Dockerfile](../deploy/ollama/Dockerfile)) are prepared only and have not been deployed live.

---

## 1. Architecture & Request Flow

### 1.1 System Architecture

```mermaid
flowchart TD
    U["User"] --> FE["React Frontend"]
    FE --> API["FastAPI Backend"]
    API --> PDF["PDF Processing"]
    API --> JD["Skill and JD Analysis"]
    API --> Match["Hybrid Matching"]
    Match --> MiniLM["MiniLM"]
    API --> LLM["Ollama DeepSeek-R1"]
    API --> DB[("SQLite")]
```

### 1.2 Request Workflow (`POST /api/resumes/parse`)

1. **Upload:** The user selects a PDF resume (up to `5 MB`) and an optional job description (`up to 5,000` chars in the UI; `10,000` API limit), sent via Axios with a `300s` timeout.
2. **PDF Extraction:** FastAPI receives the multipart upload via Starlette's `UploadFile` (`SpooledTemporaryFile`, holding uploads up to `1 MB` in memory and potentially spooling larger files up to `5 MB` to a temporary OS file until closed). `resume_parser.py` reads the stream into an in-memory buffer with PyMuPDF (`fitz`), strips icon-font glyphs, cleans Unicode text, runs optional Tesseract OCR if available, and closes all handles without saving PDFs to persistent storage.
3. **Skill and Requirement Analysis:** Normalized skill extraction matches `139` skills across `8` categories, maps related-skill evidence separately, and classifies job-description lines into mandatory or nice-to-have requirements.
4. **Scoring and Recommendations:** `job_matcher.py` computes exact coverage, chunked `all-MiniLM-L6-v2` semantic similarity, and the weighted overall score. After redacting emails, phone numbers, URLs, and guessed first-line names, Ollama (`deepseek-r1:1.5b`) runs up to `3` validated attempts.
5. **Results and History Persistence:** FastAPI returns scores, requirement statuses, and filtered recommendations to React. When `HISTORY_ENABLED=true`, only summary metadata (filename, timestamp, scores, skill maps, and recommendations—never PDF bytes, raw resume text, full JDs, or quoted requirement lines) is saved in SQLite (`backend/data/resumeai.db`).

---

## 2. Core Modules

### 2.1 Backend (`backend/app/`)

| Module | File | Summary |
| :--- | :--- | :--- |
| **App & CORS** | [main.py](../backend/app/main.py) | Startup DB init, background embedding preload, strict `CORSMiddleware` (`allow_credentials=False`). |
| **Config** | [config.py](../backend/app/config.py) | Reads `CORS_ORIGINS`, `HISTORY_ENABLED`, and `MAX_JOB_DESCRIPTION_CHARS`. |
| **Health** | [health.py](../backend/app/routes/health.py) | Lightweight `GET /` and `GET /api/health` liveness checks. |
| **Resume Route** | [resumes.py](../backend/app/routes/resumes.py) | Handles `POST /api/resumes/parse`, request deduplication (`_inflight_analyses`), and 10-min cache (`_analysis_cache`, max `8` items). |
| **History Routes** | [history.py](../backend/app/routes/history.py) | `GET /api/history`, `/insights`, `/{id}`, and `DELETE /{id}` (returns `403` if `HISTORY_ENABLED=false`). |
| **SQLite Storage** | [history_db.py](../backend/app/database/history_db.py) | Built-in `sqlite3` persistence with parameterized queries and insights aggregation. |
| **PDF Parser** | [resume_parser.py](../backend/app/services/resume_parser.py) | Validates `.pdf` signature and size, removes icon glyphs, normalizes Unicode, optional `get_textpage_ocr`. |
| **Skill Extractor** | [skill_extractor.py](../backend/app/services/skill_extractor.py) | Compiled boundary regexes matching `139` skills across `8` ordered categories (including Design & UX). |
| **Related Evidence** | [related_skills.py](../backend/app/services/related_skills.py) | Maps missing job skills to adjacent resume evidence without altering `match_score`. |
| **Requirements** | [requirement_extractor.py](../backend/app/services/requirement_extractor.py) | Extracts priority, skills, years, portfolio, degree, `9` soft skills, `9` domains, and assessment tier. |
| **Job Matcher** | [job_matcher.py](../backend/app/services/job_matcher.py) | Lazy-loads `all-MiniLM-L6-v2` (local cache first), chunks text (`160` words, `30` overlap), computes scores. |
| **Privacy Filter** | [privacy.py](../backend/app/utils/privacy.py) | Masks emails, phone numbers, and profile/web URLs before LLM prompts. |
| **LLM Client** | [recommendation_service.py](../backend/app/services/recommendation_service.py) | Serialized Ollama calls (`_ollama_lock`), up to `3` attempts (`240s` budget), strict output filtering. |

### 2.2 Frontend (`frontend/src/`)

| Module | File | Summary |
| :--- | :--- | :--- |
| **Shell & Bundling** | [App.jsx](../frontend/src/App.jsx), [vite.config.js](../frontend/vite.config.js) | Sidebar routing with `React.lazy` views and split `react` / `charts` vendor chunks. |
| **Analysis Input** | [Dashboard.jsx](../frontend/src/pages/Dashboard.jsx), [ResumeUpload.jsx](../frontend/src/components/ResumeUpload.jsx) | Drag-and-drop PDF picker, JD editor (`5,000` char cap), sample JD, `AbortController`. |
| **Results View** | [AnalysisDashboard.jsx](../frontend/src/components/AnalysisDashboard.jsx) | KPI cards, Recharts charts, requirement breakdown, LLM advice, masked text toggle. |
| **History & Insights** | [HistoryPage.jsx](../frontend/src/pages/HistoryPage.jsx), [CareerInsights.jsx](../frontend/src/pages/CareerInsights.jsx) | Saved analysis browser, record drill-down/delete, and longitudinal score trends. |
| **API & Helpers** | [api.js](../frontend/src/services/api.js), [analysisSummary.js](../frontend/src/utils/analysisSummary.js) | Axios client (`300s` timeout), request deduplication, view models, and `redactContactInfo`. |

---

## 3. Scoring & AI Methodology

1. **Exact Skill Match:**
   `match_score = matched unique recognized job skills / total unique recognized job skills × 100`
   - Returns `null` when zero catalog skills appear in the job description; fewer than `3` job skills triggers a low-confidence warning.

2. **Semantic Similarity (`sentence-transformers/all-MiniLM-L6-v2`):**
   - Documents over `160` words are split into `160`-word chunks (`30`-word overlap).
   - Chunk embeddings are L2-normalized and mean-pooled per document; cosine similarity is clamped to `[0.0, 1.0]` and scaled to `0–100`.

3. **Weighted Overall Score:**
   `overall_score = 0.4 × match_score + 0.6 × semantic_score`
   - Returns `null` when either `match_score` or `semantic_score` is unavailable.

4. **LLM Recommendations (`deepseek-r1:1.5b`):**
   - Uses `num_ctx=4096`, `num_predict=1024`, `think=True`, `keep_alive="30m"`, and temperatures `0.3 / 0.5 / 0.7` across up to `3` attempts.
   - Quality filters keep `1–3` items (`1–2` sentences, up to `40` words each) and drop unclosed `<think>` blocks, third-person references, guessed candidate names, invented numbers, copied lines, missing-skill claims, off-target skills, and duplicates—never substituting fake templates.

---

## 4. Privacy & Security Controls

- **Temporary Processing vs. Persistent Storage:** Starlette's `SpooledTemporaryFile` keeps multipart uploads in memory up to `1 MB` and may temporarily spool larger uploads (up to `5 MB`) to an OS temp file while parsing the request; `resume_parser.py` reads the stream into an in-memory PyMuPDF buffer and closes all handles on completion without saving uploaded PDFs to persistent application disk or SQLite.
- **Minimal SQLite Schema:** `analysis_history` stores only `id`, `created_at`, `filename`, page/char counts, categorized skill maps, scores, and recommendations—never PDFs, `extracted_text`, `job_description`, or JD-quoting `requirements`.
- **Contact Masking:** `redact_contact_info()` and `candidate_name_tokens()` strip personal identifiers before LLM prompts; the frontend preview masks contact details by default.

---

## 5. Verification & Test Results

### 5.1 Automated Offline Suites (`main`)

| Check | Command | Result | Scope |
| :--- | :--- | :--- | :--- |
| **Backend Tests** | `.\venv\Scripts\python.exe -m pytest -q` | **170 passed, 1 skipped** (`26.22s`) | Parsing, skills, matching, requirements, LLM filters, history privacy, deployment config ([conftest.py](../backend/tests/conftest.py)). |
| **Real-PDF Icon Test** | `RESUMEAI_LOCAL_RESUME` set -> `pytest tests\test_pdf_icon_glyphs.py -v` | **5 passed** (`0.86s`) | Verified `4,221`-char real PDF parsed with `warnings=[]` and zero icon glyphs. |
| **Frontend Tests** | `npm test` | **34 passed** (`1.00s`) | View models, coverage rules, redaction, insights, timeouts, bundle splits ([frontend/tests/](../frontend/tests/analysisSummary.test.mjs)). |
| **Frontend Build** | `npm run build` | **Passed** (`16.89s`) | `2060` modules built (`index`: `87.61 kB`, `react`: `145.36 kB`, `charts`: `432.77 kB`). |

<details>
<summary>Backend Test Files (10 modules under backend/tests/)</summary>

- [test_resume_parser.py](../backend/tests/test_resume_parser.py) & [test_pdf_icon_glyphs.py](../backend/tests/test_pdf_icon_glyphs.py)
- [test_skill_extractor.py](../backend/tests/test_skill_extractor.py) & [test_job_matcher.py](../backend/tests/test_job_matcher.py)
- [test_requirements.py](../backend/tests/test_requirements.py) & [test_role_relevance.py](../backend/tests/test_role_relevance.py)
- [test_quality_fixes.py](../backend/tests/test_quality_fixes.py) & [test_recommendation_service.py](../backend/tests/test_recommendation_service.py)
- [test_history.py](../backend/tests/test_history.py) & [test_deployment_config.py](../backend/tests/test_deployment_config.py)

</details>

### 5.2 Live Integration Validation (`all-MiniLM-L6-v2` + Ollama `deepseek-r1:1.5b`)

Tested on an isolated Uvicorn port with a temporary SQLite DB and a `1`-page resume (`17` skills detected; personal identifiers redacted):

| Job Description | Exact Match | Semantic | Overall | Requirement Coverage | LLM Time / Attempts | Wall Time |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Product Designer** *(cold MiniLM)* | `22.2%` (`2/9`) | `37.5%` | `31.4%` | `partial` (`11/12` lines) | `184.74s` (`3` attempts) | `229.32s` |
| **Machine Learning Engineer** | `35.3%` (`6/17`) | `51.5%` | `45.0%` | `partial` (`9/9` lines) | `59.44s` (`1` attempt) | `62.01s` |
| **Python Developer** | `50.0%` (`8/16`) | `55.7%` | `53.4%` | `partial` (`9/9` lines) | `205.22s` (`3` attempts) | `207.04s` |

Privacy verification confirmed `0` raw emails remaining, `0` name leaks across all `9` recommendations, zero leaked PDF/JD/email bytes in SQLite, and clean deletion via `DELETE /api/history/{id}`.

---

## 6. Known Limitations & Planned Work

### Limitations
- **Small-Model Quality (`deepseek-r1:1.5b`):** Strict filters can return fewer than `3` recommendations (or `incomplete`), and rare phrasing edge cases can still occur (such as advising to learn an existing matched skill or saying *"leverage your experience"* on missing tools).
- **Rule & Heuristic Bounds:** Extraction covers `139` catalog skills, `9` soft skills, `9` domains, experience years, degree, and portfolio rules; standalone JD role headers can return `role_title=None`, and candidate-name detection checks only `2–4` capitalized words on the first line.
- **CPU Latency & Process Scope:** Serialized Ollama retries (`_ollama_lock`) reached `207–229s` on 3-attempt CPU runs; `_analysis_cache` and `_inflight_analyses` are single-process in-memory stores.
- **Deployment Readiness Gaps:** No user authentication, API rate limiting, SQLite retention expiry, or encryption at rest; Python dependencies are locked (`requirements-torch-cpu.txt`, `requirements-lock.txt`, `requirements-dev-lock.txt`), while native Render Python lacks Tesseract OCR (`HTTP 422` on image-only PDFs).

### Planned Improvements
- Add user authentication, per-user history scoping, retention limits, and API rate limiting before public history enablement.
- Execute live Render staging deployment ([DEPLOYMENT.md](../DEPLOYMENT.md)).
- Add ATS formatting checks and chunk-level explainable semantic highlights.
