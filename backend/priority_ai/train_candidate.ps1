param(
    [string]$DatasetPath = '.priority_training\verified.jsonl',
    [string]$Version = ('urgency_' + [DateTime]::UtcNow.ToString('yyyyMMdd_HHmmss'))
)
$ErrorActionPreference = 'Stop'
$backendPath = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$pythonPath = Join-Path $backendPath '.venv\Scripts\python.exe'
if (-not [IO.Path]::IsPathRooted($DatasetPath)) { $DatasetPath = Join-Path $backendPath $DatasetPath }
if (-not (Test-Path -LiteralPath $DatasetPath)) { throw 'No verified dataset. Collect independent anonymized labels first; serving model remains unchanged.' }
Push-Location -LiteralPath $backendPath
try {
    & $pythonPath -m priority_ai.learning train --dataset $DatasetPath --version $Version
    if ($LASTEXITCODE -ne 0) { throw 'Training refused or failed. Serving model remains unchanged.' }
    & $pythonPath -m priority_ai.learning evaluate --dataset $DatasetPath --version $Version
    if ($LASTEXITCODE -ne 0) { throw 'Candidate evaluation failed. Serving model remains unchanged.' }
    Write-Output "Candidate $Version evaluated. Review urgent recall and false negatives before explicit promotion. No promotion performed."
} finally { Pop-Location }
