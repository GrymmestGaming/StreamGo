"""Profile lists, looks and app presets for the StreamGo editor.

The .conf file stays the one source of truth. The editor reads a list into
cards, changes the cards, and writes the list back in the same text format the
engine already reads. A profile's look (colour, symbol, picture) is a comment
line at the top of its list:

    # streamgo-style: {"color": "#1d4ed8", "icon": "vr"}
"""

import hashlib
import json
import os
import re
import shlex
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import paths as P

STYLE_PREFIX = "# streamgo-style:"
APP_STYLE_PREFIX = "# streamgo-app-style:"

CELLS = ("top-left", "top-right", "bottom-left", "bottom-right")
CELL_LABELS = {
    "top-left": "Top-left cell",
    "top-right": "Top-right cell",
    "bottom-left": "Bottom-left cell",
    "bottom-right": "Bottom-right cell",
}

ICON_NAMES = ("play", "vr", "monitor", "camera", "gamepad", "mic", "music",
              "star", "none")
ICON_LABELS = {
    "play": "Play",
    "vr": "VR headset",
    "monitor": "Monitor",
    "camera": "Camera",
    "gamepad": "Gamepad",
    "mic": "Microphone",
    "music": "Music",
    "star": "Star",
    "none": "Letter",
}

# Soft background textures for a profile's look. No key means a plain colour.
TEXTURE_KEYS = ("marble", "dunes", "ripples", "silk", "ink", "grain")
TEXTURE_LABELS = {
    "marble": "Marble",
    "dunes": "Dunes",
    "ripples": "Ripples",
    "silk": "Silk",
    "ink": "Ink cloud",
    "grain": "Grain",
}

# Calm, dark enough for white text on top.
COLOURS = (
    ("Blue", "#1d4ed8"),
    ("Indigo", "#4338ca"),
    ("Purple", "#7e22ce"),
    ("Pink", "#be185d"),
    ("Red", "#b91c1c"),
    ("Orange", "#c2410c"),
    ("Green", "#15803d"),
    ("Teal", "#0f766e"),
    ("Slate", "#334155"),
)
PICTURE_SIZE = 96

HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
CHANNEL_RE = re.compile(r"^[A-Za-z0-9_]{1,50}$")

# Presets shown in the "Add app" list. The tuple is
# (key, name, hint, default icon).
PRESETS = (
    ("obs", "OBS", "Starts OBS and waits for its window", "camera"),
    ("twitch", "Twitch stream manager",
     "Opens your stream manager in a new Chrome window, top-right", "monitor"),
    ("discord", "Discord", "Opens Discord in the bottom-left cell", "gamepad"),
    ("steam", "Steam", "Opens the Steam window in the top-left cell",
     "gamepad"),
    ("steamvr", "SteamVR", "Starts SteamVR and minimises it", "vr"),
    ("virtual-desktop", "Virtual Desktop Streamer",
     "Shows Virtual Desktop for 2 seconds, then minimises it", "vr"),
    ("pngtuber", "PNG Tuber Animator",
     "Opens PNG Tuber Animator and minimises it", "camera"),
    ("youtube", "YouTube", "Opens a YouTube page in your browser", "monitor"),
)
EXTRA_CHOICES = (
    ("website", "Website or link...", "Open any web address in your normal"
     " browser", "monitor"),
    ("website-chrome", "Website in Chrome...", "Open any web address in a new"
     " Chrome window", "monitor"),
    ("other", "Other program...", "Choose any program file on this PC", "play"),
)


class Card(object):
    """One line group in the list: an app, OBS, or a keep-where-it-is rule."""

    def __init__(self, kind="app", label="", command=None, once="", wait="",
                 pause=0, action="cascade", cell="", match="", fresh=False):
        self.kind = kind          # "app", "obs" or "keep"
        self.label = label
        self.command = list(command or [])
        self.once = once          # process name for launch_once, "" = always
        self.wait = wait          # word for wait_for, "" = none
        self.pause = pause        # seconds before the action or the next app
        self.action = action      # "cascade", "place" or "minimise"
        self.cell = cell          # grid cell when action is "place"
        self.match = match        # word used by place / minimise / skip
        self.fresh = fresh        # place ... new (only a window opened now)
        self.lead = []            # comment and blank lines just above it


