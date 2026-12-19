# StreamGo: install for the current user. No admin, no registry, no PATH change.
# Run it from the project win folder:
#   powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\install.ps1

[CmdletBinding()]
param(
    [switch]$UpdateList,
    [switch]$MenuOnly,
    [switch]$WithDesktop,
    [switch]$Help
)

$ErrorActionPreference = 'Stop'

function Show-Usage {
    Write-Output 'Usage: install.ps1 [-UpdateList] [-MenuOnly | -WithDesktop] [-Help]'
    Write-Output ''
    Write-Output '  -UpdateList    replace the installed streamgo.conf with the project copy'
    Write-Output '  -MenuOnly      profile shortcuts in the Start menu only'
    Write-Output '  -WithDesktop   profile shortcuts in the Start menu and on the Desktop'
    Write-Output '  -Help          show this text'
    Write-Output ''
    Write-Output 'The main StreamGo shortcut always goes in the Start menu and on the Desktop.'
}

function Find-Exe {
    param([string]$Name)
    $cmd = Get-Command $Name -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($null -eq $cmd) { return $null }
    if ($cmd.PSObject.Properties['Source'] -and -not [string]::IsNullOrWhiteSpace($cmd.Source)) {
        return $cmd.Source
    }
    return $cmd.Path
}

function Get-DesktopFolder {
    $path = [Environment]::GetFolderPath('Desktop')
    if ([string]::IsNullOrWhiteSpace($path)) {
        $path = Join-Path ([Environment]::GetFolderPath('UserProfile')) 'Desktop'
    }
    return $path
}

function New-StreamGoShortcut {
    param(
        [object]$Shell,
        [string]$Path,
        [string]$ScriptPath,
        [string]$Name,
        [string]$Description
    )
    $shortcut = $Shell.CreateShortcut($Path)
    $shortcut.TargetPath = $pythonw
    $arguments = '"' + $ScriptPath + '"'
    if (-not [string]::IsNullOrWhiteSpace($Name)) {
        $arguments = $arguments + ' --list "' + $Name + '"'
    }
    $shortcut.Arguments = $arguments
    $shortcut.WorkingDirectory = $appDir
    $shortcut.IconLocation = $shortcutIcon
    $shortcut.Description = $Description
    $shortcut.Save()
}

if ($Help) {
    Show-Usage
    exit 0
}
if ($MenuOnly -and $WithDesktop) {
    Write-Output 'Pick one: -MenuOnly or -WithDesktop, not both.'
    exit 2
}

# 1. Python.
$pythonw = Find-Exe 'pythonw.exe'
$python = Find-Exe 'python.exe'
if ([string]::IsNullOrWhiteSpace($pythonw)) {
    Write-Output 'StreamGo needs pythonw.exe (Python 3 for Windows) and it was not found.'
    Write-Output 'Install Python 3 from python.org, tick "Add python.exe to PATH", then run this again.'
    exit 1
}
if ([string]::IsNullOrWhiteSpace($python)) {
    Write-Output 'Note: python.exe was not found, only pythonw.exe. The app still runs.'
} else {
    # 1b. Tkinter. The hub and the progress box need it. Without this check a
    # Python without Tk would install, and the main shortcut would do nothing.
    $tkOk = $false
    try {
        & $python -c 'import tkinter' 2>$null | Out-Null
        $tkOk = ($LASTEXITCODE -eq 0)
    } catch { $tkOk = $false }
    if (-not $tkOk) {
        Write-Output 'StreamGo needs Python with Tkinter (Tcl/Tk) for its windows, and this Python does not have it.'
        Write-Output 'Run the Python installer again, choose Modify, tick "tcl/tk and IDLE", then run this again.'
        exit 1
    }
}

# 2. Folders.
$localAppData = [Environment]::GetFolderPath('LocalApplicationData')
if ([string]::IsNullOrWhiteSpace($localAppData)) { $localAppData = $env:LOCALAPPDATA }
if ([string]::IsNullOrWhiteSpace($localAppData)) {
    Write-Output 'Cannot find the LOCALAPPDATA folder.'
    exit 1
}
$appDir = Join-Path $localAppData 'StreamGo'
$listDir = Join-Path $appDir 'lists'
New-Item -ItemType Directory -Force -Path $appDir | Out-Null
New-Item -ItemType Directory -Force -Path $listDir | Out-Null

