# StreamGo: rebuild the profile shortcuts for the current user.
# Safe to run again and again. Used by install.ps1 and the hub.
# With no parameters it uses pythonw.exe and streamgo.py (source install).
# The standalone exe passes -Target, -ArgsPrefix, -DataDir and -MainShortcut.
# It only touches "StreamGo - NAME.lnk" and, with -MainShortcut, StreamGo.lnk.

[CmdletBinding()]
param(
    [string]$Target = '',
    [string]$ArgsPrefix = '',
    [string]$DataDir = '',
    [switch]$MainShortcut
)

$ErrorActionPreference = 'Stop'

$appDir = Split-Path -Parent $PSCommandPath
if ([string]::IsNullOrWhiteSpace($DataDir)) { $DataDir = $appDir }
$listDir  = Join-Path $DataDir 'lists'
$modeFile = Join-Path $DataDir 'profile-mode'
$engine   = Join-Path $DataDir 'streamgo.py'
$cap      = 8

function Get-StreamGoMode {
    $mode = 'both'
    if (Test-Path -LiteralPath $modeFile) {
        $saved = ''
        try { $saved = (Get-Content -LiteralPath $modeFile -TotalCount 1).Trim() } catch { $saved = '' }
        if ($saved -eq 'menu' -or $saved -eq 'both') { $mode = $saved }
    }
    return $mode
}

function Get-DesktopFolder {
    $path = [Environment]::GetFolderPath('Desktop')
    if ([string]::IsNullOrWhiteSpace($path)) {
        $path = Join-Path ([Environment]::GetFolderPath('UserProfile')) 'Desktop'
    }
    return $path
}

function Get-Pythonw {
    $cmd = Get-Command 'pythonw.exe' -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($null -eq $cmd) { return $null }
    if ($cmd.PSObject.Properties['Source'] -and -not [string]::IsNullOrWhiteSpace($cmd.Source)) {
        return $cmd.Source
    }
    return $cmd.Path
}

$useExe = -not [string]::IsNullOrWhiteSpace($Target)
if ($useExe) {
    $pythonw = $Target
    $icon = $Target + ',0'
} else {
    $pythonw = Get-Pythonw
    if ([string]::IsNullOrWhiteSpace($pythonw)) {
        [Console]::Error.WriteLine('StreamGo needs pythonw.exe to make profile shortcuts.')
        exit 1
    }
    if (-not (Test-Path -LiteralPath $engine)) {
        [Console]::Error.WriteLine('streamgo.py is missing in ' + $appDir + '. Run install.ps1 again.')
        exit 1
    }
    $icon = Join-Path $appDir 'streamgo.ico'
    if (-not (Test-Path -LiteralPath $icon)) { $icon = $pythonw + ',0' }
}

$startMenu = [Environment]::GetFolderPath('Programs')
$desktop = Get-DesktopFolder
if (-not [string]::IsNullOrWhiteSpace($env:STREAMGO_START_MENU)) { $startMenu = $env:STREAMGO_START_MENU }
if (-not [string]::IsNullOrWhiteSpace($env:STREAMGO_DESKTOP)) { $desktop = $env:STREAMGO_DESKTOP }
$mode = Get-StreamGoMode

# Remove the old profile shortcuts. The main shortcuts keep their names and stay.
foreach ($folder in @($startMenu, $desktop)) {
    if ([string]::IsNullOrWhiteSpace($folder)) { continue }
    if (-not (Test-Path -LiteralPath $folder)) { continue }
    $old = Get-ChildItem -LiteralPath $folder -Filter 'StreamGo - *.lnk' -File -ErrorAction SilentlyContinue
    foreach ($item in $old) {
        Remove-Item -LiteralPath $item.FullName -Force -ErrorAction SilentlyContinue
    }
}

