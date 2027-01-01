#!/usr/bin/env python3
"""StreamGo launcher for Windows.

Built from SPEC.md. It reads a list, opens the app or site on each line, waits
for OBS, places the windows, then tells the user that the setup is ready.

Usage: streamgo.py [--check] [--list NAME]
"""

import ctypes
import os
import queue
import random
import re
import shlex
import shutil
import subprocess
import sys
import threading
import time
from ctypes import wintypes

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import paths as P

DETACHED_PROCESS = 0x00000008
CREATE_NEW_PROCESS_GROUP = 0x00000200
CREATE_NO_WINDOW = 0x08000000
SW_MINIMIZE = 6
SW_RESTORE = 9
SPI_GETWORKAREA = 0x0030
MONITOR_DEFAULTTONEAREST = 2
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
# The longest a window may take: OBS on a cold start, and a window this run
# had to open, such as Chrome with a full profile. Nothing waits the whole
# time when the window comes sooner: the wait stops the moment it appears.
LONG_WAIT_SECONDS = 45
WINDOW_WAIT_SECONDS = 15
# A wait step sits between apps, such as SteamVR starting through Steam. That
# can take a while on a cold start. The wait still ends the moment the window
# appears, so this only matters when a window never appears.
WAIT_FOR_SECONDS = 45
# SteamVR runs several helper programs beside its main window, "SteamVR
# Status". A helper can appear a moment after the main window, so a SteamVR
# minimise keeps sweeping for this long.
STEAMVR_EXES = ("vrmonitor.exe", "vrcompositor.exe", "vrdashboard.exe",
                "vrserver.exe", "vrwebhelper.exe", "vrstartup.exe")
STEAMVR_SETTLE_SECONDS = 6
# PNG Tuber Animator opens its avatar windows one after another. A minimise
# keeps checking for this long so a late avatar window is caught too.
PNGTUBER_SETTLE_SECONDS = 3
# On a cold start Steam opens its main window, then extra windows such as
# Friends List and Special Offers. Keep watch for this long.
STEAM_SETTLE_SECONDS = 8
STEAM_EXE = "steamwebhelper.exe"

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
dwmapi = ctypes.WinDLL("dwmapi", use_last_error=True)
HMONITOR = wintypes.HANDLE
DWMWA_EXTENDED_FRAME_BOUNDS = 9


class RECT(ctypes.Structure):
    _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG),
                ("right", wintypes.LONG), ("bottom", wintypes.LONG)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", RECT),
                ("rcWork", RECT), ("dwFlags", wintypes.DWORD)]


EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def _declare():
    """Tell ctypes the real argument sizes. A wrong size here can crash."""
    user32.EnumWindows.argtypes = [EnumProc, wintypes.LPARAM]
    user32.EnumWindows.restype = wintypes.BOOL
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.IsIconic.argtypes = [wintypes.HWND]
    user32.IsIconic.restype = wintypes.BOOL
    user32.IsZoomed.argtypes = [wintypes.HWND]
    user32.IsZoomed.restype = wintypes.BOOL
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextLengthW.restype = ctypes.c_int
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowTextW.restype = ctypes.c_int
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.restype = ctypes.c_int
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(RECT)]
    user32.GetWindowRect.restype = wintypes.BOOL
    user32.GetWindowThreadProcessId.argtypes = [
        wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.MoveWindow.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                  ctypes.c_int, ctypes.c_int, wintypes.BOOL]
    user32.MoveWindow.restype = wintypes.BOOL
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.ShowWindow.restype = wintypes.BOOL
    user32.SystemParametersInfoW.argtypes = [
        wintypes.UINT, wintypes.UINT, ctypes.c_void_p, wintypes.UINT]
    user32.SystemParametersInfoW.restype = wintypes.BOOL
    user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    user32.GetSystemMetrics.restype = ctypes.c_int
    user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.MonitorFromWindow.restype = HMONITOR
    user32.GetMonitorInfoW.argtypes = [HMONITOR, ctypes.POINTER(MONITORINFO)]
    user32.GetMonitorInfoW.restype = wintypes.BOOL
    user32.MessageBoxW.argtypes = [
        wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT]
    user32.MessageBoxW.restype = ctypes.c_int
    dwmapi.DwmGetWindowAttribute.argtypes = [
        wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    dwmapi.DwmGetWindowAttribute.restype = ctypes.c_long
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD)]
    kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL


_declare()


# --------------------------------------------------------------------------
# The list
# --------------------------------------------------------------------------

class ListError(Exception):
    pass


class Step(object):
    def __init__(self, kind, number, label="", command=None, process="",
                 pause=0, fresh=False):
        self.kind = kind
        self.number = number
        self.label = label
        self.command = command or []
        self.process = process
        self.pause = pause
        # A place step with the word new moves only a window this run opened.
        self.fresh = fresh

    def __repr__(self):
        return "Step(%s, %r)" % (self.kind, self.label)


def split_line(line):
    """Split one list line. Quoted parts stay together, backslashes stay."""
    lex = shlex.shlex(line, posix=True)
    lex.whitespace_split = True
    lex.commenters = "#"
    lex.escape = ""
    return list(lex)


