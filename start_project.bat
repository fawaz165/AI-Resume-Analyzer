@echo off
setlocal EnableExtensions EnableDelayedExpansion
title ResumeAI Project Launcher

for %%I in ("%~dp0.") do set "PROJECT_ROOT=%%~fI\"
set "BAT_PATH=%~f0"
set "FRONTEND_DIR=%PROJECT_ROOT%frontend"
set "BACKEND_DIR=%PROJECT_ROOT%backend"
set "FRONTEND_URL=http://127.0.0.1:5173"
set "BACKEND_URL=http://127.0.0.1:8000"
set "OLLAMA_URL=http://127.0.0.1:11434"
set "OLLAMA_MODEL=deepseek-r1:1.5b"
set "OLLAMA_KEEP_ALIVE=30m"
set "BACKEND_PID_FILE=%PROJECT_ROOT%.resumeai-backend.pid"
set "FRONTEND_PID_FILE=%PROJECT_ROOT%.resumeai-frontend.pid"
set "VENV_PY=%BACKEND_DIR%\venv\Scripts\python.exe"
set "FRONTEND_ORIGIN="
set "CORS_ORIGINS=https://ai-resume-analyzer-puce-omega-38.vercel.app,http://127.0.0.1:5173,http://localhost:5173"
set "HISTORY_ENABLED=false"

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
call :CHECK_OLLAMA

echo.
echo Starting servers and checking readiness (maximum 20 seconds)...
echo CORS origins: !CORS_ORIGINS!
echo History enabled: !HISTORY_ENABLED!
set "BACKEND_STATUS=Startup check failed"
set "FRONTEND_STATUS=Startup check failed"
set "BROWSER_OPENED=0"
set "BACKEND_DETAIL=Unknown error"
set "FRONTEND_DETAIL=Unknown error"
set "STARTUP_ELAPSED=0.0s"
call :START_SERVERS