class Profile(object):
    def __init__(self):
        self.header = []          # leading comment lines, kept as they are
        self.style = {}           # colour, texture, icon, icon colour, picture
        self.items = []           # Card objects in list order
        self.cascade = False
        self.cascade_lead = []    # comment lines just above cascade_windows
        self.footer = []          # comments at the very end of the file
        self.extras = []          # lines the editor does not understand


# --------------------------------------------------------------------------
# List text
# --------------------------------------------------------------------------

def split_line(line):
    """Split one list line the same way the engine does."""
    lex = shlex.shlex(line, posix=True)
    lex.whitespace_split = True
    lex.commenters = "#"
    lex.escape = ""
    return list(lex)


def quote_arg(token):
    """Quote one argument only when the list needs it."""
    if token == "" or any(ch.isspace() for ch in token) or "#" in token \
            or "://" in token or "\\" in token:
        return '"' + token + '"'
    return token


def quote_label(label):
    return '"' + label.replace('"', "'") + '"'


def is_valid_colour(value):
    return bool(HEX_RE.fullmatch(value or ""))


def clean_style(style):
    """Keep only known look values with sane contents."""
    out = {}
    if not isinstance(style, dict):
        return out
    colour = style.get("color")
    if isinstance(colour, str) and is_valid_colour(colour):
        out["color"] = colour.lower()
    icon = style.get("icon")
    if isinstance(icon, str) and icon in ICON_NAMES:
        out["icon"] = icon
    icon_colour = style.get("icon_color")
    if isinstance(icon_colour, str) and is_valid_colour(icon_colour):
        out["icon_color"] = icon_colour.lower()
    picture = style.get("picture")
    if isinstance(picture, str) and picture.strip():
        out["picture"] = picture.strip()
    texture = style.get("texture")
    if isinstance(texture, str) and texture in TEXTURE_KEYS:
        out["texture"] = texture
    return out


def _parse_style_line(line):
    text = line.strip()
    if not text.lower().startswith(STYLE_PREFIX):
        return None
    body = text[len(STYLE_PREFIX):].strip()
    try:
        return clean_style(json.loads(body))
    except ValueError:
        return {}


def _add_extra(profile, line):
    profile.extras.append(line.strip())


