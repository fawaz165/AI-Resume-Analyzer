# AI Resume Analyzer — Technical Documentation

Technical overview of the **ResumeAI** codebase (`main`), detailing its system architecture, modules, scoring and LLM pipelines, privacy controls, verified test results, and known limitations.

> **Deployment Note:** All local application features and test suites below are implemented and verified. Cloud deployment files ([render.yaml](../render.yaml), [DEPLOYMENT.md](../DEPLOYMENT.md), [deploy/ollama/](../deploy/ollama/Dockerfile)) are prepared only and have not been deployed to a live Render instance.

---

## 1. System Architecture & Data Flow

### 1.1 Component Overview

```mermaid
flowchart LR
    User["User Browser"] -->|"Static Assets"| UI["React 18 + Vite 6 SPA"]
    UI -->|"GET /api/health"| HealthRoute["Health Router"]
    UI -->|"POST /api/resumes/parse"| ParseRoute["Resumes Router"]
    UI -->|"GET / DELETE /api/history & /insights"| HistoryRoute["History Router"]

    ParseRoute --> Parser["resume_parser.py (PyMuPDF In-Memory)"]
    ParseRoute --> Cache["In-Flight Dedupe & 10-Min Memory Cache"]
    ParseRoute --> Skills["skill_extractor.py (139 Skills / 8 Categories)"]
    ParseRoute --> Matcher["job_matcher.py (Exact + Requirements + MiniLM)"]
    ParseRoute --> LLM["recommendation_service.py (Ollama Client)"]
    LLM -->|"Redacts Contact & URLs"| Privacy["privacy.py"]
    LLM <-->|"POST /api/generate (Local / Private)"| Ollama["Ollama (deepseek-r1:1.5b)"]
    Matcher --> Embeddings["all-MiniLM-L6-v2 (Local Cache)"]

    ParseRoute -->|"Summary Only (when HISTORY_ENABLED=true)"| DB["history_db.py (sqlite3)"]
    HistoryRoute -->|"Parameterized SQL"| DB
    DB <--> SQLiteFile[("backend/data/resumeai.db")]
```

### 1.2 Request Execution & Privacy Pipeline (`POST /api/resumes/parse`)

```mermaid
sequenceDiagram
    participant B as Browser UI
    participant R as FastAPI Parse Route
    participant P as PyMuPDF Parser
    participant M as Matcher & Requirements
    participant O as Recommendation Service & Ollama
    participant D as SQLite History DB

    B->>R: Multipart PDF <=5 MB + optional JD <=10,000 chars
    R->>P: Extract & normalize text, strip icon glyphs, close PDF
    P-->>R: extracted_text, total_pages, character_count, warnings
    R->>R: Check _analysis_cache & _inflight_analyses via SHA-256 key
    R->>M: extract_skills + evaluate_requirements + MiniLM cosine similarity
    M-->>R: match_score, semantic_score, overall_score, related_skills, requirements
    R->>R: Skip LLM if request.is_disconnected is true
    R->>O: Pass excerpt; redact emails/phones/URLs & mask candidate name
    O-->>O: Up to 3 attempts (num_ctx=4096, num_predict=1024, think=true, _ollama_lock)
    O-->>R: Up to 3 validated recommendations (or partial/incomplete status)
    Note over R,D: PDF bytes, extracted_text, job_description & requirements excluded
    R->>D: save_analysis_record if HISTORY_ENABLED=true
    D-->>R: analysis_id UUID4 + created_at UTC ISO-8601
    R-->>B: JSON ResumeParseResponse
```

---

## 2. Module Breakdown

### 2.1 Backend (`backend/app/`)