echo.
echo ============================================================
echo Frontend: !FRONTEND_URL!  [!FRONTEND_STATUS!]
echo Backend:  !BACKEND_URL!  [!BACKEND_STATUS!]
echo CORS:     !CORS_ORIGINS!
echo History:  !HISTORY_ENABLED!
echo Ollama:   !OLLAMA_URL!  [!OLLAMA_STATUS!]
echo Model:    !OLLAMA_MODEL!  [!OLLAMA_MODEL_STATUS!]
echo API docs: !BACKEND_URL!/docs
echo Readiness check time: !STARTUP_ELAPSED!
echo.
if /I not "!OLLAMA_STATUS!"=="Running" if /I not "!OLLAMA_STATUS!"=="Already running" (
    echo [Ollama Error] !OLLAMA_DETAIL!
    echo   Troubleshooting:
    echo   - Install Ollama for Windows from https://ollama.com/download
    echo   - Start Ollama and verify !OLLAMA_URL!/api/tags responds.
    echo.
)
if /I "!OLLAMA_STATUS!"=="Running" if /I not "!OLLAMA_MODEL_STATUS!"=="Installed" (
    echo [Ollama Model Error] !OLLAMA_MODEL_DETAIL!
    echo   Install command: ollama pull !OLLAMA_MODEL!
    echo.
)
if /I "!OLLAMA_STATUS!"=="Already running" if /I not "!OLLAMA_MODEL_STATUS!"=="Installed" (
    echo [Ollama Model Error] !OLLAMA_MODEL_DETAIL!
    echo   Install command: ollama pull !OLLAMA_MODEL!
    echo.
)
if /I not "!BACKEND_STATUS!"=="Running" if /I not "!BACKEND_STATUS!"=="Already running" (
    echo [Backend Issue] !BACKEND_DETAIL!
    echo   Troubleshooting:
    echo   - Ensure no unrelated service is using port 8000.
    echo   - Test manually from backend\: venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
    echo   - Verify health endpoint: !BACKEND_URL!/api/health
    echo.
)
if /I not "!FRONTEND_STATUS!"=="Running" if /I not "!FRONTEND_STATUS!"=="Already running" (
    echo [Frontend Issue] !FRONTEND_DETAIL!
    echo   Troubleshooting:
    echo   - Ensure no unrelated service is using port 5173.
    echo   - Test manually from frontend\: npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
    echo   - Verify Vite binds to 127.0.0.1:5173 and returns HTTP 200.
    echo.
)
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
if not exist "%BACKEND_DIR%\requirements-torch-cpu.txt" (
    echo ERROR: backend\requirements-torch-cpu.txt was not found.
    exit /b 1
)
if not exist "%BACKEND_DIR%\requirements-lock.txt" (
    echo ERROR: backend\requirements-lock.txt was not found.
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
for %%I in ("%NPM_CMD%") do set "NPM_DIR=%%~dpI"
if not exist "%NPM_DIR%node_modules\npm\bin\npm-cli.js" (
    call "%NPM_CMD%" --version
    if errorlevel 1 (
        echo ERROR: npm could not run. Check the Node.js installation.
        exit /b 1
    )
) else (
    echo npm available: %NPM_CMD%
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
if exist "%FRONTEND_DIR%\node_modules\vite\bin\vite.js" if exist "%FRONTEND_DIR%\node_modules\axios\package.json" if exist "%FRONTEND_DIR%\node_modules\react\package.json" exit /b 0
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
    echo Creating backend\venv and installing locked backend requirements...
    %PY_LAUNCHER% %PY_ARGS% -m venv "%BACKEND_DIR%\venv"
    if errorlevel 1 (
        echo ERROR: Could not create backend\venv.
        exit /b 1
    )
    if not exist "%VENV_PY%" (
        echo ERROR: The virtual environment was not created at the expected path.
        exit /b 1
    )
    call :INSTALL_BACKEND_DEPS
    if errorlevel 1 exit /b 1
) else (
    if exist "%BACKEND_DIR%\venv\Lib\site-packages\fastapi\__init__.py" if exist "%BACKEND_DIR%\venv\Lib\site-packages\uvicorn\__init__.py" if exist "%BACKEND_DIR%\venv\Lib\site-packages\fitz\__init__.py" if exist "%BACKEND_DIR%\venv\Lib\site-packages\torch\__init__.py" if exist "%BACKEND_DIR%\venv\Lib\site-packages\sentence_transformers\__init__.py" if exist "%BACKEND_DIR%\venv\Lib\site-packages\sklearn\__init__.py" exit /b 0
    "%VENV_PY%" -c "import importlib.util,sys;sys.exit(0 if all(importlib.util.find_spec(m) for m in ('fastapi','uvicorn','pymupdf','torch','sentence_transformers','sklearn')) else 1)" >nul 2>&1
    if errorlevel 1 (
        echo Required FastAPI/AI packages are missing; installing locked requirements...
        call :INSTALL_BACKEND_DEPS
        if errorlevel 1 exit /b 1
    )
)
exit /b 0

:INSTALL_BACKEND_DEPS
"%VENV_PY%" -m pip install --upgrade pip
if errorlevel 1 (
    echo ERROR: Failed to upgrade pip in backend\venv.
    exit /b 1
)
"%VENV_PY%" -m pip install --index-url https://download.pytorch.org/whl/cpu -r "%BACKEND_DIR%\requirements-torch-cpu.txt"
if errorlevel 1 (
    echo ERROR: CPU PyTorch installation failed.
    exit /b 1
)
"%VENV_PY%" -m pip install -r "%BACKEND_DIR%\requirements-lock.txt"
if errorlevel 1 (
    echo ERROR: Backend dependency installation failed.
    exit /b 1
)
exit /b 0

:CHECK_OLLAMA
echo.
echo Checking Ollama at %OLLAMA_URL% and model %OLLAMA_MODEL%...
set "OLLAMA_STATUS=Unavailable"
set "OLLAMA_MODEL_STATUS=Unknown"
set "OLLAMA_DETAIL=Ollama service is unavailable."
set "OLLAMA_MODEL_DETAIL=Unable to verify model."
set "OLLAMA_STATUS_FILE=%TEMP%\resumeai-ollama-%RANDOM%-%RANDOM%.tmp"
if exist "%OLLAMA_STATUS_FILE%" del "%OLLAMA_STATUS_FILE%" >nul 2>&1
powershell -NoProfile -ExecutionPolicy Bypass -Command "$c=[IO.File]::ReadAllText($env:BAT_PATH); $m=[regex]::Match($c,'(?s)#PS_START_OLLAMA\r?\n(.*?)\r?\n#PS_END_OLLAMA'); Invoke-Expression $m.Groups[1].Value"
if exist "%OLLAMA_STATUS_FILE%" (
    for /f "usebackq tokens=1-5 delims=|" %%A in ("%OLLAMA_STATUS_FILE%") do if "%%A"=="OLLAMA" (
        set "OLLAMA_STATUS=%%B"
        set "OLLAMA_MODEL_STATUS=%%C"
        set "OLLAMA_DETAIL=%%D"
        set "OLLAMA_MODEL_DETAIL=%%E"
    )
    del "%OLLAMA_STATUS_FILE%" >nul 2>&1
)
echo Ollama status: !OLLAMA_STATUS! ^| Model !OLLAMA_MODEL!: !OLLAMA_MODEL_STATUS!
if /I not "!OLLAMA_STATUS!"=="Running" if /I not "!OLLAMA_STATUS!"=="Already running" (
    echo ERROR: !OLLAMA_DETAIL!
) else if /I not "!OLLAMA_MODEL_STATUS!"=="Installed" (
    echo ERROR: !OLLAMA_MODEL_DETAIL!
    echo Run: ollama pull %OLLAMA_MODEL%
)
exit /b 0

:START_SERVERS
set "EXPECTED_BACKEND_SCRIPT=uvicorn app.main:app"
set "EXPECTED_FRONTEND_SCRIPT=%FRONTEND_DIR%\node_modules\vite\bin\vite.js"
set "STATUS_FILE=%TEMP%\resumeai-status-%RANDOM%-%RANDOM%.tmp"
if exist "%STATUS_FILE%" del "%STATUS_FILE%" >nul 2>&1
powershell -NoProfile -ExecutionPolicy Bypass -Command "$c=[IO.File]::ReadAllText($env:BAT_PATH); $m=[regex]::Match($c,'(?s)#PS_START_SERVERS\r?\n(.*?)\r?\n#PS_END_SERVERS'); Invoke-Expression $m.Groups[1].Value"
if exist "%STATUS_FILE%" (
    for /f "usebackq tokens=1-7 delims=|" %%A in ("%STATUS_FILE%") do if "%%A"=="RESULT" (
        set "BACKEND_STATUS=%%B"
        set "FRONTEND_STATUS=%%C"
        set "BROWSER_OPENED=%%D"
        set "BACKEND_DETAIL=%%E"
        set "FRONTEND_DETAIL=%%F"
        set "STARTUP_ELAPSED=%%G"
    )
    del "%STATUS_FILE%" >nul 2>&1
)
if "!BROWSER_OPENED!"=="0" (
    if /I "!FRONTEND_STATUS!"=="Running" call :OPEN_BROWSER
    if /I "!FRONTEND_STATUS!"=="Already running" call :OPEN_BROWSER
)
exit /b 0

:OPEN_BROWSER
start "" "%FRONTEND_URL%"
if errorlevel 1 (
    powershell -NoProfile -ExecutionPolicy Bypass -Command "Start-Process -FilePath $env:FRONTEND_URL" >nul 2>&1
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
powershell -NoProfile -ExecutionPolicy Bypass -Command "$c=[IO.File]::ReadAllText($env:BAT_PATH); $m=[regex]::Match($c,'(?s)#PS_START_STOP\r?\n(.*?)\r?\n#PS_END_STOP'); Invoke-Expression $m.Groups[1].Value"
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

#PS_START_SERVERS
$ErrorActionPreference = 'SilentlyContinue'
$overallClock = [Diagnostics.Stopwatch]::StartNew()
Add-Type -AssemblyName System.Net.Http
$backendHealthUrl = $env:BACKEND_URL + '/api/health'
$frontendUrl = $env:FRONTEND_URL
$handler = [Net.Http.HttpClientHandler]::new()
$handler.UseProxy = $false
$client = [Net.Http.HttpClient]::new($handler)
$client.Timeout = [TimeSpan]::FromMilliseconds(1500)

function Sanitize-Field([string]$value) {
    if (!$value) { return 'OK' }
    return $value.Replace('|', '/').Replace('(', '[').Replace(')', ']').Replace("`r", ' ').Replace("`n", ' ').Trim()
}

function Get-ReadyFlags([bool]$checkB, [bool]$checkF) {
    $b = $null; $f = $null; $tasks = @()
    if ($checkB) {
        $b = $client.GetAsync($backendHealthUrl, [Net.Http.HttpCompletionOption]::ResponseHeadersRead)
        $tasks += $b
    }
    if ($checkF) {
        $f = $client.GetAsync($frontendUrl, [Net.Http.HttpCompletionOption]::ResponseHeadersRead)
        $tasks += $f
    }
    if ($tasks.Count -gt 0) {
        try { [void][Threading.Tasks.Task]::WaitAll([Threading.Tasks.Task[]]$tasks, 1500) } catch {}
    }
    $flags = 0
    if ($b -and $b.IsCompleted -and !$b.IsFaulted -and !$b.IsCanceled) {
        $r = $b.Result; if ($r.StatusCode -eq 200) { $flags += 1 }; $r.Dispose()
    }
    if ($f -and $f.IsCompleted -and !$f.IsFaulted -and !$f.IsCanceled) {
        $r = $f.Result; if ($r.StatusCode -eq 200) { $flags += 2 }; $r.Dispose()
    }
    return $flags
}

function Test-FrontendApp {
    try {
        $s = $client.GetStringAsync($frontendUrl).GetAwaiter().GetResult()
        return ($s -and ($s.IndexOf('ResumeAI', [StringComparison]::OrdinalIgnoreCase) -ge 0 -or $s.IndexOf('/@vite/client', [StringComparison]::OrdinalIgnoreCase) -ge 0))
    } catch { return $false }
}

function Test-BackendApp {
    try {
        $s = $client.GetStringAsync($backendHealthUrl).GetAwaiter().GetResult()
        return ($s -and $s.IndexOf('AI Resume Analyzer', [StringComparison]::OrdinalIgnoreCase) -ge 0)
    } catch { return $false }
}

$script:ActiveListenerPorts = $null
function Test-ListeningPort([int]$port) {
    try {
        if ($null -eq $script:ActiveListenerPorts) {
            $listeners = [Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners()
            $script:ActiveListenerPorts = @{}
            foreach ($ep in $listeners) { $script:ActiveListenerPorts[$ep.Port] = $true }
        }
        return $script:ActiveListenerPorts.ContainsKey($port)
    } catch {}
    foreach ($ip in @('127.0.0.1', '::1')) {
        $af = if ($ip -eq '::1') { [Net.Sockets.AddressFamily]::InterNetworkV6 } else { [Net.Sockets.AddressFamily]::InterNetwork }
        $tcp = [Net.Sockets.TcpClient]::new($af)
        try {
            $pending = $tcp.BeginConnect([Net.IPAddress]::Parse($ip), $port, $null, $null)
            if ($pending.AsyncWaitHandle.WaitOne(150) -and $tcp.Connected) { return $true }
        } catch {} finally { $tcp.Close() }
    }
    return $false
}

$script:ProcCache = $null
function Get-ProcCache {
    if ($null -eq $script:ProcCache) {
        $script:ProcCache = @{}
        try {
            $rows = Get-CimInstance Win32_Process -Filter "Name = 'python.exe' OR Name = 'node.exe' OR Name = 'cmd.exe'" -ErrorAction Stop
            foreach ($r in $rows) { $script:ProcCache[[int]$r.ProcessId] = $r }
        } catch {}
    }
    return $script:ProcCache
}

function Get-PortOwnerInfo([int]$port) {
    try {
        $lines = & netstat.exe -ano -p tcp 2>$null
        foreach ($line in $lines) {
            if ($line -match "^\s*TCP\s+\S+:$port\s+\S+\s+LISTENING\s+(\d+)\s*$") {
                $ownerPid = [int]$matches[1]
                if ($ownerPid -gt 0) {
                    $gp = Get-Process -Id $ownerPid -ErrorAction SilentlyContinue
                    $cache = Get-ProcCache
                    $cim = $cache[$ownerPid]
                    if (!$cim) {
                        try { $cim = Get-CimInstance Win32_Process -Filter ("ProcessId = $ownerPid") -ErrorAction Stop } catch {}
                    }
                    return [pscustomobject]@{
                        Id = $ownerPid
                        Name = if ($gp) { $gp.ProcessName } else { 'process' }
                        Path = if ($gp -and $gp.Path) { $gp.Path } elseif ($cim) { $cim.ExecutablePath } else { $null }
                        CommandLine = if ($cim) { $cim.CommandLine } else { $null }
                    }
                }
            }
        }
    } catch {}
    return $null
}

function Get-ActiveTrackedPid([string]$path, [string]$exe, [string]$needle, [string]$altExe, [string]$altNeedle) {
    if (!(Test-Path -LiteralPath $path)) { return 0 }
    $id = 0
    $raw = Get-Content -LiteralPath $path -Raw
    if (!$raw -or ![int]::TryParse($raw.Trim(), [ref]$id)) { $id = 0 }
    $gp = if ($id -gt 0) { Get-Process -Id $id -ErrorAction SilentlyContinue } else { $null }
    if (!$gp) {
        Remove-Item -LiteralPath $path -Force -ErrorAction SilentlyContinue
        return 0
    }
    $valid = $false
    $cache = Get-ProcCache
    $p = $cache[$id]
    if ($p -and $p.CommandLine) {
        if ($p.ExecutablePath -ieq $exe -and $p.CommandLine.IndexOf($needle, [StringComparison]::OrdinalIgnoreCase) -ge 0) { $valid = $true }
        elseif ($altExe -and $p.ExecutablePath -ieq $altExe -and $p.CommandLine.IndexOf($altNeedle, [StringComparison]::OrdinalIgnoreCase) -ge 0) { $valid = $true }
    } elseif ($cache.Count -eq 0) {
        $ft = (Get-Item -LiteralPath $path).LastWriteTimeUtc
        if (($gp.Path -ieq $exe -or ($altExe -and $gp.Path -ieq $altExe)) -and [Math]::Abs(($gp.StartTime.ToUniversalTime() - $ft).TotalSeconds) -lt 10) {
            $valid = $true
        }
    }
    if (!$valid) {
        Remove-Item -LiteralPath $path -Force -ErrorAction SilentlyContinue
        return 0
    }
    return $id
}

function Test-ProjectProcessRunning([string]$procName, [string]$needleA, [string]$needleB) {
    $cache = Get-ProcCache
    foreach ($p in $cache.Values) {
        if ($p.Name -ieq $procName -and $p.CommandLine -and $p.CommandLine.IndexOf($needleA, [StringComparison]::OrdinalIgnoreCase) -ge 0 -and $p.CommandLine.IndexOf($needleB, [StringComparison]::OrdinalIgnoreCase) -ge 0) {
            return $true
        }
    }
    return $false
}

function Open-FrontendBrowser {
    try {
        $psi = [Diagnostics.ProcessStartInfo]::new($env:ComSpec, ('/c start "" "' + $frontendUrl + '"'))
        $psi.UseShellExecute = $false
        $psi.CreateNoWindow = $true
        $bp = [Diagnostics.Process]::Start($psi)
        if ($bp -and $bp.WaitForExit(4000) -and $bp.ExitCode -eq 0) { return $true }
    } catch {}
    try {
        Start-Process -FilePath $frontendUrl -ErrorAction Stop
        return $true
    } catch { return $false }
}

$backendPortOpen = Test-ListeningPort 8000
$frontendPortOpen = Test-ListeningPort 5173
$flags = Get-ReadyFlags $backendPortOpen $frontendPortOpen
$backendState = 'Starting'; $frontendState = 'Starting'
$backendDetail = 'OK'; $frontendDetail = 'OK'
$backendProc = $null; $frontendProc = $null

if ($backendPortOpen) {
    if (($flags -band 1) -and (Test-BackendApp)) {
        $backendState = 'Already running'
    } else {
        $trackedB = (Get-ActiveTrackedPid $env:BACKEND_PID_FILE $env:VENV_PY $env:EXPECTED_BACKEND_SCRIPT '' '') -gt 0
        $isProjB = $trackedB -or (Test-ProjectProcessRunning 'python.exe' 'uvicorn' 'app.main:app')
        $ownerB = $null
        if (!$isProjB) {
            $ownerB = Get-PortOwnerInfo 8000
            if ($ownerB -and (($ownerB.Path -ieq $env:VENV_PY) -or ($ownerB.CommandLine -and $ownerB.CommandLine.IndexOf('uvicorn', [StringComparison]::OrdinalIgnoreCase) -ge 0 -and $ownerB.CommandLine.IndexOf('app.main:app', [StringComparison]::OrdinalIgnoreCase) -ge 0))) {
                $isProjB = $true
            }
        }
        if (($flags -band 1) -and $isProjB) {
            $backendState = 'Already running'
        } elseif ($isProjB) {
            $backendState = 'Starting'
        } else {
            $backendState = 'Port in use'
            if ($ownerB) {
                $backendDetail = "Port 8000 is already occupied by $($ownerB.Name) [PID $($ownerB.Id)]."
            } else {
                $backendDetail = 'Port 8000 is already occupied by another process.'
            }
        }
    }
} else {
    $ownedIdB = Get-ActiveTrackedPid $env:BACKEND_PID_FILE $env:VENV_PY $env:EXPECTED_BACKEND_SCRIPT '' ''
    if ($ownedIdB -gt 0) {
        $backendProc = Get-Process -Id $ownedIdB -ErrorAction SilentlyContinue
        $backendState = 'Starting'
    } else {
        try {
            $env:FRONTEND_ORIGIN = ''
            $env:CORS_ORIGINS = 'https://ai-resume-analyzer-puce-omega-38.vercel.app,http://127.0.0.1:5173,http://localhost:5173'
            $env:HISTORY_ENABLED = 'false'
            $backendProc = Start-Process -FilePath $env:VENV_PY -ArgumentList '-m uvicorn app.main:app --host 127.0.0.1 --port 8000' -WorkingDirectory $env:BACKEND_DIR -WindowStyle Normal -PassThru
            Set-Content -LiteralPath $env:BACKEND_PID_FILE -Value $backendProc.Id -Encoding ascii
            $backendState = 'Starting'
        } catch {
            $backendState = 'Failed to start'
            $backendDetail = 'Unable to launch backend: ' + $_.Exception.Message
        }
    }
}

if ($frontendPortOpen) {
    if (($flags -band 2) -and (Test-FrontendApp)) {
        $frontendState = 'Already running'
    } else {
        $trackedF = (Get-ActiveTrackedPid $env:FRONTEND_PID_FILE $env:NODE_EXE $env:EXPECTED_FRONTEND_SCRIPT $env:ComSpec 'ResumeAI Frontend') -gt 0
        $isProjF = $trackedF -or (Test-ProjectProcessRunning 'node.exe' 'vite' $env:FRONTEND_DIR) -or (Test-ProjectProcessRunning 'cmd.exe' 'ResumeAI Frontend' 'npm.cmd')
        $ownerF = $null
        if (!$isProjF) {
            $ownerF = Get-PortOwnerInfo 5173
            if ($ownerF -and $ownerF.CommandLine -and ($ownerF.CommandLine.IndexOf('vite', [StringComparison]::OrdinalIgnoreCase) -ge 0) -and ($ownerF.CommandLine.IndexOf($env:FRONTEND_DIR, [StringComparison]::OrdinalIgnoreCase) -ge 0)) {
                $isProjF = $true
            }
        }
        if (($flags -band 2) -and $isProjF) {
            $frontendState = 'Already running'
        } elseif ($isProjF) {
            $frontendState = 'Starting'
        } else {
            $frontendState = 'Port in use'
            if ($ownerF) {
                $frontendDetail = "Port 5173 is already occupied by $($ownerF.Name) [PID $($ownerF.Id)]."
            } else {
                $frontendDetail = 'Port 5173 is already occupied by another process.'
            }
        }
    }
} else {
    $ownedIdF = Get-ActiveTrackedPid $env:FRONTEND_PID_FILE $env:NODE_EXE $env:EXPECTED_FRONTEND_SCRIPT $env:ComSpec 'ResumeAI Frontend'
    if ($ownedIdF -gt 0) {
        $frontendProc = Get-Process -Id $ownedIdF -ErrorAction SilentlyContinue
        $frontendState = 'Starting'
    } else {
        try {
            $npmArgs = '/c title ResumeAI Frontend && "' + $env:NPM_CMD + '" run dev -- --host 127.0.0.1 --port 5173 --strictPort'
            $frontendProc = Start-Process -FilePath $env:ComSpec -ArgumentList $npmArgs -WorkingDirectory $env:FRONTEND_DIR -WindowStyle Normal -PassThru
            Set-Content -LiteralPath $env:FRONTEND_PID_FILE -Value $frontendProc.Id -Encoding ascii
            $frontendState = 'Starting'
        } catch {
            $frontendState = 'Failed to start'
            $frontendDetail = 'Unable to launch frontend: ' + $_.Exception.Message
        }
    }
}

$browserOpened = 0
if ($frontendState -eq 'Already running') {
    if (Open-FrontendBrowser) { $browserOpened = 1 }
}

$clock = [Diagnostics.Stopwatch]::StartNew()
while (($clock.Elapsed.TotalSeconds -lt 20) -and (($backendState -eq 'Starting') -or ($frontendState -eq 'Starting'))) {
    if ($backendState -eq 'Starting' -and $backendProc -and $backendProc.HasExited) {
        $backendState = 'Failed to start'
        $backendDetail = "Backend process exited with code $($backendProc.ExitCode)."
        Remove-Item -LiteralPath $env:BACKEND_PID_FILE -Force -ErrorAction SilentlyContinue
    }
    if ($frontendState -eq 'Starting' -and $frontendProc -and $frontendProc.HasExited) {
        $frontendState = 'Failed to start'
        $frontendDetail = "Frontend process exited with code $($frontendProc.ExitCode)."
        Remove-Item -LiteralPath $env:FRONTEND_PID_FILE -Force -ErrorAction SilentlyContinue
    }
    if (($backendState -ne 'Starting') -and ($frontendState -ne 'Starting')) { break }
    $flags = Get-ReadyFlags ($backendState -eq 'Starting') ($frontendState -eq 'Starting')
    if (($backendState -eq 'Starting') -and ($flags -band 1)) { $backendState = 'Running' }
    if (($frontendState -eq 'Starting') -and ($flags -band 2)) {
        $frontendState = 'Running'
        if ($browserOpened -eq 0) {
            if (Open-FrontendBrowser) { $browserOpened = 1 }
        }
    }
    if (($backendState -ne 'Starting') -and ($frontendState -ne 'Starting')) { break }
    Start-Sleep -Milliseconds 500
}

$script:ActiveListenerPorts = $null
if ($backendState -eq 'Starting') {
    $backendState = 'Timed out after 20 seconds'
    if (Test-ListeningPort 8000) {
        $backendDetail = "Port 8000 is listening, but $backendHealthUrl did not return HTTP 200 within 20 seconds."
    } else {
        $backendDetail = "Backend did not bind port 8000 or return HTTP 200 at $backendHealthUrl within 20 seconds."
    }
}
if ($frontendState -eq 'Starting') {
    $frontendState = 'Timed out after 20 seconds'
    if (Test-ListeningPort 5173) {
        $frontendDetail = "Port 5173 is listening, but $frontendUrl did not return HTTP 200 within 20 seconds."
    } else {
        $frontendDetail = "Frontend did not bind port 5173 or return HTTP 200 at $frontendUrl within 20 seconds."
    }
}

$client.Dispose()
$handler.Dispose()
$elapsedStr = '{0:0.00}s' -f $overallClock.Elapsed.TotalSeconds
$resultLine = 'RESULT|{0}|{1}|{2}|{3}|{4}|{5}' -f $backendState, $frontendState, $browserOpened, (Sanitize-Field $backendDetail), (Sanitize-Field $frontendDetail), $elapsedStr
if ($env:STATUS_FILE) {
    [IO.File]::WriteAllText($env:STATUS_FILE, $resultLine, [Text.Encoding]::ASCII)
} else {
    [Console]::Out.WriteLine($resultLine)
}
#PS_END_SERVERS

#PS_START_STOP
$procId = 0
if ([int]::TryParse(($env:CHECK_PID + '').Trim(), [ref]$procId) -and $procId -gt 0) {
    $gp = Get-Process -Id $procId -ErrorAction SilentlyContinue
    if ($gp) {
        $valid = $false
        try {
            $p = Get-CimInstance Win32_Process -Filter ("ProcessId = $procId") -ErrorAction Stop
            if ($p -and $p.CommandLine) {
                if ($p.ExecutablePath -ieq $env:EXPECTED_EXE -and $p.CommandLine -like ('*' + $env:EXPECTED_SCRIPT + '*')) {
                    $valid = $true
                } elseif ($env:PROCESS_KIND -eq 'frontend' -and $p.ExecutablePath -ieq $env:ComSpec -and $p.CommandLine -like '*ResumeAI Frontend*npm.cmd*run dev*') {
                    $valid = $true
                }
            }
        } catch {
            $ft = (Get-Item -LiteralPath $env:PID_FILE).LastWriteTimeUtc
            if (($gp.Path -ieq $env:EXPECTED_EXE -or ($env:PROCESS_KIND -eq 'frontend' -and $gp.Path -ieq $env:ComSpec)) -and [Math]::Abs(($gp.StartTime.ToUniversalTime() - $ft).TotalSeconds) -lt 10) {
                $valid = $true
            }
        }
        if ($valid) {
            & taskkill.exe /PID $procId /T /F 2>$null | Out-Null
            Start-Sleep -Milliseconds 200
            if (Get-Process -Id $procId -ErrorAction SilentlyContinue) {
                Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
            }
            Remove-Item -LiteralPath $env:PID_FILE -Force -ErrorAction SilentlyContinue
            exit 0
        }
    }
}
Remove-Item -LiteralPath $env:PID_FILE -Force -ErrorAction SilentlyContinue
exit 1
#PS_END_STOP

#PS_START_OLLAMA
$ErrorActionPreference = 'SilentlyContinue'
Add-Type -AssemblyName System.Net.Http
$ollamaUrl = ($env:OLLAMA_URL + '').TrimEnd('/')
$tagsUrl = $ollamaUrl + '/api/tags'
$targetModel = if ($env:OLLAMA_MODEL) { $env:OLLAMA_MODEL } else { 'deepseek-r1:1.5b' }

$handler = [Net.Http.HttpClientHandler]::new()
$handler.UseProxy = $false
$client = [Net.Http.HttpClient]::new($handler)
$client.Timeout = [TimeSpan]::FromMilliseconds(1500)

function Sanitize-OllamaField([string]$value) {
    if (!$value) { return 'OK' }
    return $value.Replace('|', '/').Replace('(', '[').Replace(')', ']').Replace("`r", ' ').Replace("`n", ' ').Trim()
}

function Get-OllamaTags {
    try {
        $resp = $client.GetAsync($tagsUrl).GetAwaiter().GetResult()
        if ($resp -and [int]$resp.StatusCode -eq 200) {
            $body = $resp.Content.ReadAsStringAsync().GetAwaiter().GetResult()
            $resp.Dispose()
            return $body
        }
        if ($resp) { $resp.Dispose() }
    } catch {}
    return $null
}

function Test-OllamaModel([string]$tagsJson, [string]$modelName) {
    if (!$tagsJson) { return $false }
    try {
        $parsed = $tagsJson | ConvertFrom-Json -ErrorAction Stop
        if ($parsed -and $parsed.models) {
            foreach ($item in $parsed.models) {
                if (($item.name -ieq $modelName) -or ($item.model -ieq $modelName)) {
                    return $true
                }
            }
        }
    } catch {}
    return $false
}

function Find-OllamaAppExecutable {
    $candidates = @()
    if ($env:LOCALAPPDATA) {
        $candidates += (Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama app.exe')
    }
    if ($env:ProgramFiles) {
        $candidates += (Join-Path $env:ProgramFiles 'Ollama\ollama app.exe')
    }
    $pf86 = [Environment]::GetEnvironmentVariable('ProgramFiles(x86)')
    if ($pf86) {
        $candidates += (Join-Path $pf86 'Ollama\ollama app.exe')
    }
    try {
        $cmd = Get-Command 'ollama.exe' -ErrorAction SilentlyContinue
        if ($cmd -and $cmd.Source) {
            $dir = Split-Path -Parent $cmd.Source
            $candidates += (Join-Path $dir 'ollama app.exe')
        }
    } catch {}
    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path -LiteralPath $candidate)) {
            return $candidate
        }
    }
    return $null
}

function Find-OllamaCliExecutable {
    $candidates = @()
    if ($env:LOCALAPPDATA) {
        $candidates += (Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe')
    }
    if ($env:ProgramFiles) {
        $candidates += (Join-Path $env:ProgramFiles 'Ollama\ollama.exe')
    }
    $pf86 = [Environment]::GetEnvironmentVariable('ProgramFiles(x86)')
    if ($pf86) {
        $candidates += (Join-Path $pf86 'Ollama\ollama.exe')
    }
    try {
        $cmd = Get-Command 'ollama.exe' -ErrorAction SilentlyContinue
        if ($cmd -and $cmd.Source) { $candidates += $cmd.Source }
    } catch {}
    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path -LiteralPath $candidate)) {
            return $candidate
        }
    }
    return $null
}

