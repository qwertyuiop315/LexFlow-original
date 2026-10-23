$ErrorActionPreference = 'Stop'
$stateFile = Join-Path (Split-Path -Parent $PSScriptRoot) '.local-vision\processes.json'
if (-not (Test-Path -LiteralPath $stateFile)) { Write-Host 'No managed LexFlow processes.'; exit 0 }
function Stop-Tree([int]$processId) {
    $childProcesses = Get-CimInstance Win32_Process -Filter "ParentProcessId = $processId" -ErrorAction SilentlyContinue
    foreach ($childProcess in $childProcesses) { Stop-Tree $childProcess.ProcessId }
    Stop-Process -Id $processId -ErrorAction SilentlyContinue
}
$records = Get-Content -LiteralPath $stateFile -Raw | ConvertFrom-Json
# Windows PowerShell 5.1 emits a JSON array as one pipeline object. Assign it
# before foreach so each saved PID is visited on both PowerShell 5.1 and 7.
foreach ($record in $records) {
    $process = Get-Process -Id $record.pid -ErrorAction SilentlyContinue
    if ($process -and $process.StartTime.Ticks.ToString() -eq $record.started) { Stop-Tree $process.Id }
}
Remove-Item -LiteralPath $stateFile
Write-Host 'LexFlow stopped.'