def parse_profile(path):
    """Read a list file into a Profile. Missing file raises OSError."""
    with open(path, encoding="utf-8-sig", errors="replace") as handle:
        raw_lines = handle.read().splitlines()

    profile = Profile()
    header = []
    pending = []
    seen_step = False
    last = None

    def split_leading():
        """Lines before the first step: file header, then the first card.

        The writer puts one blank line between the header and card comments.
        Lines after the last blank line stay with the first card, so its
        comments keep their owner when rows move.
        """
        last_blank = None
        for at, line in enumerate(pending):
            if not line.strip():
                last_blank = at
        if last_blank is None:
            header.extend(pending)
            del pending[:]
        else:
            header.extend(pending[:last_blank + 1])
            del pending[:last_blank + 1]

    def take(card):
        card.lead = list(pending)
        del pending[:]

    def extra(line):
        profile.extras.extend(pending)
        profile.extras.append(line)
        del pending[:]

    for raw in raw_lines:
        stripped = raw.strip()
        if stripped.lower().startswith(STYLE_PREFIX):
            style = _parse_style_line(stripped)
            if style:
                profile.style = style
            continue
        if not stripped or stripped.startswith("#"):
            pending.append(raw)
            continue
        if not seen_step:
            seen_step = True
            split_leading()
        line = stripped
        try:
            parts = split_line(line)
        except ValueError:
            parts = []
        if not parts:
            extra(line)
            last = None
            continue
        kind = parts[0].lower()
        if kind in ("launch", "launch_once"):
            if len(parts) < 3 or (kind == "launch_once" and len(parts) < 4):
                extra(line)
                last = None
                continue
            if kind == "launch_once":
                last = Card("app", parts[1], parts[3:], once=parts[2])
            else:
                last = Card("app", parts[1], parts[2:])
            take(last)
            profile.items.append(last)
        elif kind == "start_obs":
            if len(parts) < 2:
                extra(line)
                last = None
                continue
            last = Card("obs", "OBS", parts[1:])
            take(last)
            profile.items.append(last)
        elif kind == "wait_for":
            if len(parts) < 2:
                extra(line)
            elif last is not None and last.kind in ("app", "obs") \
                    and not last.wait:
                last.wait = parts[1]
            else:
                extra(line)
        elif kind == "pause":
            if len(parts) < 2 or not (parts[1].isascii()
                                      and parts[1].isdigit()):
                extra(line)
            elif last is not None and not last.pause:
                last.pause = int(parts[1])
            else:
                extra(line)
        elif kind == "place":
            if len(parts) >= 3 and parts[1].lower() in CELLS \
                    and [p.lower() for p in parts[3:]] in ([], ["new"]) \
                    and last is not None and last.kind in ("app", "obs") \
                    and last.action == "cascade":
                last.action = "place"
                last.cell = parts[1].lower()
                last.match = parts[2]
                last.fresh = len(parts) > 3
            else:
                extra(line)
        elif kind in ("minimise", "minimize"):
            if len(parts) >= 2 and last is not None \
                    and last.kind in ("app", "obs") \
                    and last.action == "cascade":
                last.action = "minimise"
                last.match = parts[1]
            else:
                extra(line)
        elif kind == "skip":
            if len(parts) >= 2:
                last = Card("keep", parts[1], match=parts[1])
                take(last)
                profile.items.append(last)
            else:
                extra(line)
            last = None
        elif kind == "arrange_windows":
            obs = None
            for card in profile.items:
                if card.kind == "obs" and card.action == "cascade":
                    obs = card
                    break
            if obs is not None and last is not None and last.kind == "app" \
                    and last.action == "cascade":
                obs.action = "place"
                obs.cell = "bottom-right"
                obs.match = "obs"
                last.action = "place"
                last.cell = "bottom-left"
                last.match = last.wait or last.label.lower()
            else:
                extra(line)
            last = None
        elif kind == "cascade_windows":
            profile.cascade = True
            profile.cascade_lead = list(pending)
            del pending[:]
            last = None
        else:
            extra(line)
            last = None
    profile.header = header
    profile.footer = pending
    return profile


def _use_arrange(items):
    """True when the default arrange_windows step fits this order."""
    obs_index = None
    discord_index = None
    for index, card in enumerate(items):
        if card.kind == "obs" and obs_index is None:
            obs_index = index
        if (discord_index is None and card.kind == "app"
                and card.action == "place" and card.cell == "bottom-left"
                and (card.once.lower() == "discord.exe"
                     or card.label.lower() == "discord")):
            discord_index = index
    if obs_index is None or discord_index is None:
        return False
    obs = items[obs_index]
    if obs.action != "place" or obs.cell != "bottom-right":
        return False
    return obs_index < discord_index


def text_from_profile(profile):
    """Write a Profile back as list text the engine reads."""
    lines = []
    header = list(profile.header)
    while header and not header[-1].strip():
        header.pop()
    lines.extend(header)
    style = clean_style(profile.style)
    if style:
        lines.append(STYLE_PREFIX + " " + json.dumps(style, sort_keys=True))
    if lines:
        lines.append("")

    items = profile.items
    arrange = _use_arrange(items)
    for index, card in enumerate(items):
        lead = list(card.lead)
        if index == 0:
            # The blank line below, or the one already after the header,
            # separates the first card's comments from the file header.
            while lead and not lead[0].strip():
                lead.pop(0)
        if index == 0 and not lines and lead:
            lines.append("")
        lines.extend(lead)
        if card.kind == "keep":
            lines.append("skip " + quote_arg(card.match or card.label))
            continue
        if card.kind == "obs":
            lines.append("start_obs "
                         + " ".join(quote_arg(part) for part in card.command))
            if arrange:
                continue
            _emit_action(lines, card, None)
            continue
        command = " ".join(quote_arg(part) for part in card.command)
        if card.once:
            lines.append("launch_once %s %s %s" % (
                quote_label(card.label), quote_arg(card.once), command))
        else:
            lines.append("launch %s %s" % (quote_label(card.label), command))
        if card.wait:
            lines.append("wait_for " + quote_arg(card.wait))
        if card.pause:
            lines.append("pause %d" % int(card.pause))
        if arrange and card.action == "place" and card.cell == "bottom-left" \
                and (card.once.lower() == "discord.exe"
                     or card.label.lower() == "discord"):
            lines.append("arrange_windows")
        else:
            _emit_action(lines, card, None)
    for line in profile.extras:
        lines.append(line)
    if profile.cascade:
        lines.extend(profile.cascade_lead)
        lines.append("cascade_windows")
    lines.extend(profile.footer)
    return "\n".join(lines) + "\n"


