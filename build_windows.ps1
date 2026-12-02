param(
    [switch]$OneFile = $true
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

Write-Host "=== Preparation de l'environnement de build ==="
if (!(Test-Path ".venv-build")) {
    python -m venv .venv-build
}

$py = Join-Path $PSScriptRoot ".venv-build\Scripts\python.exe"
& $py -m pip install --upgrade pip
& $py -m pip install -r requirements.txt pyinstaller

# Recuperation de typst.exe pour l'embarquer dans l'executable
New-Item -ItemType Directory -Force -Path "bin" | Out-Null
$typstLocal = (Get-Command typst -ErrorAction SilentlyContinue).Source
if (-not $typstLocal) {
    $wingetTypst = Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Links\typst.exe"
    if (Test-Path $wingetTypst) { $typstLocal = $wingetTypst }
}
if (-not $typstLocal) {
    throw "typst.exe introuvable pour le build. Installez Typst (winget install Typst.Typst) ou placez typst.exe dans bin/."
}
Copy-Item $typstLocal "bin\typst.exe" -Force

Write-Host "=== Build PyInstaller ==="
$modeFlag = if ($OneFile) { "--onefile" } else { "--onedir" }

& $py -m PyInstaller `
    $modeFlag `
    --noconfirm `
    --clean `
    --name "CVlocal" `
    --add-data "templates;templates" `
    --add-data "static;static" `
    --add-data "bin\typst.exe;bin" `
    app.py

Write-Host "=== Build termine ==="
Get-ChildItem dist
