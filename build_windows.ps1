# PowerShell script to build KMB-Hof-Creator for Windows
# Run from project root: .\build_windows.ps1

$ErrorActionPreference = "Stop"

Write-Host "=== KMB-Hof-Creator Windows Build Script ===" -ForegroundColor Cyan
Write-Host ""

# Check Python installation
Write-Host "Checking Python installation..." -ForegroundColor Yellow
try {
    $pythonVersion = python --version 2>&1
    Write-Host "Found: $pythonVersion" -ForegroundColor Green
} catch {
    Write-Host "ERROR: Python not found in PATH" -ForegroundColor Red
    Write-Host "Please install Python 3.11+ from https://www.python.org/" -ForegroundColor Red
    exit 1
}

# Check Python version (requires 3.11+)
$versionMatch = $pythonVersion -match "Python (\d+)\.(\d+)"
if ($versionMatch) {
    $major = [int]$Matches[1]
    $minor = [int]$Matches[2]
    if (($major -lt 3) -or (($major -eq 3) -and ($minor -lt 11))) {
        Write-Host "ERROR: Python 3.11+ required, found $pythonVersion" -ForegroundColor Red
        exit 1
    }
}

# Check if virtual environment exists
if (Test-Path ".venv") {
    Write-Host "Activating existing virtual environment..." -ForegroundColor Yellow
    & .\.venv\Scripts\Activate.ps1
} else {
    Write-Host "Creating virtual environment..." -ForegroundColor Yellow
    python -m venv .venv
    & .\.venv\Scripts\Activate.ps1
    
    Write-Host "Installing dependencies..." -ForegroundColor Yellow
    pip install --upgrade pip
    pip install -r requirements.txt
}

# Clean previous build
Write-Host ""
Write-Host "Cleaning previous build..." -ForegroundColor Yellow
if (Test-Path "build") {
    Remove-Item -Recurse -Force build
}
if (Test-Path "dist") {
    Remove-Item -Recurse -Force dist
}

# Run tests
Write-Host ""
Write-Host "Running tests..." -ForegroundColor Yellow
python -m pytest -q
if ($LASTEXITCODE -ne 0) {
    Write-Host "ERROR: Tests failed" -ForegroundColor Red
    exit 1
}
Write-Host "Tests passed!" -ForegroundColor Green

# Build with PyInstaller
Write-Host ""
Write-Host "Building with PyInstaller..." -ForegroundColor Yellow
pyinstaller KMB-Hof-Creator.spec --clean
if ($LASTEXITCODE -ne 0) {
    Write-Host "ERROR: Build failed" -ForegroundColor Red
    exit 1
}

# Verify build
Write-Host ""
Write-Host "Verifying build..." -ForegroundColor Yellow
$exePath = "dist\KMB-Hof-Creator\KMB-Hof-Creator.exe"
if (Test-Path $exePath) {
    Write-Host "Build successful!" -ForegroundColor Green
    Write-Host ""
    Write-Host "Executable: $exePath" -ForegroundColor Cyan
    Write-Host "Distribution folder: dist\KMB-Hof-Creator\" -ForegroundColor Cyan
} else {
    Write-Host "ERROR: Executable not found at $exePath" -ForegroundColor Red
    exit 1
}

# Check for UI files
Write-Host ""
Write-Host "Verifying UI files..." -ForegroundColor Yellow
$uiFiles = @("Welc.ui", "HOFView.ui", "Generation.ui", "AddTermini.ui", "AddRouteEntry.ui", "AddDDU.ui", "AddBusStop.ui", "ReviewUnresolved.ui")
$missingFiles = @()
foreach ($uiFile in $uiFiles) {
    $uiPath = "dist\KMB-Hof-Creator\$uiFile"
    if (Test-Path $uiPath) {
        Write-Host "  ✓ $uiFile" -ForegroundColor Green
    } else {
        Write-Host "  ✗ $uiFile MISSING" -ForegroundColor Red
        $missingFiles += $uiFile
    }
}

if ($missingFiles.Count -gt 0) {
    Write-Host ""
    Write-Host "WARNING: Some UI files are missing from the distribution" -ForegroundColor Yellow
    Write-Host "Missing files: $($missingFiles -join ', ')" -ForegroundColor Yellow
}

# Check for termini.json
$terminiPath = "dist\KMB-Hof-Creator\app\kmb_hof\assets\termini.json"
if (Test-Path $terminiPath) {
    Write-Host "  ✓ termini.json" -ForegroundColor Green
} else {
    Write-Host "  ✗ termini.json MISSING" -ForegroundColor Red
}

Write-Host ""
Write-Host "=== Build Complete ===" -ForegroundColor Cyan
Write-Host ""
Write-Host "To run the application:" -ForegroundColor Yellow
Write-Host "  cd dist\KMB-Hof-Creator" -ForegroundColor White
Write-Host "  .\KMB-Hof-Creator.exe" -ForegroundColor White
Write-Host ""
Write-Host "To create a release package:" -ForegroundColor Yellow
Write-Host "  Compress-Archive -Path dist\KMB-Hof-Creator -DestinationPath KMB-Hof-Creator-Windows.zip" -ForegroundColor White
