"""Shared paths and exact words for StreamGo on Windows.

When StreamGo runs from the project folder, APP_DIR is the win folder, so you
can test without installing. When StreamGo is installed with install.ps1, APP_DIR
is %LOCALAPPDATA%\\StreamGo. In the standalone StreamGo.exe build, RES_DIR is
the folder that holds the packed picture and sound files, and APP_DIR is always
%LOCALAPPDATA%\\StreamGo for lists, logs and the copied program.
"""

import os
import re
import sys

FROZEN = bool(getattr(sys, "frozen", False))
if FROZEN:
    RES_DIR = getattr(sys, "_MEIPASS", os.path.dirname(
        os.path.abspath(sys.executable)))
    _local = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    APP_DIR = os.path.join(_local, "StreamGo")
else:
    RES_DIR = os.path.dirname(os.path.abspath(__file__))
    APP_DIR = RES_DIR

DATA_DIR = APP_DIR
LIST_DIR = os.path.join(DATA_DIR, "lists")
CONFIG = os.path.join(DATA_DIR, "streamgo.conf")
STARTER = os.path.join(RES_DIR, "streamgo.conf")
LOG = os.path.join(DATA_DIR, "streamgo.log")
MODE_FILE = os.path.join(DATA_DIR, "profile-mode")
PICTURE_DIR = os.path.join(DATA_DIR, "icons")
SYMBOL_DIR = os.path.join(RES_DIR, "icons", "symbols")
APP_ICON_DIR = os.path.join(RES_DIR, "icons", "apps")
BACKUP_DIR = os.path.join(os.path.expanduser("~"), "StreamGo Backups")

ENGINE = os.path.join(RES_DIR, "streamgo.py")
HUB = os.path.join(RES_DIR, "hub.py")
SHORTCUTS = os.path.join(RES_DIR, "shortcuts.ps1")
ICON = os.path.join(RES_DIR, "streamgo.png")
ICON_ICO = os.path.join(RES_DIR, "streamgo.ico")
GAMING_LOGO = os.path.join(RES_DIR, "grymmest-gaming.png")
MYEH_SOUND = os.path.join(RES_DIR, "myeh.wav")
MYEH_DAY = os.path.join(DATA_DIR, "myeh-day")
EXE = os.path.join(APP_DIR, "StreamGo.exe")

PROFILE_CAP = 8
NAME_RE = re.compile(r"^[A-Za-z0-9 _-]+$")

# Words that must not change.
READY_TEXT = "All required apps open and ready"
END_TEXT = "All done, have fun"
BYE_BUTTON = "Thanks, bye"
MORE_BUTTON = "Wait, there's more"
BYE_TEXT = "You're welcome, Have a great stream!!"


_BAD_NAMES = {"CON", "PRN", "AUX", "NUL"}
_BAD_NAMES.update("COM%d" % number for number in range(1, 10))
_BAD_NAMES.update("LPT%d" % number for number in range(1, 10))


def usable_name(name):
    """True when a profile name is allowed and safe as a Windows file name."""
    if not name or not NAME_RE.fullmatch(name):
        return False
    if name != name.strip():
        return False
    if name.upper() in _BAD_NAMES:
        return False
    return True


def profile_mode():
    """'menu' for the app menu only, 'both' for the app menu and the desktop."""
    try:
        with open(MODE_FILE, encoding="utf-8") as handle:
            saved = handle.read().strip()
    except OSError:
        return "both"
    return saved if saved in ("menu", "both") else "both"


def set_profile_mode(mode):
    if mode not in ("menu", "both"):
        raise ValueError("Unknown profile mode: " + mode)
    with open(MODE_FILE, "w", encoding="utf-8") as handle:
        handle.write(mode + "\n")
