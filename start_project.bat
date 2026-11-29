@echo off
setlocal EnableExtensions
title ResumeAI Project Launcher

for %%I in ("%~dp0.") do set "PROJECT_ROOT=%%~fI\"
set "FRONTEND_DIR=%PROJECT_ROOT%frontend"
set "BACKEND_DIR=%PROJECT_ROOT%backend"
set "FRONTEND_URL=http://localhost:5173"
set "BACKEND_URL=http://localhost:8000"
set "BACKEND_PID_FILE=%PROJECT_ROOT%.resumeai-backend.pid"
set "FRONTEND_PID_FILE=%PROJECT_ROOT%.resumeai-frontend.pid"
set "VENV_PY=%BACKEND_DIR%\venv\Scripts\python.exe"

:MENU
cls
echo ============================================================
echo                   ResumeAI Launcher
echo ============================================================
echo.
echo   [1] Start the application
echo   [2] Stop the application
echo   [3] Exit
echo.
choice /C 123 /N /M "Select an option: "
if errorlevel 3 exit /b 0
if errorlevel 2 goto :STOP_APP
if errorlevel 1 goto :START_APP

:START_APP
cls
echo ============================================================
echo                   Starting ResumeAI
echo ============================================================
echo.
call :CHECK_PROJECT
if errorlevel 1 goto :ACTION_DONE
call :CHECK_TOOLS
if errorlevel 1 goto :ACTION_DONE
call :CHECK_FRONTEND_DEPS
if errorlevel 1 goto :ACTION_DONE
call :CHECK_BACKEND_DEPS
if errorlevel 1 goto :ACTION_DONE

echo.
echo Checking for existing project servers...
set "PROCESS_KIND=backend"
set "EXPECTED_EXE=%VENV_PY%"
set "EXPECTED_SCRIPT=uvicorn app.main:app"
set "PID_FILE=%BACKEND_PID_FILE%"
call :PID_IS_ACTIVE
if not errorlevel 1 (
    echo Backend is already running for this project.
    set "BACKEND_TRACKED=1"
)

set "PROCESS_KIND=frontend"
set "EXPECTED_EXE=%NODE_EXE%"
set "EXPECTED_SCRIPT=%FRONTEND_DIR%\node_modules\vite\bin\vite.js"
set "PID_FILE=%FRONTEND_PID_FILE%"
call :PID_IS_ACTIVE
if not errorlevel 1 (
    echo Frontend is already running for this project.
    set "FRONTEND_TRACKED=1"
)

if not defined BACKEND_TRACKED call :START_BACKEND
if not defined FRONTEND_TRACKED call :START_FRONTEND

echo.
echo Waiting 5 seconds for server initialization...
timeout /t 5 /nobreak >nul

set "BACKEND_STATUS=Not responding"
powershell -NoProfile -Command "try {$r=Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 '%BACKEND_URL%/api/health'; if($r.StatusCode -eq 200){exit 0}} catch {}; exit 1"
if not errorlevel 1 set "BACKEND_STATUS=Running"

set "FRONTEND_STATUS=Not responding"
powershell -NoProfile -Command "try {$r=Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 '%FRONTEND_URL%'; if($r.StatusCode -eq 200){exit 0}} catch {}; exit 1"
if not errorlevel 1 (
    set "FRONTEND_STATUS=Running"
    start "" "%FRONTEND_URL%"
)

echo.
echo ============================================================
echo Frontend: %FRONTEND_URL%  [%FRONTEND_STATUS%]
echo Backend:  %BACKEND_URL%  [%BACKEND_STATUS%]
echo API docs: %BACKEND_URL%/docs
echo.
if /I not "%BACKEND_STATUS%"=="Running" echo Check the backend terminal for startup errors.
if /I not "%FRONTEND_STATUS%"=="Running" echo Check the frontend terminal for startup errors.
echo Choose [2] from this menu to stop only the tracked project processes.
echo Closing the server terminal windows also stops their servers.
echo ============================================================
goto :ACTION_DONE

