# AI Resume Analyzer — Technical Documentation

Technical reference for **ResumeAI** (`main`), covering system architecture, core backend/frontend modules, PDF extraction, hybrid scoring, requirement priority classification, LLM validation, testing, and privacy/security controls.

> **Current Deployment Architecture:** The production static frontend runs on **Vercel** (`https://ai-resume-analyzer-puce-omega-38.vercel.app/`), calling a locally hosted **FastAPI** backend (`127.0.0.1:8000`) with MiniLM and Ollama `deepseek-r1:1.5b` on the developer's Windows laptop via the persistent `ngrok` domain `negation-cotton-drew.ngrok-free.dev`. The laptop must be awake and online for public requests to work, and `HISTORY_ENABLED=false` is enforced on demo launches. Render configs ([render.yaml](../render.yaml), [DEPLOYMENT.md](../DEPLOYMENT.md), [deploy/ollama/Dockerfile](../deploy/ollama/Dockerfile)) are **prepared only and not deployed live**.

---

## 1. Architecture & Request Flow

### 1.1 System Architecture

```mermaid
flowchart TD
    User["User Browser"] --> Vercel["Vercel Frontend (React and Vite)"]
    User --> LocalFE["Local Frontend (127.0.0.1:5173)"]
    Vercel --> Ngrok["ngrok Static Domain (negation-cotton-drew.ngrok-free.dev)"]
    LocalFE --> API["Local FastAPI Backend (127.0.0.1:8000)"]
    Ngrok --> API
    API --> PDF["PDF Parsing (PyMuPDF)"]
    API --> REQ["Skills and Requirement Classifier"]
    API --> MINILM["MiniLM Semantic Matcher"]
    API --> LLM["Local Ollama (deepseek-r1:1.5b)"]
    API --> DB[("Local SQLite (disabled when HISTORY_ENABLED=false)")]
```

### 1.2 Request Workflow (`POST /api/resumes/parse`)

1. **Upload & Request Headers:** React sends a PDF (`<= 5 MB`) and optional job description (`up to 5,000` chars in the UI; `10,000` API cap) via Axios (`300s` timeout) with `ngrok-skip-browser-warning: true` (`allow_headers` in `CORSMiddleware`).
2. **Transient PDF Extraction:** Starlette's `UploadFile` (`SpooledTemporaryFile`) keeps uploads `<= 1 MB` in memory and may temporarily spool `1–5 MB` uploads to an OS temp file until closed. `resume_parser.py` reads the stream into an in-memory buffer with PyMuPDF (`fitz`), strips icon-font glyphs, cleans Unicode text, runs optional Tesseract OCR if available, and closes all handles without saving PDFs to persistent storage.
3. **Skill & Requirement Classification:** Normalized extraction matches `139` skills across `8` categories, maps related-skill evidence separately, and classifies JD lines into `mandatory`, `nice_to_have`, or `unspecified` requirements.
4. **Scoring & LLM Recommendations:** `job_matcher.py` computes `match_score`, chunked `all-MiniLM-L6-v2` `semantic_score`, and weighted `overall_score`. After redacting emails, phone numbers, URLs, profile links, and heuristic first-line names, Ollama (`deepseek-r1:1.5b`) generates coached bullets checked by strict quality filters.
5. **Response & Optional History:** FastAPI returns parsed text, skills, scores, reconciled requirement summaries, and recommendations. When `HISTORY_ENABLED=false` (manual demo default), `/api/history*` returns HTTP `403` and nothing is saved to SQLite.

### 1.3 Manual Startup (`start_resumeai.bat`)

Automatic Windows logon startup is disabled (`0` Task Scheduler jobs). Running **[start_resumeai.bat](../start_resumeai.bat)** invokes [resumeai_autostart.ps1](../resumeai_autostart.ps1), which verifies or starts Ollama, FastAPI (`127.0.0.1:8000` with `HISTORY_ENABLED=false`, exact allowed origins, and optimized `OLLAMA_*` values), Vite (`127.0.0.1:5173`), and `ngrok` (`negation-cotton-drew.ngrok-free.dev`), waits for health checks without duplicate processes, and opens both local and Vercel URLs.

