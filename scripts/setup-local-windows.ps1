$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$toolsDir = Join-Path $root '.local-tools'
New-Item -ItemType Directory -Force $toolsDir | Out-Null
$env:PYTHONUTF8 = '1'
$env:UV_PYTHON_INSTALL_DIR = Join-Path $toolsDir 'python'
if (Test-Path -LiteralPath (Join-Path $root '.local-vision\processes.json')) {
    Write-Host 'Stopping managed LexFlow services before updating the environment.'
    & (Join-Path $PSScriptRoot 'stop-local-windows.ps1')
}
$uvCommand = Get-Command uv -ErrorAction SilentlyContinue
$uvExe = if ($uvCommand) { $uvCommand.Source } else { Join-Path $toolsDir 'uv\bin\uv.exe' }
if (-not (Test-Path -LiteralPath $uvExe)) {
    & python -m pip install --target (Join-Path $toolsDir 'uv') 'uv==0.12.24'
    if ($LASTEXITCODE -ne 0) { throw 'Could not install uv. Python 3.11 or later is required to bootstrap.' }
}
Push-Location $root
try {
    & $uvExe python install 3.12 --no-bin
    if ($LASTEXITCODE -ne 0) { throw 'Could not install Python 3.12.' }
    $managedPython = Get-ChildItem -LiteralPath $env:UV_PYTHON_INSTALL_DIR -Directory -Filter 'cpython-3.12.*-windows-x86_64-none' | Sort-Object Name -Descending | Select-Object -First 1
    if (-not $managedPython) { throw 'Managed Python 3.12 installation was not found.' }
    & $uvExe venv --python (Join-Path $managedPython.FullName 'python.exe') --allow-existing backend/.venv
    if ($LASTEXITCODE -ne 0) { throw 'Could not create Python 3.12 environment.' }
    # Repository search uses tree-sitter. Keep the workbench's ONNX and
    # NumPy pins, adding just the tokenizer used by optional local reranking.
    & $uvExe pip install --python backend/.venv/Scripts/python.exe -r backend/requirements-cloud.txt -r backend/requirements-software.txt 'tokenizers==0.20.3'
    if ($LASTEXITCODE -ne 0) { throw 'Backend installation failed.' }
    & backend/.venv/Scripts/python.exe (Join-Path $PSScriptRoot 'verify-local-models.py')
    if ($LASTEXITCODE -ne 0) {
        if (-not (Test-Path -LiteralPath (Join-Path $root '.git'))) { throw 'Model weights are missing. Use the release bundle with verified models.' }
        & git lfs pull
        if ($LASTEXITCODE -ne 0) { throw 'Git LFS weights were not downloaded.' }
        & backend/.venv/Scripts/python.exe (Join-Path $PSScriptRoot 'verify-local-models.py')
        if ($LASTEXITCODE -ne 0) { throw 'Local model integrity check failed.' }
    }
} finally { Pop-Location }
$pnpmCommand = Get-Command pnpm -ErrorAction SilentlyContinue
$pnpmExe = if ($pnpmCommand) { $pnpmCommand.Source } else { Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\bin\fallback\pnpm.cmd' }
Push-Location (Join-Path $root 'frontend')
try {
    if (Test-Path -LiteralPath $pnpmExe) { & $pnpmExe install --frozen-lockfile }
    else { & npx --yes pnpm@11.22.0 install --frozen-lockfile }
    if ($LASTEXITCODE -ne 0) { throw 'Frontend installation failed.' }
    $env:NEXT_PUBLIC_API_BASE = '/api'
    $env:NEXT_PUBLIC_LOCAL_WORKBENCH = 'true'
    $env:LEXFLOW_BACKEND_PROXY = 'http://127.0.0.1:8785'
    $env:NEXT_TELEMETRY_DISABLED = '1'
    & (Join-Path $root 'backend\.venv\Scripts\python.exe') (Join-Path $PSScriptRoot 'local-frontend-build.py') --node (Get-Command node).Source --force
    if ($LASTEXITCODE -ne 0) { throw 'Frontend build failed.' }
} finally { Pop-Location }
Write-Host 'Setup complete. Run start-local-windows.ps1.'
