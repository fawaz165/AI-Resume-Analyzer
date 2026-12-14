# AI Resume Analyzer — Technical Documentation

Technical reference for **ResumeAI** (`main`), covering system architecture, core backend/frontend modules, PDF extraction, ONNX Runtime MiniLM inference, hybrid scoring, requirement priority classification, deterministic recommendations, authentication, rate limiting, and testing.

> **Deployed Production Architecture (`a7a6db5`):** The production static frontend runs on **Vercel** (`https://ai-resume-analyzer-puce-omega-38.vercel.app/`), communicating directly with the hosted **FastAPI** backend on **Render Free (`512 MB`)** (`https://resumeai-api-gqox.onrender.com`). Semantic matching uses `all-MiniLM-L6-v2` via **ONNX Runtime FP32**, recommendations use deterministic **`rule-based-v1`**, and production persistence uses **Neon PostgreSQL** (`DATABASE_URL`)—with no Ollama/DeepSeek, external LLM API, `ngrok` tunnel, or developer laptop dependency.

---

## 1. Architecture & Request Flow

### 1.1 System Architecture

```mermaid
flowchart TD
    User["User Browser"] --> Vercel["Vercel Static Frontend (React + Vite)"]
    User --> LocalFE["Local Frontend (127.0.0.1:5173)"]
    Vercel --> RenderAPI["Render Free FastAPI Backend (resumeai-api-gqox.onrender.com)"]
    LocalFE --> LocalAPI["Local FastAPI Backend (127.0.0.1:8000)"]
    RenderAPI --> PDF["PDF Parsing (PyMuPDF)"]
    RenderAPI --> REQ["Skills and Requirement Classifier"]
    RenderAPI --> MINILM["ONNX FP32 MiniLM Matcher (all-MiniLM-L6-v2)"]
    RenderAPI --> RULES["Rule-Based Recommendations (rule-based-v1)"]
    RenderAPI --> NEON[("Neon PostgreSQL (DATABASE_URL)")]
    LocalAPI --> SQLITE[("Local SQLite (backend/data/resumeai.db)")]
```

**Local vs. Production Storage:**
- **Production (`DATABASE_URL` set):** Uses **Neon PostgreSQL** via `psycopg[binary]` (`3.3.10`) for persistent `users` and `analysis_history` storage.
- **Local Development (`DATABASE_URL` unset):** Automatically uses **SQLite** (`backend/data/resumeai.db` or `RESUMEAI_DB_PATH`).

### 1.2 Request Workflow (`POST /api/resumes/parse`)

1. **Upload, Rate Limit & Request Headers:** React sends a PDF (`<= 5 MB`) and optional job description (`<= 5,000` chars in UI; `10,000` API cap) via Axios (`300s` timeout) with standard JSON/multipart headers and optional `Authorization: Bearer <token>`. `enforce_rate_limit` caps `parse` calls (`10` per `60s` per `user_id` or client IP).
2. **Transient PDF Extraction:** Starlette's `UploadFile` (`SpooledTemporaryFile`) keeps uploads `<= 1 MB` in memory and may temporarily spool `1–5 MB` uploads to an OS temp file until closed. `resume_parser.py` reads the stream into an in-memory buffer with PyMuPDF (`fitz`), strips icon-font glyphs, cleans Unicode text, runs optional Tesseract OCR if available, and closes all handles without saving PDFs to persistent storage.
3. **Deduplication & Short-TTL Cache:** `_inflight_analyses` coalesces identical concurrent requests, and `_analysis_cache` caches up to `8` completed analysis payloads for `600s` keyed by SHA-256 of `(user_id, extracted_text, normalized_jd)`.
4. **Skill & Requirement Classification:** Normalized extraction matches `139` skills across `8` categories, maps related-skill evidence separately, and classifies JD lines into `mandatory`, `nice_to_have`, or `unspecified` requirements.
5. **ONNX Semantic Scoring & Deterministic Recommendations:** `job_matcher.py` computes exact `match_score`, chunked ONNX FP32 `all-MiniLM-L6-v2` `semantic_score`, and weighted `overall_score`. `recommendation_service.py` (`rule-based-v1`) generates up to 3 grounded recommendations directly from matched/missing skills, related evidence, structured requirements, and scores.
6. **Response & User-Scoped History:** FastAPI returns parsed text, skills, scores, reconciled requirement summaries, and recommendations. Summary metadata is saved to `analysis_history` **only when `HISTORY_ENABLED=true` and the caller is authenticated** (anonymous parses are never persisted).