---

## 2. Core Modules

### 2.1 Backend (`backend/app/`)

| Module | File | Responsibility |
| :--- | :--- | :--- |
| **App & CORS** | [main.py](../backend/app/main.py) | Lifespan startup logging (`resumeai.startup`), DB init guard, background MiniLM preload, exact-origin `CORSMiddleware` allowing `Accept`, `Content-Type`, and `ngrok-skip-browser-warning`. |
| **Config** | [config.py](../backend/app/config.py) | Reads `CORS_ORIGINS` (or fallback `FRONTEND_ORIGIN`), `HISTORY_ENABLED`, and `MAX_JOB_DESCRIPTION_CHARS`. |
| **Health** | [health.py](../backend/app/routes/health.py) | `GET /` and `GET /api/health` liveness checks. |
| **Resume Route** | [resumes.py](../backend/app/routes/resumes.py) | `POST /api/resumes/parse`, request deduplication (`_inflight_analyses`), and 10-min in-memory cache (`_analysis_cache`, max `8` entries). |
| **History Routes** | [history.py](../backend/app/routes/history.py) | `GET /api/history`, `/insights`, `/{id}`, and `DELETE /{id}` (`403` when `HISTORY_ENABLED=false`). |
| **SQLite Storage** | [history_db.py](../backend/app/database/history_db.py) | Built-in `sqlite3` persistence with parameterized queries and Career Insights aggregation. |
| **PDF Parser** | [resume_parser.py](../backend/app/services/resume_parser.py) | Validates `.pdf` suffix, `5 MB` cap (`413`), `%PDF-` header (`400`), encryption (`422`), strips icon glyphs, normalizes Unicode, optional OCR fallback. |
| **Skill Extractor** | [skill_extractor.py](../backend/app/services/skill_extractor.py) | Compiled boundary regexes matching `139` skills across `8` categories (including `23` Design & UX skills). |
| **Related Evidence** | [related_skills.py](../backend/app/services/related_skills.py) | Maps missing job skills to adjacent resume evidence without altering `match_score`. |
| **Requirements** | [requirement_extractor.py](../backend/app/services/requirement_extractor.py) | Classifies headings and lines into `mandatory`, `nice_to_have`, and `unspecified` priorities across skills, years, portfolio, degree, `9` soft skills, `9` domains, and reconciles line vs. item counts. |
| **Job Matcher** | [job_matcher.py](../backend/app/services/job_matcher.py) | Lazy-loads `all-MiniLM-L6-v2`, chunks text (`160` words, `30` overlap), computes cosine similarity and hybrid score. |
| **Privacy Filter** | [privacy.py](../backend/app/utils/privacy.py) | Masks emails, phone numbers, profile links, and URLs prior to LLM prompts. |
| **LLM Client** | [recommendation_service.py](../backend/app/services/recommendation_service.py) | Serialized Ollama requests (`_ollama_lock`), prompt builder, reasoning/format parser, and validation filters. |

### 2.2 Frontend (`frontend/src/`)

| Module | File | Responsibility |
| :--- | :--- | :--- |
| **Shell & Bundling** | [App.jsx](../frontend/src/App.jsx), [vite.config.js](../frontend/vite.config.js) | Sidebar routing with `React.lazy` views and split `react` / `charts` vendor chunks. |
| **Analysis Input** | [Dashboard.jsx](../frontend/src/pages/Dashboard.jsx), [ResumeUpload.jsx](../frontend/src/components/ResumeUpload.jsx) | Drag-and-drop PDF picker, JD input (`5,000` char cap), sample Product Designer JD, `AbortController`. |
| **Results View** | [AnalysisDashboard.jsx](../frontend/src/components/AnalysisDashboard.jsx) | KPI cards, Recharts charts, reconciled requirement badges & columns, LLM advice, masked text toggle. |
| **History & Insights** | [HistoryPage.jsx](../frontend/src/pages/HistoryPage.jsx), [CareerInsights.jsx](../frontend/src/pages/CareerInsights.jsx) | Saved analysis list and score trend dashboard (available only when `HISTORY_ENABLED=true`). |
| **API & Helpers** | [api.js](../frontend/src/services/api.js), [analysisSummary.js](../frontend/src/utils/analysisSummary.js) | Axios client (`300s` timeout, `ngrok-skip-browser-warning: true` header), requirement/summary view models, `redactContactInfo`. |

