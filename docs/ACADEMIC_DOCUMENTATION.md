# AI Resume Analyzer (ResumeAI): Technical & Academic Project Documentation

> **Project Status:** Local application development and automated verification on `main` (`885f839`) are **implemented and tested**. Cloud deployment artifacts for Render (`render.yaml`, `deploy/ollama/`, `DEPLOYMENT.md`) are **prepared only and have not been deployed** to a live hosting environment.

---

## 1. Project Abstract and Problem Statement

### 1.1 Abstract

**AI Resume Analyzer (ResumeAI)** is a full-stack, privacy-focused career intelligence web application designed to evaluate how well a candidate's PDF resume aligns with a target job description (JD). The system combines deterministic, transparent rule-based analysis with local neural natural language processing (NLP) and local large language model (LLM) generation:

1. **In-Memory PDF Ingestion & Normalization:** PDFs up to 5 MB are parsed in memory using PyMuPDF (`fitz`) with icon-font glyph stripping, Unicode cleanup, undecodable-character detection, and optional Tesseract OCR fallback.
2. **Normalized Technical & Design Skill Extraction:** Regular-expression matching across **8 categories and 139 canonical skills** extracts normalized resume and job skills while mapping related evidence separately without inflating exact scores.
3. **Structured Requirement & Priority Assessment:** Job-description lines are parsed into *must-have* (`mandatory`) and *nice-to-have* (`nice_to_have`) requirements covering skills, experience duration, portfolio evidence (including design-role specificity), education degree, domain background, and soft skills.
4. **Hybrid Quantitative Scoring:** Exact skill coverage (`match_score`), chunked `sentence-transformers/all-MiniLM-L6-v2` cosine similarity (`semantic_score`), and weighted alignment (`overall_score = 0.4 * match_score + 0.6 * semantic_score`, `null` when either component is unavailable) are computed alongside explicit coverage indicators.
5. **Grounded Local LLM Recommendations:** Local Ollama (`deepseek-r1:1.5b`) generates up to 3 concise, quality-filtered recommendations grounded in matched skills, unmet requirements, and contact-redacted resume text, without ever fabricating fallback text.
6. **Privacy-First Persistence & Analytics:** Completed summaries are persisted to a local SQLite database (`backend/data/resumeai.db`) without retaining uploaded PDF binaries, raw extracted resume text, full job descriptions, or quoted JD requirement lines. A code-split React + Vite interface exposes **Resume Analysis**, **Analysis History**, and **Career Insights** views.

### 1.2 Problem Statement

Job seekers routinely submit resumes without objective visibility into how well their documented experience matches specific job requirements:

- **Opaque Gap Identification:** Manual comparison between multi-section resumes and unstructured job postings frequently misses normalized skill aliases (e.g., `JS` vs. `JavaScript`, `Postgres` vs. `PostgreSQL`), implied priorities (*must-have* vs. *nice-to-have*), and non-skill criteria such as domain experience or portfolio requirements.
- **Misleading Single-Metric Tools:** Pure keyword counters fail to capture semantic similarity between differently phrased experiences, whereas unconstrained generative AI tools often hallucinate qualifications a candidate does not possess or give generic boilerplate advice.
- **Privacy Risks of Cloud Analyzers:** Third-party online resume checkers typically require uploading raw resumes and personal contact details to external servers.