### 1.3 Local Development Launcher

Production hosting requires no local launcher. For local Windows development, **[start_project.bat](../start_project.bat)** provides an interactive menu (`Start`, `Stop`, `Exit`) that verifies or installs `backend/requirements-lock.txt` and `frontend/node_modules` and manages local FastAPI (`127.0.0.1:8000`, `HISTORY_ENABLED=true`) and Vite (`127.0.0.1:5173`) processes without any external tunnel.

---

## 2. Core Modules

### 2.1 Backend (`backend/app/`)

| Module | File | Responsibility |
| :--- | :--- | :--- |
| **App, Security Headers & CORS** | [main.py](../backend/app/main.py) | Lifespan startup logging (`resumeai.startup`), `init_db()`, background MiniLM preload, `/api/*` security headers (`Cache-Control: no-store`, `Pragma: no-cache`, `X-Content-Type-Options: nosniff`), and exact-origin `CORSMiddleware` (`allow_credentials=False`, `allow_headers=["Accept", "Content-Type", "Cache-Control", "Authorization"]`). |
| **Config** | [config.py](../backend/app/config.py) | Reads `CORS_ORIGINS` / `FRONTEND_ORIGIN`, `DATABASE_URL` normalization (`postgres://`, `postgresql+psycopg://`), `AUTH_SECRET_KEY` (production `>= 32`-char fail-closed guard), `AUTH_TOKEN_TTL_SECONDS`, `HISTORY_ENABLED`, `MAX_JOB_DESCRIPTION_CHARS`, and cloud env detection (`K_SERVICE`, `RENDER`, `RESUMEAI_ENV`). |
| **Health** | [health.py](../backend/app/routes/health.py) | `GET /` and `GET /api/health` readiness payload (app status, `history_enabled`, `auth.configured`, `database` backend/connection/persistence, and `recommendations` engine `rule-based-v1`). |
| **Auth Routes & Service** | [auth.py](../backend/app/routes/auth.py), [auth_service.py](../backend/app/services/auth_service.py) | `POST /api/auth/register`, `POST /api/auth/login`, `GET /api/auth/me`; salted `scrypt` (`N=16384, r=8, p=1`, 16-byte CSPRNG salt) + dummy timing equalization; custom HMAC-SHA256 (`HS256`) signed bearer tokens (`header.payload.signature`). |
| **Rate Limiter** | [rate_limit.py](../backend/app/utils/rate_limit.py) | Thread-safe in-memory sliding-window rate limiter (`_MAX_TRACKED_KEYS=4096`) enforcing `15`/min (`auth`), `10`/min (`parse`), `60`/min (`history`) with HTTP `429` + `Retry-After`. |
| **Resume Route** | [resumes.py](../backend/app/routes/resumes.py) | `POST /api/resumes/parse` (rate-limited, optional auth), `_inflight_analyses` deduplication, `_analysis_cache` (max `8` entries, `600s` TTL), and user-scoped DB persistence excluding `_NOT_SAVED_TO_HISTORY` (`requirements`). |
| **History Routes** | [history.py](../backend/app/routes/history.py) | Auth-protected (`401`) and toggle-guarded (`403` if `HISTORY_ENABLED=false`) `GET /api/history`, `GET /api/history/insights`, `GET /api/history/{id}`, and `DELETE /api/history/{id}` scoped by `current_user["id"]`. |
| **Database Layer** | [history_db.py](../backend/app/database/history_db.py) | Dual SQLite (`sqlite3`) / PostgreSQL (`psycopg` with `dict_row`) persistence, idempotent schema creation & `ALTER TABLE` migrations, parameterized queries, `user_id` isolation, and Career Insights aggregations. |
| **PDF Parser** | [resume_parser.py](../backend/app/services/resume_parser.py) | Validates `.pdf` suffix, `5 MB` cap (`413`), `%PDF-` header (`400`), encryption (`422`), strips icon glyphs, normalizes Unicode, optional OCR fallback. |
| **Skill Extractor** | [skill_extractor.py](../backend/app/services/skill_extractor.py) | Compiled boundary regexes matching `139` skills across `8` categories (including `23` Design & UX skills). |
| **Related Evidence** | [related_skills.py](../backend/app/services/related_skills.py) | Maps missing job skills to adjacent resume evidence without altering `match_score`. |
| **Requirements** | [requirement_extractor.py](../backend/app/services/requirement_extractor.py) | Classifies headings and lines into `mandatory`, `nice_to_have`, and `unspecified` priorities across skills, years, portfolio, degree, `9` soft skills, `9` domains, and reconciles line vs. item counts. |
| **Job Matcher (ONNX)** | [job_matcher.py](../backend/app/services/job_matcher.py) | Thread-safe lazy ONNX Runtime (`CPUExecutionProvider`) + `tokenizers` implementation of `all-MiniLM-L6-v2` (`fp32` default, optional `int8`), chunking, masked mean pooling, NumPy cosine similarity, and hybrid scoring. |
| **Privacy Filter** | [privacy.py](../backend/app/utils/privacy.py) | `redact_contact_info()` masking emails, phone numbers, profile links, and URLs. |
| **Recommendation Engine** | [recommendation_service.py](../backend/app/services/recommendation_service.py) | Deterministic rule-based recommendation engine (`rule-based-v1`) grounded in skill gaps, related evidence, and requirements (zero external LLM calls). |