---

## 3. Scoring, Requirement Classification & AI Methodology

> **Score Interpretation:** All ResumeAI scores are **project-specific text- and skill-matching indicators** comparing a single resume against a pasted job description. They are **not** probabilities of getting hired and do not reflect holistic human evaluation.

### 3.1 Exact Skill Match & Semantic Similarity
1. **Exact Skill Match (`match_score`):**
   `match_score = matched unique recognized job skills / total unique recognized job skills × 100`
   - Returns `null` when zero catalog skills are found in the JD; `< 3` recognized job skills triggers a low-confidence notice.
2. **Semantic Similarity (`semantic_score`, `all-MiniLM-L6-v2`):**
   - Texts over `160` words are split into `160`-word chunks with `30`-word overlap.
   - Chunk embeddings are L2-normalized and mean-pooled per document; cosine similarity is clamped to `[0.0, 1.0]` and scaled to `0–100`.
3. **Hybrid Overall Score (`overall_score`):**
   `overall_score = 0.4 × match_score + 0.6 × semantic_score`
   - Returns `null` if either `match_score` or `semantic_score` is unavailable.

### 3.2 Requirement Priority Classification & Count Reconciliation
- **Three Priorities:**
  - **`mandatory` (*Must-have*):** Requirements under `Required Skills`, `Must-have Skills`, `Essential Skills`, `Requirements`, `Qualifications`, `What we're looking for`, `What you'll do`, or lines with explicit mandatory wording (`must`, `required`, `mandatory`, `essential`, `minimum`).
  - **`nice_to_have` (*Nice-to-have*):** Requirements under `Preferred Skills`, `Nice-to-have Skills`, `Optional Skills`, `Bonus Skills`, `Good to have`, `Extra credit`, `Desirable`, parenthetical qualifiers such as `(Preferred)` / `(Optional)`, or lines with plus/preferred cues. Preserved across multiline bullet lists and non-priority sub-labels.
  - **`unspecified` (*Priority not specified*):** Requirements under neutral headings (`Skills`, `Technical Skills`) or untitled prose without priority cues—never silently forced into `mandatory`. Priority deduplication resolves `mandatory > nice_to_have > unspecified`.
- **Reconciled Line vs. Requirement Counts:**
  - Section headings are excluded from `line_count` and `unrecognized_lines`.
  - Line invariants: `recognized_line_count + len(unrecognized_lines) == line_count`.
  - Requirement invariants: `summary.mandatory.total + summary.nice_to_have.total + summary.unspecified.total == summary.total.total == len(items)`, with `met + missing + unverified == total`.
  - A single recognized JD line (e.g., `"Python, Java, and SQL"`) can yield multiple requirements, and repeated skills across lines deduplicate into one item—which is why both checked requirements and recognized lines are displayed together on the dashboard. Unrecognized lines are excluded from all scoring and reported explicitly.

### 3.3 DeepSeek-R1 (`1.5B`) Recommendation Generation & Validation
- **Runtime Tuning:** Code defaults are `num_ctx=4096`, `num_predict=1024`, `think=True`, `keep_alive="30m"`, `max_attempts=3`, `timeout=240s`. Manual/demo scripts (`start_resumeai.bat`, `start_public_demo.bat`) configure `OLLAMA_THINK=true`, `OLLAMA_MAX_ATTEMPTS=2`, `OLLAMA_NUM_PREDICT=1024`, `OLLAMA_TIMEOUT_SECONDS=120`.
- **Output Parsing & Guardrails:** Strips closed and unclosed `<think>` / `<thinking>` tags, Markdown code fences, bold list prefixes (`**1.**`, `(1)`), and section labels; normalizes missing trailing periods only on finished non-truncated sentences (`>= 20` chars, `>= 5` words, no dangling connectors). Filters out fragments, prompt echoes, third-person wording/names, missing-skill claims, invented numbers not in the resume, ungrounded/off-target lines, and duplicates.
- **Honest Partial Results:** If `1` or `2` bullets pass, they are returned with an explanation of discarded lines—nothing is fabricated. Because the `1.5B` model runs locally, inference can take ~30–120s across attempts or return `incomplete` when strict filters drop candidate bullets.