| Module | File | Responsibility |
| :--- | :--- | :--- |
| **App Entry & CORS** | [main.py](../backend/app/main.py) | Initializes FastAPI lifespan (SQLite schema init when `history_enabled()` is true; background preload thread for `all-MiniLM-L6-v2`) and strict `CORSMiddleware` (`allow_credentials=False`, `GET`/`POST`/`DELETE`/`OPTIONS`). |
| **Configuration** | [config.py](../backend/app/config.py) | Reads `CORS_ORIGINS` / `FRONTEND_ORIGIN`, `HISTORY_ENABLED`, and `MAX_JOB_DESCRIPTION_CHARS` (`10000` default). |
| **Health Endpoint** | [health.py](../backend/app/routes/health.py) | Lightweight `GET /` and `GET /api/health` checks without triggering model loading. |
| **Analysis Endpoint** | [resumes.py](../backend/app/routes/resumes.py) | Orchestrates `POST /api/resumes/parse`, concurrent request coalescing (`_inflight_analyses`), bounded 10-minute result cache (`_analysis_cache`, max `8` entries, skipping transient LLM errors), stage timing logs (`resumeai.timing`), and summary persistence. |
| **History & Insights API** | [history.py](../backend/app/routes/history.py) | Enforces `HISTORY_ENABLED` (`403` when disabled) across `GET /api/history`, `GET /api/history/insights`, `GET /api/history/{id}`, and `DELETE /api/history/{id}`. |
| **SQLite Layer** | [history_db.py](../backend/app/database/history_db.py) | Built-in `sqlite3` persistence defaulting to `backend/data/resumeai.db` (`RESUMEAI_DB_PATH` override) using `?`-parameterized queries and insights aggregation (`aggregate_history_insights`). |
| **PDF Parser** | [resume_parser.py](../backend/app/services/resume_parser.py) | Enforces `.pdf` suffix, `%PDF-` signature, `5 MB` max size, non-encrypted checks, span-level icon-glyph stripping, Unicode NFC normalization, unreliable-text detection, and optional Tesseract OCR fallback (`get_textpage_ocr`). |
| **Skill Extractor** | [skill_extractor.py](../backend/app/services/skill_extractor.py) | Compiled longest-first boundary regex matching **139 canonical skills across 8 categories** (`Programming Languages`: 22, `Frameworks & Libraries`: 20, `AI & Machine Learning`: 20, `Databases`: 16, `Cloud`: 10, `DevOps`: 15, `Networking`: 13, `Design & UX`: 23). |
| **Related Evidence** | [related_skills.py](../backend/app/services/related_skills.py) | Maps missing job skills to adjacent resume skills (`RELATED_SKILL_EVIDENCE`), surfaced separately without changing `match_score`. |
| **Requirement Extractor** | [requirement_extractor.py](../backend/app/services/requirement_extractor.py) | Classifies JD lines into `mandatory` vs. `nice_to_have` requirements across skills, experience years, portfolio (enforcing design evidence for design roles), degree, `9` soft skills, and `9` domains; assigns assessment tier (`none`, `limited`, `partial`, `comprehensive`). |
| **Semantic & Hybrid Matcher** | [job_matcher.py](../backend/app/services/job_matcher.py) | Lazy-loads `all-MiniLM-L6-v2` (local cache first), chunks long inputs (`160` words, `30`-word overlap), computes mean-normalized cosine similarity, and merges skill, requirement, and semantic results. |
| **Contact Redactor** | [privacy.py](../backend/app/utils/privacy.py) | Masks email addresses, 10–15 digit phone numbers, profile links, and URLs via `redact_contact_info`. |
| **LLM Service** | [recommendation_service.py](../backend/app/services/recommendation_service.py) | Serializes Ollama `/api/generate` calls (`_ollama_lock`), runs up to `3` attempts (`temperatures: 0.3, 0.5, 0.7`, shared `240s` budget, `20s` minimum retry threshold), and filters responses for quality and groundedness. |

### 2.2 Frontend (`frontend/src/`)

