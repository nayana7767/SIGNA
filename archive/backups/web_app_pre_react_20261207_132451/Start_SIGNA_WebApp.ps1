$ErrorActionPreference = 'Stop'
$appDir = Split-Path -Parent $PSScriptRoot
$projectDir = $env:SIGNA_PROJECT_DIR
if (-not $projectDir) { $projectDir = Join-Path $HOME 'OneDrive\Desktop\ISL_Project' }
if (-not (Test-Path -LiteralPath (Join-Path $projectDir '.venv\Scripts\python.exe'))) {
    $projectDir = Join-Path $HOME 'Desktop\ISL_Project'
}
$python = Join-Path $projectDir '.venv\Scripts\python.exe'
$url = 'http://127.0.0.1:8765/'
$health = 'http://127.0.0.1:8765/api/health'

try {
    $null = Invoke-RestMethod -Uri $health -TimeoutSec 2
} catch {
    if (-not (Test-Path -LiteralPath $python)) {
        Add-Type -AssemblyName PresentationFramework
        [System.Windows.MessageBox]::Show("SIGNA Python environment was not found:`n$python", 'SIGNA') | Out-Null
        exit 1
    }
    $log = Join-Path $env:TEMP 'SIGNA_WebApp.log'
    $err = Join-Path $env:TEMP 'SIGNA_WebApp_error.log'
    Start-Process -FilePath $python -ArgumentList @('-u', (Join-Path $appDir 'web_app\run_webapp.py'), '--application-dir', $appDir, '--project-dir', $projectDir, '--host', '0.0.0.0', '--port', '8765') -WorkingDirectory $appDir -WindowStyle Hidden -RedirectStandardOutput $log -RedirectStandardError $err
    $ready = $false
    for ($i = 0; $i -lt 45; $i++) {
        Start-Sleep -Milliseconds 500
        try { $null = Invoke-RestMethod -Uri $health -TimeoutSec 2; $ready = $true; break } catch {}
    }
    if (-not $ready) {
        Add-Type -AssemblyName PresentationFramework
        [System.Windows.MessageBox]::Show("SIGNA server did not start. Check:`n$err", 'SIGNA') | Out-Null
        exit 1
    }
}
Start-Process $url
