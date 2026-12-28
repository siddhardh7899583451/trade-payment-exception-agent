param([switch]$SkipBrowser)

$ErrorActionPreference = "Stop"
$projectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = (Get-Command python -ErrorAction Stop).Source

$env:PYTHONPATH = Join-Path $projectDir "backend/src"

if (-not (Test-Path (Join-Path $projectDir "data\generated\cases.json"))) {
    Push-Location $projectDir
    try { & $python -m exc_assistant.fixtures.cli --seed 42 --out data/generated }
    finally { Pop-Location }
}

& $python -c "import fastapi, uvicorn, pydantic, rank_bm25, exc_assistant"
if ($LASTEXITCODE -ne 0) {
    throw "Dependencies missing. Install requirements.txt in your Python environment, then rerun."
}

$proc = Start-Process -FilePath $python `
    -ArgumentList "-m uvicorn exc_assistant.api.app:create_app --factory --host 127.0.0.1 --port 8000" `
    -WorkingDirectory $projectDir -PassThru -WindowStyle Minimized

for ($i = 0; $i -lt 45; $i++) {
    if (-not (Get-Process -Id $proc.Id -ErrorAction SilentlyContinue)) {
        throw "Payment Exception server exited before becoming ready."
    }
    try {
        $resp = Invoke-WebRequest -Uri "http://127.0.0.1:8000/health" -UseBasicParsing -TimeoutSec 2
        if ($resp.StatusCode -eq 200) { break }
    } catch { Start-Sleep -Seconds 1 }
}

if (-not $SkipBrowser) { Start-Process "http://127.0.0.1:8000/" }
Write-Host "Payment Exception Console running at http://127.0.0.1:8000/ (PID $($proc.Id)). Close the minimized server window to stop."