| Module | File | Responsibility |
| :--- | :--- | :--- |
| **Shell & Code Splitting** | [App.jsx](../frontend/src/App.jsx), [vite.config.js](../frontend/vite.config.js) | Sidebar workspace routing with `React.lazy`/`Suspense` and manual chunk splitting (`react` and `charts` chunks isolated from the initial bundle). |
| **Analysis Page** | [Dashboard.jsx](../frontend/src/pages/Dashboard.jsx), [ResumeUpload.jsx](../frontend/src/components/ResumeUpload.jsx) | Drag-and-drop PDF upload, `5,000`-char JD editor with sample loader, `AbortController` cleanup, and lazy results mount. |
| **Results Dashboard** | [AnalysisDashboard.jsx](../frontend/src/components/AnalysisDashboard.jsx) | Renders score KPIs, coverage badge, Recharts pie & category bar charts, JD requirement status breakdown, LLM recommendations, strengths/gaps card, and masked text preview with reveal toggle. |
| **History & Insights Pages** | [HistoryPage.jsx](../frontend/src/pages/HistoryPage.jsx), [CareerInsights.jsx](../frontend/src/pages/CareerInsights.jsx) | Lists, inspects, and deletes saved analyses; charts score trends and recurring gaps from `/api/history/insights`. |
| **API & View Helpers** | [api.js](../frontend/src/services/api.js), [analysisSummary.js](../frontend/src/utils/analysisSummary.js) | Axios client (`300s` parse timeout, in-flight deduplication) and pure summary/redaction helpers (`redactContactInfo`). |

---

## 3. AI Models & Matching Methodology

1. **Exact Skill Match & Coverage:**
   $$\text{match\_score} = \frac{\text{Matched unique recognized job skills}}{\text{Total unique recognized job skills}} \times 100$$
   Returns `null` when zero catalog skills are detected in the job description; scores derived from fewer than `3` job skills are flagged as low-confidence.
2. **Semantic Similarity (`sentence-transformers/all-MiniLM-L6-v2`):**
   Texts exceeding `160` words are split with a `30`-word overlap. Chunk embeddings are L2-normalized and mean-pooled per document; cosine similarity is clamped to `[0.0, 1.0]` and scaled to `0–100` (rounded to 1 decimal place).
3. **Weighted Overall Score:**
   $$\text{overall\_score} = 0.4 \times \text{match\_score} + 0.6 \times \text{semantic\_score}$$
   Returns `null` if either `match_score` or `semantic_score` is unavailable.
4. **Constrained Local LLM Recommendations (`deepseek-r1:1.5b`):**
   Prompted with matched skills, prioritized unmet requirements, and contact-redacted excerpts (`num_ctx=4096`, `num_predict=1024`, `think=True`, `keep_alive="30m"`). Output filtering enforces `1–2` sentences (`<=40` words per item, max `3` items) and discards unclosed `<think>` blocks, third-person references, guessed candidate names, invented metrics, copied lines, and duplicate points without inventing replacement text.

---

## 4. Privacy & Security Design

- **Zero File Retention:** Uploaded PDFs are processed exclusively in memory (`bytearray` -> PyMuPDF stream -> explicit close).
- **Scoped SQLite Persistence:** `analysis_history` stores `id`, `created_at`, `filename`, page/character counts, categorized skill maps, scores, and recommendations—explicitly excluding PDF bytes, `extracted_text`, `job_description`, and `requirements` (`_NOT_SAVED_TO_HISTORY`).
- **Pre-LLM & UI Redaction:** `redact_contact_info()` and `candidate_name_tokens()` strip contact info and guessed first-line names before prompts reach Ollama; the UI preview masks contact info by default.

---

## 5. Testing & Verified Results

### 5.1 Automated Offline Suites (`main`)

