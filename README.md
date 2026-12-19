# StreamGo for Windows

Open your stream apps and sites in one click. StreamGo starts them in order,
waits for their windows, puts OBS and Discord in a 2x2 grid, stacks the other
windows, and tells you when everything is ready.

Download: [itch.io](https://grymmest-gaming.itch.io/streamgo) or
[GitHub Releases](https://github.com/GrymmestGaming/StreamGo/releases/tag/v1.0.0).

## Standalone StreamGo.exe (no Python needed)

1. Download `StreamGo.exe` (or the Windows zip) from the Releases page.
2. Double-click it.

The first run copies StreamGo to `%LOCALAPPDATA%\StreamGo`, adds the
**StreamGo** shortcut to the Start menu and the Desktop, makes profile
shortcuts, and opens the hub. Use the new shortcuts from now on. You can
delete the downloaded file.

Windows 10 or 11 is all you need. Python and the window tools are inside
`StreamGo.exe`. No admin rights are needed.

StreamGo is not signed, so Windows may show a SmartScreen warning the first
time. Click **More info**, then **Run anyway**.

## Run from source (needs Python)

- Windows 10 or 11.
- Python 3 for Windows, from python.org. Tick **Add python.exe to PATH** and
  keep **tcl/tk and IDLE** ticked. The installer checks for both.

1. Put the `win` folder on your PC.
2. Open PowerShell in that folder.
3. Run:

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\install.ps1
```

The installer copies the app to `%LOCALAPPDATA%\StreamGo`, adds the
**StreamGo** shortcut to the Start menu and the Desktop, and makes profile
shortcuts. It keeps your lists when you install a new version.

Options: `-UpdateList` replaces the installed default list with the folder's
copy, `-MenuOnly` keeps profile shortcuts in the Start menu only,
`-WithDesktop` puts them in the Start menu and on the Desktop, `-Help` shows
all options.

To build the standalone exe, run `win\build.ps1` on a PC with Python 3 and
PyInstaller. The result is `release\StreamGo.exe`.

## Use

Click **StreamGo** on the Desktop or in the Start menu. The hub opens with
your profiles as tiles.

- One click picks a tile. Double click, or Enter, starts that profile.
- **New profile** copies the default list and opens the editor.
- **Edit profile** (or right-click a tile) changes the look (colour, texture,
  symbol or picture) and the apps in the list.
- **Add app...** in the editor lists presets: OBS, Twitch stream manager,
  Discord, Steam, SteamVR, Virtual Desktop Streamer, PNG Tuber Animator,
  YouTube, a website, or another program. The presets find Chrome, OBS and
  the other apps on your PC. Twitch asks for your channel name.
- **Backup profiles** writes a zip to `StreamGo Backups` in your home folder.
  **Restore profiles** loads one of those zips back.

The starter list has OBS, Discord and Steam. Change it to fit your apps.

While a profile starts, a small black box with green text shows each app as
`OK` or `FAILED`. When everything is ready you hear `All required apps open
and ready` and see **All done, have fun**:

- **Thanks, bye** shows `You're welcome, Have a great stream!!` and closes.
- **Wait, there's more** opens the hub.

If a step fails, a window lists the failed steps and the log path. The log is
`%LOCALAPPDATA%\StreamGo\streamgo.log`. Run the check any time with:

```powershell
python "%LOCALAPPDATA%\StreamGo\streamgo.py" --check
```

Twitch stream manager opens in a new Chrome window in the top-right cell.
The rest of the apps open in order and the leftover windows cascade from the
top-left corner at 45 degrees. A window that was already open keeps its place.

Profiles are plain text lists. The default list is
`%LOCALAPPDATA%\StreamGo\streamgo.conf`; named lists are in
`%LOCALAPPDATA%\StreamGo\lists\NAME.conf`. The list format is explained in
the comments at the top of the default list. Profile names may use letters,
numbers, spaces, `-` and `_`, and may not start or end with a space.

One click on the Grymmest Gaming logo in the hub plays the MYEH sound, once
per day.

## Uninstall

1. In the hub, close the hub and any StreamGo run.
2. Delete the **StreamGo** shortcut from the Desktop and the Start menu, and
   every **StreamGo - NAME** shortcut.
3. Delete the folder `%LOCALAPPDATA%\StreamGo`.
4. Optional: delete your backups in `StreamGo Backups` in your home folder.

Your lists and backups are only deleted if you delete those folders.

## Licence

MIT License. Copyright (c) 2026 Grymmest Gaming. See `LICENSE`.