def _emit_action(lines, card, _unused):
    if card.action == "place" and card.cell in CELLS:
        match = card.match or card.wait or card.label.lower()
        text = "place %s %s" % (card.cell, quote_arg(match))
        if card.fresh:
            text += " new"
        lines.append(text)
    elif card.action == "minimise":
        match = card.match or card.wait or card.label.lower()
        lines.append("minimise " + quote_arg(match))


def save_profile(path, profile):
    text = text_from_profile(profile)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    return text


def style_for(path):
    """The look of one list file, {} when it cannot be read."""
    try:
        return parse_profile(path).style
    except OSError:
        return {}


def card_colour(card):
    """The custom icon colour of one app row, or "" when it has none."""
    for line in reversed(card.lead):
        text = line.strip()
        if text.lower().startswith(APP_STYLE_PREFIX):
            try:
                data = json.loads(text[len(APP_STYLE_PREFIX):].strip())
            except ValueError:
                return ""
            colour = data.get("color") if isinstance(data, dict) else None
            if isinstance(colour, str) and is_valid_colour(colour):
                return colour.lower()
    return ""


def set_card_colour(card, colour):
    """Set or clear the custom icon colour of one app row.

    The colour is kept as a comment line just above the app, so the engine
    ignores it and the rest of the list text stays as it is.
    """
    kept = [line for line in card.lead
            if not line.strip().lower().startswith(APP_STYLE_PREFIX)]
    if colour and is_valid_colour(colour):
        kept.insert(0, APP_STYLE_PREFIX + " "
                    + json.dumps({"color": colour.lower()}, sort_keys=True))
    card.lead = kept


# --------------------------------------------------------------------------
# App presets
# --------------------------------------------------------------------------

def find_obs_path():
    places = []
    for env in ("ProgramFiles(x86)", "ProgramFiles"):
        base = os.environ.get(env, "")
        if base:
            places.append(os.path.join(base, "obs-studio", "bin", "64bit",
                                       "obs64.exe"))
    for path in places:
        if os.path.isfile(path):
            return path
    return places[0] if places else "obs64.exe"


def find_chrome_path():
    places = []
    for env in ("ProgramFiles", "ProgramFiles(x86)"):
        base = os.environ.get(env, "")
        if base:
            places.append(os.path.join(base, "Google", "Chrome", "Application",
                                       "chrome.exe"))
    local = os.environ.get("LOCALAPPDATA", "")
    if local:
        places.append(os.path.join(local, "Google", "Chrome", "Application",
                                   "chrome.exe"))
    for path in places:
        if os.path.isfile(path):
            return path
    return "chrome.exe"


def find_vd_path():
    places = []
    for env in ("ProgramFiles", "ProgramFiles(x86)"):
        base = os.environ.get(env, "")
        if base:
            places.append(os.path.join(base, "Virtual Desktop Streamer",
                                       "VirtualDesktop.Streamer.exe"))
    for path in places:
        if os.path.isfile(path):
            return path
    return places[0] if places else "VirtualDesktop.Streamer.exe"


