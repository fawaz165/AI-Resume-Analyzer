@echo off
setlocal EnableExtensions
title ResumeAI Manual Launcher

for %%I in ("%~dp0.") do set "PROJECT_ROOT=%%~fI\"
set "AUTOSTART_SCRIPT=%PROJECT_ROOT%resumeai_autostart.ps1"
set "LOG_FILE=%LOCALAPPDATA%\ResumeAI\logs\autostart.log"

echo ============================================================
echo                  ResumeAI Manual Launcher
echo ============================================================
echo Project:       %PROJECT_ROOT%
echo Local site:    http://127.0.0.1:5173/
echo Public site:   https://ai-resume-analyzer-puce-omega-38.vercel.app/
echo Ngrok domain:  negation-cotton-drew.ngrok-free.dev
echo History:       disabled (HISTORY_ENABLED=false)
echo ============================================================
echo.

if not exist "%AUTOSTART_SCRIPT%" (
    echo ERROR: Required startup script was not found:
    echo   "%AUTOSTART_SCRIPT%"
    if not defined RESUMEAI_NO_PAUSE pause
    exit /b 1
)

where powershell.exe >nul 2>&1
if errorlevel 1 (
    echo ERROR: powershell.exe was not found on PATH.
    if not defined RESUMEAI_NO_PAUSE pause
    exit /b 1
)

echo Starting Ollama, FastAPI backend, Vite frontend, and ngrok...
echo Waiting for health checks before opening the websites...
echo.

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%AUTOSTART_SCRIPT%" %*
set "EXIT_CODE=%ERRORLEVEL%"

if not "%EXIT_CODE%"=="0" (
    echo.
    echo ERROR: ResumeAI startup failed with exit code %EXIT_CODE%.
    echo Check log file: "%LOG_FILE%"
    if not defined RESUMEAI_NO_PAUSE pause
    exit /b %EXIT_CODE%
)

echo.
echo ResumeAI services are healthy and ready.
echo Log file: "%LOG_FILE%"
echo ============================================================
if not defined RESUMEAI_NO_PAUSE timeout /t 3 /nobreak >nul
exit /b 0