| Check | Command | Result | Coverage Summary |
| :--- | :--- | :--- | :--- |
| **Backend (`pytest`)** | `.\venv\Scripts\python.exe -m pytest -q` | **170 passed, 1 skipped** (`26.22s`) | PDF error/privacy checks ([test_resume_parser.py](../backend/tests/test_resume_parser.py)), icon glyph removal ([test_pdf_icon_glyphs.py](../backend/tests/test_pdf_icon_glyphs.py)), skill regexes ([test_skill_extractor.py](../backend/tests/test_skill_extractor.py)), matching/chunking ([test_job_matcher.py](../backend/tests/test_job_matcher.py)), requirement priority ([test_requirements.py](../backend/tests/test_requirements.py)), LLM filtering ([test_quality_fixes.py](../backend/tests/test_quality_fixes.py), [test_role_relevance.py](../backend/tests/test_role_relevance.py), [test_recommendation_service.py](../backend/tests/test_recommendation_service.py)), SQLite privacy ([test_history.py](../backend/tests/test_history.py)), and env config ([test_deployment_config.py](../backend/tests/test_deployment_config.py)). Skipped case requires `RESUMEAI_LOCAL_RESUME`. |
| **Real-PDF Icon Test** | `RESUMEAI_LOCAL_RESUME` set -> `pytest tests\test_pdf_icon_glyphs.py -v` | **5 passed** (`0.86s`) | Confirmed 1-page real resume (`4,221` chars) parsed cleanly with `warnings=[]` and zero icon-glyph artifacts. |
| **Frontend Unit Tests** | `npm test` | **34 passed** (`1.00s`) | View-model transforms, requirement grouping, redaction, Career Insights, timeout handling, and bundle code splitting ([analysisSummary.test.mjs](../frontend/tests/analysisSummary.test.mjs), [api.test.mjs](../frontend/tests/api.test.mjs), [qualityFixes.test.mjs](../frontend/tests/qualityFixes.test.mjs), [requirements.test.mjs](../frontend/tests/requirements.test.mjs)). |
| **Production Build** | `npm run build` | **Passed** (`16.89s`) | `2060` modules transformed; code-split chunks (`index`: `87.61 kB`, `react`: `145.36 kB`, `charts`: `432.77 kB`). |

### 5.2 Live Integration Validation (`all-MiniLM-L6-v2` + Ollama `deepseek-r1:1.5b`)

Executed against an isolated Uvicorn instance on a spare localhost port with a temporary SQLite DB and a real `1`-page resume (`17` skills detected; personal identifiers redacted):

| Job Description | Exact Match | Semantic | Overall | Requirement Coverage | LLM Time / Attempts | Wall Time |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Product Designer** *(cold MiniLM `34.22s`)* | `22.2%` (`2/9`) | `37.5%` | `31.4%` | `partial` (`11/12` lines, `1` unrecognized) | `184.74s` (`3` attempts) | `229.32s` |
| **Machine Learning Engineer** *(warm)* | `35.3%` (`6/17`) | `51.5%` | `45.0%` | `partial` (`9/9` lines; `2` related skills) | `59.44s` (`1` attempt) | `62.01s` |
| **Python Developer** *(warm)* | `50.0%` (`8/16`) | `55.7%` | `53.4%` | `partial` (`9/9` lines; `2` related skills) | `205.22s` (`3` attempts) | `207.04s` |

Privacy audit confirmed `0` remaining raw emails, `0` name leaks across all `9` recommendations, zero leaked PDF/JD/email bytes in SQLite, and clean deletion via `DELETE /api/history/{id}`.

---

## 6. Known Limitations & Planned Improvements

### Current Limitations
- **Small-Model Quality (`deepseek-r1:1.5b`):** Multi-attempt filtering can return `<3` recommendations (or `incomplete`) if candidate lines fail checks, and subtle `1.5B` edge cases can still occur (such as advising *"Learn Python"* when already matched, or *"leverage your experience"* on missing tools).
- **Rule & Catalog Boundaries:** Extraction relies on `139` skills, `9` soft skills, `9` domains, degree, experience, and portfolio heuristics; standalone JD headers can yield `role_title=None`, and candidate-name detection checks only `2–4` capitalized words on the first line.
- **CPU Latency & Single-Process State:** Serialized retries (`_ollama_lock`) reached `207–229s` on 3-attempt CPU runs; `_analysis_cache` and `_inflight_analyses` are single-process memory structures.
- **Public Security Gaps:** No authentication, rate limiting, DB retention expiry, or at-rest SQLite encryption; dependency versions are unpinned ranges (`requirements.txt`, `package.json`), and native Render Python lacks Tesseract OCR (`HTTP 422` on image-only PDFs).

### Planned Improvements
- Add user authentication, per-user history isolation, retention policies, and request rate limiting before public history enablement.
- Pin dependency lockfiles and execute live Render staging deployment ([DEPLOYMENT.md](../DEPLOYMENT.md)).
- Add ATS formatting/keyword checks and chunk-level explainable semantic matching.
