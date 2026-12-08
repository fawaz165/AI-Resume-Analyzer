@echo off
setlocal EnableExtensions
title ResumeAI Public Demo Backend

for %%I in ("%~dp0.") do set "PROJECT_ROOT=%%~fI\"
set "BACKEND_DIR=%PROJECT_ROOT%backend"
set "VENV_PY=%BACKEND_DIR%\venv\Scripts\python.exe"
set "HOST=127.0.0.1"
set "PORT=8000"

if not exist "%BACKEND_DIR%\app\main.py" (
    echo ERROR: backend\app\main.py was not found.
    echo Place start_public_demo.bat in the repository root.
    pause
    exit /b 1
)

if not exist "%VENV_PY%" (
    echo ERROR: backend\venv\Scripts\python.exe was not found.
    echo Run start_project.bat once or create the backend virtual environment first.
    pause
    exit /b 1
)

for /f "tokens=5" %%P in ('netstat -ano -p tcp ^| findstr /R /C:":%PORT% .*LISTENING"') do (
    echo.
    echo ERROR: Port %PORT% is already in use by PID %%P.
    echo Stop the existing backend before launching the public demo backend so
    echo Cloudflare Tunnel routes to this process cleanly.
    echo.
    echo To stop only the old backend while keeping Cloudflare Tunnel running:
    echo   taskkill /PID %%P /T /F
    echo.
    pause
    exit /b 1
)

rem Define environment variables directly inside this process before launching Uvicorn.
set "FRONTEND_ORIGIN="
set "CORS_ORIGINS=https://ai-resume-analyzer-puce-omega-38.vercel.app,http://127.0.0.1:5173,http://localhost:5173"
set "HISTORY_ENABLED=false"
set "OLLAMA_THINK=true"
set "OLLAMA_MAX_ATTEMPTS=2"
set "OLLAMA_NUM_PREDICT=1024"
set "OLLAMA_TIMEOUT_SECONDS=120"

echo ============================================================
echo          ResumeAI Public Demo Backend Launcher
echo ============================================================
echo Bind Address:           http://%HOST%:%PORT%
echo CORS_ORIGINS:           %CORS_ORIGINS%
echo HISTORY_ENABLED:        %HISTORY_ENABLED%
echo OLLAMA_THINK:           %OLLAMA_THINK%
echo OLLAMA_MAX_ATTEMPTS:    %OLLAMA_MAX_ATTEMPTS%
echo OLLAMA_NUM_PREDICT:     %OLLAMA_NUM_PREDICT%
echo OLLAMA_TIMEOUT_SECONDS: %OLLAMA_TIMEOUT_SECONDS%
echo ============================================================
echo Starting Uvicorn in this process (press Ctrl+C to stop)...
echo.

cd /d "%BACKEND_DIR%"
"%VENV_PY%" -m uvicorn app.main:app --host %HOST% --port %PORT%
set "EXIT_CODE=%ERRORLEVEL%"

if not "%EXIT_CODE%"=="0" (
    echo.
    echo ERROR: Backend exited with code %EXIT_CODE%.
    pause
)
exit /b %EXIT_CODE%