### 2.2 Frontend (`frontend/src/`)

| Module | File | Responsibility |
| :--- | :--- | :--- |
| **Shell & Bundling** | [App.jsx](../frontend/src/App.jsx), [vite.config.js](../frontend/vite.config.js) | Sidebar routing with `React.lazy` views, auth session context, and split `react` / `charts` vendor chunks. |
| **Auth Panel** | [AuthPanel.jsx](../frontend/src/components/AuthPanel.jsx) | Registration and login forms for History and Career Insights access. |
| **Analysis Input** | [Dashboard.jsx](../frontend/src/pages/Dashboard.jsx), [ResumeUpload.jsx](../frontend/src/components/ResumeUpload.jsx) | Drag-and-drop PDF picker, JD input (`5,000` char cap), sample Product Designer JD, `AbortController`. |
| **Results View** | [AnalysisDashboard.jsx](../frontend/src/components/AnalysisDashboard.jsx) | KPI cards, Recharts charts, reconciled requirement badges & columns, `rule-based-v1` recommendations, masked text toggle. |
| **History & Insights** | [HistoryPage.jsx](../frontend/src/pages/HistoryPage.jsx), [CareerInsights.jsx](../frontend/src/pages/CareerInsights.jsx) | Authenticated saved analysis list and score trend dashboard. |
| **API & Helpers** | [api.js](../frontend/src/services/api.js), [analysisSummary.js](../frontend/src/utils/analysisSummary.js) | Axios client (`300s` analysis timeout, `Bearer` token interceptor, `localStorage` key `resumeai_auth_token`), requirement/summary view models, `redactContactInfo`. |

---

## 3. Scoring, ONNX Inference, Requirement Classification & Recommendations

> **Score Interpretation:** All ResumeAI scores are **project-specific text- and skill-matching indicators** comparing a single resume against a pasted job description. They are **not** probabilities of getting hired and do not reflect holistic human evaluation.