---

## 4. API Endpoints

| Method & Path | Summary |
| :--- | :--- |
| `GET /` | Simple service status message |
| `GET /api/health` | JSON health payload (`status`, `application`, `version`) |
| `POST /api/resumes/parse` | Multipart `file` (`.pdf`, `<= 5 MB`) + optional `job_description` (`<= 10,000` chars) |
| `GET /api/history` | Saved analysis summaries (`403` when `HISTORY_ENABLED=false`) |
| `GET /api/history/{analysis_id}` | Single saved summary without PDF/text/JD (`403` when disabled) |
| `DELETE /api/history/{analysis_id}` | Deletes a saved record (`403` when disabled) |
| `GET /api/history/insights` | Aggregated scores, categories, recurring gaps, and trends (`403` when disabled) |

---

## 5. Privacy & Security Controls

- **Transient Uploads vs. Persistent Disk:** Starlette's `SpooledTemporaryFile` (`1 MB` threshold) may briefly spool `1–5 MB` uploads to an OS temp file until closed, but `PyMuPDF` reads streams in memory and application code never writes uploaded PDFs to persistent disk or SQLite.
- **SQLite Scope (`HISTORY_ENABLED`):** Stored metadata excludes PDF bytes, `extracted_text`, `job_description`, and `_NOT_SAVED_TO_HISTORY` (`requirements`). Public/demo launches enforce `HISTORY_ENABLED=false` because `/api/history*` has no authentication.
- **Contact Masking & Demo Posture:** `redact_contact_info()` and `candidate_name_tokens()` strip personal identifiers before LLM prompts. API authentication and rate limiting are not yet implemented ([SECURE_DEMO_PLAN.md](SECURE_DEMO_PLAN.md)).

---

## 6. Verification & Test Results

| Check | Command | Latest Result | Scope |
| :--- | :--- | :--- | :--- |
| **Backend Tests** | `.\venv\Scripts\python.exe -m pytest -q` (in `backend/`) | **187 passed, 1 skipped** (`16.70s`) | PDF parsing, `139` skills, MiniLM/matching, priority extraction & intern JD counts, LLM filters, history privacy, CORS & launcher config ([conftest.py](../backend/tests/conftest.py)). |
| **Frontend Tests** | `npm test` (in `frontend/`) | **35 passed, 0 failed** (`1.68s`) | Summary models, requirement totals & `unspecified` priority, redaction, insights, `ngrok-skip-browser-warning` header, bundle split ([analysisSummary.test.mjs](../frontend/tests/analysisSummary.test.mjs)). |
| **Frontend Build** | `npm run build` (in `frontend/`) | **Passed** (`12.43s`) | `2060` modules built with code-split vendor chunks. |
| **GitHub Actions CI** | `.github/workflows/ci.yml` (`ubuntu-24.04`, Node `22`) | **Passed** (`d9258f8`) | Run `48030307563` completed with `conclusion: success`. |

---

## 7. Known Limitations & Planned Work

- **Public Demo Dependency:** Public access via Vercel + `ngrok` (`negation-cotton-drew.ngrok-free.dev`) requires the developer's Windows laptop to stay on, awake, and online. Render configuration ([render.yaml](../render.yaml)) is prepared but not deployed.
- **Security Readiness:** No user authentication, per-user history scoping, API rate limiting, response `Cache-Control: no-store` headers, or SQLite retention TTL yet.
- **Small-Model & OCR Limits:** Local `deepseek-r1:1.5b` inference may return fewer than `3` bullets or `incomplete` on strict filter checks; image-only PDFs require local Tesseract OCR (`HTTP 422` otherwise).
- **Planned:** Add authentication, rate limiting, `owner_id` DB isolation, retention expiry, and optional Render staging deployment ([DEPLOYMENT.md](../DEPLOYMENT.md)).
