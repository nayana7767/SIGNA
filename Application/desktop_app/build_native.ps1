$ErrorActionPreference = 'Stop'

$applicationDir = Split-Path -Parent $PSScriptRoot
$projectDir = $env:SIGNA_PROJECT_DIR
if (-not $projectDir) {
    $candidates = @(
        (Join-Path $env:USERPROFILE 'OneDrive\Desktop\ISL_Project'),
        (Join-Path $env:USERPROFILE 'Desktop\ISL_Project')
    )
    $projectDir = $candidates | Where-Object {
        Test-Path -LiteralPath (Join-Path $_ '.venv\Scripts\python.exe')
    } | Select-Object -First 1
}

if (-not $projectDir) {
    throw 'Could not find ISL_Project. Set SIGNA_PROJECT_DIR to the folder containing its .venv.'
}
$python = Join-Path $projectDir '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    throw "Could not find SIGNA Python environment: $python"
}

$outputDir = Join-Path $projectDir 'signa-native-build'
$distDir = Join-Path $outputDir 'dist'
$workDir = Join-Path $outputDir 'work'
New-Item -ItemType Directory -Path $outputDir -Force | Out-Null
Set-Location -LiteralPath $applicationDir

& $python -m pip install 'PyInstaller>=6.10,<7'
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller could not be installed in the selected project environment.' }

$arguments = @(
    '--noconfirm', '--onedir', '--windowed', '--name', 'SIGNA',
    '--icon', (Join-Path $applicationDir 'desktop_app\assets\signa.ico'),
    '--paths', (Join-Path $applicationDir 'web_app'),
    '--paths', $applicationDir,
    '--add-data', ((Join-Path $applicationDir 'desktop_app\themes') + ';desktop_app\themes'),
    '--add-data', ((Join-Path $applicationDir 'desktop_app\assets') + ';desktop_app\assets'),
    '--distpath', $distDir,
    '--workpath', $workDir,
    '--specpath', $outputDir,
    (Join-Path $applicationDir 'desktop_app\main.py')
)
& $python -m PyInstaller @arguments
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller returned an error while building SIGNA.' }

$packagedLauncher = Join-Path $distDir 'SIGNA\Run_SIGNA.cmd'
Copy-Item -LiteralPath (Join-Path $applicationDir 'Run_SIGNA_Packaged.cmd') -Destination $packagedLauncher -Force
Write-Host "Build output: $(Join-Path $distDir 'SIGNA')"
Write-Host 'This package uses the existing SIGNA Application folder and project model/assets.'