### 3.1 ONNX Model Initialization, Inference & Hybrid Scoring
1. **Model Initialization & Cold-Start Thread Safety ([job_matcher.py](../backend/app/services/job_matcher.py)):**
   - FastAPI `lifespan` starts `preload_embedding_model()` in a background daemon thread (unless `PYTEST_CURRENT_TEST` or `DISABLE_MODEL_PRELOAD=1` is set).
   - `_get_embedding_model()` uses double-checked locking with `_model_lock` so concurrent cold-start requests block cleanly until single-instance initialization finishes before importing `numpy` or running inference.
   - `ensure_onnx_model_files()` checks `ONNX_MODEL_DIR` (default `backend/.onnx-cache/all-MiniLM-L6-v2`) with `local_files_only=True` first, downloading `tokenizer.json` and the configured ONNX file (`onnx/model.onnx` for `fp32` default, or `onnx/model_quint8_avx2.onnx` for `int8`) via `huggingface_hub` only if absent.
2. **Tokenization, Batch Inference & Pooling (`_OnnxMiniLMEmbedder`):**
   - Loads `tokenizer.json` via `tokenizers.Tokenizer.from_file`, configuring truncation at `max_length=256` and padding (`pad_id=0`, `[PAD]`) once at initialization.
   - Runs `onnxruntime.InferenceSession` on `CPUExecutionProvider` (`intra_op_num_threads=1`, `inter_op_num_threads=1`, memory arena & pattern enabled) in mini-batches of `8` chunks (`DEFAULT_ENCODE_BATCH_SIZE = 8`).
   - Applies attention-mask mean pooling over `token_embeddings` and L2-normalizes each 384-dim chunk vector.
3. **Chunking, Cosine Similarity & Score Formulas:**
   - **Exact Skill Match (`match_score`):**
     `match_score = matched unique recognized job skills / total unique recognized job skills × 100`
     Returns `null` when zero catalog skills are found in the JD; `< 3` recognized job skills triggers a low-confidence notice.
   - **Semantic Similarity (`semantic_score`, `all-MiniLM-L6-v2`):**
     Texts over `160` words are split into `160`-word chunks with `30`-word overlap. Normalized chunk vectors are mean-pooled per document (`_mean_normalized_embedding`), compared via NumPy `_cosine_similarity` (`dot(a, b) / (||a|| * ||b||)`), clamped to `[0.0, 1.0]`, and scaled to `0–100`.
   - **Hybrid Overall Score (`overall_score`):**
     `overall_score = 0.4 × match_score + 0.6 × semantic_score`
     Returns `null` if either `match_score` or `semantic_score` is unavailable.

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

### 3.3 Rule-Based Recommendation Generation (`rule-based-v1`)
- **Deterministic Pipeline:** Builds up to `3` non-duplicate recommendations directly from `matched_skills`, `missing_skills`, `related_skills`, `requirements`, and alignment scores without calling any external LLM API.
- **Priority Ordering:** Focuses first on mandatory skill gaps or role-specific portfolio gaps, then frames adjacent resume evidence honestly (without overstating direct proficiency), highlights matched strengths or unverified requirements with measurable metrics hints, and adds semantic alignment or nice-to-have cues if slots remain.
- **Empty & Non-Technical Handling:** Blank/missing inputs return `status: "skipped"` with zero fabricated suggestions; JDs with no recognized catalog skills or structured requirements receive general role-alignment guidance with an explicit notice.

---

## 4. API Endpoints

| Method & Path | Auth | Summary |
| :--- | :--- | :--- |
| `GET /` & `GET /api/health` | Public | Service status and readiness (`auth`, `database`, `recommendations`) |
| `POST /api/auth/register` | Public (rate-limited `15`/min) | Creates user account (salted `scrypt`) and returns `HS256` bearer token (`201`, `409` duplicate) |
| `POST /api/auth/login` | Public (rate-limited `15`/min) | Verifies password with constant-time `scrypt` and returns bearer token (`200`, `401`) |
| `GET /api/auth/me` | Required (`401`) | Returns authenticated user profile |
| `POST /api/resumes/parse` | Optional (rate-limited `10`/min) | Parses `.pdf` (`<= 5 MB`) + optional `job_description` (`<= 10,000` chars); persists only when authenticated and `HISTORY_ENABLED=true` |
| `GET /api/history` | Required (`401`), `HISTORY_ENABLED=true` (`403`) | Lists authenticated user's saved analysis summaries (rate-limited `60`/min) |
| `GET /api/history/{analysis_id}` | Required (`401`), `HISTORY_ENABLED=true` (`403`) | Retrieves one summary owned by caller (`404` if missing or owned by another user) |
| `DELETE /api/history/{analysis_id}` | Required (`401`), `HISTORY_ENABLED=true` (`403`) | Deletes one summary owned by caller (`404` if missing or owned by another user) |
| `GET /api/history/insights` | Required (`401`), `HISTORY_ENABLED=true` (`403`) | Aggregated scores, categories, recurring gaps, and score trends scoped to `user_id` |

