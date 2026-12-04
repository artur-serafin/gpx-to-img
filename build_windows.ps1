$ErrorActionPreference = "Stop"

$projectRoot = $PSScriptRoot
$distRoot = Join-Path $projectRoot "dist"
$workRoot = Join-Path $projectRoot "build"
$appDir = Join-Path $distRoot "GPXRouteMapper"
$archivePath = Join-Path $distRoot "GPXRouteMapper.zip"
$venvPython = Join-Path $projectRoot ".venv\Scripts\python.exe"
$pythonCommand = "python"

if (Test-Path $venvPython) {
    $pythonCommand = $venvPython
}

Set-Location $projectRoot

& $pythonCommand -m PyInstaller `
    --noconfirm `
    --clean `
    --windowed `
    --onedir `
    --name GPXRouteMapper `
    --distpath $distRoot `
    --workpath $workRoot `
    --specpath $workRoot `
    (Join-Path $projectRoot "map_generator_gui.py")

if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller failed with exit code $LASTEXITCODE."
}

Copy-Item (Join-Path $projectRoot "config.json") (Join-Path $appDir "config.json") -Force
New-Item -ItemType Directory -Path (Join-Path $appDir "output") -Force | Out-Null
New-Item -ItemType Directory -Path (Join-Path $appDir "tile_cache") -Force | Out-Null
Compress-Archive -Path $appDir -DestinationPath $archivePath -Force

Write-Host "Application created in: $appDir"
Write-Host "Shareable archive created at: $archivePath"
Write-Host "Run GPXRouteMapper.exe in that folder."