:STOP_APP
cls
echo ============================================================
echo                    Stopping ResumeAI
echo ============================================================
echo.
set "PROCESS_KIND=backend"
set "EXPECTED_EXE=%VENV_PY%"
set "EXPECTED_SCRIPT=uvicorn app.main:app"
set "PID_FILE=%BACKEND_PID_FILE%"
call :STOP_TRACKED
set "PROCESS_KIND=frontend"
set "EXPECTED_EXE="
for /f "delims=" %%I in ('where node.exe 2^>nul') do if not defined EXPECTED_EXE set "EXPECTED_EXE=%%I"
set "EXPECTED_SCRIPT=%FRONTEND_DIR%\node_modules\vite\bin\vite.js"
set "PID_FILE=%FRONTEND_PID_FILE%"
call :STOP_TRACKED
echo.
goto :ACTION_DONE

:CHECK_PROJECT
if not exist "%FRONTEND_DIR%\package.json" (
    echo ERROR: frontend\package.json was not found.
    echo Place start_project.bat in the project root folder.
    exit /b 1
)
if not exist "%BACKEND_DIR%\app\main.py" (
    echo ERROR: backend\app\main.py was not found. Expected FastAPI entry point: app.main:app
    exit /b 1
)
if not exist "%BACKEND_DIR%\requirements.txt" (
    echo ERROR: backend\requirements.txt was not found.
    exit /b 1
)
exit /b 0

:CHECK_TOOLS
echo Checking Node.js and npm...
set "NODE_EXE="
set "NPM_CMD="
for /f "delims=" %%I in ('where node.exe 2^>nul') do if not defined NODE_EXE set "NODE_EXE=%%I"
for /f "delims=" %%I in ('where npm.cmd 2^>nul') do if not defined NPM_CMD set "NPM_CMD=%%I"
if not defined NODE_EXE (
    echo ERROR: Node.js was not found. Install Node.js and reopen this launcher.
    exit /b 1
)
if not defined NPM_CMD (
    echo ERROR: npm was not found. Reinstall Node.js with npm included.
    exit /b 1
)
"%NODE_EXE%" --version
call "%NPM_CMD%" --version
if errorlevel 1 (
    echo ERROR: npm could not run. Check the Node.js installation.
    exit /b 1
)

echo Checking Python 3...
set "PY_LAUNCHER="
set "PY_ARGS="
where py.exe >nul 2>&1
if not errorlevel 1 (
    set "PY_LAUNCHER=py"
    set "PY_ARGS=-3"
) else (
    set "PY_LAUNCHER=python"
)
%PY_LAUNCHER% %PY_ARGS% --version
if errorlevel 1 (
    echo ERROR: Python 3 was not found. Install Python 3 and retry.
    exit /b 1
)
exit /b 0

:CHECK_FRONTEND_DEPS
if exist "%FRONTEND_DIR%\node_modules\vite\bin\vite.js" exit /b 0
echo.
echo Frontend dependencies are missing.
choice /C YN /N /M "Run npm install now? [Y/N]: "
if errorlevel 2 exit /b 1
pushd "%FRONTEND_DIR%"
call "%NPM_CMD%" install
set "INSTALL_RESULT=%ERRORLEVEL%"
popd
if not "%INSTALL_RESULT%"=="0" (
    echo ERROR: npm install failed. Check your network and package files.
    exit /b 1
)
if not exist "%FRONTEND_DIR%\node_modules\vite\bin\vite.js" (
    echo ERROR: Vite is still missing after npm install.
    exit /b 1
)
exit /b 0

:CHECK_BACKEND_DEPS
if not exist "%VENV_PY%" (
    echo.
    echo Creating backend\venv and installing backend requirements...
    %PY_LAUNCHER% %PY_ARGS% -m venv "%BACKEND_DIR%\venv"
    if errorlevel 1 (
        echo ERROR: Could not create backend\venv.
        exit /b 1
    )
    if not exist "%VENV_PY%" (
        echo ERROR: The virtual environment was not created at the expected path.
        exit /b 1
    )
    "%VENV_PY%" -m pip install -r "%BACKEND_DIR%\requirements.txt"
    if errorlevel 1 (
        echo ERROR: Backend dependency installation failed.
        exit /b 1
    )
) else (
    "%VENV_PY%" -c "import fastapi, uvicorn, pymupdf" >nul 2>&1
    if errorlevel 1 (
        echo Required FastAPI packages are missing; installing requirements...
        "%VENV_PY%" -m pip install -r "%BACKEND_DIR%\requirements.txt"
        if errorlevel 1 (
            echo ERROR: Backend dependency installation failed.
            exit /b 1
        )
    )
)
exit /b 0