$ollamaStatus = 'Unavailable'
$modelStatus = 'Not checked'
$ollamaDetail = 'Ollama is not responding at ' + $ollamaUrl
$modelDetail = 'Cannot verify model while Ollama is unavailable.'

$tagsBody = Get-OllamaTags
if ($null -ne $tagsBody) {
    $ollamaStatus = 'Already running'
    $ollamaDetail = 'OK'
} else {
    $existingProc = Get-Process -Name 'ollama', 'ollama app' -ErrorAction SilentlyContinue | Select-Object -First 1
    $launched = $false
    $launchedAppProc = $null
    $fallbackAttempted = $false
    if ($existingProc) {
        $launched = $true
    } else {
        $appExe = Find-OllamaAppExecutable
        if ($appExe) {
            try {
                $launchedAppProc = Start-Process -FilePath $appExe -PassThru -ErrorAction Stop
                $launched = $true
            } catch {
                $ollamaStatus = 'Failed to start'
                $ollamaDetail = 'Unable to launch Ollama application: ' + $_.Exception.Message
            }
        } else {
            $cliExe = Find-OllamaCliExecutable
            if ($cliExe) {
                try {
                    $launchedAppProc = Start-Process -FilePath $cliExe -ArgumentList 'serve' -WindowStyle Hidden -PassThru -ErrorAction Stop
                    $launched = $true
                    $fallbackAttempted = $true
                } catch {
                    $ollamaStatus = 'Failed to start'
                    $ollamaDetail = 'Unable to launch Ollama CLI: ' + $_.Exception.Message
                }
            } else {
                $ollamaStatus = 'Not installed'
                $ollamaDetail = 'Ollama Windows application was not found.'
            }
        }
    }

    if ($launched) {
        $clock = [Diagnostics.Stopwatch]::StartNew()
        while ($clock.Elapsed.TotalSeconds -lt 60) {
            $tagsBody = Get-OllamaTags
            if ($null -ne $tagsBody) {
                $ollamaStatus = 'Running'
                $ollamaDetail = 'OK'
                break
            }
            if ($launchedAppProc -and $launchedAppProc.HasExited -and !$fallbackAttempted) {
                $anyOllama = Get-Process -Name 'ollama', 'ollama app' -ErrorAction SilentlyContinue | Select-Object -First 1
                if (!$anyOllama) {
                    $fallbackAttempted = $true
                    $cliExe = Find-OllamaCliExecutable
                    if ($cliExe) {
                        try {
                            $launchedAppProc = Start-Process -FilePath $cliExe -ArgumentList 'serve' -WindowStyle Hidden -PassThru -ErrorAction Stop
                        } catch {}
                    }
                }
            }
            Start-Sleep -Milliseconds 500
        }
        if ($null -eq $tagsBody -and $ollamaStatus -eq 'Unavailable') {
            $ollamaStatus = 'Timed out'
            $ollamaDetail = 'Launched Ollama, but API at ' + $tagsUrl + ' did not respond within 60 seconds.'
        }
    }
}

if ($null -ne $tagsBody) {
    if (Test-OllamaModel $tagsBody $targetModel) {
        $modelStatus = 'Installed'
        $modelDetail = 'OK'
    } else {
        $modelStatus = 'Missing'
        $modelDetail = "Required Ollama model '$targetModel' is not installed. Run: ollama pull $targetModel"
    }
}

$client.Dispose()
$handler.Dispose()
$line = 'OLLAMA|{0}|{1}|{2}|{3}' -f $ollamaStatus, $modelStatus, (Sanitize-OllamaField $ollamaDetail), (Sanitize-OllamaField $modelDetail)
if ($env:OLLAMA_STATUS_FILE) {
    [IO.File]::WriteAllText($env:OLLAMA_STATUS_FILE, $line, [Text.Encoding]::ASCII)
} else {
    [Console]::Out.WriteLine($line)
}
#PS_END_OLLAMA
