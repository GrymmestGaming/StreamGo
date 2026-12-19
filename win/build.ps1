# StreamGo: build the standalone StreamGo.exe (no Python needed on the PC).
# Run from anywhere:
#   powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\win\build.ps1
# Needs Python 3 with PyInstaller on the build PC only.
# Result: release\StreamGo.exe. Other files in release\ are kept.

[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'

$winDir = (Resolve-Path (Split-Path -Parent $PSCommandPath)).Path
$projDir = (Resolve-Path (Split-Path -Parent $winDir)).Path
$releaseDir = Join-Path $projDir 'release'
$workDir = Join-Path $projDir 'build-exe'
$version = '1.0.0'

function Find-Python {
    $cmd = Get-Command 'python.exe' -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($null -ne $cmd) {
        if ($cmd.PSObject.Properties['Source'] -and -not [string]::IsNullOrWhiteSpace($cmd.Source)) {
            return $cmd.Source
        }
        return $cmd.Path
    }
    return $null
}

$python = Find-Python
if ([string]::IsNullOrWhiteSpace($python)) {
    Write-Output 'Python 3 with PyInstaller is needed to build the standalone exe.'
    exit 1
}
& $python -m PyInstaller --version 2>$null | Out-Null
if ($LASTEXITCODE -ne 0) {
    Write-Output 'PyInstaller is not installed. Run: python -m pip install pyinstaller'
    exit 1
}

if (Test-Path -LiteralPath $workDir) { Remove-Item -LiteralPath $workDir -Recurse -Force }
New-Item -ItemType Directory -Force -Path $workDir | Out-Null
New-Item -ItemType Directory -Force -Path $releaseDir | Out-Null

$versionFile = Join-Path $workDir 'version.txt'
$versionText = @"
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=(1, 0, 0, 0),
    prodvers=(1, 0, 0, 0),
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable('040904B0', [
        StringStruct('CompanyName', 'Grymmest Gaming'),
        StringStruct('FileDescription', 'StreamGo profile launcher'),
        StringStruct('FileVersion', '$version'),
        StringStruct('InternalName', 'StreamGo'),
        StringStruct('LegalCopyright', 'Copyright (c) 2026 Grymmest Gaming'),
        StringStruct('OriginalFilename', 'StreamGo.exe'),
        StringStruct('ProductName', 'StreamGo'),
        StringStruct('ProductVersion', '$version')
      ])
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
"@
Set-Content -LiteralPath $versionFile -Value $versionText -Encoding UTF8

Push-Location $projDir
try {
    $data = @(
        ((Join-Path $winDir 'icons') + ';icons'),
        ((Join-Path $winDir 'streamgo.conf') + ';.'),
        ((Join-Path $winDir 'streamgo.png') + ';.'),
        ((Join-Path $winDir 'streamgo.ico') + ';.'),
        ((Join-Path $winDir 'grymmest-gaming.png') + ';.'),
        ((Join-Path $winDir 'myeh.wav') + ';.'),
        ((Join-Path $winDir 'shortcuts.ps1') + ';.')
    )
    $pyArgs = @(
        '-m', 'PyInstaller',
        '--noconfirm', '--clean', '--onefile', '--windowed',
        '--name', 'StreamGo',
        '--icon', (Join-Path $winDir 'streamgo.ico'),
        '--version-file', $versionFile,
        '--distpath', (Join-Path $workDir 'dist'),
        '--workpath', $workDir,
        '--specpath', $workDir,
        '--paths', $winDir
    )
    foreach ($item in $data) {
        $pyArgs += @('--add-data', $item)
    }
    $pyArgs += (Join-Path $winDir 'launcher.py')
    & $python @pyArgs
    if ($LASTEXITCODE -ne 0) {
        Write-Output 'PyInstaller failed.'
        exit 1
    }
} finally {
    Pop-Location
}

$built = Join-Path $workDir 'dist\StreamGo.exe'
if (-not (Test-Path -LiteralPath $built)) {
    Write-Output 'StreamGo.exe was not made.'
    exit 1
}
$exe = Join-Path $releaseDir 'StreamGo.exe'
Copy-Item -LiteralPath $built -Destination $exe -Force
Remove-Item -LiteralPath $workDir -Recurse -Force -ErrorAction SilentlyContinue
$sizeMb = [math]::Round((Get-Item -LiteralPath $exe).Length / 1MB, 1)
Write-Output ('Made ' + $exe + ' (' + $sizeMb + ' MB).')
exit 0
