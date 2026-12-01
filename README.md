# AI Resume Analyzer & Job Matching System

AI Resume Analyzer is a resume-analysis and job-matching project. The current version provides a responsive resume workspace, in-memory PDF text extraction, regex-based technical skill extraction, job-description input, and a FastAPI health service. Job matching, semantic similarity, and AI recommendations are planned features.

> **Current status:** PDF text extraction and regex-based technical skill extraction are implemented. Resume–job matching, semantic similarity, and AI recommendations remain planned and are not implemented.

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

- Responsive React and Vite dashboard with placeholder navigation.
- PDF resume selection, drag and drop, removal, and 5 MB file-size validation.
- Job-description text entry, character counter, clear action, and sample description.
- In-memory extraction of selectable text from every page of a PDF, with filename, page count, and character count.
- Regex-based technical skill extraction across programming languages, frameworks, AI/ML, databases, cloud, DevOps, and networking with alias normalization and deduplication.
- Categorized skill chips and expandable extracted-text preview with clear parser loading, success, and error states.
- Live backend health check through the FastAPI `/api/health` endpoint.
- Windows launcher with start, stop, and exit options (`start_project.bat`).

### Planned

- Resume–job match score.
- Skills overlap and missing-skills analysis.
- ATS keyword coverage.
- Experience and education relevance.
- Tailored resume improvement recommendations and AI insights.
- Analysis history and career insights dashboard.

## Technology stack

| Area | Technologies |
| --- | --- |
| Frontend | React, Vite, JavaScript, Axios, Lucide React, Recharts, CSS |
| Backend | Python, FastAPI, Uvicorn, Python Multipart, PyMuPDF |
| Future matching | NLP and semantic similarity (planned; no matching model is included yet) |

## System architecture

The React single-page application collects a resume file and job description in the browser. Axios sends the selected PDF to the FastAPI parser, which reads it in memory with PyMuPDF, extracts categorized technical skills with regex patterns, and returns the text, skills, and metadata. The frontend also calls the health endpoint to show whether the backend is reachable. No resume–job matching is performed yet.

```text
Browser (React + Vite)
  ├── Resume selection and job description form
  ├── Axios PDF upload ─────────────────┐
  └── Axios health check ───────────────┤
                                        ▼
                               FastAPI application
                               ├── GET /
                               ├── GET /api/health
                               └── POST /api/resumes/parse
                                      ├── PyMuPDF (in-memory)
                                      └── Regex skill extractor
```

## Project structure

```text
AI-Resume-Analyzer/
├── backend/
│   ├── app/
│   │   ├── database/          # Reserved for future persistence; resumes are not stored
│   │   ├── routes/
│   │   │   ├── health.py
│   │   │   └── resumes.py     # PDF parsing endpoint
│   │   ├── services/
│   │   │   ├── resume_parser.py
│   │   │   └── skill_extractor.py
│   │   ├── utils/             # Shared backend helpers
│   │   └── main.py            # FastAPI app: app.main:app
│   ├── requirements.txt
│   ├── requirements-dev.txt
│   ├── .env.example
│   └── tests/
│       ├── test_resume_parser.py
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
│   ├── .env.example
│   ├── package.json
│   └── vite.config.js
├── .gitignore
├── README.md
└── start_project.bat
```

## Requirements

- Python 3.10 or newer.
- Node.js and npm (Node.js 18 or newer recommended).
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

### Frontend setup

In a second terminal:

```powershell
cd frontend
npm install
Copy-Item .env.example .env
```

The example frontend setting is `VITE_API_URL=http://localhost:8000`. The FastAPI application allows the local Vite origin `http://localhost:5173` by default.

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
4. Select **Analyze my resume**. The frontend sends the PDF to the parser and shows its filename, page count, character count, categorized technical skill chips, and an expandable extracted-text preview.
5. Use the backend status card to check the real API health endpoint.

The current version extracts PDF text and technical skills from the resume, but does not calculate a match score or compare the resume with the job description.

## PDF parsing & skill extraction API

`POST /api/resumes/parse` accepts one multipart form field named `file` and returns extracted text, categorized technical skills, `skill_count`, and metadata. The maximum upload size is 5 MB. Only `.pdf` uploads with a PDF signature that PyMuPDF can open are accepted. Empty, corrupt, password-protected, unsupported, and no-text PDFs return a clear error. Scanned or image-only PDFs are not OCR processed; upload a text-based PDF instead.

Example request:

```bash
curl -X POST http://127.0.0.1:8000/api/resumes/parse \
  -F "file=@sample_resume.pdf"
```

Example success response:

```json
{
  "success": true,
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
  "message": "Resume text extracted successfully."
}
```

Invalid/corrupt PDFs return HTTP 400, files over 5 MB return HTTP 413, and unsupported formats, password-protected files, or PDFs without selectable text return HTTP 422. The parser reads the upload in memory, closes the upload and PDF document after processing, and does not write resume files or extracted text to disk or a database. Scanned PDFs need OCR, which is not included.

| Status | Meaning |
| --- | --- |
| 200 | Text extracted successfully |
| 400 | Empty, invalid-signature, or corrupt PDF |
| 413 | File exceeds 5 MB |
| 422 | Unsupported format, password protection, or no selectable text |

## Matching algorithm overview

The intended matching pipeline will extract structured text from a resume and job description, normalize the content, identify skills and relevant terms, and compare semantic representations to estimate alignment. It can then explain matched skills, missing requirements, and keyword coverage. The specific models, scoring weights, and evaluation approach remain to be selected and validated. **No matching algorithm or NLP model is implemented in the current foundation.**

## Screenshots

Screenshots are not included yet. Add reviewed, privacy-safe product screenshots here as the interface evolves.

```text
![Resume analysis dashboard](docs/screenshots/resume-analysis.png)
```

## Future enhancements

- Optional authenticated upload controls and retention settings.
- NLP and semantic similarity-based matching with explainable scoring.
- Skills, ATS keywords, experience, and education analysis.
- Tailored improvement recommendations.
- Persistent analysis history and dashboard visualizations.
- Automated tests, deployment configuration, and accessibility review.

## License

No license has been selected for this project yet. Until a license file is added, all rights are reserved by the copyright holder.
