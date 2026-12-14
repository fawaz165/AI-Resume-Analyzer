param(
    [switch]$NoBrowser
)

$ErrorActionPreference = 'Stop'

$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$BackendDir = Join-Path $ProjectRoot 'backend'
$FrontendDir = Join-Path $ProjectRoot 'frontend'
$VenvPy = Join-Path $BackendDir 'venv\Scripts\python.exe'
$ViteEntry = Join-Path $FrontendDir 'node_modules\vite\bin\vite.js'

$LocalFrontendUrl = 'http://127.0.0.1:5173/'
$PublicFrontendUrl = 'https://ai-resume-analyzer-puce-omega-38.vercel.app/'
$BackendHost = '127.0.0.1'
$BackendPort = 8000
$BackendHealthUrl = "http://${BackendHost}:${BackendPort}/api/health"
$FrontendPort = 5173
$NgrokApiUrl = 'http://127.0.0.1:4040/api/tunnels'
$DefaultNgrokDomain = 'negation-cotton-drew.ngrok-free.dev'

$AppDataRoot = Join-Path $env:LOCALAPPDATA 'ResumeAI'
$LogDir = Join-Path $AppDataRoot 'logs'
$LogFile = Join-Path $LogDir 'autostart.log'
$NgrokDomainFile = Join-Path $AppDataRoot 'ngrok-domain.txt'

New-Item -ItemType Directory -Path $LogDir -Force | Out-Null
if ((Test-Path -LiteralPath $LogFile) -and ((Get-Item -LiteralPath $LogFile).Length -gt 524288)) {
    Move-Item -LiteralPath $LogFile -Destination "$LogFile.bak" -Force -ErrorAction SilentlyContinue
}

function Write-Log {
    param(
        [string]$Message,
        [ValidateSet('INFO', 'WARN', 'ERROR')]
        [string]$Level = 'INFO'
    )
    $stamp = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
    $line = "[$stamp] [$Level] $Message"
    Add-Content -LiteralPath $LogFile -Value $line -Encoding UTF8 -ErrorAction SilentlyContinue
    Write-Host $line
}

function New-NoProxyHttpClient {
    param([int]$TimeoutMs = 2000)
    Add-Type -AssemblyName System.Net.Http
    $handler = [Net.Http.HttpClientHandler]::new()
    $handler.UseProxy = $false
    $client = [Net.Http.HttpClient]::new($handler)
    $client.Timeout = [TimeSpan]::FromMilliseconds($TimeoutMs)
    return $client
}

