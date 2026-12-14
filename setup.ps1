# Plaso Studio - one-time setup.
# Creates a private Python 3.13 virtual environment (.venv) next to this script
# and installs the pinned plaso version, the GUI toolkit and optional extras.
param(
    [string]$Python = "3.13",
    [switch]$NoTimesketch
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$venv = Join-Path $root ".venv"

Write-Host "== Plaso Studio setup ==" -ForegroundColor Cyan
if (-not (Get-Command py -ErrorAction SilentlyContinue)) {
    throw "The Python launcher 'py' was not found. Install Python $Python from python.org first."
}
if (-not (Test-Path (Join-Path $venv "Scripts\python.exe"))) {
    Write-Host "Creating virtual environment with Python $Python ..."
    & py "-$Python" -m venv $venv
    if ($LASTEXITCODE -ne 0) { throw "Could not create the virtual environment with Python $Python." }
}
$py = Join-Path $venv "Scripts\python.exe"
& $py -m pip install --upgrade pip --quiet
Write-Host "Installing requirements (plaso, PySide6) ..."
& $py -m pip install -r (Join-Path $root "requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "pip install failed." }
if (-not $NoTimesketch) {
    Write-Host "Installing optional Timesketch importer ..."
    & $py -m pip install -r (Join-Path $root "requirements-optional.txt")
    if ($LASTEXITCODE -ne 0) { Write-Warning "Optional Timesketch importer failed to install; the rest works without it." }
}
Write-Host "Running self-test ..."
& $py (Join-Path $root "plaso_studio.py") --self-test
if ($LASTEXITCODE -ne 0) { throw "Self-test failed - see output above." }
Write-Host "`nSetup complete. Start the app with: .\PlasoStudio.bat" -ForegroundColor Green