# Default plus the first 8 named profiles. A bad name gets no shortcut.
# Keep the same rule and sort order as paths.usable_name and hub.py
# (plain code-point order), so the hub and the shortcuts pick the same 8.
$badNames = @('CON', 'PRN', 'AUX', 'NUL',
    'COM1', 'COM2', 'COM3', 'COM4', 'COM5', 'COM6', 'COM7', 'COM8', 'COM9',
    'LPT1', 'LPT2', 'LPT3', 'LPT4', 'LPT5', 'LPT6', 'LPT7', 'LPT8', 'LPT9')
$names = @()
if (Test-Path -LiteralPath $listDir) {
    $files = Get-ChildItem -LiteralPath $listDir -Filter '*.conf' -File -ErrorAction SilentlyContinue
    $names = @($files |
        ForEach-Object { $_.BaseName } |
        Where-Object {
            $n = $_
            ($n -cmatch '^[A-Za-z0-9 _-]+$') -and
                ($n -ceq $n.Trim()) -and
                ($badNames -notcontains $n.ToUpperInvariant())
        })
    $sorted = [string[]]$names
    [Array]::Sort($sorted, [System.StringComparer]::Ordinal)
    $names = @($sorted)
}
$chosen = @($names | Select-Object -First $cap)

$count = 0
if ($chosen.Count -gt 0) {
    $shell = New-Object -ComObject WScript.Shell
    try {
        foreach ($name in $chosen) {
            if ($useExe) {
                $arguments = (($ArgsPrefix + ' --list "' + $name + '"').Trim())
            } else {
                $arguments = '"' + $engine + '" --list "' + $name + '"'
            }
            $targets = @()
            if (-not [string]::IsNullOrWhiteSpace($startMenu) -and (Test-Path -LiteralPath $startMenu)) {
                $targets += (Join-Path $startMenu ('StreamGo - ' + $name + '.lnk'))
            }
            if ($mode -eq 'both' -and -not [string]::IsNullOrWhiteSpace($desktop) -and (Test-Path -LiteralPath $desktop)) {
                $targets += (Join-Path $desktop ('StreamGo - ' + $name + '.lnk'))
            }
            foreach ($linkPath in $targets) {
                $shortcut = $shell.CreateShortcut($linkPath)
                $shortcut.TargetPath = $pythonw
                $shortcut.Arguments = $arguments
                $shortcut.WorkingDirectory = $DataDir
                $shortcut.IconLocation = $icon
                $shortcut.Description = 'Open the StreamGo profile ' + $name
                $shortcut.Save()
            }
            $count++
        }
    } finally {
        [void][Runtime.InteropServices.Marshal]::ReleaseComObject($shell)
    }
}

if ($MainShortcut -and $useExe) {
    $mainTargets = @()
    if (-not [string]::IsNullOrWhiteSpace($startMenu) -and (Test-Path -LiteralPath $startMenu)) {
        $mainTargets += (Join-Path $startMenu 'StreamGo.lnk')
    }
    if (-not [string]::IsNullOrWhiteSpace($desktop) -and (Test-Path -LiteralPath $desktop)) {
        $mainTargets += (Join-Path $desktop 'StreamGo.lnk')
    }
    $shell = New-Object -ComObject WScript.Shell
    try {
        foreach ($linkPath in $mainTargets) {
            $shortcut = $shell.CreateShortcut($linkPath)
            $shortcut.TargetPath = $Target
            $shortcut.Arguments = ''
            $shortcut.WorkingDirectory = $DataDir
            $shortcut.IconLocation = $icon
            $shortcut.Description = 'Choose a StreamGo profile and start it'
            $shortcut.Save()
        }
        $stale = @()
        if (-not [string]::IsNullOrWhiteSpace($startMenu)) { $stale += (Join-Path $startMenu 'StreamGo Hub.lnk') }
        if (-not [string]::IsNullOrWhiteSpace($desktop)) { $stale += (Join-Path $desktop 'StreamGo Hub.lnk') }
        foreach ($old in $stale) {
            if (Test-Path -LiteralPath $old) { Remove-Item -LiteralPath $old -Force -ErrorAction SilentlyContinue }
        }
    } finally {
        [void][Runtime.InteropServices.Marshal]::ReleaseComObject($shell)
    }
}

Write-Output ('Profile shortcuts: ' + $count)
exit 0