def find_pngtuber_path():
    """Where PNG Tuber Animator sits on this PC, or "" when it is not found."""
    local = os.environ.get("LOCALAPPDATA", "")
    places = []
    if local:
        programs = os.path.join(local, "Programs")
        places.append(os.path.join(programs, "pngtuber-studio",
                                   "PNGTuberAnimator.exe"))
        try:
            for entry in sorted(os.listdir(programs)):
                if "pngtuber" in entry.lower():
                    places.append(os.path.join(programs, entry,
                                               "PNGTuberAnimator.exe"))
        except OSError:
            pass
        places.append(os.path.join(local, "pngtuber-studio",
                                   "PNGTuberAnimator.exe"))
    for env in ("ProgramFiles", "ProgramFiles(x86)"):
        base = os.environ.get(env, "")
        if base:
            places.append(os.path.join(base, "PNGTuberAnimator",
                                       "PNGTuberAnimator.exe"))
    for path in places:
        if os.path.isfile(path):
            return path
    return ""


def twitch_url(channel):
    name = (channel or "").strip().lstrip("@")
    if not CHANNEL_RE.fullmatch(name):
        raise ValueError("Use only letters, numbers and _ in the channel"
                         " name.")
    return "https://dashboard.twitch.tv/u/" + name + "/stream-manager"


def clean_link(url):
    text = (url or "").strip()
    if not text:
        return ""
    if "://" not in text:
        text = "https://" + text
    return text


SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*://")
SITE_RE = re.compile(r"^[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+(:\d+)?([/?#].*)?$")
PROGRAM_EXTENSIONS = (".exe", ".bat", ".cmd", ".lnk", ".url", ".msi",
                      ".ps1")


def looks_like_link(text):
    """True for a web address or a link like steam://, not a program file."""
    value = (text or "").strip()
    if not value or any(ch.isspace() for ch in value):
        return False
    if SCHEME_RE.match(value):
        return True
    if SITE_RE.match(value):
        return not value.lower().endswith(PROGRAM_EXTENSIONS)
    return False


def link_label(url):
    """A short, friendly name for a link, used when the user gives none."""
    value = (url or "").strip()
    if value.lower().startswith("steam://"):
        return "Steam game"
    text = SCHEME_RE.sub("", value)
    if text.lower().startswith("www."):
        text = text[4:]
    head = text.split("/", 1)[0]
    if head and ("." in head or "@" in head):
        return head
    return text or "Website"


def link_card(url, label="", chrome=False):
    """A step that opens a web address, in Chrome or the normal browser."""
    address = clean_link(url)
    if chrome:
        command = [find_chrome_path(), "--new-window", address]
    else:
        command = ["start", address]
    name = (label or "").strip() or link_label(address)
    return Card("app", name, command, action="cascade")


def card_from_preset(key, channel="", url="", program=""):
    """Build one Card for a preset, with sensible places and timing."""
    if key == "obs":
        return Card("obs", "OBS", [program or find_obs_path()],
                    action="place", cell="bottom-right", match="obs")
    if key == "twitch":
        return Card("app", "Twitch stream manager",
                    [find_chrome_path(), "--new-window", twitch_url(channel)],
                    action="place", cell="top-right", match="twitch",
                    fresh=True)
    if key == "discord":
        return Card("app", "Discord", ["start", "discord://"],
                    once="Discord.exe", wait="discord", action="place",
                    cell="bottom-left", match="discord")
    if key == "steam":
        return Card("app", "Steam", ["start", "steam://open/main"],
                    wait="steam", action="place", cell="top-left",
                    match="steam")
    if key == "steamvr":
        return Card("app", "SteamVR",
                    ["start", "steam://rungameid/250820"],
                    once="vrmonitor.exe", wait="vrmonitor", action="minimise",
                    match="vrmonitor")
    if key == "virtual-desktop":
        path = program or find_vd_path()
        return Card("app", "Virtual Desktop", [path],
                    once=os.path.basename(path) or "VirtualDesktop.Streamer.exe",
                    wait="Virtual Desktop Streamer", pause=2,
                    action="minimise", match="VirtualDesktop.Streamer")
    if key == "pngtuber":
        path = program or find_pngtuber_path()
        name = os.path.basename(path)
        stem = os.path.splitext(name)[0].lower() or "pngtuber"
        return Card("app", "PNG Tuber Animator", [path],
                    once=name or "PNGTuberAnimator.exe", wait=stem,
                    action="minimise", match=stem)
    if key in ("youtube", "website", "website-chrome"):
        address = clean_link(url) or "https://www.youtube.com/"
        if key == "youtube":
            return link_card(address, "YouTube")
        return link_card(address, chrome=(key == "website-chrome"))
    raise ValueError("Unknown app preset: " + str(key))