function Test-TcpPortListening {
    param([int]$Port)
    try {
        $listeners = [Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners()
        foreach ($ep in $listeners) {
            if ($ep.Port -eq $Port) { return $true }
        }
    } catch {}
    return $false
}

function Get-HttpBody {
    param(
        [Net.Http.HttpClient]$Client,
        [string]$Url
    )
    try {
        $resp = $Client.GetAsync($Url).GetAwaiter().GetResult()
        if ($resp -and [int]$resp.StatusCode -eq 200) {
            $body = $resp.Content.ReadAsStringAsync().GetAwaiter().GetResult()
            $resp.Dispose()
            return $body
        }
        if ($resp) { $resp.Dispose() }
    } catch {}
    return $null
}

function Find-ExecutableFromCandidates {
    param(
        [string]$CommandName,
        [string[]]$CandidatePaths
    )
    try {
        $cmd = Get-Command $CommandName -ErrorAction SilentlyContinue
        if ($cmd -and $cmd.Source -and (Test-Path -LiteralPath $cmd.Source)) {
            return $cmd.Source
        }
    } catch {}
    foreach ($candidate in $CandidatePaths) {
        if ($candidate -and (Test-Path -LiteralPath $candidate)) {
            return $candidate
        }
    }
    return $null
}

function Ensure-BackendRunning {
    param([Net.Http.HttpClient]$Client)
    if (!(Test-Path -LiteralPath (Join-Path $BackendDir 'app\main.py'))) {
        throw "Backend entry point not found under $BackendDir"
    }
    if (!(Test-Path -LiteralPath $VenvPy)) {
        throw "Backend Python venv not found at $VenvPy. Run start_project.bat once to install dependencies."
    }

    for ($i = 0; $i -lt 5; $i++) {
        $body = Get-HttpBody -Client $Client -Url $BackendHealthUrl
        if ($body -and ($body.IndexOf('AI Resume Analyzer', [StringComparison]::OrdinalIgnoreCase) -ge 0)) {
            Write-Log "FastAPI backend already healthy at $BackendHealthUrl (skipping duplicate launch)."
            return $true
        }
        if (!(Test-TcpPortListening -Port $BackendPort)) {
            break
        }
        Start-Sleep -Milliseconds 1000
    }
    if (Test-TcpPortListening -Port $BackendPort) {
        throw "Port $BackendPort is already in use by another process that did not pass $BackendHealthUrl."
    }

    $expectedCors = 'https://ai-resume-analyzer-puce-omega-38.vercel.app,http://127.0.0.1:5173,http://localhost:5173'
    $env:FRONTEND_ORIGIN = ''
    $env:CORS_ORIGINS = $expectedCors
    $env:HISTORY_ENABLED = 'true'

    Write-Log "Starting FastAPI backend on http://${BackendHost}:${BackendPort}..."
    Write-Log "Configured CORS_ORIGINS=$expectedCors | HISTORY_ENABLED=true"

    $backendOut = Join-Path $LogDir 'backend-stdout.log'
    $backendErr = Join-Path $LogDir 'backend-stderr.log'
    $proc = Start-Process -FilePath $VenvPy `
        -ArgumentList "-m uvicorn app.main:app --host $BackendHost --port $BackendPort" `
        -WorkingDirectory $BackendDir `
        -RedirectStandardOutput $backendOut `
        -RedirectStandardError $backendErr `
        -WindowStyle Hidden `
        -PassThru

    $clock = [Diagnostics.Stopwatch]::StartNew()
    while ($clock.Elapsed.TotalSeconds -lt 60) {
        if ($proc.HasExited) {
            throw "Uvicorn exited unexpectedly with code $($proc.ExitCode). Check $backendErr"
        }
        $body = Get-HttpBody -Client $Client -Url $BackendHealthUrl
        if ($body -and ($body.IndexOf('healthy', [StringComparison]::OrdinalIgnoreCase) -ge 0)) {
            Write-Log "FastAPI backend healthy in $([math]::Round($clock.Elapsed.TotalSeconds, 1))s."
            return $true
        }
        Start-Sleep -Milliseconds 500
    }
    throw "Timed out waiting 60s for backend health check at $BackendHealthUrl."
}

function Ensure-FrontendRunning {
    param([Net.Http.HttpClient]$Client)
    for ($i = 0; $i -lt 5; $i++) {
        $body = Get-HttpBody -Client $Client -Url $LocalFrontendUrl
        if ($body -and ($body.IndexOf('ResumeAI', [StringComparison]::OrdinalIgnoreCase) -ge 0 -or $body.IndexOf('/@vite/client', [StringComparison]::OrdinalIgnoreCase) -ge 0)) {
            Write-Log "Vite frontend already running at $LocalFrontendUrl."
            return $true
        }
        if (!(Test-TcpPortListening -Port $FrontendPort)) {
            break
        }
        Start-Sleep -Milliseconds 1000
    }
    if (Test-TcpPortListening -Port $FrontendPort) {
        throw "Port $FrontendPort is already in use by another process."
    }
    if (!(Test-Path -LiteralPath $ViteEntry)) {
        throw "Vite dependencies missing ($ViteEntry). Run 'npm install' in $FrontendDir or run start_project.bat once."
    }
    $npmCmd = Find-ExecutableFromCandidates -CommandName 'npm.cmd' -CandidatePaths @(
        $(if ($env:ProgramFiles) { Join-Path $env:ProgramFiles 'nodejs\npm.cmd' })
    )
    if (!$npmCmd) {
        throw 'npm.cmd was not found. Ensure Node.js is installed and on PATH.'
    }

    $frontendOut = Join-Path $LogDir 'frontend-stdout.log'
    $frontendErr = Join-Path $LogDir 'frontend-stderr.log'
    Write-Log "Starting Vite frontend on $LocalFrontendUrl..."
    $npmArgs = '/c title ResumeAI Frontend && "' + $npmCmd + '" run dev -- --host 127.0.0.1 --port 5173 --strictPort'
    $proc = Start-Process -FilePath $env:ComSpec `
        -ArgumentList $npmArgs `
        -WorkingDirectory $FrontendDir `
        -RedirectStandardOutput $frontendOut `
        -RedirectStandardError $frontendErr `
        -WindowStyle Hidden `
        -PassThru

    $clock = [Diagnostics.Stopwatch]::StartNew()
    while ($clock.Elapsed.TotalSeconds -lt 30) {
        if ($proc.HasExited) {
            throw "Frontend dev server exited with code $($proc.ExitCode). Check $frontendErr"
        }
        $body = Get-HttpBody -Client $Client -Url $LocalFrontendUrl
        if ($null -ne $body) {
            Write-Log "Vite frontend healthy in $([math]::Round($clock.Elapsed.TotalSeconds, 1))s."
            return $true
        }
        Start-Sleep -Milliseconds 500
    }
    throw "Timed out waiting 30s for Vite frontend at $LocalFrontendUrl."
}

function Get-ActiveNgrokHttpsUrl {
    param([Net.Http.HttpClient]$Client)
    $raw = Get-HttpBody -Client $Client -Url $NgrokApiUrl
    if (!$raw) { return $null }
    try {
        $parsed = $raw | ConvertFrom-Json -ErrorAction Stop
        foreach ($tunnel in $parsed.tunnels) {
            if ($tunnel.public_url -like 'https://*' -and "$($tunnel.config.addr)" -match '(^|127\.0\.0\.1:|localhost:)8000$') {
                return [string]$tunnel.public_url
            }
        }
    } catch {}
    return $null
}

function Ensure-NgrokRunning {
    param([Net.Http.HttpClient]$Client)
    $activeUrl = Get-ActiveNgrokHttpsUrl -Client $Client
    if ($activeUrl) {
        Write-Log "ngrok tunnel already active: $activeUrl -> http://127.0.0.1:8000"
        return $activeUrl
    }

    $existingNgrok = Get-Process -Name 'ngrok' -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($existingNgrok) {
        Write-Log 'ngrok process is already running without an active port-8000 tunnel; waiting up to 10s...' 'WARN'
        $waitClock = [Diagnostics.Stopwatch]::StartNew()
        while ($waitClock.Elapsed.TotalSeconds -lt 10) {
            $activeUrl = Get-ActiveNgrokHttpsUrl -Client $Client
            if ($activeUrl) {
                Write-Log "ngrok tunnel ready: $activeUrl"
                return $activeUrl
            }
            Start-Sleep -Milliseconds 500
        }
        return $null
    }

    $ngrokExe = Find-ExecutableFromCandidates -CommandName 'ngrok.exe' -CandidatePaths @(
        $(if ($env:LOCALAPPDATA) { Join-Path $env:LOCALAPPDATA 'Microsoft\WindowsApps\ngrok.exe' }),
        $(if ($env:LOCALAPPDATA) { Join-Path $env:LOCALAPPDATA 'Microsoft\WinGet\Links\ngrok.exe' }),
        $(if ($env:LOCALAPPDATA) { Join-Path $env:LOCALAPPDATA 'Programs\ngrok\ngrok.exe' }),
        $(if ($env:LOCALAPPDATA) { Join-Path $env:LOCALAPPDATA 'ngrok\ngrok.exe' }),
        $(if ($env:ProgramFiles) { Join-Path $env:ProgramFiles 'ngrok\ngrok.exe' }),
        $(if ($env:ProgramData) { Join-Path $env:ProgramData 'chocolatey\bin\ngrok.exe' })
    )
    if (!$ngrokExe) {
        Write-Log 'ngrok.exe was not found. Install ngrok and run: ngrok config add-authtoken <TOKEN>' 'WARN'
        return $null
    }

    $domain = $DefaultNgrokDomain
    if (Test-Path -LiteralPath $NgrokDomainFile) {
        $rawDomain = (Get-Content -LiteralPath $NgrokDomainFile -Raw -ErrorAction SilentlyContinue)
        if ($rawDomain) {
            $candidateDomain = ($rawDomain.Trim() -replace '^https?://', '').TrimEnd('/')
            if ($candidateDomain -match '^[A-Za-z0-9.-]+\.[A-Za-z]{2,}$') {
                $domain = $candidateDomain
            } else {
                Write-Log "Ignoring invalid static domain format in $NgrokDomainFile; using default domain $DefaultNgrokDomain." 'WARN'
            }
        }
    }
    $ngrokArgs = "http --url=$domain $BackendPort"

    $ngrokOut = Join-Path $LogDir 'ngrok-stdout.log'
    $ngrokErr = Join-Path $LogDir 'ngrok-stderr.log'
    Write-Log "Starting ngrok tunnel ($ngrokArgs)..."
    $proc = Start-Process -FilePath $ngrokExe `
        -ArgumentList $ngrokArgs `
        -WorkingDirectory $ProjectRoot `
        -RedirectStandardOutput $ngrokOut `
        -RedirectStandardError $ngrokErr `
        -WindowStyle Hidden `
        -PassThru

    $clock = [Diagnostics.Stopwatch]::StartNew()
    while ($clock.Elapsed.TotalSeconds -lt 25) {
        if ($proc.HasExited) {
            Write-Log "ngrok exited with code $($proc.ExitCode). Verify authtoken and static domain in ngrok config. See $ngrokErr" 'WARN'
            return $null
        }
        $activeUrl = Get-ActiveNgrokHttpsUrl -Client $Client
        if ($activeUrl) {
            Write-Log "ngrok tunnel ready: $activeUrl"
            return $activeUrl
        }
        Start-Sleep -Milliseconds 500
    }
    Write-Log 'Timed out waiting for ngrok API at http://127.0.0.1:4040/api/tunnels.' 'WARN'
    return $null
}

$createdNew = $false
$mutex = [Threading.Mutex]::new($false, 'Local\ResumeAIAutoStartMutex', [ref]$createdNew)
$hasLock = $false
try {
    try {
        $hasLock = $mutex.WaitOne(0)
    } catch [Threading.AbandonedMutexException] {
        $hasLock = $true
    }
    if (!$hasLock) {
        Write-Log 'Another ResumeAI autostart run is already in progress; exiting cleanly.' 'WARN'
        exit 0
    }

    $httpClient = New-NoProxyHttpClient -TimeoutMs 10000
    try {
        Write-Log '=== ResumeAI AutoStart sequence initiated ==='
        $backendOk = Ensure-BackendRunning -Client $httpClient
        $frontendOk = Ensure-FrontendRunning -Client $httpClient
        $ngrokPublicUrl = Ensure-NgrokRunning -Client $httpClient

        if ($backendOk -and $frontendOk) {
            if (!$NoBrowser) {
                Write-Log "Opening local frontend: $LocalFrontendUrl"
                Start-Process $LocalFrontendUrl | Out-Null
                if ($ngrokPublicUrl) {
                    Write-Log "Opening public frontend: $PublicFrontendUrl (tunnel: $ngrokPublicUrl)"
                    Start-Process $PublicFrontendUrl | Out-Null
                } else {
                    Write-Log "Skipping automatic launch of $PublicFrontendUrl because the ngrok tunnel is not active yet." 'WARN'
                }
            }
            Write-Log "=== ResumeAI AutoStart finished cleanly (Tunnel=$ngrokPublicUrl) ==="
            exit 0
        }
    } finally {
        $httpClient.Dispose()
    }
} catch {
    Write-Log "AutoStart error: $($_.Exception.Message)" 'ERROR'
    exit 1
} finally {
    if ($hasLock) {
        $mutex.ReleaseMutex()
    }
    $mutex.Dispose()
}
