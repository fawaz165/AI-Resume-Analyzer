# AI Resume Analyzer & Job Matching System

An AI-powered resume analysis and intelligent job matching system using natural language processing (NLP) and semantic similarity. This repository currently contains the Day 1 application foundation: a responsive resume-analysis workspace, PDF selection and validation, job-description input, and a FastAPI health service.

> **Current status:** The matching algorithm, PDF text extraction, and AI recommendations described below are planned. They are not implemented in this Day 1 foundation. The Analyze action validates the inputs and explains that analysis will be added in a later stage.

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
- Input validation and a clear placeholder response for the not-yet-implemented analysis engine.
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
| Backend | Python, FastAPI, Uvicorn, Python Multipart |
| Future matching | NLP and semantic similarity (planned; no matching model is included yet) |

## System architecture

The React single-page application collects a resume file and job description in the browser. The Axios service calls the FastAPI health endpoint to show whether the backend is reachable. Resume analysis and document processing endpoints will be added in a later development stage; currently, the frontend does not upload the selected resume.

```text
Browser (React + Vite)
  ├── Resume selection and job description form
  └── Axios health check ──────────────┐
                                       ▼
                              FastAPI application
                              ├── GET /
                              └── GET /api/health
```

## Project structure

```text
AI-Resume-Analyzer/
├── backend/
│   ├── app/
│   │   ├── database/          # Future persistence boundary
│   │   ├── routes/            # FastAPI route modules
│   │   ├── services/          # Future analysis services
│   │   ├── utils/             # Shared backend helpers
│   │   └── main.py            # FastAPI app: app.main:app
│   ├── requirements.txt
│   └── .env.example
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
git clone https://github.com/fawaz165/AI-Resume-Analyzer-.git
cd AI-Resume-Analyzer-
```

### Backend setup

Create the required virtual environment and install the backend dependencies:

```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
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
4. Select **Analyze my resume**. The page validates the inputs and reports that the analysis engine is planned for a later stage.
5. Use the backend status card to check the real API health endpoint.

The current version does not upload or extract resume content and does not calculate a match score.

## Matching algorithm overview

The intended matching pipeline will extract structured text from a resume and job description, normalize the content, identify skills and relevant terms, and compare semantic representations to estimate alignment. It can then explain matched skills, missing requirements, and keyword coverage. The specific models, scoring weights, and evaluation approach remain to be selected and validated. **No matching algorithm or NLP model is implemented in the current foundation.**

## Screenshots

Screenshots are not included yet. Add reviewed, privacy-safe product screenshots here as the interface evolves.

```text
![Resume analysis dashboard](docs/screenshots/resume-analysis.png)
```

## Future enhancements

- Secure resume upload and PDF text extraction.
- NLP and semantic similarity-based matching with explainable scoring.
- Skills, ATS keywords, experience, and education analysis.
- Tailored improvement recommendations.
- Persistent analysis history and dashboard visualizations.
- Automated tests, deployment configuration, and accessibility review.

## License

No license has been selected for this project yet. Until a license file is added, all rights are reserved by the copyright holder.