AI Resume Analyzer addresses these challenges by running semantic embeddings (`all-MiniLM-L6-v2`) and generative recommendations (`deepseek-r1:1.5b`) locally, separating exact skill coverage from semantic similarity and requirement-level status (*met*, *missing*, *can't verify*), redacting personal contact details before LLM inference, and excluding raw documents from persistent storage.

---

## 2. Objectives and Scope

### 2.1 Primary Objectives

- Build an intuitive, responsive single-page workspace (**Resume Analysis**, **Analysis History**, and **Career Insights**) using React, Vite, and Recharts.
- Extract selectable text reliably from PDF resumes in memory without writing uploaded files to disk.
- Identify normalized skills across engineering, data/AI, cloud/DevOps, and Design/UX domains with alias normalization and deduplication.
- Distinguish *must-have* from *nice-to-have* JD requirements (skills, experience years, portfolio, degree, domains, soft skills) and flag unrecognized JD lines honestly.
- Combine exact skill match (`match_score`) with chunked semantic similarity (`semantic_score`) into a transparent `overall_score`.
- Generate personalized, grounded improvement advice using a local Ollama LLM (`deepseek-r1:1.5b`) with strict post-generation validation.
- Persist privacy-safe analysis summaries in SQLite (`sqlite3`) for historical tracking and longitudinal Career Insights, with a server-side toggle (`HISTORY_ENABLED`) for public deployments.

### 2.2 Scope Distinction: Implemented vs. Prepared vs. Planned

| Status | Included Capabilities |
| :--- | :--- |
| **Implemented & Verified (Local Workspace / `main`)** | In-memory PyMuPDF PDF parsing + icon glyph stripping + optional Tesseract OCR fallback; regex extraction across 8 categories (139 skills); related-skill evidence map; JD requirement parser; `all-MiniLM-L6-v2` semantic similarity & hybrid score; Ollama `deepseek-r1:1.5b` multi-attempt recommendations with quality & privacy filtering; SQLite persistence (`analysis_history`, list/detail/delete, Career Insights aggregation); code-split React UI; Windows batch launcher (`start_project.bat`); 170 passing backend tests (`pytest`), 34 passing frontend tests (`npm test`), and passing Vite build. |
| **Prepared Only (Not Deployed)** | Render Blueprint (`render.yaml`) defining `resumeai-web` (static site), `resumeai-api` (Python web service with 1 GB disk at `/var/data`), optional Ollama Docker container (`deploy/ollama/Dockerfile`, `deploy/ollama/start.sh`), environment configuration (`backend/app/config.py`), and `DEPLOYMENT.md`. **No live Render deployment has been executed.** |
| **Out of Scope / Future Work** | User authentication/OAuth, per-user history ownership & data retention expiry, API rate limiting, ATS formatting/keyword scoring, dependency lockfile pinning, and database encryption at rest. |

---

## 3. Literature-Review Outline

To ground the architectural choices of AI Resume Analyzer, the project draws upon four established technical areas in automated recruitment and document analysis:

1. **Structured Document Parsing & PDF Text Recovery**
   - Multi-column PDF layouts, custom font encodings, missing Unicode ToUnicode maps, and icon fonts (e.g., FontAwesome glyphs mapped to Printable ASCII/Latin-1 code points) distort naive text extraction.
   - *Design choice applied:* Span-level font inspection with PyMuPDF (`fitz`), private-use glyph cleanup, Unicode NFC normalization, reliability heuristics, and conditional Tesseract OCR (`get_textpage_ocr`) when `tessdata` is available.
2. **Dictionary/Pattern Skill Extraction vs. Related-Skill Graphs**
   - Exact canonical skill dictionaries using word-boundary and boundary-aware regex prevent substring false positives (e.g., matching `Java` inside `JavaScript` or `C` inside `CI/CD`) while normalizing aliases (`TS` -> `TypeScript`, `k8s` -> `Kubernetes`).
   - *Design choice applied:* Case-insensitive compiled boundary regex patterns with a curated taxonomy (`SKILL_CATALOG`) paired with a separate curated evidence map (`RELATED_SKILL_EVIDENCE`) so adjacent technologies inform users without corrupting exact match ratios.
3. **Dense Sentence Embeddings for Resume–JD Semantic Alignment**
   - Lexical matching misses conceptual overlap between job descriptions and project narratives. Lightweight bi-encoder transformers such as MiniLM (`sentence-transformers/all-MiniLM-L6-v2`, 384-dimensional embeddings) provide fast CPU cosine similarity.
   - *Design choice applied:* Overlapping word chunking (`160` words, `30`-word overlap), L2-normalized chunk mean pooling, and cosine similarity scaled to `0–100`, weighted `0.6` alongside `0.4` exact skill score.
4. **Constrained Local LLM Guidance & Hallucination Mitigation**
   - Small open-weight reasoning models (`deepseek-r1:1.5b`) preserve data locality on consumer hardware but can emit incomplete `<think>` blocks, fabricated metrics, third-person references, or advice assuming missing skills already exist.
   - *Design choice applied:* Explicit separation of *met*, *missing*, and *unverified* requirement facts in the prompt, PII/contact redaction, candidate name masking, and deterministic multi-stage post-filtering rather than unconstrained generation.

---

## 4. System Architecture and Data-Flow Diagrams

### 4.1 High-Level Component Architecture

```mermaid
flowchart LR
    User["User Browser"] -->|"HTTP / Static Assets"| UI["React 18 + Vite 6 SPA"]
    UI -->|"GET /api/health"| HealthRoute["Health Router"]
    UI -->|"POST /api/resumes/parse (PDF + JD)"| ParseRoute["Resumes Router"]
    UI -->|"GET / DELETE /api/history & /insights"| HistoryRoute["History Router"]

    ParseRoute --> Parser["resume_parser.py (PyMuPDF In-Memory)"]
    ParseRoute --> Cache["In-Flight Dedupe & 10-Min Memory Cache"]
    ParseRoute --> Skills["skill_extractor.py (139 Skills / 8 Categories)"]
    ParseRoute --> Matcher["job_matcher.py (Exact + Requirements + MiniLM)"]
    ParseRoute --> LLM["recommendation_service.py (Ollama Client)"]
    LLM -->|"Redacts Contact & Links"| Privacy["privacy.py (Contact & URL Redaction)"]
    LLM <-->|"POST /api/generate (Local / Private)"| Ollama["Local Ollama (deepseek-r1:1.5b)"]
    Matcher --> Embeddings["all-MiniLM-L6-v2 (Local HF Cache)"]

    ParseRoute -->|"Summary Only (when HISTORY_ENABLED=true)"| DB["history_db.py (sqlite3)"]
    HistoryRoute -->|"Parameterized SQL"| DB
    DB <--> SQLiteFile[("backend/data/resumeai.db")]
```

### 4.2 Request & Privacy Data-Flow (`POST /api/resumes/parse`)

```mermaid
sequenceDiagram
    participant B as Browser UI
    participant R as FastAPI Parse Route
    participant P as PyMuPDF Parser
    participant M as Matcher & Requirements
    participant O as Recommendation Service & Ollama
    participant D as SQLite History DB

    B->>R: Multipart PDF <=5 MB + optional JD <=10,000 API / <=5,000 UI
    R->>P: Extract & normalize text, strip icon glyphs, close PDF
    P-->>R: extracted_text, total_pages, character_count, warnings
    R->>R: Check _analysis_cache & _inflight_analyses via SHA-256 key
    R->>M: extract_skills + evaluate_requirements + all-MiniLM-L6-v2 cosine similarity
    M-->>R: match_score, semantic_score, overall_score, skills, related_skills, requirements
    R->>R: Check request.is_disconnected before LLM call
    R->>O: Pass excerpt; redact emails/phones/URLs & mask candidate name
    O-->>O: Up to 3 attempts (num_ctx=4096, num_predict=1024, think=true, _ollama_lock)
    O-->>R: Validated <=3 concise recommendations or partial/incomplete status
    Note over R,D: PDF bytes, extracted_text, job_description & requirements are excluded
    R->>D: save_analysis_record if HISTORY_ENABLED=true
    D-->>R: analysis_id UUID4 + created_at UTC ISO-8601
    R-->>B: JSON ResumeParseResponse
```

---

## 5. Module-Wise Implementation Details

### 5.1 Backend Modules (`backend/app/`)

| Module | File | Key Responsibilities & Implementation Details |
| :--- | :--- | :--- |
| **App Entry & Middleware** | [main.py](../backend/app/main.py) | Configures `FastAPI` with `lifespan` startup DB initialization (`init_db` when `history_enabled()`) and background `preload_embedding_model()` daemon thread. Configures `CORSMiddleware` with `allow_credentials=False` and `GET`, `POST`, `DELETE`, `OPTIONS`. |
| **Runtime Configuration** | [config.py](../backend/app/config.py) | Reads environment variables dynamically: `CORS_ORIGINS` / `FRONTEND_ORIGIN` (`get_cors_origins`), `HISTORY_ENABLED` (`history_enabled`), and `MAX_JOB_DESCRIPTION_CHARS` (`10000` default). |
| **Health Route** | [health.py](../backend/app/routes/health.py) | Exposes `GET /` and `GET /api/health` returning service operational status without loading heavy models synchronously. |
| **Resume Analysis Route** | [resumes.py](../backend/app/routes/resumes.py) | Implements `POST /api/resumes/parse`. Validates JD length (`422` if over limit), extracts PDF text in memory, deduplicates concurrent identical requests (`_inflight_analyses`), caches up to 8 completed analyses for 600s (`_analysis_cache`) while skipping cache for transient LLM failures (`unavailable`/`timeout`/`incomplete`/`model_missing`), logs stage timings to `resumeai.timing`, saves summary metadata (excluding `requirements` via `_NOT_SAVED_TO_HISTORY`) if `history_enabled()`, and returns `ResumeParseResponse`. |
| **History & Insights Routes** | [history.py](../backend/app/routes/history.py) | Protected by `require_history_enabled` (`403` when `HISTORY_ENABLED=false`). Exposes `GET /api/history` (paginated), `GET /api/history/insights` (aggregated KPIs & score trend), `GET /api/history/{analysis_id}`, and `DELETE /api/history/{analysis_id}`. |
| **SQLite Persistence** | [history_db.py](../backend/app/database/history_db.py) | Built-in `sqlite3` storage defaulting to `backend/data/resumeai.db` (`RESUMEAI_DB_PATH` override). Uses `?`-parameterized SQL queries for `analysis_history`, raises `HistoryDatabaseError` on DB failures, and computes aggregated `get_history_insights` metrics. |
| **PDF Parser** | [resume_parser.py](../backend/app/services/resume_parser.py) | Enforces `.pdf` suffix, `%PDF-` signature, 5 MB limit (`MAX_PDF_SIZE`), non-encrypted check, span-level icon-font glyph removal, Unicode NFC/whitespace cleanup, unreliable character heuristic, optional PyMuPDF Tesseract OCR (`get_textpage_ocr`), and strict upload/document closure. |
| **Skill Extractor** | [skill_extractor.py](../backend/app/services/skill_extractor.py) | Matches **139 canonical skills across 8 ordered categories** (`Programming Languages`: 22, `Frameworks & Libraries`: 20, `AI & Machine Learning`: 20, `Databases`: 16, `Cloud`: 10, `DevOps`: 15, `Networking`: 13, `Design & UX`: 23) using custom boundary regexes that tolerate punctuation tokens (`C++`, `C#`, `.NET`, `CI/CD`). |
| **Related Skill Evidence** | [related_skills.py](../backend/app/services/related_skills.py) | Maps missing job skills to adjacent skills detected on the resume (`RELATED_SKILL_EVIDENCE`), reported informatively without altering `match_score`. |
| **Requirement Extractor** | [requirement_extractor.py](../backend/app/services/requirement_extractor.py) | Parses JD lines, identifies headings/phrasing for `mandatory` vs. `nice_to_have`, evaluates skills, `Portfolio` (enforcing design evidence for design roles), years of experience, degree, `SOFT_SKILL_CATALOG` (9), `DOMAIN_CATALOG` (9), unrecognized lines, and assessment tier (`none`, `limited`, `partial`, `comprehensive`). |
| **Job & Semantic Matcher** | [job_matcher.py](../backend/app/services/job_matcher.py) | Lazy-loads `all-MiniLM-L6-v2` (local cache first), chunks text (`160` words, `30`-word overlap), calculates cosine similarity (`semantic_score`), exact `match_score`, weighted `overall_score`, and combines `related_skills` + `requirements`. |
| **Privacy Redactor** | [privacy.py](../backend/app/utils/privacy.py) | Redacts emails (`[email]`), 10–15 digit phones (`[phone]`), profile links (`[profile link]`), and URLs (`[link]`) via `redact_contact_info`. |
| **LLM Recommendations** | [recommendation_service.py](../backend/app/services/recommendation_service.py) | Calls Ollama `/api/generate` with `_ollama_lock`, `OLLAMA_THINK=true`, `OLLAMA_NUM_PREDICT=1024`, and up to `OLLAMA_MAX_ATTEMPTS=3` retries (temperatures `0.3`, `0.5`, `0.7` sharing `OLLAMA_TIMEOUT_SECONDS=240`, skipping retries when `<20s` remain). Calls `redact_contact_info` and `candidate_name_tokens`, validates completeness, and rejects third-person phrasing, guessed names, invented numbers, copied lines, missing-skill claims, off-target resume skills, and repeated requirements. |

### 5.2 Frontend Modules (`frontend/src/`)

| Module | File | Key Responsibilities |
| :--- | :--- | :--- |
| **App Shell & Lazy Routing** | [App.jsx](../frontend/src/App.jsx) | Responsive sidebar navigation (**Resume Analysis**, **Analysis History**, **Career Insights**), live API connection health card, and `React.lazy` + `Suspense` loading for secondary pages. |
| **Main Analysis Workspace** | [Dashboard.jsx](../frontend/src/pages/Dashboard.jsx) | Handles PDF upload state, job description input (`5,000` char UI cap + sample Product Designer JD), cancellation via `AbortController`, privacy notices, and lazy-loaded `<AnalysisDashboard />`. |
| **PDF Upload Control** | [ResumeUpload.jsx](../frontend/src/components/ResumeUpload.jsx) | Drag-and-drop and click file picker enforcing PDF validation before upload. |
| **Analytics Dashboard** | [AnalysisDashboard.jsx](../frontend/src/components/AnalysisDashboard.jsx) | Displays Card 01 (Overall Match Score + formula + coverage), Card 02 (Semantic AI Similarity), Card 03 (AI Insights & Recommendations), Card 04 (Gaps, Strengths & Next Steps), Recharts Pie & Category Bar charts, JD Requirement Breakdown (`mandatory` vs. `nice_to_have`), All Detected Skills, extraction/OCR warnings, and masked extracted-text preview with reveal toggle. |
| **History View** | [HistoryPage.jsx](../frontend/src/pages/HistoryPage.jsx) | Lists saved analyses with timestamps, IDs, score pills, matched/missing skill chips, full `<AnalysisDashboard />` drill-down, two-step delete confirmation, and `403` disabled-history handling. |
| **Career Insights View** | [CareerInsights.jsx](../frontend/src/pages/CareerInsights.jsx) | Fetches `/api/history/insights`, showing average overall/exact/semantic scores, pooled skill coverage, strongest categories, recurring missing skills, and a Recharts chronological score trend chart. |
| **API Client** | [api.js](../frontend/src/services/api.js) | Axios client (`VITE_API_URL` base URL) with `300,000 ms` analysis timeout, client-side in-flight request deduplication (`inFlightAnalysis`), and normalized error messages. |
| **View Model & Privacy Helpers** | [analysisSummary.js](../frontend/src/utils/analysisSummary.js) | Pure functions shaping dashboard cards, chart data, strengths/improvement areas, requirement summaries, career insights aggregation, and UI contact-info masking (`redactContactInfo`). |
| **Bundle Chunking Config** | [vite.config.js](../frontend/vite.config.js) | Splits `react` and `charts` (`recharts` + `d3-*`) into dedicated chunks so initial landing load remains minimal. |

---

## 6. Technologies and AI Models Used

### 6.1 Application & Infrastructure Stack

| Layer | Technologies Used (Verified in `requirements.txt` / `package.json`) |
| :--- | :--- |
| **Frontend UI & Tooling** | React `^18.3.1`, Vite `^6.0.7`, `@vitejs/plugin-react ^4.3.4`, Axios `^1.7.9`, Recharts `^2.15.0`, Lucide React `^0.468.0`, CSS3 (`App.css`, `index.css`), Node.js `>=22` (`node --test`). |
| **Backend API & Parsing** | Python `3.11.4` (tested; `3.10+` supported), FastAPI, Uvicorn (`uvicorn[standard]`), `python-multipart`, PyMuPDF (`PyMuPDF>=1.24,<2`), Pydantic; test extras `pytest` and `httpx2` (`backend/requirements-dev.txt`). |
| **ML & Numerical Libraries** | Direct dependencies: `sentence-transformers`, `scikit-learn` (`cosine_similarity`); transitive/build runtimes: `numpy` and `torch` (CPU PyTorch index specified in `render.yaml`). |
| **Persistence & Local Ops** | Python built-in `sqlite3` (`backend/data/resumeai.db`), `start_project.bat` (Windows launcher with Ollama process detection/startup). |
| **Prepared Deployment** | Render Blueprint (`render.yaml`), `deploy/ollama/Dockerfile` + `deploy/ollama/start.sh` (**not yet deployed**). |

### 6.2 AI & Scoring Models

1. **Semantic Embedding Model — `sentence-transformers/all-MiniLM-L6-v2`**
   - Compact ~90 MB local sentence-transformer model cached in Hugging Face cache (`local_files_only=True` first).
   - Splits documents over `160` words into overlapping windows (`30`-word overlap), L2-normalizes each chunk embedding, computes mean-pooled document vectors for resume and JD, clamps cosine similarity to `[0.0, 1.0]`, and scales to `0–100` (rounded to 1 decimal place).
2. **Hybrid Scoring Formula**
   - $\text{match\_score} = \frac{\text{Matched unique recognized job skills}}{\text{Total unique recognized job skills}} \times 100$ (or `null` if $0$ job skills matched catalog).
   - $\text{overall\_score} = 0.4 \times \text{match\_score} + 0.6 \times \text{semantic\_score}$ (or `null` if either score is unavailable).
3. **Local Generative LLM — Ollama `deepseek-r1:1.5b`**
   - Invoked locally via HTTP `POST http://127.0.0.1:11434/api/generate` (`OLLAMA_BASE_URL`).
   - Generation settings: `num_ctx=4096`, `num_predict=1024`, `keep_alive="30m"`, `think=True` (`OLLAMA_THINK`), up to `3` attempts (`temperatures: 0.3, 0.5, 0.7`) sharing a `240s` timeout budget (`OLLAMA_TIMEOUT_SECONDS`).

---

## 7. Testing Methodology and Verified Results

### 7.1 Testing Strategy

- **Deterministic Offline Unit & API Tests:** Both backend (`pytest`) and frontend (`node --test`) test suites run offline using deterministic mocks/fakes (`FakeEmbeddingModel`, mocked `urllib.request.urlopen` for Ollama) and isolated temporary SQLite databases created per test via `RESUMEAI_DB_PATH` in [conftest.py](../backend/tests/conftest.py) so real user databases are never polluted.
- **Production Bundle Verification:** Vite production build validates JSX transformation, ES module bundling, asset chunking, and CSS compilation.

### 7.2 Automated Test Suites Covered

| Suite | File(s) | Scope Covered |
| :--- | :--- | :--- |
| **Resume Parsing** | [test_resume_parser.py](../backend/tests/test_resume_parser.py) | Single/multi-page PDFs, empty/corrupt/non-PDF/>5 MB rejections (`400`, `413`, `422`), password-protected PDFs, image-only OCR limits, `/api/health`, CORS, memory-only parsing (`tmp_path` clean), PDF/upload closure. |
| **Icon Glyph & Text Cleanup** | [test_pdf_icon_glyphs.py](../backend/tests/test_pdf_icon_glyphs.py) | FontAwesome/icon-font glyph stripping while keeping accents, bullets, and shared glyphs; optional real local PDF check (`RESUMEAI_LOCAL_RESUME`). |
| **Skill Extraction** | [test_skill_extractor.py](../backend/tests/test_skill_extractor.py) | All categories, alias normalization, case-insensitivity, deduplication, punctuation/substring boundaries, empty inputs. |
| **Job & Semantic Matching** | [test_job_matcher.py](../backend/tests/test_job_matcher.py) | Full/partial/no match, null score on non-technical JD, chunked semantic similarity + `0.4/0.6` hybrid score, graceful degradation when model is missing, local-cache singleton reuse, in-flight/cache dedupe. |
| **Requirements & Priority** | [test_requirements.py](../backend/tests/test_requirements.py) | `mandatory` vs. `nice_to_have` detection, unrecognized lines, `limited`/`partial`/`comprehensive` assessment, requirement-grounded prompt & history exclusion. |
| **Quality, Relevance & Role** | [test_quality_fixes.py](../backend/tests/test_quality_fixes.py), [test_role_relevance.py](../backend/tests/test_role_relevance.py), [test_recommendation_service.py](../backend/tests/test_recommendation_service.py) | Incomplete/unclosed `<think>` responses, related-skill evidence, gap phrasing rules, design-role portfolio evidence, candidate name/third-person rejection, invented number filtering, off-target skill filtering, duplicate-requirement filtering, contact redaction, multi-attempt retries. |
| **History & Deployment Config** | [test_history.py](../backend/tests/test_history.py), [test_deployment_config.py](../backend/tests/test_deployment_config.py) | Default DB path, save/list/detail/delete, SQL injection parameterization, privacy scan of SQLite bytes, `HISTORY_ENABLED=false` (`403`), `CORS_ORIGINS`, `MAX_JOB_DESCRIPTION_CHARS`, `DELETE` CORS preflight. |
| **Frontend View Models & Build** | [analysisSummary.test.mjs](../frontend/tests/analysisSummary.test.mjs), [api.test.mjs](../frontend/tests/api.test.mjs), [qualityFixes.test.mjs](../frontend/tests/qualityFixes.test.mjs), [requirements.test.mjs](../frontend/tests/requirements.test.mjs) | Score formatting, Recharts data shaping, coverage warnings, Card 04 selection logic, contact redaction & masking toggle, Career Insights aggregation, `300s` timeout error handling, code splitting verification. |

### 7.3 Verified Execution Results (Observed on `main` @ `885f839`)

| Check | Command | Observed Result |
| :--- | :--- | :--- |
| **Backend Test Suite (Mocked AI)** | `.\venv\Scripts\python.exe -m pytest -v` | **170 passed, 1 skipped** in `26.22s` (171 collected; `test_local_resume_icon_glyphs_removed_without_losing_words` skipped when `RESUMEAI_LOCAL_RESUME` is unset). |
| **Real-PDF Icon-Glyph Test** | `RESUMEAI_LOCAL_RESUME` set -> `pytest tests\test_pdf_icon_glyphs.py -v` | **5 passed in 0.86s** (1-page real PDF, `4221` chars, `ocr_used=False`, `warnings=[]`, zero icon glyphs remaining). |
| **Frontend Unit Tests** | `npm test` (`node --test "tests/*.test.mjs"`) | **34 passed, 0 failed** in `1002.73ms`. |
| **Frontend Production Build** | `npm run build` (`vite build`) | **Succeeded** (`2060` modules transformed, `16.89s`). Emitted code-split bundles (`index`: `87.61 kB`, `react`: `145.36 kB`, `charts`: `432.77 kB`, `AnalysisDashboard`: `24.72 kB`, `analysisSummary`: `16.09 kB`, `HistoryPage`: `10.62 kB`, `CareerInsights`: `8.10 kB`). |

### 7.4 Live End-to-End Integration Validation (Real Resume, MiniLM & Ollama `deepseek-r1:1.5b`)

Executed against an isolated FastAPI/Uvicorn instance on a spare localhost port with a temporary SQLite database and `RESUMEAI_LOCAL_RESUME` (`1` page, `4,221` characters, `17` detected skills across 6 categories; personal identifiers redacted):

| Target Job Description | Exact Match (`match_score`) | Semantic (`all-MiniLM-L6-v2`) | Overall Score | Requirement Coverage | LLM Latency & Attempts | Total Wall Time |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Product Designer** *(cold MiniLM load `34.22s`)* | `22.2%` (`2/9`) | `37.5%` | `31.4%` | `partial` (`11/12` lines, `1` unrecognized; mandatory `2` met / `7` missing / `1` unverified) | `184.74s` (`3` attempts; attempt 1 exhausted `1024`-token reasoning budget) | `229.32s` |
| **Machine Learning Engineer** *(warm)* | `35.3%` (`6/17`) | `51.5%` | `45.0%` | `partial` (`9/9` lines; mandatory `7` met / `9` missing / `1` unverified; `related_skills`: `Machine Learning`, `PostgreSQL`) | `59.44s` (`1` attempt) | `62.01s` |
| **Python Developer** *(warm)* | `50.0%` (`8/16`) | `55.7%` | `53.4%` | `partial` (`9/9` lines; mandatory `8` met / `7` missing / `2` unverified; `related_skills`: `TypeScript`, `PostgreSQL`) | `205.22s` (`3` attempts) | `207.04s` |

- **Privacy & History Persistence Checks:** `redact_contact_info()` masked `1` raw email -> `0` remaining and substituted `1` phone placeholder; `candidate_name_tokens()` masked `4` name tokens with `0` name leaks across all `9` generated recommendations. All `3` analyses persisted to temporary SQLite (`saved_count=3`, `insights_total=3`), binary scan found zero `%PDF-`, raw email, or raw JD leaks (`db_pdf_leak=False`, `db_jd_leak=False`, `db_email_matches=0`), and `DELETE /api/history/{id}` removed all temporary rows (`remaining_total=0`).

---

## 8. Results, Limitations, and Future Enhancements

### 8.1 Achieved System Results

- Delivered a working local resume-to-JD analyzer combining deterministic skill/requirement analysis (`139` skills across `8` categories plus experience, degree, domain, portfolio, and soft skills) with neural semantic similarity (`all-MiniLM-L6-v2`) and local LLM guidance (`deepseek-r1:1.5b`).
- Enforced measurable privacy guarantees verified by automated tests: raw PDF bytes, full `extracted_text`, full `job_description`, and JD-quoting `requirements` are never stored in `backend/data/resumeai.db`, and contact details/profile links are redacted before reaching the LLM.
- Kept initial frontend download footprint lightweight via code splitting while providing full interactive Recharts dashboards, Analysis History management, and longitudinal Career Insights.

### 8.2 Known Limitations

1. **Small-Model Reasoning Quality (`deepseek-r1:1.5b`):** Because validation strictly rejects copied lines, unfinished thoughts, fabricated numbers, third-person references, and off-target advice without generating fake replacements, weak model outputs can yield fewer than 3 recommendations or an `incomplete` status requiring retry. Furthermore, live validation showed that pattern filters can still pass edge-case phrasings—for example advising *"Learn Python"* when `Python` is already matched, or saying *"leverage your experience with ... Figma"* (bypassing stricter `"Highlight your ... experience"` rules) for missing skills.
2. **Pattern-Based Validation & Catalog Boundaries:** `skill_extractor.py` and `requirement_extractor.py` only recognize the curated `139` skills, `9` soft skills, `9` domains, experience years, degrees, and portfolios; unstated soft skills/domains/years resolve to `unverified`, and unrecognized JD lines reduce assessment confidence (`none`, `limited`, or `partial`). Role-title extraction (`_ROLE_TITLE_RE`) expects phrasing like *"looking for / hiring / seeking ..."*, so standalone role headings (e.g., `"Machine Learning Engineer"`) yield `role_title=None`. Additionally, `candidate_name_tokens()` only detects `2–4` capitalized words on the first non-empty line, leaving other name formats unmasked and intentionally skipping common ambiguous words.
3. **CPU Inference Latency & Single-Process State:** Sequential Ollama attempts (`_ollama_lock`, up to 3 generations) and cold embedding initialization took **`62.01s`** (1 LLM attempt, warm MiniLM) up to **`229.32s`** (3 LLM attempts + `34.22s` cold MiniLM load) on CPU hardware. In-flight deduplication and `_analysis_cache` are stored in single-process memory and do not share across multiple worker processes.
4. **No Authentication or Rate Limiting:** All API routes are unauthenticated; `HISTORY_ENABLED=false` mitigates shared-history exposure on public hosts until user accounts exist, and concurrent `POST /api/resumes/parse` calls have no per-IP throttling.
5. **Conditional OCR Support:** Image-only/scanned PDFs return HTTP `422` when Tesseract OCR (`TESSDATA_PREFIX` / `fitz.get_tessdata()`) is absent on the host (the default for Render's native Python runtime).
6. **Unpinned Dependencies & Unencrypted Local SQLite:** `requirements.txt` and `package.json` use open/caret version ranges, and `resumeai.db` has no application-level retention expiry or encryption beyond filesystem permissions.
7. **Deployment Status:** Render Blueprint configuration (`render.yaml`, `DEPLOYMENT.md`, `deploy/ollama/`) is complete in code/docs but has **not yet been deployed or verified on a live Render environment**.

### 8.3 Future Enhancements

- Implement user authentication (e.g., OAuth/OIDC), per-user ownership on `analysis_history`, retention/purge policies, and API rate limiting before enabling persistent history publicly.
- Introduce ATS keyword density and resume formatting checks alongside deeper experience-duration/recency weighting.
- Generate explainable per-chunk semantic similarity highlights showing which resume sections matched specific JD responsibilities.
- Pin exact production dependencies via lockfiles (`requirements.lock` / `package-lock.json`) and execute live staging deployment on Render.

---

## 9. Conclusion and References

### 9.1 Conclusion

AI Resume Analyzer (ResumeAI) demonstrates a modular, privacy-conscious approach to automated resume evaluation. Rather than relying solely on brittle keyword counts or opaque cloud LLMs, the application combines boundary-safe skill normalization, explicit requirement-priority tracking, local sentence-transformer embeddings, constrained local LLM recommendations, and privacy-scoped SQLite analytics. Verification against the stabilized codebase confirms 170 passing backend tests (1 local-file-conditional skip), 34 passing frontend unit tests, and a clean code-split Vite production build, while clearly documenting the remaining authentication, latency, and deployment steps needed prior to public hosting.

### 9.2 References

1. **FastAPI Framework Documentation:** <https://fastapi.tiangolo.com/>
2. **PyMuPDF (`fitz`) Documentation:** <https://pymupdf.readthedocs.io/>
3. **Sentence-Transformers (`all-MiniLM-L6-v2`) Model Card:** <https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2>
4. **Scikit-learn Pairwise Metrics (`cosine_similarity`):** <https://scikit-learn.org/stable/modules/generated/sklearn.metrics.pairwise.cosine_similarity.html>
5. **Ollama Platform (`deepseek-r1:1.5b` local `/api/generate` runtime):** <https://ollama.com/>
6. **React & Vite Documentation:** <https://react.dev/> and <https://vite.dev/>
7. **Recharts Visualization Library:** <https://recharts.org/>
8. **Python Standard Library `sqlite3` Documentation:** <https://docs.python.org/3/library/sqlite3.html>
9. **Project Repository Artifacts:** [README.md](../README.md), [DEPLOYMENT.md](../DEPLOYMENT.md), [render.yaml](../render.yaml)