# 3. Copy the program files.
$srcDir = Split-Path -Parent $PSCommandPath
$sameDir = ($srcDir.TrimEnd('\') -ieq $appDir.TrimEnd('\'))
if ($sameDir) {
    Write-Output 'Running from the installed folder. The program files are not copied again.'
} else {
    $required = @('streamgo.py', 'hub.py', 'paths.py', 'profile.py', 'textures.py', 'shortcuts.ps1', 'launcher.py')
    $optional = @('streamgo.png', 'streamgo.ico', 'grymmest-gaming.png', 'myeh.wav')
    $missing = @()
    foreach ($name in $required) {
        if (-not (Test-Path -LiteralPath (Join-Path $srcDir $name))) { $missing += $name }
    }
    if ($missing.Count -gt 0) {
        Write-Output ('These files are missing in ' + $srcDir + ': ' + ($missing -join ', '))
        Write-Output 'Run install.ps1 from the project win folder.'
        exit 1
    }
    foreach ($name in ($required + $optional)) {
        $from = Join-Path $srcDir $name
        if (-not (Test-Path -LiteralPath $from)) { continue }
        Copy-Item -LiteralPath $from -Destination (Join-Path $appDir $name) -Force
    }
    foreach ($folder in @('symbols', 'apps')) {
        $fromDir = Join-Path $srcDir ('icons\' + $folder)
        if (-not (Test-Path -LiteralPath $fromDir)) { continue }
        $targetDir = Join-Path $appDir ('icons\' + $folder)
        New-Item -ItemType Directory -Force -Path $targetDir | Out-Null
        Copy-Item -Path (Join-Path $fromDir '*.png') -Destination $targetDir -Force
    }
}

# 3b. Remove old files that are no longer part of StreamGo.
foreach ($name in @('myeh-original.wav')) {
    $old = Join-Path $appDir $name
    if (Test-Path -LiteralPath $old) {
        Remove-Item -LiteralPath $old -Force -ErrorAction SilentlyContinue
    }
}

# 4. Lists. The installed default list is kept unless -UpdateList is given.
$configTarget = Join-Path $appDir 'streamgo.conf'
$configSource = Join-Path $srcDir 'streamgo.conf'
if ($UpdateList) {
    if ($sameDir) {
        $listState = 'Running from the installed folder, so the list was kept.'
    } elseif (Test-Path -LiteralPath $configSource) {
        Copy-Item -LiteralPath $configSource -Destination $configTarget -Force
        $listState = 'The list was replaced from the project copy.'
    } else {
        $listState = 'No project streamgo.conf was found. The list was kept.'
    }
} elseif (Test-Path -LiteralPath $configTarget) {
    $listState = 'The existing list was kept. Use -UpdateList to replace it.'
} elseif (Test-Path -LiteralPath $configSource) {
    Copy-Item -LiteralPath $configSource -Destination $configTarget -Force
    $listState = 'The project list was copied in.'
} else {
    $listState = 'No default list yet. Put streamgo.conf in ' + $appDir + '.'
}

$srcListDir = Join-Path $srcDir 'lists'
$copiedLists = 0
if (Test-Path -LiteralPath $srcListDir) {
    $samples = Get-ChildItem -LiteralPath $srcListDir -Filter '*.conf' -File -ErrorAction SilentlyContinue
    foreach ($file in $samples) {
        $target = Join-Path $listDir $file.Name
        if (-not (Test-Path -LiteralPath $target)) {
            Copy-Item -LiteralPath $file.FullName -Destination $target
            $copiedLists++
        }
    }
}

# 5. Profile shortcut mode. The saved value is kept unless a switch is given.
$modeFile = Join-Path $appDir 'profile-mode'
$mode = 'both'
if (Test-Path -LiteralPath $modeFile) {
    $saved = ''
    try { $saved = (Get-Content -LiteralPath $modeFile -TotalCount 1).Trim() } catch { $saved = '' }
    if ($saved -eq 'menu' -or $saved -eq 'both') { $mode = $saved }
}
if ($MenuOnly) { $mode = 'menu' } elseif ($WithDesktop) { $mode = 'both' }
Set-Content -LiteralPath $modeFile -Value $mode -Encoding ASCII

# 6. The main shortcut. It opens the hub. Profile shortcuts are separate.
$startMenu = [Environment]::GetFolderPath('Programs')
$desktop = Get-DesktopFolder
$engine = Join-Path $appDir 'streamgo.py'
$hub = Join-Path $appDir 'hub.py'
$shortcutIcon = Join-Path $appDir 'streamgo.ico'
if (-not (Test-Path -LiteralPath $shortcutIcon)) { $shortcutIcon = $pythonw + ',0' }
$mainDescription = 'Choose a StreamGo profile and start it'

# One icon starts the app: the hub with the profiles. The setup actions live in
# the same window. Any old separate "StreamGo Hub" shortcut is removed.
$stale = @()
foreach ($folder in @($startMenu, $desktop)) {
    if ([string]::IsNullOrWhiteSpace($folder)) { continue }
    $stale += (Join-Path $folder 'StreamGo Hub.lnk')
}

$desktopMade = $false
$shell = New-Object -ComObject WScript.Shell
try {
    foreach ($old in $stale) {
        if (Test-Path -LiteralPath $old) {
            Remove-Item -LiteralPath $old -Force -ErrorAction SilentlyContinue
        }
    }
    if (-not [string]::IsNullOrWhiteSpace($startMenu) -and (Test-Path -LiteralPath $startMenu)) {
        New-StreamGoShortcut -Shell $shell -Path (Join-Path $startMenu 'StreamGo.lnk') `
            -ScriptPath $hub -Name '' -Description $mainDescription
    }
    if (-not [string]::IsNullOrWhiteSpace($desktop) -and (Test-Path -LiteralPath $desktop)) {
        New-StreamGoShortcut -Shell $shell -Path (Join-Path $desktop 'StreamGo.lnk') `
            -ScriptPath $hub -Name '' -Description $mainDescription
        $desktopMade = $true
    }
} finally {
    [void][Runtime.InteropServices.Marshal]::ReleaseComObject($shell)
}

# 7. The profile shortcuts, through the helper the hub also uses after a restore.
$profileLine = 'Profile shortcuts: not made.'
$helper = Join-Path $appDir 'shortcuts.ps1'
if (Test-Path -LiteralPath $helper) {
    $output = & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $helper
    if ($LASTEXITCODE -eq 0) {
        $last = @($output | Where-Object { $_ -match '^Profile shortcuts: ' })
        if ($last.Count -gt 0) { $profileLine = $last[-1] }
    } else {
        $profileLine = 'Profile shortcuts: failed. Run shortcuts.ps1 to see why.'
    }
}

# 8. Say where everything went.
$modeText = 'app menu only'
if ($mode -eq 'both') { $modeText = 'app menu and desktop' }

Write-Output ''
Write-Output 'StreamGo is installed.'
Write-Output ('App folder:  ' + $appDir)
Write-Output ('Your list:   ' + $configTarget)
Write-Output ($listState)
if ($copiedLists -gt 0) {
    Write-Output ('Sample lists added: ' + $copiedLists)
}
Write-Output ('Profile mode: ' + $modeText)
if (-not [string]::IsNullOrWhiteSpace($startMenu)) {
    Write-Output ('Start menu:   ' + (Join-Path $startMenu 'StreamGo.lnk'))
}
if ($desktopMade) {
    Write-Output ('Desktop:      ' + (Join-Path $desktop 'StreamGo.lnk'))
} else {
    Write-Output 'Desktop:      no Desktop folder was found, so no desktop shortcut was made.'
}
Write-Output ($profileLine)
Write-Output 'No extra tools are needed: Windows has the window tools built in (no wmctrl, zenity or notify-send).'

# 9. OBS hint. The list is not changed.
$obsPlaces = @(
    (Join-Path $env:ProgramFiles 'obs-studio\bin\64bit\obs64.exe')
)
if (-not [string]::IsNullOrWhiteSpace(${env:ProgramFiles(x86)})) {
    $obsPlaces += (Join-Path ${env:ProgramFiles(x86)} 'obs-studio\bin\64bit\obs64.exe')
}
$obsFound = @()
foreach ($place in $obsPlaces) {
    if ([string]::IsNullOrWhiteSpace($place)) { continue }
    if (Test-Path -LiteralPath $place) { $obsFound += $place }
}
if ($obsFound.Count -gt 0) {
    Write-Output ''
    Write-Output 'OBS was found here. If the list cannot find "obs64", use this full path:'
    foreach ($place in $obsFound) { Write-Output ('  ' + $place) }
}

exit 0
