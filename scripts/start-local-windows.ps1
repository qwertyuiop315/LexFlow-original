param([switch]$NoOpen)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$stateDir = Join-Path $root '.local-vision'
$backend = Join-Path $root 'backend'
$frontend = Join-Path $root 'frontend'
$pythonExe = Join-Path $backend '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonExe)) { throw 'Please run scripts/setup-local-windows.ps1 first.' }
& $pythonExe (Join-Path $PSScriptRoot 'verify-local-models.py')
if ($LASTEXITCODE -ne 0) { throw 'Local model integrity check failed. Run setup-local-windows.ps1.' }
$nodeCommand = Get-Command node -ErrorAction SilentlyContinue
$nodeExe = if ($nodeCommand) { $nodeCommand.Source } else { Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\node\bin\node.exe' }
if (-not (Test-Path -LiteralPath $nodeExe)) { throw 'Node.js is required.' }
New-Item -ItemType Directory -Force (Join-Path $stateDir 'logs') | Out-Null
function Test-Service([string]$url) {
    try { return (Invoke-WebRequest -Uri $url -TimeoutSec 2 -UseBasicParsing).StatusCode -eq 200 } catch { return $false }
}
$url = 'http://127.0.0.1:8784'
if ((Test-Service 'http://127.0.0.1:8785/health') -and (Test-Service "$url/ocr")) {
    Write-Host "LexFlow: $url"
    if (-not $NoOpen) { Start-Process "$url" }
    exit 0
}
foreach ($port in @(8784, 8785)) {
    if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) { throw "Port $port is occupied. Existing processes were left running." }
}
$env:PYTHONUTF8 = '1'
$env:LEXFLOW_ENV = 'development'
$env:LEXFLOW_LOCAL_VISION = 'true'
$env:LEXFLOW_LOCAL_OCR = 'true'
$env:LEXFLOW_SEED_DEMO = 'false'
$env:ALLOW_LOCAL_AI_FALLBACK = 'true'
$env:LEGAL_RESEARCH_PROVIDER = 'verified_catalog'
$env:CASE_RETRIEVAL_PROVIDER = 'verified_catalog'
$env:CASE_RETRIEVAL_ALLOW_FAKE = 'false'
$env:STORAGE_PROVIDER = 'local'
$env:UPLOAD_DIR = Join-Path $stateDir 'uploads'
$env:DATABASE_URL = 'sqlite:///' + (Join-Path $stateDir 'lexflow.db').Replace('\', '/')
$env:CORS_ORIGINS = 'http://127.0.0.1:8784,http://localhost:8784'
$env:LEXFLOW_FFMPEG = Join-Path $frontend 'node_modules\ffmpeg-static\ffmpeg.exe'
$env:NO_PROXY = '127.0.0.1,localhost'
$env:NEXT_PUBLIC_API_BASE = '/api'
$env:NEXT_PUBLIC_LOCAL_WORKBENCH = 'true'
$env:LEXFLOW_BACKEND_PROXY = 'http://127.0.0.1:8785'
$env:NEXT_TELEMETRY_DISABLED = '1'
Push-Location $backend
try { & $pythonExe -m alembic upgrade head; if ($LASTEXITCODE -ne 0) { throw 'Database migration failed.' } } finally { Pop-Location }
& $pythonExe (Join-Path $PSScriptRoot 'local-frontend-build.py') --node $nodeExe
if ($LASTEXITCODE -ne 0) { throw 'Frontend build failed.' }
# Loopback only by default. Set it to 0.0.0.0 to let a phone connect; see docs/workbench.md.
$backendHost = if ($env:LEXFLOW_BACKEND_HOST) { $env:LEXFLOW_BACKEND_HOST } else { '127.0.0.1' }
$children = @()
try {
    $back = Start-Process -FilePath $pythonExe -ArgumentList @('-m', 'uvicorn', 'app.main:app', '--host', $backendHost, '--port', '8785') -WorkingDirectory $backend -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $stateDir 'logs\backend.log') -RedirectStandardError (Join-Path $stateDir 'logs\backend-error.log')
    $children += $back
    $front = Start-Process -FilePath $nodeExe -ArgumentList @('node_modules/next/dist/bin/next', 'start', '--hostname', '127.0.0.1', '--port', '8784') -WorkingDirectory $frontend -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $stateDir 'logs\frontend.log') -RedirectStandardError (Join-Path $stateDir 'logs\frontend-error.log')
    $children += $front
    $children | ForEach-Object { @{ pid = $_.Id; started = $_.StartTime.Ticks.ToString() } } | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $stateDir 'processes.json') -Encoding utf8
    for ($attempt = 0; $attempt -lt 60; $attempt++) {
        if ((Test-Service 'http://127.0.0.1:8785/health') -and (Test-Service "$url/ocr")) {
            Write-Host "LexFlow detection: $url/aigc"
            Write-Host "LexFlow OCR: $url/ocr"
            Write-Host "LexFlow audio: $url/audio"
            if (-not $NoOpen) { Start-Process "$url" }
            exit 0
        }
        if ($back.HasExited -or $front.HasExited) { break }
        Start-Sleep -Seconds 1
        $back.Refresh(); $front.Refresh()
    }
    throw "Startup failed. See $stateDir\logs"
} catch {
    foreach ($child in $children) { if (-not $child.HasExited) { Stop-Process -Id $child.Id -ErrorAction SilentlyContinue } }
    throw
}