def parse_list(path):
    """Return (steps, errors). errors is a list of (line number, message)."""
    steps = []
    errors = []
    try:
        handle = open(path, encoding="utf-8-sig", errors="replace")
    except OSError:
        raise ListError("Cannot read the list file: " + path)
    with handle:
        for number, raw in enumerate(handle, 1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            try:
                parts = split_line(line)
            except ValueError as exc:
                errors.append((number, "bad quoting: " + str(exc)))
                continue
            if not parts:
                continue
            kind = parts[0].lower()
            if kind == "pause":
                value = parts[1] if len(parts) > 1 else ""
                if not (value.isascii() and value.isdigit()):
                    errors.append((number, "invalid pause: " + (value or "none")))
                    continue
                steps.append(Step("pause", number, pause=int(value)))
            elif kind in ("launch", "launch_once"):
                if len(parts) < 3:
                    errors.append((number, kind + " needs a name and a command"))
                    continue
                name = parts[1]
                if kind == "launch_once":
                    if len(parts) < 4:
                        errors.append((number, "launch_once needs a process name"))
                        continue
                    steps.append(Step(kind, number, label=name,
                                      process=parts[2], command=parts[3:]))
                else:
                    steps.append(Step(kind, number, label=name, command=parts[2:]))
            elif kind == "start_obs":
                if len(parts) < 2:
                    errors.append((number, "start_obs needs a command"))
                    continue
                steps.append(Step(kind, number, label="OBS", command=parts[1:]))
            elif kind == "wait_for":
                if len(parts) < 2:
                    errors.append((number, "wait_for needs a match, "
                                   "for example: wait_for discord"))
                    continue
                steps.append(Step("wait_for", number, label="wait",
                                  command=[parts[1]]))
            elif kind == "skip":
                if len(parts) < 2:
                    errors.append((number, "skip needs a match, "
                                   "for example: skip youtube"))
                    continue
                steps.append(Step("skip", number, label="skip",
                                  command=[parts[1]]))
            elif kind == "place":
                cells = ("top-left", "top-right", "bottom-left", "bottom-right")
                if len(parts) < 3 or parts[1].lower() not in cells:
                    errors.append((number, "place needs a cell and a match, "
                                   "for example: place top-right twitch"))
                    continue
                extra = [part.lower() for part in parts[3:]]
                if extra not in ([], ["new"]):
                    errors.append((number, "place takes only the word new "
                                   "after the match"))
                    continue
                steps.append(Step("place", number, label=parts[1].lower(),
                                  command=[parts[2]], fresh=bool(extra)))
            elif kind in ("minimise", "minimize"):
                if len(parts) < 2:
                    errors.append((number, "minimise needs a match, "
                                   "for example: minimise vrmonitor.exe"))
                    continue
                steps.append(Step("minimise", number, label="minimise",
                                  command=[parts[1]]))
            elif kind in ("arrange_windows", "cascade_windows"):
                steps.append(Step(kind, number))
            else:
                errors.append((number, "unknown step: " + parts[0]))
    return steps, errors


URI_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")


def obs_candidates():
    """The usual places OBS installs to on Windows."""
    places = []
    for env in ("ProgramFiles", "ProgramFiles(x86)"):
        base = os.environ.get(env, "")
        if base:
            places.append(os.path.join(base, "obs-studio", "bin", "64bit",
                                       "obs64.exe"))
    local = os.environ.get("LOCALAPPDATA", "")
    if local:
        places.append(os.path.join(local, "Programs", "obs-studio", "bin",
                                   "64bit", "obs64.exe"))
    return places


def resolve(command):
    """Return ('run', path) or ('startfile', target) or (None, None)."""
    if not command:
        return None, None
    first = command[0]
    if first.lower() in ("start", "open") and len(command) > 1:
        return "startfile", command[1]
    path = shutil.which(first)
    if path:
        return "run", path
    if os.path.isabs(first) and os.path.isfile(first):
        return "run", first
    full = os.path.expandvars(first)
    if full != first and os.path.isfile(full):
        return "run", full
    if first.lower() in ("obs64", "obs64.exe"):
        for place in obs_candidates():
            if os.path.isfile(place):
                return "run", place
    # A named program file that is missing is a failure. Do not fall back to
    # a link in the same step (for example a missing Chrome opening the
    # default browser and then failing to land top-right).
    if first.lower().endswith((".exe", ".bat", ".cmd", ".com", ".lnk")):
        return None, None
    for argument in command[1:]:
        if URI_RE.match(argument):
            return "startfile", argument
    if len(command) == 1 and URI_RE.match(first):
        return "startfile", first
    return None, None


# --------------------------------------------------------------------------
# Windows
# --------------------------------------------------------------------------

class Win(object):
    __slots__ = ("hwnd", "title", "cls", "exe", "pid")

    def __init__(self, hwnd, title, cls, exe, pid):
        self.hwnd = hwnd
        self.title = title
        self.cls = cls
        self.exe = exe
        self.pid = pid

    def __repr__(self):
        return "Win(%r, %r, %r)" % (self.title, self.cls, self.exe)


_exe_cache = {}


def exe_name(pid):
    if pid in _exe_cache:
        return _exe_cache[pid]
    name = ""
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if handle:
        try:
            buffer = ctypes.create_unicode_buffer(1024)
            size = wintypes.DWORD(1024)
            if kernel32.QueryFullProcessImageNameW(
                    handle, 0, buffer, ctypes.byref(size)):
                name = os.path.basename(buffer.value)
        finally:
            kernel32.CloseHandle(handle)
    _exe_cache[pid] = name
    return name


def list_windows(include_hidden=False):
    """Top-level windows in the order Windows gives them.

    A window that is closed to the tray is not visible, so it is left out
    unless include_hidden is set.
    """
    found = []

    def collect(hwnd, _param):
        if not include_hidden and not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        title = ""
        if length > 0:
            buffer = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buffer, length + 1)
            title = buffer.value
        class_buffer = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, class_buffer, 256)
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        found.append(Win(hwnd, title, class_buffer.value,
                         exe_name(pid.value), pid.value))
        return True

    callback = EnumProc(collect)
    user32.EnumWindows(callback, 0)
    return found


def window_rect(hwnd):
    rect = RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return None
    return rect.left, rect.top, rect.right, rect.bottom


def monitor_rect(hwnd):
    handle = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
    if not handle:
        return None
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(MONITORINFO)
    if not user32.GetMonitorInfoW(handle, ctypes.byref(info)):
        return None
    rect = info.rcMonitor
    return rect.left, rect.top, rect.right, rect.bottom


