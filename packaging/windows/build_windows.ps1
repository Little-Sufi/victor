# Build standalone self-contained Windows executable (victor.exe)
$ErrorActionPreference = "Stop"

$Root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Set-Location $Root

$PyInstaller = Join-Path $Root ".venv\Scripts\pyinstaller.exe"
if (-not (Test-Path $PyInstaller)) {
    python -m pip install --upgrade pyinstaller
    $PyInstaller = "pyinstaller"
}

& $PyInstaller --noconfirm --clean --distpath (Join-Path $Root "dist\windows") (Join-Path $PSScriptRoot "victor.spec")

$OutExe = Join-Path $Root "dist\windows\victor.exe"
if (Test-Path $OutExe) {
    Copy-Item $OutExe (Join-Path $Root "victor.exe") -Force
    Write-Host "[OK] Built standalone Windows executable at $OutExe"
}