---

## 5. Privacy & Security Controls

- **Transient Uploads vs. Persistent Disk:** Starlette's `SpooledTemporaryFile` (`1 MB` threshold) may briefly spool `1–5 MB` uploads to an OS temp file until closed, but `PyMuPDF` reads streams in memory and application code never writes uploaded PDFs to persistent disk or the database.
- **Authentication & Per-User Isolation:** Accounts use salted `scrypt` password hashes (`N=16384, r=8, p=1`, 16-byte random salt) and custom HMAC-SHA256 signed bearer tokens (`AUTH_SECRET_KEY`, `>= 32` chars enforced fail-closed in production). All `/api/history*` queries filter and delete strictly by `user_id`.
- **Database Scope:** `analysis_history` excludes PDF bytes, `extracted_text`, `job_description`, and `_NOT_SAVED_TO_HISTORY` (`requirements`). Anonymous `/api/resumes/parse` requests never write to the database.
- **Rate Limiting & Security Headers:** Sliding-window rate limits (`429` + `Retry-After`) protect auth, parse, and history endpoints; `/api/*` responses include `Cache-Control: no-store`, `Pragma: no-cache`, and `X-Content-Type-Options: nosniff`; CORS allows only exact configured origins with `allow_credentials=False`.
- **Contact Redaction Utility:** `redact_contact_info()` in [privacy.py](../backend/app/utils/privacy.py) masks emails, phone numbers, profile links, and URLs.

---

## 6. Verification & Test Results

| Check | Command | Latest Verified Result | Scope |
| :--- | :--- | :--- | :--- |
| **Backend Tests** | `.\venv\Scripts\python.exe -m pytest tests` (in `backend/`) | **159 passed, 1 skipped** (`37.65s`) | PDF parsing, `139` skills, ONNX/cold-start concurrency, priority extraction, `rule-based-v1`, auth & `user_id` isolation, PostgreSQL adapter, CORS, `render.yaml` & `Dockerfile` ([conftest.py](../backend/tests/conftest.py)). |
| **Frontend Tests** | `npm test` (in `frontend/`) | **38 passed, 0 failed** | Summary models, auth helpers, `VITE_API_URL` resolution, requirement totals, redaction, insights, bundle split ([analysisSummary.test.mjs](../frontend/tests/analysisSummary.test.mjs)). |
| **Frontend Build** | `npm run build` (in `frontend/`) | **Passed** | `2061` modules built with code-split vendor chunks. |
| **GitHub Actions CI** | `.github/workflows/ci.yml` (`ubuntu-24.04`, Node `22`) | **Success** (`a7a6db5`) | Run #15 (`49351374639`) completed with `conclusion: success` (`Backend Tests` + `Frontend Tests and Build`). |

---

## 7. Known Limitations

- **Free-Tier Cold Starts:** Render Free (`512 MB` RAM) spins down after `15` minutes of inactivity (~30–60s cold wake), and Neon Free auto-suspends compute after `5` minutes idle (~1–3s wake).
- **Rate Limiter, Retention & Auth Scope:** Rate limiting is in-memory per single worker process (`--workers 1`); self-service email verification, password reset, database retention TTL pruning, and token revocation lists are not implemented yet.
- **Public OpenAPI Endpoints:** FastAPI's `/docs` and `/openapi.json` remain publicly accessible on the deployed API (`HTTP 200`).
- **OCR Limits:** Image-only PDFs without selectable text require local Tesseract OCR (`HTTP 422` otherwise).