def is_fullscreen(win):
    window = window_rect(win.hwnd)
    monitor = monitor_rect(win.hwnd)
    if not window or not monitor:
        return False
    return (abs(window[0] - monitor[0]) <= 2 and abs(window[1] - monitor[1]) <= 2
            and abs(window[2] - monitor[2]) <= 2
            and abs(window[3] - monitor[3]) <= 2)


def work_area():
    """The usable screen, so the taskbar is not covered."""
    rect = RECT()
    if user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(rect), 0):
        return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top
    return 0, 0, user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)


def matches(kind, win):
    exe = win.exe.lower()
    title = win.title.lower()
    cls = win.cls.lower()
    if kind == "obs":
        return exe.startswith("obs") or "obs" in cls
    if kind == "discord":
        return exe.startswith("discord") or "discord" in title
    return False


def find_window(kind, timeout):
    end = time.time() + timeout
    while True:
        for win in list_windows():
            if matches(kind, win):
                return win
        if time.time() >= end:
            return None
        time.sleep(1)


def restore_windows(exe):
    """Bring a minimised window of one app back on screen.

    The Virtual Desktop tray app can hold its window minimised and hidden,
    so it has no taskbar button. Only minimised windows are touched: the
    helper windows an app keeps hidden stay hidden.
    """
    exe = exe.lower()
    if not exe.endswith(".exe"):
        exe += ".exe"
    # SteamVR is started only to go straight to the taskbar. Bringing its
    # windows back first would flash helper windows over the grid.
    if exe in STEAMVR_EXES:
        return 0
    done = 0
    for win in list_windows(include_hidden=True):
        if win.exe.lower() != exe or not win.title:
            continue
        if any(bad in win.title.lower() for bad in HELPER_TITLES):
            continue
        if not user32.IsIconic(win.hwnd):
            continue
        user32.ShowWindow(win.hwnd, SW_RESTORE)
        done += 1
    return done


def visible_rect(hwnd):
    """The on-screen bounds of a window, without its invisible resize borders."""
    rect = RECT()
    result = dwmapi.DwmGetWindowAttribute(
        hwnd, DWMWA_EXTENDED_FRAME_BOUNDS, ctypes.byref(rect),
        ctypes.sizeof(rect))
    if result != 0:
        return window_rect(hwnd)
    return rect.left, rect.top, rect.right, rect.bottom


def frame_insets(hwnd):
    """How far the invisible borders of a window reach past its visible edge."""
    outer = window_rect(hwnd)
    inner = visible_rect(hwnd)
    if not outer or not inner:
        return 0, 0, 0, 0
    return (max(0, inner[0] - outer[0]), max(0, inner[1] - outer[1]),
            max(0, outer[2] - inner[2]), max(0, outer[3] - inner[3]))


def move_window(win, x, y, width, height, verify=False):
    """Place one window. Returns True when the window ends up there.

    The move allows for the invisible resize borders, so the visible window
    fills the cell exactly, with no gaps, the same as a Windows snap. With
    verify, the position is read back and the move is tried again when the
    app puts its window back on its own saved spot, as Steam does.
    """
    if user32.IsIconic(win.hwnd) or user32.IsZoomed(win.hwnd):
        user32.ShowWindow(win.hwnd, SW_RESTORE)
        time.sleep(0.3)
    want = (int(x), int(y), int(x + width), int(y + height))
    for _attempt in range(3 if verify else 1):
        left, top, right, bottom = frame_insets(win.hwnd)
        accepted = bool(user32.MoveWindow(
            win.hwnd, want[0] - left, want[1] - top,
            int(width) + left + right, int(height) + top + bottom, True))
        if not verify:
            return accepted
        time.sleep(0.4)
        rect = visible_rect(win.hwnd)
        if rect and all(abs(rect[i] - want[i]) <= 2 for i in range(4)):
            return True
    return False


SHELL_CLASSES = {"shell_traywnd", "shell_secondarytraywnd", "progman",
                 "workerw", "tasklistthumbnailclass", "windows.ui.core.corewindow"}

# Windows an app keeps for itself. They are never the window the user means,
# and showing one can put a blank sheet on the screen.
HELPER_TITLES = ("hidden window", "gdi+ window", "systemresourcenotifywindow",
                 "mediacontextnotificationwindow")


def is_steamvr(win):
    """True for the SteamVR main window and every SteamVR helper window."""
    title = win.title.lower()
    return (win.exe.lower() in STEAMVR_EXES or title == "vrmonitor"
            or title.startswith("steamvr"))


def find_match(match, timeout, avoid=None, only_new=False):
    """Find a window whose title or program name contains the word.

    An exact title or program name wins. Steam matches only its own window,
    titled "Steam": not SteamVR windows or short-lived start windows.
    SteamVR waits for its real window, not the helper titled "vrmonitor".
    After that the shortest title wins, because the app's own window is
    shorter than the page or game name inside it. A window that was not open
    before the run wins over one that was, so the window this run opened is
    the one that moves. An avoided window is only used when nothing else
    matches, unless only_new is set: then an avoided window is never used.
    """
    needle = match.lower()
    avoid = avoid or set()
    end = time.time() + timeout
    while True:
        exact = []
        loose = []
        for win in list_windows():
            if not win.title:
                continue
            if win.cls.lower() in SHELL_CLASSES:
                continue
            if only_new and win.hwnd in avoid:
                continue
            title = win.title.lower()
            exe = win.exe.lower()
            # SteamVR Status contains "steam", but it is not the Steam
            # window. Steam waits for its own window, titled exactly
            # "Steam", not SteamVR or a start window like "Sign in to Steam".
            if needle == "steam" and (is_steamvr(win) or title != "steam"):
                continue
            # SteamVR opens a helper titled "vrmonitor" beside its real
            # window. Skip it so the wait does not stop too early.
            if needle == "vrmonitor" and title == "vrmonitor":
                continue
            if title == needle or exe == needle:
                exact.append(win)
            elif needle in title or needle in exe:
                loose.append(win)
        found = exact or loose
        if found:
            # A window that was open before the run loses. With only_new no
            # such window is in the list, so this one order serves both.
            found.sort(key=lambda item: (item.hwnd in avoid, len(item.title)))
            return found[0]
        if time.time() >= end:
            return None
        time.sleep(1)


