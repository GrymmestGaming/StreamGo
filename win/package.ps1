# StreamGo: prepare the release package in release\.
# Run after win\build.ps1:
#   powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\win\package.ps1
# Keeps release\StreamGo.exe, adds README.md, README.txt, LICENSE, screenshots,
# a clean source folder and the two zip files. Keeps source\.git when it exists;
# the Source zip never includes the .git folder.

[CmdletBinding()]
param([string]$Version = '1.0.0')

$ErrorActionPreference = 'Stop'

$winDir = (Resolve-Path (Split-Path -Parent $PSCommandPath)).Path
$projDir = (Resolve-Path (Split-Path -Parent $winDir)).Path
$releaseDir = Join-Path $projDir 'release'
$exe = Join-Path $releaseDir 'StreamGo.exe'

if (-not (Test-Path -LiteralPath $exe)) {
    Write-Output 'release\StreamGo.exe is missing. Run win\build.ps1 first.'
    exit 1
}

Copy-Item -LiteralPath (Join-Path $projDir 'LICENSE') -Destination (Join-Path $releaseDir 'LICENSE') -Force
Copy-Item -LiteralPath (Join-Path $winDir 'README.md') -Destination (Join-Path $releaseDir 'README.md') -Force

# Page screenshots for itch / GitHub, with short names.
$shotDir = Join-Path $releaseDir 'screenshots'
if (Test-Path -LiteralPath $shotDir) { Remove-Item -LiteralPath $shotDir -Recurse -Force }
New-Item -ItemType Directory -Force -Path $shotDir | Out-Null
$shots = @(
    @('14-profile-icon-colour.png', '01-hub.png'),
    @('15-editor-icon-colour.png', '02-editor.png'),
    @('13-editor-full-texture.png', '03-editor-texture.png'),
    @('10-hub-texture.png', '04-hub-texture.png'),
    @('11-editor-texture.png', '05-editor-look.png')
)
$srcShots = Join-Path $projDir 'screenshots'
foreach ($pair in $shots) {
    $from = Join-Path $srcShots $pair[0]
    if (Test-Path -LiteralPath $from) {
        Copy-Item -LiteralPath $from -Destination (Join-Path $shotDir $pair[1]) -Force
    }
}

# Download zip for itch.io and GitHub releases.
$zipWindows = Join-Path $releaseDir ("StreamGo-$Version-Windows.zip")
if (Test-Path -LiteralPath $zipWindows) { Remove-Item -LiteralPath $zipWindows -Force }
$stage = Join-Path $releaseDir '_stage_windows'
if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force }
New-Item -ItemType Directory -Force -Path $stage | Out-Null
Copy-Item -LiteralPath $exe -Destination (Join-Path $stage 'StreamGo.exe') -Force
Copy-Item -LiteralPath (Join-Path $releaseDir 'README.txt') -Destination (Join-Path $stage 'README.txt') -Force
Copy-Item -LiteralPath (Join-Path $releaseDir 'LICENSE') -Destination (Join-Path $stage 'LICENSE') -Force
Compress-Archive -Path (Join-Path $stage '*') -DestinationPath $zipWindows -CompressionLevel Optimal
Remove-Item -LiteralPath $stage -Recurse -Force

# Clean source folder and zip for GitHub. Keep source\.git so a rebuild does
# not erase the local git history.
$sourceDir = Join-Path $releaseDir 'source'
New-Item -ItemType Directory -Force -Path $sourceDir | Out-Null
Get-ChildItem -LiteralPath $sourceDir -Force | Where-Object { $_.Name -ne '.git' } |
    ForEach-Object { Remove-Item -LiteralPath $_.FullName -Recurse -Force }
Copy-Item -LiteralPath (Join-Path $releaseDir 'README.md') -Destination (Join-Path $sourceDir 'README.md') -Force
Copy-Item -LiteralPath (Join-Path $projDir 'LICENSE') -Destination (Join-Path $sourceDir 'LICENSE') -Force
Copy-Item -LiteralPath (Join-Path $projDir '.gitignore') -Destination (Join-Path $sourceDir '.gitignore') -Force
$sourceWin = Join-Path $sourceDir 'win'
New-Item -ItemType Directory -Force -Path $sourceWin | Out-Null
$skip = @('__pycache__', 'build', 'dist', '*.pyc', 'streamgo.log', 'myeh-day', 'profile-mode')
Get-ChildItem -LiteralPath $winDir | Where-Object {
    $name = $_.Name
    -not ($skip -contains $name)
} | ForEach-Object {
    Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $sourceWin $_.Name) -Recurse -Force
}
if (Test-Path -LiteralPath (Join-Path $sourceWin 'lists')) {
    Remove-Item -LiteralPath (Join-Path $sourceWin 'lists') -Recurse -Force
}
Get-ChildItem -LiteralPath $sourceWin -Recurse -Directory -Filter '__pycache__' -ErrorAction SilentlyContinue |
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue

$zipSource = Join-Path $releaseDir ("StreamGo-$Version-Source.zip")
if (Test-Path -LiteralPath $zipSource) { Remove-Item -LiteralPath $zipSource -Force }
$stageSource = Join-Path $releaseDir '_stage_source'
if (Test-Path -LiteralPath $stageSource) { Remove-Item -LiteralPath $stageSource -Recurse -Force }
New-Item -ItemType Directory -Force -Path $stageSource | Out-Null
Get-ChildItem -LiteralPath $sourceDir -Force | Where-Object { $_.Name -ne '.git' } | ForEach-Object {
    Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $stageSource $_.Name) -Recurse -Force
}
Compress-Archive -Path (Join-Path $stageSource '*') -DestinationPath $zipSource -CompressionLevel Optimal
Remove-Item -LiteralPath $stageSource -Recurse -Force

Write-Output ('Release package ready in ' + $releaseDir)
Write-Output ('  StreamGo.exe')
Write-Output ('  StreamGo-' + $Version + '-Windows.zip')
Write-Output ('  StreamGo-' + $Version + '-Source.zip')
Write-Output ('  README.md, README.txt, LICENSE, screenshots\, source\')
exit 0