def card_from_program(path):
    """A profile step for any program file the user picked."""
    name = os.path.basename(path)
    stem = os.path.splitext(name)[0]
    label = stem.replace("_", " ").strip() or name
    word = stem.lower()
    return Card("app", label, [path], once=name, wait=word, action="cascade",
                match="")


def app_icon_key(card):
    """Which preset picture fits one card: obs, twitch, ... or other."""
    if card.kind == "obs":
        return "obs"
    if card.kind == "keep":
        return "other"
    text = " ".join([card.label or ""] + list(card.command or [])).lower()
    once = (card.once or "").lower()
    names = (card.label or "").strip().lower()
    if once == "vrmonitor.exe" or "steamvr" in names \
            or "rungameid/250820" in text:
        return "steamvr"
    if once == "discord.exe" or "discord://" in text:
        return "discord"
    if "virtualdesktop" in text or "virtual desktop" in text:
        return "virtual-desktop"
    if "pngtuber" in text or "png tuber" in text:
        return "pngtuber"
    if names == "steam" or "steam://open/main" in text:
        return "steam"
    if "dashboard.twitch.tv" in text or "twitch" in names:
        return "twitch"
    if names == "youtube" or "youtu.be" in text or "youtube.com" in text:
        return "youtube"
    if "--new-window" in text or "chrome.exe" in text:
        return "website-chrome"
    if "://" in text or "www." in text:
        return "website"
    return "other"


# --------------------------------------------------------------------------
# Pictures
# --------------------------------------------------------------------------

def picture_key(name):
    base = "default" if name is None else name
    safe = "".join(ch if (ch.isalnum() or ch in "-_") else "_" for ch in base)
    digest = hashlib.md5(base.encode("utf-8")).hexdigest()[:6]
    return (safe or "profile") + "-" + digest


CONVERT_PS1 = r"""Add-Type -AssemblyName System.Drawing
$src = [System.Drawing.Image]::FromFile($env:SG_SRC)
try {
    $size = [int]$env:SG_SIZE
    $bmp = New-Object System.Drawing.Bitmap $size, $size
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::HighQualityBicubic
    $g.Clear([System.Drawing.Color]::Transparent)
    $scale = [Math]::Min($size / $src.Width, $size / $src.Height)
    $w = [int]($src.Width * $scale)
    $h = [int]($src.Height * $scale)
    $g.DrawImage($src, [int](($size - $w) / 2), [int](($size - $h) / 2), $w, $h)
    $bmp.Save($env:SG_DST, [System.Drawing.Imaging.ImageFormat]::Png)
    $g.Dispose()
    $bmp.Dispose()
} finally {
    $src.Dispose()
}
"""

PICTURE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".bmp", ".gif")


def install_picture(source, name):
    """Copy a picture into the app's icons folder as a small PNG.

    Returns the relative path to store in the style line.
    """
    if not os.path.isfile(source):
        raise ValueError("That picture file was not found.")
    ext = os.path.splitext(source)[1].lower()
    if ext not in PICTURE_EXTENSIONS:
        raise ValueError("Use a PNG, JPG, GIF or BMP picture.")
    os.makedirs(P.PICTURE_DIR, exist_ok=True)
    target = os.path.join(P.PICTURE_DIR, picture_key(name) + ".png")
    script = tempfile.NamedTemporaryFile("w", suffix=".ps1", delete=False,
                                         encoding="utf-8")
    script.write(CONVERT_PS1)
    script.close()
    env = dict(os.environ)
    env["SG_SRC"] = source
    env["SG_DST"] = target
    env["SG_SIZE"] = str(PICTURE_SIZE)
    try:
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
             "-File", script.name],
            env=env, capture_output=True, text=True, timeout=60,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        raise ValueError("The picture could not be read. Try a PNG or JPG"
                         " picture.")
    finally:
        try:
            os.remove(script.name)
        except OSError:
            pass
    if result.returncode != 0 or not os.path.isfile(target):
        raise ValueError("The picture could not be read. Try a PNG or JPG"
                         " picture.")
    return "icons/" + os.path.basename(target)
