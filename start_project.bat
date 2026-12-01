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
echo Starting servers and checking readiness (maximum 15 seconds)...
set "BACKEND_STATUS=Startup check failed"
set "FRONTEND_STATUS=Startup check failed"
call :START_SERVERS

echo.
echo ============================================================
echo Frontend: %FRONTEND_URL%  [%FRONTEND_STATUS%]
echo Backend:  %BACKEND_URL%  [%BACKEND_STATUS%]
echo API docs: %BACKEND_URL%/docs
echo.
if /I not "%BACKEND_STATUS%"=="Running" if /I not "%BACKEND_STATUS%"=="Already running" echo Check the backend terminal or port 8000 for startup errors.
if /I not "%FRONTEND_STATUS%"=="Running" if /I not "%FRONTEND_STATUS%"=="Already running" echo Check the frontend terminal or port 5173 for startup errors.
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

:START_SERVERS
set "EXPECTED_BACKEND_SCRIPT=uvicorn app.main:app"
set "EXPECTED_FRONTEND_SCRIPT=%FRONTEND_DIR%\node_modules\vite\bin\vite.js"
for /f "usebackq tokens=1-3 delims=|" %%A in (`powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='SilentlyContinue'; $client=[Net.Http.HttpClient]::new(); $client.Timeout=[TimeSpan]::FromMilliseconds(300); function Get-ReadyFlags { $b=$client.GetAsync('http://127.0.0.1:8000/api/health',[Net.Http.HttpCompletionOption]::ResponseHeadersRead); $f=$client.GetAsync('http://127.0.0.1:5173',[Net.Http.HttpCompletionOption]::ResponseHeadersRead); try{[void][Threading.Tasks.Task]::WaitAll([Threading.Tasks.Task[]]@($b,$f),300)}catch{}; $flags=0; if($b.IsCompleted -and !$b.IsFaulted -and !$b.IsCanceled){$r=$b.Result;if($r.StatusCode -eq 200){$flags+=1};$r.Dispose()}; if($f.IsCompleted -and !$f.IsFaulted -and !$f.IsCanceled){$r=$f.Result;if($r.StatusCode -eq 200){$flags+=2};$r.Dispose()}; return $flags }; function Test-ListeningPort([int]$port) { $tcp=[Net.Sockets.TcpClient]::new(); try{$pending=$tcp.BeginConnect('127.0.0.1',$port,$null,$null); return ($pending.AsyncWaitHandle.WaitOne(150) -and $tcp.Connected)}catch{return $false}finally{$tcp.Close()} }; function Test-TrackedProcess([string]$path,[string]$exe,[string]$needle) { if(!(Test-Path -LiteralPath $path)){return $false}; $id=0; $raw=Get-Content -LiteralPath $path -Raw; if(![int]::TryParse($raw.Trim(),[ref]$id)){$id=0}; $p=$null; if($id -gt 0){$p=Get-CimInstance Win32_Process -Filter ('ProcessId = '+$id)}; $valid=$false; if($p -and $p.ExecutablePath -ieq $exe -and $p.CommandLine -and $p.CommandLine.IndexOf($needle,[StringComparison]::OrdinalIgnoreCase) -ge 0){$valid=$true}; if(!$valid){Remove-Item -LiteralPath $path -Force -ErrorAction SilentlyContinue}; return $valid }; $flags=Get-ReadyFlags; $backendState='Starting'; $frontendState='Starting';  if($flags -band 1){$backendState='Already running'}else{$owned=Test-TrackedProcess $env:BACKEND_PID_FILE $env:VENV_PY $env:EXPECTED_BACKEND_SCRIPT; if($owned){$backendState='Starting'}elseif(Test-ListeningPort 8000){$backendState='Port in use'}else{try{$p=Start-Process -FilePath $env:VENV_PY -ArgumentList '-m uvicorn app.main:app --host 127.0.0.1 --port 8000' -WorkingDirectory $env:BACKEND_DIR -WindowStyle Normal -PassThru; Set-Content -LiteralPath $env:BACKEND_PID_FILE -Value $p.Id -Encoding ascii;$backendState='Starting'}catch{$backendState='Failed to start'}}}; if($flags -band 2){$frontendState='Already running'}else{$owned=Test-TrackedProcess $env:FRONTEND_PID_FILE $env:NODE_EXE $env:EXPECTED_FRONTEND_SCRIPT; if($owned){$frontendState='Starting'}elseif(Test-ListeningPort 5173){$frontendState='Port in use'}else{try{$viteArgs='"'+$env:EXPECTED_FRONTEND_SCRIPT+'" --host 0.0.0.0 --port 5173';$p=Start-Process -FilePath $env:NODE_EXE -ArgumentList $viteArgs -WorkingDirectory $env:FRONTEND_DIR -WindowStyle Normal -PassThru;Set-Content -LiteralPath $env:FRONTEND_PID_FILE -Value $p.Id -Encoding ascii;$frontendState='Starting'}catch{$frontendState='Failed to start'}}}; $clock=[Diagnostics.Stopwatch]::StartNew(); while($clock.Elapsed.TotalSeconds -lt 15){$flags=Get-ReadyFlags;if(($flags -band 1) -and $backendState -ne 'Already running'){$backendState='Running'};if($flags -band 2){if($frontendState -ne 'Already running'){$frontendState='Running'}};if(($flags -band 1) -and ($flags -band 2)){break};Start-Sleep -Milliseconds 200};if($backendState -eq 'Starting'){$backendState='Timed out after 15 seconds'};if($frontendState -eq 'Starting'){$frontendState='Timed out after 15 seconds'};$client.Dispose();[Console]::Out.WriteLine(('RESULT|{0}|{1}' -f $backendState,$frontendState))"`) do if "%%A"=="RESULT" (set "BACKEND_STATUS=%%B"&set "FRONTEND_STATUS=%%C")
if /I "%FRONTEND_STATUS%"=="Running" start "" "%FRONTEND_URL%"
if /I "%FRONTEND_STATUS%"=="Already running" start "" "%FRONTEND_URL%"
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