:START_BACKEND
set "PROCESS_KIND=backend"
powershell -NoProfile -Command "$p=Get-NetTCPConnection -State Listen -LocalPort 8000 -ErrorAction SilentlyContinue; if($p){exit 0}else{exit 1}"
if not errorlevel 1 (
    echo Backend port 8000 is already occupied; leaving that process untouched.
    exit /b 0
)
echo Starting FastAPI (app.main:app) in a separate terminal...
set "PROCESS_EXE=%VENV_PY%"
set "PROCESS_DIR=%BACKEND_DIR%"
set "PROCESS_PID_FILE=%BACKEND_PID_FILE%"
set "PROCESS_ARGS=-m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000"
call :LAUNCH_PROCESS
exit /b %ERRORLEVEL%

:START_FRONTEND
set "PROCESS_KIND=frontend"
powershell -NoProfile -Command "$p=Get-NetTCPConnection -State Listen -LocalPort 5173 -ErrorAction SilentlyContinue; if($p){exit 0}else{exit 1}"
if not errorlevel 1 (
    echo Frontend port 5173 is already occupied; leaving that process untouched.
    exit /b 0
)
echo Starting Vite in a separate terminal...
set "PROCESS_EXE=%NODE_EXE%"
set "PROCESS_DIR=%FRONTEND_DIR%"
set "PROCESS_PID_FILE=%FRONTEND_PID_FILE%"
set "VITE_SCRIPT=%FRONTEND_DIR%\node_modules\vite\bin\vite.js"
set "PROCESS_ARGS="%VITE_SCRIPT%" --host 0.0.0.0 --port 5173"
call :LAUNCH_PROCESS
exit /b %ERRORLEVEL%

:LAUNCH_PROCESS
powershell -NoProfile -Command "$p=Start-Process -FilePath $env:PROCESS_EXE -ArgumentList $env:PROCESS_ARGS -WorkingDirectory $env:PROCESS_DIR -PassThru; $p.Id | Set-Content -LiteralPath $env:PROCESS_PID_FILE -Encoding ascii; if($p.HasExited){exit 1}"
if errorlevel 1 (
    echo ERROR: Could not start %PROCESS_KIND%. Check the server terminal and configuration.
    exit /b 1
)
exit /b 0

:PID_IS_ACTIVE
if not exist "%PID_FILE%" exit /b 1
set "CHECK_PID="
set /p CHECK_PID=<"%PID_FILE%"
if not defined CHECK_PID exit /b 1
powershell -NoProfile -Command "$p=Get-CimInstance Win32_Process -Filter ('ProcessId=' + $env:CHECK_PID) -ErrorAction SilentlyContinue; if(!$p){exit 1}; if($p.ExecutablePath -ieq $env:EXPECTED_EXE -and $p.CommandLine -like ('*' + $env:EXPECTED_SCRIPT + '*')){exit 0}; exit 1"
if errorlevel 1 (
    del "%PID_FILE%" >nul 2>&1
    exit /b 1
)
exit /b 0

:STOP_TRACKED
if not exist "%PID_FILE%" (
    echo No tracked %PROCESS_KIND% process was found.
    exit /b 0
)
set "CHECK_PID="
set /p CHECK_PID=<"%PID_FILE%"
if not defined CHECK_PID (
    del "%PID_FILE%" >nul 2>&1
    echo Removed an empty %PROCESS_KIND% process marker.
    exit /b 0
)
powershell -NoProfile -Command "$procId=[int]$env:CHECK_PID; $p=Get-CimInstance Win32_Process -Filter ('ProcessId=' + $procId) -ErrorAction SilentlyContinue; $valid=$false; if($p -and $p.ExecutablePath -ieq $env:EXPECTED_EXE -and $p.CommandLine -like ('*' + $env:EXPECTED_SCRIPT + '*')){$valid=$true}; if($valid){& taskkill.exe /PID $procId /T /F | Out-Null; Remove-Item -LiteralPath $env:PID_FILE -Force -ErrorAction SilentlyContinue; exit 0}; Remove-Item -LiteralPath $env:PID_FILE -Force -ErrorAction SilentlyContinue; exit 1"
if errorlevel 1 (
    echo %PROCESS_KIND% marker was stale or did not match this project; no unrelated process was stopped.
) else (
    echo Stopped the tracked %PROCESS_KIND% process tree.
)
exit /b 0

:ACTION_DONE
echo.
pause
goto :MENU