def cascade_list(own_pid, allow=None, skip=None, skip_exes=None, before=None):
    """Visible windows that take part in the cascade.

    Only windows of apps that this run opened or placed take part. A window
    that was open before the run and is not in the list stays where it is.
    """
    allow = allow or set()
    skip = skip or set()
    skip_exes = skip_exes or set()
    before = before or set()
    out = []
    for win in list_windows():
        if win.pid == own_pid:
            continue
        if win.exe.lower() not in allow:
            continue
        # A window that was already open before the run keeps its place.
        if win.hwnd in before:
            continue
        if win.hwnd in skip:
            continue
        # An app that was told to minimise stays out of the cascade, even if
        # it opened a new window after the minimise step ran.
        if win.exe.lower() in skip_exes:
            continue
        if not win.title:
            continue
        if win.cls.lower() in SHELL_CLASSES:
            continue
        if matches("obs", win) or matches("discord", win):
            continue
        if user32.IsIconic(win.hwnd):
            continue
        if is_fullscreen(win):
            continue
        out.append(win)
    return out


# --------------------------------------------------------------------------
# Launching
# --------------------------------------------------------------------------

def process_running(name):
    """True when a process with this image name is running.

    The whole list is read, because tasklist's IMAGENAME filter misses names
    longer than 25 characters.
    """
    exe = name if name.lower().endswith(".exe") else name + ".exe"
    try:
        result = subprocess.run(
            ["tasklist", "/NH", "/FO", "CSV"], capture_output=True,
            text=True, creationflags=CREATE_NO_WINDOW, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return False
    wanted = exe.lower()
    for line in result.stdout.splitlines():
        line = line.strip()
        if not line.startswith('"'):
            continue
        first = line.split('","', 1)[0].lstrip('"').lower()
        if first == wanted:
            return True
    return False


def start_process(command):
    kind, target = resolve(command)
    if kind is None:
        return False, "command not found: " + command[0]
    try:
        if kind == "startfile":
            os.startfile(target)
        else:
            folder = os.path.dirname(target) or None
            subprocess.Popen([target] + command[1:], cwd=folder,
                             close_fds=True,
                             creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP)
    except OSError as exc:
        return False, str(exc)
    return True, ""


def pythonw():
    exe = sys.executable or "python.exe"
    sibling = os.path.join(os.path.dirname(exe), "pythonw.exe")
    return sibling if os.path.isfile(sibling) else exe


def run_hidden(args, env=None):
    """Start a helper without a console window. Never blocks."""
    full_env = dict(os.environ)
    if env:
        full_env.update(env)
    try:
        subprocess.Popen(args, close_fds=True, env=full_env,
                         creationflags=DETACHED_PROCESS | CREATE_NO_WINDOW,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL)
    except OSError:
        pass


def powershell(lines, env=None):
    run_hidden(["powershell.exe", "-NoProfile", "-WindowStyle", "Hidden",
                "-Command", "; ".join(lines)], env)


def notify(text):
    """Show a Windows notification, as the spec asks."""
    powershell([
        "Add-Type -AssemblyName System.Windows.Forms",
        "Add-Type -AssemblyName System.Drawing",
        "$n = New-Object System.Windows.Forms.NotifyIcon",
        "$n.Icon = [System.Drawing.SystemIcons]::Information",
        "$n.Visible = $true",
        "$n.ShowBalloonTip(5000, 'StreamGo', $env:STREAMGO_MSG, "
        "[System.Windows.Forms.ToolTipIcon]::Info)",
        "Start-Sleep -Seconds 6",
        "$n.Dispose()",
    ], env={"STREAMGO_MSG": text})


def play_sound():
    try:
        import winsound
        winsound.MessageBeep(winsound.MB_ICONASTERISK)
    except Exception:
        pass


def speak(text):
    if not text:
        return
    powershell([
        "Add-Type -AssemblyName System.Speech",
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer",
        "$s.Speak($env:STREAMGO_SAY)",
    ], env={"STREAMGO_SAY": text})


def announce(text):
    notify(text)
    play_sound()
    speak(text)


def message_box(text, flags=0x40):
    return user32.MessageBoxW(None, text, "StreamGo", flags)


# --------------------------------------------------------------------------
# The runner
# --------------------------------------------------------------------------

class Runner(object):
    def __init__(self, conf, steps, progress=None):
        self.conf = conf
        self.steps = steps
        self.progress = progress or (lambda name, status: None)
        self.failed = []
        self.log_path = P.LOG
        self._handle = None
        self.placed = set()
        self.minimised = set()
        # Apps that are part of this run's list. Only their windows cascade.
        self.sequence = set()
        # Windows that were open before the run keep their place.
        self.before = set()
        # True when this run started Steam from cold, not from the tray.
        self.cold_steam = False

    def log(self, text):
        line = time.strftime("%H:%M:%S ") + text + "\n"
        if self._handle:
            try:
                self._handle.write(line)
                self._handle.flush()
            except OSError:
                pass

    def fail(self, label, reason=""):
        self.failed.append(label + (" (" + reason + ")" if reason else ""))
        self.log("FAILED " + label + (" " + reason if reason else ""))

    def run(self):
        try:
            self._handle = open(self.log_path, "w", encoding="utf-8")
        except OSError:
            self._handle = None
        try:
            self.log("list: " + self.conf)
            self.before = {win.hwnd for win in list_windows()}
            for step in self.steps:
                self.do(step)
            self.log("done, failed: " + (", ".join(self.failed) or "none"))
        finally:
            if self._handle:
                self._handle.close()
                self._handle = None

    def do(self, step):
        kind = step.kind
        if kind == "pause":
            self.log("wait %ss" % step.pause)
            time.sleep(step.pause)
        elif kind in ("launch", "launch_once"):
            self.do_launch(step)
        elif kind == "start_obs":
            self.do_start_obs(step)
        elif kind == "wait_for":
            self.do_wait(step)
        elif kind == "skip":
            self.do_skip(step)
        elif kind == "place":
            self.do_place(step)
        elif kind == "minimise":
            self.do_minimise(step)
        elif kind == "arrange_windows":
            self.do_arrange()
        elif kind == "cascade_windows":
            self.do_cascade()

    def do_launch(self, step, quiet=False):
        if step.kind == "launch_once" and process_running(step.process):
            self.log("already open: %s (%s)" % (step.label, step.process))
            # It runs, but its window may be minimised and hidden, which
            # leaves no taskbar button. Bring it back on screen.
            if restore_windows(step.process):
                self.log("brought back on screen: " + step.label)
            self.progress(step.label, "OK")
            return True
        cold_steam = ("steam://open/main" in " ".join(step.command).lower()
                      and not process_running("steam.exe"))
        ok, reason = start_process(step.command)
        if not ok:
            self.fail(step.label, reason)
            self.progress(step.label, "FAILED")
            return False
        if cold_steam:
            self.cold_steam = True
        self.log("open %s: %s" % (step.label, " ".join(step.command)))
        if not quiet:
            self.progress(step.label, "OK")
        return True

    def do_start_obs(self, step):
        # OBS shows a warning dialog when a second copy starts, so start it
        # only when it is not already running.
        if process_running("obs64.exe"):
            self.log("already open: OBS")
        elif not self.do_launch(step, quiet=True):
            return
        self.log("wait for the OBS window")
        win = find_window("obs", LONG_WAIT_SECONDS)
        if win is None:
            self.fail("OBS", "no window found")
            self.progress("OBS", "FAILED")
            return
        self.log("OBS window is up")
        self.progress("OBS", "OK")

    def do_arrange(self):
        wa_x, wa_y, wa_w, wa_h = work_area()
        width = wa_w // 2
        height = wa_h // 2
        ok = True
        discord = find_window("discord", WINDOW_WAIT_SECONDS)
        obs = find_window("obs", WINDOW_WAIT_SECONDS)
        for name, win, x, y in (
                ("Discord", discord, wa_x, wa_y + height),
                ("OBS", obs, wa_x + width, wa_y + height)):
            if win is None:
                self.fail("Windows", name + " window not found")
                ok = False
                continue
            if not move_window(win, x, y, width, height):
                self.fail("Windows", name + " would not move")
                ok = False
            else:
                self.placed.add(win.hwnd)
                self.sequence.add(win.exe.lower())
                self.log("place %s at %s,%s %sx%s" % (name, x, y, width, height))
        if ok:
            self.progress("Windows", "OK")
        else:
            self.progress("Windows", "FAILED")

    def do_wait(self, step):
        """Wait for a named window, so the next app starts only after this one."""
        match = step.command[0]
        win = find_match(match, WAIT_FOR_SECONDS)
        if win is None:
            self.fail(match, "no window after %ss" % WAIT_FOR_SECONDS)
            self.progress(match, "FAILED")
            return
        self.log("window is up: " + (win.title or win.exe))
        self.sequence.add(win.exe.lower())

    def do_skip(self, step):
        """Keep a named window exactly where it is, out of the cascade."""
        needle = step.command[0].lower()
        kept = 0
        for win in list_windows():
            if not win.title:
                continue
            if needle in win.title.lower() or needle in win.exe.lower():
                self.placed.add(win.hwnd)
                kept += 1
                self.log("keep where it is: " + win.title)
        if kept:
            self.progress("Windows", "OK")
        else:
            # A window that is not open is fine here: this step is optional.
            self.log("skip: no window for " + step.command[0])

    def do_place(self, step):
        """Put one named window in one cell of the 2x2 grid."""
        cell = step.label
        match = step.command[0]
        only_new = step.fresh
        timeout = LONG_WAIT_SECONDS if only_new else WINDOW_WAIT_SECONDS
        win = find_match(match, timeout, self.before, only_new)
        if win is None:
            reason = "no new window for " + match if only_new else (
                "no window for " + match)
            self.fail("Windows", reason)
            self.progress("Windows", "FAILED")
            return
        wa_x, wa_y, wa_w, wa_h = work_area()
        width = wa_w // 2
        height = wa_h // 2
        places = {
            "top-left": (wa_x, wa_y),
            "top-right": (wa_x + width, wa_y),
            "bottom-left": (wa_x, wa_y + height),
            "bottom-right": (wa_x + width, wa_y + height),
        }
        x, y = places[cell]
        if not move_window(win, x, y, width, height, verify=True):
            self.fail("Windows", "would not move " + match)
            self.progress("Windows", "FAILED")
            return
        self.placed.add(win.hwnd)
        self.sequence.add(win.exe.lower())
        self.log("place %s %s at %s,%s %sx%s (%s)" % (
            match, cell, x, y, width, height, win.title or win.exe))
        self.progress("Windows", "OK")
        if match.lower() == "steam" and self.cold_steam:
            self.settle_steam(win, x, y, width, height)

    def settle_steam(self, main, x, y, width, height):
        """Wait for a cold Steam start to finish its extra windows.

        Steam opens its main window first, then its own windows such as
        "Friends List" and "Special Offers". Keep the main window in its
        cell and send the extra windows to the taskbar so they do not land on
        the grid.
        """
        want = (int(x), int(y), int(x + width), int(y + height))
        end = time.time() + STEAM_SETTLE_SECONDS
        while time.time() < end:
            for win in list_windows():
                if win.exe.lower() != STEAM_EXE:
                    continue
                if win.cls.lower() in SHELL_CLASSES or not win.title:
                    continue
                if win.title.lower() == "steam":
                    if win.hwnd != main.hwnd:
                        main = win
                    rect = window_rect(win.hwnd)
                    if not (rect and all(abs(rect[i] - want[i]) <= 2
                                         for i in range(4))):
                        move_window(win, x, y, width, height, verify=True)
                    self.placed.add(win.hwnd)
                    continue
                self.placed.add(win.hwnd)
                if not user32.IsIconic(win.hwnd):
                    if user32.ShowWindow(win.hwnd, SW_MINIMIZE):
                        self.log("minimise Steam window: " + win.title)
            time.sleep(0.4)
        self.placed.add(main.hwnd)

    def do_minimise(self, step):
        """Minimise every matching window, so none of them gets cascaded.

        A SteamVR minimise also covers every SteamVR helper program, and
        keeps sweeping for a few seconds because a helper can show up after
        the main window. PNG Tuber Animator gets a shorter sweep for its late
        avatar windows. Every other app gets one pass: every app has a wait
        step before its minimise, so the window is already there, and an app
        with no window (the Virtual Desktop tray icon) passes at once.
        """
        needle = step.command[0].lower()
        steamvr = needle == "vrmonitor" or "steamvr" in needle
        if steamvr:
            settle = STEAMVR_SETTLE_SECONDS
        elif "pngtuber" in needle:
            settle = PNGTUBER_SETTLE_SECONDS
        else:
            settle = 0
        seen = set()
        done = 0
        end = time.time() + settle
        while True:
            for win in list_windows():
                if win.cls.lower() in SHELL_CLASSES:
                    continue
                if steamvr:
                    if not is_steamvr(win):
                        continue
                elif needle not in win.title.lower() \
                        and needle not in win.exe.lower():
                    continue
                # Keep it out of the cascade even if the minimise call fails.
                self.placed.add(win.hwnd)
                self.minimised.add(win.exe.lower())
                self.sequence.add(win.exe.lower())
                iconic = bool(user32.IsIconic(win.hwnd))
                if iconic or user32.ShowWindow(win.hwnd, SW_MINIMIZE):
                    if win.hwnd not in seen:
                        seen.add(win.hwnd)
                        done += 1
                        self.log("minimise " + (win.title or win.exe))
            if not settle or time.time() >= end:
                break
            time.sleep(0.4)
        if steamvr:
            # A helper that opens after this step still stays out of the cascade.
            self.minimised.update(STEAMVR_EXES)
        # Nothing to minimise is not a failure: the window is already out of
        # the way, or that app is not open on this run.
        if not done:
            self.log("nothing to minimise: " + step.command[0])
        self.progress("Windows", "OK")

    def do_cascade(self):
        wa_x, wa_y, wa_w, wa_h = work_area()
        width = wa_w // 2
        height = wa_h // 2
        windows = cascade_list(os.getpid(), self.sequence, self.placed,
                               self.minimised, self.before)
        count = len(windows)
        if count == 0:
            self.log("cascade: no other windows")
            self.progress("Windows", "OK")
            return
        step = (wa_w - width) // count
        room = (wa_h - height) // count
        if room < step:
            step = room
        if step > 160:
            step = 160
        if step < 40:
            step = 40
        ok = True
        for index, win in enumerate(windows):
            offset = index * step
            if move_window(win, wa_x + offset, wa_y + offset, width, height):
                self.log("cascade %s at %s,%s" % (win.exe or win.title,
                                                  wa_x + offset, wa_y + offset))
            else:
                self.fail("Windows", "cascade of " + (win.exe or win.title))
                ok = False
        self.progress("Windows", "OK" if ok else "FAILED")


# --------------------------------------------------------------------------
# Check mode
# --------------------------------------------------------------------------

def describe(step):
    """Return (label, detail, ok) for the check table."""
    if step.kind == "pause":
        return "-", "wait %ss" % step.pause, True
    if step.kind == "wait_for":
        return "wait", "wait for the " + step.command[0] + " window", True
    if step.kind == "skip":
        return "skip", step.command[0] + " stays where it is", True
    if step.kind == "place":
        return step.label, ("put " + step.command[0] + " in the " + step.label
                            + " cell" + (" (new window only)"
                                         if step.fresh else "")), True
    if step.kind == "minimise":
        return "minimise", step.command[0], True
    if step.kind == "arrange_windows":
        return "-", "arrange Discord and OBS in a 2x2 grid", True
    if step.kind == "cascade_windows":
        return "-", "cascade the windows from this list only", True
    if step.kind == "start_obs":
        kind, target = resolve(step.command)
        if kind is None:
            return "OBS", "start_obs " + " ".join(step.command), False
        return "OBS", "open and wait for the window", True
    kind, target = resolve(step.command)
    detail = " ".join(step.command)
    if kind == "startfile":
        detail += "  (opens the link)"
    elif kind == "run" and target and target.lower() != step.command[0].lower():
        detail += "  (" + target + ")"
    if step.kind == "launch_once":
        detail += "  [skip if " + step.process + " runs]"
    return step.label, detail, kind is not None


def do_check(conf, steps, errors):
    print("List: " + conf)
    failed = []
    for step in steps:
        label, detail, ok = describe(step)
        print("%-20s %s%s" % (label, detail, "" if ok else "  MISSING"))
        if not ok:
            failed.append(label + ": " + " ".join(step.command))
    for number, message in errors:
        print("line %-13d %s" % (number, message))
        failed.append("line %d: %s" % (number, message))
    print("")
    if failed:
        print("Failed: " + ", ".join(failed))
        return 1
    print("All commands found.")
    return 0


# --------------------------------------------------------------------------
# The window part
# --------------------------------------------------------------------------

def failure_text(runner):
    lines = ["These steps failed:"]
    for item in runner.failed:
        lines.append("- " + item)
    lines.append("")
    lines.append("List: " + runner.conf)
    lines.append("Log:  " + runner.log_path)
    lines.append("")
    lines.append("Fix the list, then start StreamGo again.")
    return "\n".join(lines)


def open_hub():
    if P.FROZEN:
        args = [sys.executable]
    else:
        if not os.path.isfile(P.HUB):
            message_box("The profile hub is missing. Run install.ps1 again.",
                        0x30)
            return
        args = [pythonw(), P.HUB]
    try:
        subprocess.Popen(args, close_fds=True,
                         creationflags=DETACHED_PROCESS | CREATE_NO_WINDOW)
    except OSError as exc:
        message_box("Cannot open the hub: " + str(exc), 0x30)


BG = "#0f172a"
PANEL = "#1f2937"
TEXT = "#f8fafc"
MUTED = "#94a3b8"
ACCENT = "#0a84ff"
GREEN = "#33ff33"
RED = "#ff5555"


def run_gui(conf, steps):
    import tkinter as tk

    root = tk.Tk()
    root.withdraw()
    root.title("StreamGo")
    if os.path.isfile(P.ICON):
        try:
            icon = tk.PhotoImage(file=P.ICON)
            root.iconphoto(True, icon)
        except tk.TclError:
            pass

    # Progress box: black background, green text, one line per app.
    box = tk.Toplevel(root)
    box.title("StreamGo")
    box.configure(bg="black")

    def stop_now():
        # Closing the progress box stops the run and closes StreamGo at once.
        # Apps that are already open stay open.
        root.destroy()

    box.protocol("WM_DELETE_WINDOW", stop_now)
    box.resizable(False, False)
    box.attributes("-topmost", True)
    width, height = 480, 320
    screen_w = root.winfo_screenwidth()
    screen_h = root.winfo_screenheight()
    box.geometry("%dx%d+%d+%d" % (width, height, max(0, screen_w - width - 30),
                                  max(0, screen_h - height - 60)))
    text = tk.Text(box, bg="black", fg=GREEN, bd=0, highlightthickness=2,
                   highlightbackground=GREEN, font=("Consolas", 12, "bold"),
                   padx=16, pady=12, wrap="none")
    text.pack(fill="both", expand=True)
    text.tag_configure("green", foreground=GREEN)
    text.tag_configure("red", foreground=RED)
    text.tag_configure("dim", foreground="#1f8f1f")
    text.insert("end", "STREAMGO\n", "green")
    text.insert("end", "-" * 30 + "\n", "dim")
    text.insert("end", "WAITING FOR APPS...\n", "dim")
    text.config(state="disabled")

    def add_line(name, status):
        text.config(state="normal")
        if name == "__first__":
            text.delete("1.0", "end")
            text.insert("end", "STREAMGO\n", "green")
            text.insert("end", "-" * 30 + "\n", "dim")
        text.insert("end", "%-22s" % name.upper(),
                    "green" if status == "OK" else "red")
        text.insert("end", status + "\n", "green" if status == "OK" else "red")
        text.config(state="disabled")
        box.update_idletasks()

    def centre(window, w, h):
        window.update_idletasks()
        x = max(0, (window.winfo_screenwidth() - w) // 2)
        y = max(0, (window.winfo_screenheight() - h) // 2)
        window.geometry("%dx%d+%d+%d" % (w, h, x, y))

    def dialog(title_text, body, buttons):
        """buttons is a list of (label, value). Returns the chosen value."""
        win = tk.Toplevel(root)
        win.title("StreamGo")
        win.configure(bg=BG)
        win.attributes("-topmost", True)
        chosen = {"value": buttons[0][1] if buttons else None}

        def close_dialog():
            chosen["value"] = None
            win.destroy()

        win.protocol("WM_DELETE_WINDOW", close_dialog)
        tk.Label(win, text=title_text, bg=BG, fg=TEXT,
                 font=("Segoe UI", 16, "bold"), wraplength=460,
                 justify="center").pack(padx=30, pady=(26, 10))
        if body:
            tk.Label(win, text=body, bg=BG, fg=MUTED, font=("Segoe UI", 10),
                     wraplength=460, justify="center").pack(padx=30, pady=(0, 14))
        row = tk.Frame(win, bg=BG)
        row.pack(pady=(4, 22))
        for label, value in buttons:
            def pick(v=value):
                chosen["value"] = v
                win.destroy()
            tk.Button(row, text=label, command=pick, bg=PANEL, fg=TEXT,
                      activebackground=ACCENT, activeforeground="white",
                      relief="flat", bd=0, padx=20, pady=8,
                      font=("Segoe UI", 11)).pack(side="left", padx=8)
        centre(win, 520, 220)
        win.grab_set()
        win.wait_window()
        return chosen["value"]

    def farewell_message(message):
        """Show the last words, eat them away in squares, then close.

        There is no button. The message sits for 4 seconds, then random
        little squares turn transparent until it is gone about 3 seconds
        later. The window closes and StreamGo exits.
        """
        win = tk.Toplevel(root)
        win.title("StreamGo")
        win.overrideredirect(True)
        win.attributes("-topmost", True)
        width, height = 520, 220
        key = "#010203"
        canvas = tk.Canvas(win, width=width, height=height, bg=BG,
                           highlightthickness=0, bd=0)
        canvas.pack(fill="both", expand=True)
        canvas.create_text(width // 2, height // 2, text=message, fill=TEXT,
                           width=width - 60, justify="center", anchor="center",
                           font=("Segoe UI", 16, "bold"))
        try:
            win.attributes("-transparentcolor", key)
            hole = key
        except tk.TclError:
            # No transparent colour on this system: erase with the panel
            # colour instead, so the squares still eat the message away.
            hole = BG
        win.protocol("WM_DELETE_WINDOW", win.destroy)
        centre(win, width, height)
        cell = 8
        cols = (width + cell - 1) // cell
        rows = (height + cell - 1) // cell
        cells = [(c * cell, r * cell) for r in range(rows)
                 for c in range(cols)]
        random.shuffle(cells)
        ticks = max(1, 3000 // 40)
        per_tick = max(1, (len(cells) + ticks - 1) // ticks)
        next_cell = 0

        def eat():
            nonlocal next_cell
            if not win.winfo_exists():
                return
            stop = min(len(cells), next_cell + per_tick)
            for cx, cy in cells[next_cell:stop]:
                canvas.create_rectangle(cx, cy, cx + cell, cy + cell,
                                        outline=hole, fill=hole)
            next_cell = stop
            if next_cell < len(cells):
                win.after(40, eat)
            else:
                win.after(250, win.destroy)

        win.after(4000, eat)
        win.wait_window()

    def failure_window(message):
        win = tk.Toplevel(root)
        win.title("StreamGo")
        win.configure(bg=BG)
        win.attributes("-topmost", True)
        frame = tk.Frame(win, bg=BG)
        frame.pack(fill="both", expand=True, padx=14, pady=14)
        scroll = tk.Scrollbar(frame)
        scroll.pack(side="right", fill="y")
        area = tk.Text(frame, wrap="word", yscrollcommand=scroll.set, bg=PANEL,
                       fg=TEXT, relief="flat", font=("Segoe UI", 10),
                       padx=12, pady=10)
        area.pack(side="left", fill="both", expand=True)
        scroll.config(command=area.yview)
        area.insert("1.0", message)
        area.config(state="disabled")
        tk.Button(win, text="Close", command=win.destroy, bg=PANEL, fg=TEXT,
                  activebackground=ACCENT, activeforeground="white",
                  relief="flat", bd=0, padx=22, pady=8,
                  font=("Segoe UI", 10)).pack(pady=(0, 14))
        centre(win, 620, 420)
        win.grab_set()
        win.wait_window()

    events = queue.Queue()
    runner = Runner(conf, steps, lambda name, status: events.put((name, status)))

    def work():
        try:
            runner.run()
        except Exception as exc:
            runner.failed.append("StreamGo error: " + str(exc))
        finally:
            events.put(("__DONE__", ""))

    threading.Thread(target=work, daemon=True).start()

    state = {"done": False, "lines": 0}

    def poll():
        while True:
            try:
                name, status = events.get_nowait()
            except queue.Empty:
                break
            if name == "__DONE__":
                state["done"] = True
                continue
            if state["lines"] == 0:
                add_line("__first__", status)
            state["lines"] += 1
            add_line(name, status)
        if not state["done"]:
            root.after(120, poll)
            return
        box.destroy()
        if runner.failed:
            failure_window(failure_text(runner))
        else:
            announce(P.READY_TEXT)
            choice = dialog(P.END_TEXT, "",
                            [(P.BYE_BUTTON, "bye"), (P.MORE_BUTTON, "more")])
            if choice == "bye":
                farewell_message(P.BYE_TEXT)
            elif choice == "more":
                open_hub()
        root.destroy()

    root.after(400, poll)
    root.mainloop()
    return 0 if not runner.failed else 1


def run_headless(conf, steps):
    """Used only when Tk is missing. Steps run, dialogs fall back to Windows."""
    runner = Runner(conf, steps)
    runner.run()
    if runner.failed:
        message_box(failure_text(runner), 0x30)
        return 1
    announce(P.READY_TEXT)
    answer = message_box(P.END_TEXT + "\n\nYes = " + P.BYE_BUTTON
                         + "\nNo = " + P.MORE_BUTTON, 0x04 | 0x40)
    if answer == 6:
        message_box(P.BYE_TEXT, 0x40)
    else:
        open_hub()
    return 0


# --------------------------------------------------------------------------

def usage():
    print("Usage: streamgo.py [--check] [--list NAME]")


def main(argv):
    check = False
    list_name = None
    index = 0
    while index < len(argv):
        arg = argv[index]
        if arg == "--check":
            check = True
        elif arg == "--list":
            index += 1
            if index >= len(argv):
                usage()
                return 2
            list_name = argv[index]
        elif arg in ("-h", "--help"):
            usage()
            return 0
        else:
            usage()
            return 2
        index += 1

    if list_name is not None:
        if not P.usable_name(list_name):
            print("Invalid list name: " + list_name, file=sys.stderr)
            print("Use letters, numbers, spaces, - or _. Do not start or end"
                  " with a space, and do not use a reserved Windows name"
                  " such as CON.", file=sys.stderr)
            return 2
        conf = os.path.join(P.LIST_DIR, list_name + ".conf")
    else:
        conf = P.CONFIG

    try:
        steps, errors = parse_list(conf)
    except ListError as exc:
        if check:
            print(str(exc), file=sys.stderr)
            return 1
        message_box(str(exc) + "\n\nFix the list, then start StreamGo again.",
                    0x30)
        return 1

    if check:
        return do_check(conf, steps, errors)

    if errors:
        text = "The list has a problem:\n"
        for number, message in errors:
            text += "\nline %d: %s" % (number, message)
        text += "\n\nList: " + conf + "\n\nFix the list, then start StreamGo again."
        message_box(text, 0x30)
        return 1

    try:
        import tkinter  # noqa: F401
    except Exception:
        return run_headless(conf, steps)
    return run_gui(conf, steps)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
