#!/usr/bin/env python3
"""StreamGo profile hub for Windows.

A window with the profiles as square tiles. One click picks a tile and two
clicks start it. A tile can show a colour, a symbol or a picture. The Edit
profile window changes the look and the apps of a profile, so nobody has to
edit the list text by hand. Side actions check the list, show the log, open
the folders, and back up or restore the profile lists.

Built from SPEC.md. The Linux hub (streamgo-hub.py) is the style reference.
"""

import datetime
import glob
import math
import os
import struct
import subprocess
import sys
import winsound
import zipfile
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import paths as P
import profile as PR
import textures as TX

BG = "#0f172a"
SIDEBAR = "#111827"
PANEL = "#1f2937"
TEXT = "#f8fafc"
MUTED = "#94a3b8"
ACCENT = "#0a84ff"
BORDER = "#334155"
CREAM = "#fff9e8"
DANGER = "#ff6b6b"

# Windows fonts. The Linux hub used DejaVu Sans, which Windows does not have.
FONT_UI = "Segoe UI"
FONT_MONO = "Consolas"

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
DETACHED = (getattr(subprocess, "DETACHED_PROCESS", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))

TILE_SIZE = 108          # drawn area inside the tile frame
WHERE_CHOICES = ("With the other windows (stacked)",
                 "In a corner of the screen",
                 "On the taskbar (minimised)")
WHERE_KEYS = {WHERE_CHOICES[0]: "cascade", WHERE_CHOICES[1]: "place",
              WHERE_CHOICES[2]: "minimise"}
KEY_WHERE = dict((value, key) for key, value in WHERE_KEYS.items())
CORNER_KEYS = {"top-left corner": "top-left", "top-right corner": "top-right",
               "bottom-left corner": "bottom-left",
               "bottom-right corner": "bottom-right"}
ADD_HINT = ("Pick one from the list, or type to search."
            " You can also type or paste a web address.")


def hex_rgb(value):
    """A #rrggbb colour as (red, green, blue)."""
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))


def mix_colour(first, second, amount):
    """Blend two #rrggbb colours. 0 is first, 1 is second."""
    a = hex_rgb(first)
    b = hex_rgb(second)
    return "#%02x%02x%02x" % tuple(
        int(round(a[i] + (b[i] - a[i]) * amount)) for i in range(3))


def ink_on(colour):
    """Main text and muted text colours that read well on colour."""
    r, g, b = hex_rgb(colour)
    lum = (0.299 * r + 0.587 * g + 0.114 * b) / 255.0
    if lum > 0.62:
        return "#0f172a", "#334155"
    return TEXT, MUTED


def _python(console=True):
    """The python.exe or pythonw.exe next to the running interpreter."""
    exe = sys.executable or "python"
    folder, _ = os.path.split(exe)
    want = "python.exe" if console else "pythonw.exe"
    candidate = os.path.join(folder, want) if folder else want
    if os.path.isfile(candidate):
        return candidate
    return exe


def named_profiles():
    """Every list file in the lists folder. Bad names included.

    Sorted by name in the same order shortcuts.ps1 uses, so both pick the
    same first 8 profiles.
    """
    return sorted(glob.glob(os.path.join(P.LIST_DIR, "*.conf")),
                  key=os.path.basename)


def profiles():
    """Tiles as (label, name). name is None for the default list.

    A list file with a name that breaks the rule gets no tile.
    """
    items = []
    if os.path.isfile(P.CONFIG):
        items.append(("Default", None))
    for path in named_profiles():
        name = os.path.basename(path)[:-5]
        if P.usable_name(name):
            items.append((name, name))
    return items


def blocked_names():
    """List files that get no tile because the name breaks the rule."""
    return [os.path.basename(path)[:-5] for path in named_profiles()
            if not P.usable_name(os.path.basename(path)[:-5])]


def conf_path(name):
    """Path of one profile list. name None is the default list."""
    if name is None:
        return P.CONFIG
    return os.path.join(P.LIST_DIR, name + ".conf")


def start_profile(name):
    """Start one profile in its own process, without a console window."""
    if P.FROZEN:
        args = [sys.executable, "--engine"]
    else:
        if not os.path.isfile(P.ENGINE):
            raise FileNotFoundError("streamgo.py is missing in " + P.APP_DIR)
        args = [_python(console=False), P.ENGINE]
    if name is not None:
        args += ["--list", name]
    subprocess.Popen(args, cwd=P.APP_DIR, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=DETACHED, close_fds=True)


def refresh_shortcuts(main=False, target=None):
    """Rebuild the profile shortcuts. Returns (ok, detail)."""
    if not os.path.isfile(P.SHORTCUTS):
        return False, "The shortcut helper is missing: " + P.SHORTCUTS
    command = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
               "-File", P.SHORTCUTS]
    if P.FROZEN:
        exe = target or P.EXE
        if not os.path.isfile(exe):
            return False, ("StreamGo could not copy itself to " + P.EXE
                           + ". Shortcuts were not changed.")
        command += ["-Target", exe, "-ArgsPrefix", "--engine",
                    "-DataDir", P.DATA_DIR]
        if main:
            command += ["-MainShortcut"]
    try:
        result = subprocess.run(
            command, cwd=P.APP_DIR, capture_output=True, text=True,
            timeout=120, creationflags=NO_WINDOW)
    except Exception as exc:
        return False, str(exc)
    detail = (result.stdout + result.stderr).strip()
    if result.returncode != 0:
        return False, detail or "The shortcut helper failed."
    return True, detail


def check_text():
    """Output of the engine check, for the default list."""
    if P.FROZEN:
        import contextlib
        import io
        import streamgo
        try:
            steps, errors = streamgo.parse_list(P.CONFIG)
        except streamgo.ListError as exc:
            return str(exc)
        except Exception as exc:
            return "Could not run the check:\n" + str(exc)
        buffer = io.StringIO()
        try:
            with contextlib.redirect_stdout(buffer):
                streamgo.do_check(P.CONFIG, steps, errors)
        except Exception as exc:
            return "Could not run the check:\n" + str(exc)
        output = buffer.getvalue().strip()
        return output or "(the check printed nothing)"
    if not os.path.isfile(P.ENGINE):
        return "streamgo.py is missing in " + P.APP_DIR
    try:
        result = subprocess.run([_python(console=True), P.ENGINE, "--check"],
                                cwd=P.APP_DIR, capture_output=True, text=True,
                                timeout=120, creationflags=NO_WINDOW)
    except Exception as exc:
        return "Could not run the check:\n" + str(exc)
    output = (result.stdout + result.stderr).strip()
    return output or "(the check printed nothing)"


def backup_profiles(dest_dir=None):
    """One zip with the default list and every named list. Returns the path."""
    dest_dir = dest_dir or P.BACKUP_DIR
    files = []
    if os.path.isfile(P.CONFIG):
        files.append((P.CONFIG, "streamgo.conf"))
    for path in named_profiles():
        files.append((path, "lists/" + os.path.basename(path)))
    if not files:
        raise FileNotFoundError("There are no profiles to back up.")
    os.makedirs(dest_dir, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y-%m-%d-%H%M%S")
    target = os.path.join(dest_dir, "streamgo-profiles-" + stamp + ".zip")
    count = 2
    while os.path.exists(target):
        target = os.path.join(
            dest_dir, "streamgo-profiles-{}-{}.zip".format(stamp, count))
        count += 1
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for source, name in files:
            archive.write(source, name)
    return target


def restore_profiles(zip_path, make_backup=True):
    """Replace the default list and all named lists.

    Returns (files written, safety backup path, safety backup error).
    """
    with zipfile.ZipFile(zip_path) as archive:
        data = {}
        total = 0
        for info in archive.infolist():
            if info.is_dir():
                continue
            name = info.filename.replace("\\", "/")
            if name == "streamgo.conf":
                pass
            elif (name.startswith("lists/") and name.count("/") == 1
                  and name.endswith(".conf")
                  and len(name) > len("lists/.conf")):
                pass
            else:
                raise ValueError("This is not a StreamGo profile backup.")
            total += info.file_size
            if total > 1024 * 1024:
                raise ValueError("The backup is too large.")
            data[name] = archive.read(info)
    if "streamgo.conf" not in data:
        raise ValueError("This is not a StreamGo profile backup.")
    if len(data) > 200:
        raise ValueError("The backup has too many files.")

    safety = None
    safety_error = ""
    if make_backup:
        try:
            safety = backup_profiles()
        except Exception as exc:
            safety_error = str(exc)

    os.makedirs(P.LIST_DIR, exist_ok=True)
    for old in named_profiles():
        os.remove(old)
    for name, content in data.items():
        if name == "streamgo.conf":
            target = P.CONFIG
        else:
            target = os.path.join(P.LIST_DIR, name[len("lists/"):])
        with open(target, "wb") as handle:
            handle.write(content)
    return len(data), safety, safety_error


def create_profile(name):
    """Copy the default list to a new named list. Returns the new path."""
    if not P.usable_name(name):
        raise ValueError("Use letters, numbers, spaces, - or _ only.")
    if not os.path.isfile(P.CONFIG):
        raise FileNotFoundError("The default list is missing.")
    target = os.path.join(P.LIST_DIR, name + ".conf")
    if os.path.exists(target):
        raise FileExistsError("A profile called " + name + " already exists.")
    if len(named_profiles()) >= P.PROFILE_CAP:
        raise ValueError("Only " + str(P.PROFILE_CAP)
                         + " named profiles are allowed. Delete a list file,"
                         " then try again.")
    os.makedirs(P.LIST_DIR, exist_ok=True)
    with open(P.CONFIG, "rb") as source, open(target, "wb") as handle:
        handle.write(source.read())
    return target


def open_path(path):
    """Open a file or folder with the Windows default program."""
    if not path or not os.path.exists(path):
        return False
    try:
        os.startfile(path)  # noqa: S606 - Windows shell open
    except OSError:
        return False
    return True


def draw_logo(canvas):
    canvas.create_rectangle(10, 10, 140, 140, fill=CREAM,
                            outline=ACCENT, width=8)
    canvas.create_line(75, 48, 52, 18, fill=ACCENT, width=7,
                       capstyle="round")
    canvas.create_line(75, 48, 98, 18, fill=ACCENT, width=7,
                       capstyle="round")
    canvas.create_oval(64, 36, 86, 60, fill=ACCENT, outline=ACCENT)
    canvas.create_rectangle(28, 56, 122, 112, outline=ACCENT, width=7)
    canvas.create_rectangle(42, 68, 108, 100, outline=ACCENT, width=4)
    canvas.create_line(48, 112, 36, 134, fill=ACCENT, width=7,
                       capstyle="round")
    canvas.create_line(102, 112, 114, 134, fill=ACCENT, width=7,
                       capstyle="round")
    canvas.create_text(75, 84, text="GO!", fill=ACCENT,
                       font=(FONT_UI, 19, "bold"))


def draw_symbol(canvas, name, cx, cy, s, colour):
    """Draw one simple tile symbol. s is about half its width."""
    w = max(2, int(round(s * 0.16)))
    if name == "play":
        canvas.create_polygon(cx - s * 0.55, cy - s * 0.8,
                              cx - s * 0.55, cy + s * 0.8,
                              cx + s * 0.85, cy, fill=colour, outline=colour)
    elif name == "vr":
        canvas.create_line(cx - s * 1.12, cy - s * 0.42, cx - s,
                           cy - s * 0.12, fill=colour, width=w)
        canvas.create_line(cx + s * 1.12, cy - s * 0.42, cx + s,
                           cy - s * 0.12, fill=colour, width=w)
        canvas.create_rectangle(cx - s, cy - s * 0.5, cx + s, cy + s * 0.5,
                                outline=colour, width=w)
        canvas.create_oval(cx - s * 0.82, cy - s * 0.26, cx - s * 0.2,
                           cy + s * 0.26, outline=colour, width=w)
        canvas.create_oval(cx + s * 0.2, cy - s * 0.26, cx + s * 0.82,
                           cy + s * 0.26, outline=colour, width=w)
    elif name == "monitor":
        canvas.create_rectangle(cx - s, cy - s * 0.9, cx + s, cy + s * 0.35,
                                outline=colour, width=w)
        canvas.create_line(cx, cy + s * 0.35, cx, cy + s * 0.78,
                           fill=colour, width=w)
        canvas.create_line(cx - s * 0.55, cy + s * 0.84, cx + s * 0.55,
                           cy + s * 0.84, fill=colour, width=w)
    elif name == "camera":
        canvas.create_rectangle(cx - s, cy - s * 0.85, cx + s, cy + s * 0.4,
                                outline=colour, width=w)
        canvas.create_oval(cx - s * 0.42, cy - s * 0.52, cx + s * 0.42,
                           cy + s * 0.06, outline=colour, width=w)
        canvas.create_line(cx - s * 0.42, cy + s * 0.4, cx - s * 0.62,
                           cy + s * 0.86, fill=colour, width=w)
        canvas.create_line(cx + s * 0.42, cy + s * 0.4, cx + s * 0.62,
                           cy + s * 0.86, fill=colour, width=w)
        canvas.create_line(cx - s * 0.9, cy + s * 0.88, cx + s * 0.9,
                           cy + s * 0.88, fill=colour, width=w)
    elif name == "gamepad":
        canvas.create_polygon(cx - s * 0.95, cy - s * 0.52,
                              cx + s * 0.95, cy - s * 0.52,
                              cx + s * 1.0, cy + s * 0.5,
                              cx + s * 0.55, cy + s * 0.55,
                              cx + s * 0.35, cy + s * 0.15,
                              cx - s * 0.35, cy + s * 0.15,
                              cx - s * 0.55, cy + s * 0.55,
                              cx - s * 1.0, cy + s * 0.5,
                              smooth=True, outline=colour, width=w)
        canvas.create_line(cx - s * 0.58, cy - s * 0.2, cx - s * 0.16,
                           cy - s * 0.2, fill=colour, width=w)
        canvas.create_line(cx - s * 0.37, cy - s * 0.41, cx - s * 0.37,
                           cy + s * 0.01, fill=colour, width=w)
        canvas.create_oval(cx + s * 0.22, cy - s * 0.32, cx + s * 0.42,
                           cy - s * 0.12, fill=colour, outline=colour)
        canvas.create_oval(cx + s * 0.55, cy - s * 0.1, cx + s * 0.75,
                           cy + s * 0.1, fill=colour, outline=colour)
    elif name == "mic":
        canvas.create_oval(cx - s * 0.32, cy - s * 0.95, cx + s * 0.32,
                           cy + s * 0.2, outline=colour, width=w)
        canvas.create_arc(cx - s * 0.65, cy - s * 0.35, cx + s * 0.65,
                          cy + s * 0.55, start=180, extent=180, style="arc",
                          outline=colour, width=w)
        canvas.create_line(cx, cy + s * 0.55, cx, cy + s * 0.85,
                           fill=colour, width=w)
        canvas.create_line(cx - s * 0.4, cy + s * 0.86, cx + s * 0.4,
                           cy + s * 0.86, fill=colour, width=w)
    elif name == "music":
        canvas.create_line(cx - s * 0.55, cy + s * 0.35, cx - s * 0.55,
                           cy - s * 0.7, fill=colour, width=w)
        canvas.create_line(cx + s * 0.55, cy + s * 0.2, cx + s * 0.55,
                           cy - s * 0.85, fill=colour, width=w)
        canvas.create_line(cx - s * 0.55, cy - s * 0.7, cx + s * 0.55,
                           cy - s * 0.85, fill=colour, width=w)
        canvas.create_line(cx - s * 0.55, cy - s * 0.42, cx + s * 0.55,
                           cy - s * 0.57, fill=colour, width=w)
        canvas.create_oval(cx - s * 0.95, cy + s * 0.25, cx - s * 0.45,
                           cy + s * 0.6, fill=colour, outline=colour)
        canvas.create_oval(cx + s * 0.15, cy + s * 0.1, cx + s * 0.65,
                           cy + s * 0.45, fill=colour, outline=colour)
    elif name == "star":
        points = []
        for step in range(10):
            radius = s * (0.95 if step % 2 == 0 else 0.42)
            angle = -math.pi / 2 + step * math.pi / 5
            points.extend([cx + radius * math.cos(angle),
                           cy + radius * math.sin(angle)])
        canvas.create_polygon(points, fill=colour, outline=colour)


def main():
    import tkinter as tk
    from tkinter import colorchooser, filedialog, messagebox, simpledialog
    from tkinter import font as tkfont
    from tkinter import ttk

    root = tk.Tk()
    root.title("StreamGo")
    root.geometry("860x430")
    root.minsize(620, 400)
    root.configure(bg=BG)

    def scaled_photo(path, target):
        """A PNG picture scaled to about target pixels, or None if missing."""
        if not os.path.isfile(path):
            return None
        try:
            raw = tk.PhotoImage(file=path)
        except tk.TclError:
            return None
        factor = max(1, int(round(
            max(raw.width(), raw.height()) / float(target))))
        return raw.subsample(factor) if factor > 1 else raw

    # The StreamGo logo sits at the top of the sidebar. The Grymmest Gaming
    # logo sits in the bottom-right corner of the window.
    logo_image = scaled_photo(P.ICON, 92)
    if logo_image is not None:
        root.iconphoto(True, logo_image)
    gaming_logo = scaled_photo(P.GAMING_LOGO, 100)

    root.iconname("StreamGo")

    ttk_style = ttk.Style(root)
    try:
        ttk_style.theme_use("clam")
    except tk.TclError:
        pass
    ttk_style.configure("TCombobox", fieldbackground=PANEL,
                        background=SIDEBAR, foreground=TEXT, arrowcolor=TEXT,
                        bordercolor=BORDER, lightcolor=PANEL,
                        darkcolor=PANEL)
    ttk_style.map("TCombobox",
                  fieldbackground=[("readonly", PANEL), ("disabled", BG)],
                  foreground=[("readonly", TEXT), ("disabled", MUTED)],
                  selectbackground=[("readonly", PANEL)],
                  selectforeground=[("readonly", TEXT)],
                  arrowcolor=[("disabled", MUTED), ("", TEXT)])
    root.option_add("*TCombobox*Listbox.background", PANEL)
    root.option_add("*TCombobox*Listbox.foreground", TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
    root.option_add("*TCombobox*Listbox.selectForeground", "white")

    def center_dialog(dlg, parent):
        """Put a dialog in the middle of the window that owns it."""
        dlg.update_idletasks()
        width = dlg.winfo_reqwidth()
        height = dlg.winfo_reqheight()
        x = parent.winfo_rootx() + max(0, (parent.winfo_width() - width) // 2)
        y = parent.winfo_rooty() + max(0, (parent.winfo_height() - height) // 3)
        dlg.geometry("+%d+%d" % (max(0, x), max(0, y)))

    icon_cache = {}

    def load_icon(path, target):
        """One shipped PNG icon scaled to about target pixels, kept in memory.

        Returns None when the file is missing or cannot be read, so the
        caller can fall back to a drawn symbol.
        """
        key = (path, target)
        if key not in icon_cache:
            icon_cache[key] = scaled_photo(path, target)
        return icon_cache[key]

    def symbol_icon(name, target):
        """The shipped picture for one tile symbol, or None."""
        return load_icon(os.path.join(P.SYMBOL_DIR, name + ".png"), target)

    def symbol_icon_coloured(name, target, colour, backdrop=PANEL):
        """The tile symbol in white, or in its custom colour when it has one."""
        path = os.path.join(P.SYMBOL_DIR, name + ".png")
        if colour and PR.is_valid_colour(colour):
            return tinted_icon(path, target, colour, backdrop)
        return load_icon(path, target)

    def app_icon(key, target):
        """The shipped picture for one app preset, or None."""
        return load_icon(os.path.join(P.APP_ICON_DIR, key + ".png"), target)

    png_alpha_cache = {}

    def png_alpha(path):
        """Width, height and shade map of one RGBA PNG, from the file.

        The shipped white icons keep their soft shading in the alpha
        channel. The value for each pixel is alpha times brightness, 0-255.
        """
        found = png_alpha_cache.get(path)
        if found is not None:
            return found
        with open(path, "rb") as handle:
            data = handle.read()
        if data[:8] != b"\x89PNG\r\n\x1a\n":
            raise ValueError("not a PNG")
        at = 8
        width = height = depth = kind = interlace = None
        blocks = []
        while at + 8 <= len(data):
            length, tag = struct.unpack(">I4s", data[at:at + 8])
            body = data[at + 8:at + 8 + length]
            at += 12 + length
            if tag == b"IHDR":
                (width, height, depth, kind, _comp, _filt,
                 interlace) = struct.unpack(">IIBBBBB", body)
            elif tag == b"IDAT":
                blocks.append(body)
            elif tag == b"IEND":
                break
        if depth != 8 or kind != 6 or interlace != 0:
            raise ValueError("unsupported PNG")
        raw = zlib.decompress(b"".join(blocks))
        stride = width * 4
        prev = bytearray(stride)
        shade = [0] * (width * height)
        pos = 0
        out = 0
        for _y in range(height):
            ftype = raw[pos]
            pos += 1
            line = bytearray(raw[pos:pos + stride])
            pos += stride
            if ftype == 1:
                for i in range(4, stride):
                    line[i] = (line[i] + line[i - 4]) & 255
            elif ftype == 2:
                for i in range(stride):
                    line[i] = (line[i] + prev[i]) & 255
            elif ftype == 3:
                for i in range(stride):
                    left = line[i - 4] if i >= 4 else 0
                    line[i] = (line[i] + ((left + prev[i]) >> 1)) & 255
            elif ftype == 4:
                for i in range(stride):
                    a = line[i - 4] if i >= 4 else 0
                    b = prev[i]
                    c = prev[i - 4] if i >= 4 else 0
                    p = a + b - c
                    pa = abs(p - a)
                    pb = abs(p - b)
                    pc = abs(p - c)
                    if pa <= pb and pa <= pc:
                        pr = a
                    elif pb <= pc:
                        pr = b
                    else:
                        pr = c
                    line[i] = (line[i] + pr) & 255
            for x in range(width):
                j = x * 4
                a = line[j + 3]
                if a:
                    lum = (line[j] * 299 + line[j + 1] * 587
                           + line[j + 2] * 114) // 1000
                    shade[out] = (a * lum + 127) // 255
                out += 1
            prev = line
        result = (width, height, shade)
        png_alpha_cache[path] = result
        return result

    def tinted_icon(path, target, colour, backdrop=PANEL):
        """The white icon picture recoloured to colour, or None.

        The picture is scaled by area averaging and blended into the
        backdrop colour, so the edges stay smooth and the soft shading
        of the icon stays visible.
        """
        key = (path, target, colour, backdrop)
        if key in icon_cache:
            return icon_cache[key]
        try:
            width, height, shade = png_alpha(path)
        except (OSError, ValueError, struct.error, zlib.error):
            return None
        if target < 2 or width < 1 or height < 1:
            return None
        scale = float(max(width, height)) / float(target)
        out_w = max(1, int(round(width / scale)))
        out_h = max(1, int(round(height / scale)))
        cr, cg, cb = hex_rgb(colour)
        br, bg, bb = hex_rgb(backdrop)
        rows = []
        clear = []
        for ty in range(out_h):
            sy0 = int(ty * height / float(out_h))
            sy1 = min(height, max(sy0 + 1, int(math.ceil(
                (ty + 1) * height / float(out_h)))))
            cells = []
            for tx in range(out_w):
                sx0 = int(tx * width / float(out_w))
                sx1 = min(width, max(sx0 + 1, int(math.ceil(
                    (tx + 1) * width / float(out_w)))))
                total = 0
                count = (sy1 - sy0) * (sx1 - sx0)
                for sy in range(sy0, sy1):
                    base = sy * width
                    for sx in range(sx0, sx1):
                        total += shade[base + sx]
                cover = total / float(count * 255) if count else 0.0
                if cover <= 0.0:
                    clear.append((tx, ty))
                    cells.append("#000000")
                    continue
                cells.append("#%02x%02x%02x" % (
                    int(round(br + (cr - br) * cover)),
                    int(round(bg + (cg - bg) * cover)),
                    int(round(bb + (cb - bb) * cover))))
            rows.append("{" + " ".join(cells) + "}")
        out = tk.PhotoImage(width=out_w, height=out_h)
        out.put(" ".join(rows))
        for px, py in clear:
            out.transparency_set(px, py, True)
        if len(icon_cache) >= 256:
            icon_cache.pop(next(iter(icon_cache)))
        icon_cache[key] = out
        return out

    def app_icon_coloured(key, target, colour, backdrop=PANEL):
        """The app icon in white, or in its custom colour when it has one."""
        path = os.path.join(P.APP_ICON_DIR, key + ".png")
        if colour and PR.is_valid_colour(colour):
            return tinted_icon(path, target, colour, backdrop)
        return load_icon(path, target)

    texture_cache = {}

    def textured_photo(key, colour, width, height, darken=0.0):
        """A soft texture tinted onto colour, or None when it cannot be made."""
        if (key not in PR.TEXTURE_KEYS or not PR.is_valid_colour(colour)
                or width < 2 or height < 2):
            return None
        cache_key = (key, colour, width, height, darken)
        found = texture_cache.get(cache_key)
        if found is not None:
            return found
        try:
            rows = TX.rows_for(key, colour, width, height, darken)
        except Exception:
            return None
        image = tk.PhotoImage(width=width, height=height)
        image.put(" ".join(rows))
        if len(texture_cache) >= 16:
            texture_cache.pop(next(iter(texture_cache)))
        texture_cache[cache_key] = image
        return image

    def paint_tile(canvas, size, label, style, images):
        """Draw one square tile: colour, then picture or symbol, then name."""
        canvas.delete("all")
        style = style or {}
        colour = style.get("color", "")
        texture = style.get("texture", "")
        if not isinstance(texture, str) or texture not in PR.TEXTURE_KEYS:
            texture = ""
        if PR.is_valid_colour(colour):
            bg = colour
            fg, label_fg = ink_on(colour)
        else:
            bg = PANEL
            fg = ACCENT
            label_fg = TEXT
        backdrop = None
        if texture:
            backdrop = textured_photo(texture, bg, size, size, darken=0.08)
        if backdrop is not None:
            images.append(backdrop)
            canvas.create_image(0, 0, anchor="nw", image=backdrop)
        else:
            canvas.create_rectangle(0, 0, size, size, fill=bg, outline=bg)
        cx = size / 2.0
        icon_cy = size * 0.37
        drew = False
        picture = style.get("picture", "")
        if picture:
            path = picture if os.path.isabs(picture) else os.path.join(
                P.APP_DIR, picture)
            if os.path.isfile(path):
                try:
                    image = tk.PhotoImage(file=path)
                    target = int(size * 0.56)
                    factor = max(1, (max(image.width(), image.height())
                                     + target - 1) // target)
                    if factor > 1:
                        image = image.subsample(factor)
                    images.append(image)
                    canvas.create_image(cx, size * 0.38, image=image)
                    drew = True
                except tk.TclError:
                    drew = False
        if not drew:
            icon = style.get("icon", "play")
            icon_colour = style.get("icon_color")
            if not isinstance(icon_colour, str) or not PR.is_valid_colour(
                    icon_colour):
                icon_colour = ""
            if icon == "none":
                letter = (label or "?")[:1].upper()
                canvas.create_text(cx, icon_cy, text=letter,
                                   fill=icon_colour or fg,
                                   font=(FONT_UI, max(12, int(size * 0.26)),
                                         "bold"))
            else:
                if icon_colour:
                    image = symbol_icon_coloured(
                        icon, max(16, int(size * 0.62)), icon_colour, bg)
                else:
                    image = symbol_icon(icon, max(16, int(size * 0.62)))
                if image is not None:
                    canvas.create_image(cx, icon_cy, image=image)
                else:
                    draw_symbol(canvas, icon, cx, icon_cy, size * 0.28,
                                icon_colour or fg)
        canvas.create_text(cx, size * 0.84, text=label, fill=label_fg,
                           width=size - 16, anchor="center", justify="center",
                           font=(FONT_UI, max(9, int(round(size * 0.06))),
                                 "bold"))

    def small_button(parent, text, command, accent=False):
        return tk.Button(
            parent, text=text, command=command,
            bg=ACCENT if accent else PANEL,
            fg="white" if accent else TEXT,
            activebackground=ACCENT, activeforeground="white",
            relief="flat", bd=0, highlightthickness=0, padx=10, pady=4,
            font=(FONT_UI, 9), cursor="hand2")

    def make_entry(parent, variable, width=38):
        return tk.Entry(parent, textvariable=variable, width=width, bg=PANEL,
                        fg=TEXT, insertbackground=TEXT, relief="flat",
                        font=(FONT_UI, 10))

    side = tk.Frame(root, bg=SIDEBAR)
    side.pack(side="left", fill="y")
    # A zero-height spacer holds the sidebar at one width while the sidebar
    # still reports the height of its menu to the window.
    tk.Frame(side, width=220, height=0, bg=SIDEBAR).pack()

    # The main area is one canvas, so a soft texture can sit behind the
    # title, the tiles and the logo.
    stage = tk.Canvas(root, bg=BG, bd=0, highlightthickness=0,
                      width=463, height=400)
    stage.pack(side="left", fill="both", expand=True)

    def played_today():
        """True when the logo sound already played on this calendar day."""
        today = datetime.date.today().isoformat()
        try:
            with open(P.MYEH_DAY, encoding="utf-8") as handle:
                return handle.read().strip() == today
        except OSError:
            return False

    logo_holder = {"item": None, "over": False}

    def myeh_cursor():
        """A hand until today's click is used, then the normal mouse."""
        if not os.path.isfile(P.MYEH_SOUND):
            return ""
        return "" if played_today() else "hand2"

    def apply_logo_cursor():
        over = logo_holder["over"] and logo_holder["item"] is not None
        want = myeh_cursor() if over else ""
        if str(stage.cget("cursor")) != want:
            stage.config(cursor=want)

    def sync_logo_cursor(_event=None):
        apply_logo_cursor()

    def stage_motion(event):
        item = logo_holder["item"]
        over = False
        if item is not None:
            box = stage.bbox(item)
            if (box and box[0] <= event.x <= box[2]
                    and box[1] <= event.y <= box[3]):
                over = True
        if over != logo_holder["over"]:
            logo_holder["over"] = over
            apply_logo_cursor()

    def stage_leave(_event=None):
        if logo_holder["over"]:
            logo_holder["over"] = False
            apply_logo_cursor()

    stage.bind("<Motion>", stage_motion)
    stage.bind("<Leave>", stage_leave)

    def watch_logo_cursor():
        sync_logo_cursor()
        root.after(30000, watch_logo_cursor)

    def play_myeh(_event=None):
        """Click action for the logo: play the sound once per calendar day.

        The day it last played is saved as a date, so it comes back at
        midnight instead of 24 hours after the click. Nothing is shown on
        screen, so the Easter egg is not given away. After the click the
        pointer goes back to the normal mouse until the next day.
        """
        if played_today():
            return
        if not os.path.isfile(P.MYEH_SOUND):
            return
        try:
            winsound.PlaySound(P.MYEH_SOUND,
                               winsound.SND_FILENAME | winsound.SND_ASYNC)
        except RuntimeError:
            return
        today = datetime.date.today().isoformat()
        try:
            with open(P.MYEH_DAY, "w", encoding="utf-8") as handle:
                handle.write(today + "\n")
        except OSError:
            pass
        sync_logo_cursor()

    if logo_image is not None:
        tk.Label(side, image=logo_image, bg=SIDEBAR).pack(pady=(12, 2))
    elif gaming_logo is None:
        canvas = tk.Canvas(side, width=150, height=150, bg=SIDEBAR,
                           highlightthickness=0)
        canvas.pack(pady=(12, 2))
        draw_logo(canvas)

    tk.Label(side, text="StreamGo", bg=SIDEBAR, fg=TEXT,
             font=(FONT_UI, 16, "bold")).pack()
    tk.Label(side, text="Profile launcher", bg=SIDEBAR, fg=MUTED,
             font=(FONT_UI, 8)).pack(pady=(0, 4))

    SUB_TEXT = ("Click once to pick a profile, twice to start it."
                " Right-click a tile to edit it.")
    sub_font = tkfont.Font(family=FONT_UI, size=10)
    sub_width = sub_font.measure(SUB_TEXT) + 56

    TILES_X = 28
    TILES_Y = 98
    # One tile cell: the tile, its focus border, and the gaps on both sides.
    TILE_STEP = TILE_SIZE + 6 + 2 * 3 + 2 * 8

    note_items = []

    title_item = stage.create_text(28, 18, text="Profiles (lazy button)",
                                   anchor="nw", fill=TEXT,
                                   font=(FONT_UI, 20, "bold"))
    sub_item = stage.create_text(28, 57, text=SUB_TEXT, anchor="nw",
                                 fill=MUTED, font=(FONT_UI, 10))

    # The Grymmest Gaming logo sits in the bottom-right corner.
    if gaming_logo is not None:
        logo_holder["item"] = stage.create_image(
            0, 0, image=gaming_logo, anchor="se", tags=("logo",))
        stage.tag_bind("logo", "<Button-1>", play_myeh)

    # The soft texture of the picked profile, behind everything else.
    main_tex = {"item": None, "image": None, "key": None, "colour": None,
                "size": (0, 0)}
    resize_job = {"id": None}

    def show_stage_texture():
        """Show the picked profile's texture, or clear it for a plain look."""
        if main_tex["item"] is not None:
            stage.delete(main_tex["item"])
            main_tex["item"] = None
            main_tex["image"] = None
            main_tex["size"] = (0, 0)
        key = main_tex["key"]
        colour = main_tex["colour"]
        if not key or not colour:
            return
        width = stage.winfo_width()
        height = stage.winfo_height()
        if width < 20 or height < 20:
            return
        image = textured_photo(key, colour, width, height)
        if image is None:
            return
        main_tex["image"] = image
        main_tex["item"] = stage.create_image(0, 0, anchor="nw", image=image)
        stage.tag_lower(main_tex["item"])
        main_tex["size"] = (width, height)

    def texture_after_resize():
        resize_job["id"] = None
        show_stage_texture()

    def stage_configure(event):
        if logo_holder["item"] is not None:
            stage.coords(logo_holder["item"], event.width - 22,
                         event.height - 14)
        if main_tex["key"] is None:
            return
        if (event.width, event.height) == main_tex["size"]:
            return
        if resize_job["id"] is not None:
            root.after_cancel(resize_job["id"])
        resize_job["id"] = root.after(120, texture_after_resize)

    stage.bind("<Configure>", stage_configure)

    status = tk.Label(side, text="", bg=SIDEBAR, fg=MUTED,
                      font=(FONT_UI, 8), anchor="w", wraplength=176,
                      justify="left")
    status.pack(side="bottom", fill="x", padx=20, pady=(2, 10))

    def say(text):
        status.config(text=text)

    def change_mode():
        mode = mode_var.get()
        try:
            P.set_profile_mode(mode)
        except Exception as exc:
            messagebox.showerror("StreamGo", "Cannot save the setting:\n"
                                 + str(exc))
            mode_var.set(P.profile_mode())
            return
        ok, detail = refresh_shortcuts()
        if ok:
            say("Shortcuts refreshed.")
        else:
            say("Shortcuts not refreshed: " + detail)

    def start(name):
        try:
            start_profile(name)
        except Exception as exc:
            messagebox.showerror("StreamGo", str(exc))
            return
        root.destroy()

    # The tile with the box round it. Enter starts it, so a profile is two
    # key presses away: the app in the Start menu, then Enter.
    tiles = []
    tile_images = []
    selected = {"index": 0}

    def select(index):
        if not tiles:
            return
        index = max(0, min(index, len(tiles) - 1))
        selected["index"] = index
        style = PR.style_for(conf_path(tiles[index][2]))
        colour = style.get("color", "")
        styled = PR.is_valid_colour(colour)
        main_bg = colour if styled else BG
        ink, muted_ink = ink_on(main_bg)
        stage.config(bg=main_bg)
        stage.itemconfigure(title_item, fill=ink)
        stage.itemconfigure(sub_item, fill=muted_ink)
        for item in note_items:
            stage.itemconfigure(item, fill=muted_ink)
        texture = style.get("texture", "")
        if not isinstance(texture, str) or texture not in PR.TEXTURE_KEYS:
            texture = ""
        main_tex["key"] = texture or None
        main_tex["colour"] = main_bg if texture else None
        show_stage_texture()
        picked = ACCENT if not styled else mix_colour(
            main_bg, "#ffffff", 0.8)
        other = BORDER if not styled else mix_colour(
            main_bg, "#ffffff", 0.25)
        for at, (cell, _widget, _name) in enumerate(tiles):
            border = picked if at == index else other
            cell.config(bg=main_bg, highlightbackground=border,
                        highlightcolor=border)
        tiles[index][1].focus_set()

    def pick(index):
        """One click picks a tile. A second click starts it."""
        select(index)
        return "break"

    def go(name):
        start(name)
        return "break"

    def on_a_tile():
        try:
            focus = root.focus_get()
        except KeyError:
            return True
        if focus is None:
            return True
        return focus in [widget for _cell, widget, _name in tiles]

    def start_selected(_event=None):
        if tiles and on_a_tile():
            start(tiles[selected["index"]][2])
        return "break"

    def move_selection(step):
        if tiles:
            select(selected["index"] + step)
        return "break"

    def card_summary(card):
        if card.kind == "keep":
            return "Leaves this window exactly where it is"
        bits = []
        if card.kind == "obs":
            bits.append("Starts OBS")
        elif card.once:
            bits.append("Opens, or brings back if already open")
        else:
            bits.append("Opens")
        if card.wait:
            bits.append("waits for its window")
        if card.pause:
            bits.append("waits %d seconds" % card.pause)
        if card.action == "place":
            corner = PR.CELL_LABELS.get(card.cell, card.cell).lower()
            corner = corner.replace(" cell", "")
            bits.append("goes to the " + corner + " corner"
                        + (" (new window only)" if card.fresh else ""))
        elif card.action == "minimise":
            bits.append("goes to the taskbar")
        else:
            bits.append("lands in the stack")
        return " - ".join(bits)

    def edit_profile(name):
        """The profile editor: look, then apps in order, then save."""
        title = "Default" if name is None else name
        path = conf_path(name)
        if not os.path.isfile(path):
            messagebox.showerror("StreamGo",
                                 "That profile list is missing:\n" + path)
            return
        try:
            model = PR.parse_profile(path)
        except Exception as exc:
            messagebox.showerror("StreamGo",
                                 "Cannot read this profile:\n" + str(exc))
            return
        style = dict(model.style)
        editor_hooks = {"apply": None}

        win = tk.Toplevel(root)
        win.title("Edit profile - " + title)
        screen_w = win.winfo_screenwidth()
        screen_h = win.winfo_screenheight()
        fit_w = min(960, max(640, screen_w - 40))
        fit_h = min(840, max(560, screen_h - 80))
        win.geometry("%dx%d" % (fit_w, fit_h))
        win.minsize(min(900, fit_w), min(640, fit_h))
        win.configure(bg=BG)
        win.transient(root)

        # ----- Look: colour, texture, symbol or picture -----
        # One canvas fills the editor window, so the profile colour and
        # texture cover the whole menu, not only the app list.
        ed_bg = tk.Canvas(win, bg=BG, bd=0, highlightthickness=0)
        ed_bg.pack(fill="both", expand=True)

        PAD = 24
        PREVIEW_X, PREVIEW_Y = PAD, 40
        CTRL_X = PREVIEW_X + 128 + 18
        SWATCH_X = CTRL_X + 72
        ROWS_Y = 256

        editor_tex = {"item": None, "image": None, "job": None,
                      "content_bottom": 0}
        ed_tex = {"image": None, "job": None}
        look_tex_images = []
        symbol_images = []

        BG_ROLES = {BG: "bg", PANEL: "panel", SIDEBAR: "side",
                    BORDER: "line"}
        FG_ROLES = {TEXT: "text", MUTED: "muted"}
        OPT_ROLES = (("background", BG_ROLES), ("foreground", FG_ROLES),
                     ("activebackground", BG_ROLES),
                     ("activeforeground", FG_ROLES),
                     ("insertbackground", FG_ROLES),
                     ("selectcolor", BG_ROLES))

        def editor_palette():
            colour = style.get("color") if PR.is_valid_colour(
                style.get("color", "")) else None
            if not colour:
                return {"bg": BG, "panel": PANEL, "side": SIDEBAR,
                        "line": BORDER, "text": TEXT, "muted": MUTED}
            main_text, muted = ink_on(colour)
            return {"bg": colour,
                    "panel": mix_colour(colour, "#ffffff", 0.08),
                    "side": mix_colour(colour, "#000000", 0.16),
                    "line": mix_colour(colour, "#ffffff", 0.24),
                    "text": main_text, "muted": muted}

        def restyle(widget, pal):
            roles = getattr(widget, "_sg_roles", None)
            if roles is None:
                roles = {}
                try:
                    widget._sg_roles = roles
                except Exception:
                    pass
            for option, table in OPT_ROLES:
                try:
                    value = str(widget.cget(option)).lower()
                except Exception:
                    continue
                if option not in roles:
                    role = table.get(value)
                    if role is None:
                        continue
                    roles[option] = role
                try:
                    widget.configure({option: pal[roles[option]]})
                except Exception:
                    pass
            for child in widget.winfo_children():
                restyle(child, pal)

        def ed_label(x, y, text, size=10, muted=False, bold=False):
            font = (FONT_UI, size, "bold") if bold else (FONT_UI, size)
            tags = ("edlabel",) + (("muted",) if muted else ("text",))
            return ed_bg.create_text(x, y, text=text, anchor="w",
                                     fill=MUTED if muted else TEXT,
                                     font=font, tags=tags)

        ed_label(PAD, 16, "LOOK", size=8, muted=True, bold=True)

        preview_images = []
        preview_canvas = tk.Canvas(ed_bg, width=128, height=128, bg=BG,
                                   bd=0, highlightthickness=0)
        ed_bg.create_window(PREVIEW_X, PREVIEW_Y, anchor="nw",
                            window=preview_canvas)

        def repaint():
            preview_images.clear()
            paint_tile(preview_canvas, 128, title, style, preview_images)
            hook = editor_hooks.get("apply")
            if hook is not None:
                hook()

        def set_colour(value):
            if value is None:
                style.pop("color", None)
            else:
                style["color"] = value.lower()
            repaint()

        def set_icon(key):
            style["icon"] = key
            style.pop("picture", None)
            repaint()

        def choose_picture():
            source = filedialog.askopenfilename(
                parent=win, title="Choose a profile picture",
                filetypes=[("Pictures", "*.png *.jpg *.jpeg *.gif *.bmp"),
                           ("All files", "*.*")])
            if not source:
                return
            try:
                style["picture"] = PR.install_picture(source, name)
            except Exception as exc:
                messagebox.showerror(
                    "StreamGo",
                    str(exc) or "The picture could not be read.", parent=win)
                return
            repaint()

        def remove_picture():
            style.pop("picture", None)
            repaint()

        # Colour row.
        ed_label(CTRL_X, 54, "Colour")
        swatches = []

        def add_swatch(value):
            x = SWATCH_X + len(swatches) * 30
            rect = ed_bg.create_rectangle(x, 42, x + 24, 66,
                                          fill=value or PANEL,
                                          outline=BORDER, width=2)
            if value is None:
                ed_bg.create_line(x + 5, 62, x + 19, 46, fill=MUTED,
                                  width=2)
            ed_bg.tag_bind(rect, "<Button-1>",
                           lambda _event, v=value: set_colour(v))
            swatches.append((rect, value))

        add_swatch(None)
        for _name, hex_value in PR.COLOURS:
            add_swatch(hex_value)

        def more_colours():
            _rgb, chosen = colorchooser.askcolor(
                color=style.get("color", "#1d4ed8"), parent=win,
                title="Pick a tile colour")
            if chosen and PR.is_valid_colour(chosen):
                set_colour(chosen)

        btn_more = small_button(ed_bg, "More...", more_colours)
        ed_bg.create_window(SWATCH_X + 10 * 30 + 6, 40, anchor="nw",
                            window=btn_more)

        # Texture row: a soft background pattern over the profile colour.
        ed_label(CTRL_X, 100, "Texture")
        texture_picks = []

        def set_texture(key):
            if key is None:
                style.pop("texture", None)
            else:
                style["texture"] = key
            repaint()

        def draw_texture_swatches(colour, texture, pal):
            ed_bg.delete("texpick")
            del look_tex_images[:]
            keys = [None] + list(PR.TEXTURE_KEYS)
            for index, key in enumerate(keys):
                x = SWATCH_X + index * 58
                y = 84
                tag = "texpick_" + str(index)
                image = None
                if key is not None:
                    image = textured_photo(key, colour or PANEL, 52, 34)
                if image is not None:
                    look_tex_images.append(image)
                    ed_bg.create_image(x, y, anchor="nw", image=image,
                                       tags=("texpick", tag))
                else:
                    ed_bg.create_rectangle(
                        x, y, x + 52, y + 34,
                        fill=colour or pal["panel"], outline=pal["line"],
                        width=1, tags=("texpick", tag))
                if key is None:
                    ed_bg.create_line(x + 6, y + 28, x + 46, y + 6,
                                      fill=pal["muted"], width=2,
                                      tags=("texpick", tag))
                active = (key or "") == texture
                ed_bg.create_rectangle(
                    x - 3, y - 3, x + 55, y + 37, fill="",
                    outline=ACCENT if active else pal["line"], width=2,
                    tags=("texpick", tag))
                ed_bg.tag_bind(tag, "<Button-1>",
                               lambda _event, k=key: set_texture(k))

        # Symbol row.
        ed_label(CTRL_X, 141, "Symbol")
        symbol_picks = []

        def draw_symbol_icons(icon_colour, pal):
            ed_bg.delete("symicon")
            del symbol_images[:]
            for _index, icon_key in enumerate(PR.ICON_NAMES):
                x = SWATCH_X + _index * 40
                y = 124
                tag = "sympick_" + str(_index)
                if icon_key == "none":
                    ed_bg.create_text(x + 17, y + 17, text="A",
                                      fill=icon_colour or pal["text"],
                                      font=(FONT_UI, 13, "bold"),
                                      tags=("sympick", tag, "symicon"))
                    continue
                if icon_colour:
                    image = symbol_icon_coloured(icon_key, 32, icon_colour,
                                                 pal["panel"])
                else:
                    image = symbol_icon(icon_key, 32)
                if image is not None:
                    symbol_images.append(image)
                    ed_bg.create_image(x + 17, y + 17, image=image,
                                       tags=("sympick", tag, "symicon"))
                else:
                    ed_bg.create_text(x + 17, y + 17, text="?",
                                      fill=icon_colour or pal["text"],
                                      font=(FONT_UI, 13, "bold"),
                                      tags=("sympick", tag, "symicon"))

        for _index, icon_key in enumerate(PR.ICON_NAMES):
            x = SWATCH_X + _index * 40
            y = 124
            tag = "sympick_" + str(_index)
            rect = ed_bg.create_rectangle(
                x, y, x + 34, y + 34, fill=PANEL, outline=BORDER, width=2,
                tags=("sympick", tag, "symbox"))
            ed_bg.tag_bind(tag, "<Button-1>",
                           lambda _event, k=icon_key: set_icon(k))
            symbol_picks.append((rect, icon_key))

        def choose_icon_colour():
            current = style.get("icon_color")
            if not isinstance(current, str) or not PR.is_valid_colour(current):
                current = ""
            icon_key = style.get("icon", "play")
            dlg = tk.Toplevel(win)
            dlg.title("Profile icon colour")
            dlg.configure(bg=BG)
            dlg.transient(win)
            dlg.resizable(False, False)
            tk.Label(dlg, text="Icon colour", bg=BG, fg=TEXT,
                     font=(FONT_UI, 11, "bold"), anchor="w").pack(
                         fill="x", padx=20, pady=(16, 2))
            tk.Label(dlg, text="Pick a colour for this profile's icon."
                     " Default uses white, so it reads on the tile.",
                     bg=BG, fg=MUTED, font=(FONT_UI, 9), anchor="w").pack(
                         fill="x", padx=20, pady=(0, 8))
            picks_box = tk.Frame(dlg, bg=BG)
            picks_box.pack(padx=20, pady=(0, 4))
            dlg_images = []

            def apply_choice(value):
                if value and PR.is_valid_colour(value):
                    style["icon_color"] = value.lower()
                else:
                    style.pop("icon_color", None)
                dlg.destroy()
                repaint()

            picks = [("Default", None)] + [
                (name, value) for name, value in PR.COLOURS]
            for at, (name, value) in enumerate(picks):
                at_row, at_col = divmod(at, 5)
                frame = tk.Frame(picks_box, bg=BG, highlightthickness=2,
                                 highlightbackground=(
                                     ACCENT if (value or "") == current
                                     else BORDER))
                frame.grid(row=at_row, column=at_col, padx=4, pady=4)
                cv = tk.Canvas(frame, width=40, height=40, bg=PANEL, bd=0,
                               highlightthickness=0, cursor="hand2")
                cv.pack(padx=1, pady=1)
                tint = value or ""
                if icon_key == "none":
                    cv.create_text(20, 20, text="A", fill=tint or TEXT,
                                   font=(FONT_UI, 15, "bold"))
                else:
                    if tint:
                        image = symbol_icon_coloured(icon_key, 30, tint,
                                                     PANEL)
                    else:
                        image = symbol_icon(icon_key, 30)
                    if image is not None:
                        dlg_images.append(image)
                        cv.create_image(20, 20, image=image)
                    elif tint:
                        cv.create_rectangle(10, 10, 30, 30, fill=tint,
                                            outline=tint)
                    else:
                        cv.create_rectangle(10, 10, 30, 30, fill=TEXT,
                                            outline=TEXT)
                cv.bind("<Button-1>", lambda _event, v=value: apply_choice(v))

            def more():
                _rgb, chosen = colorchooser.askcolor(
                    color=current or "#ffffff", parent=dlg,
                    title="Pick an icon colour")
                if chosen and PR.is_valid_colour(chosen):
                    apply_choice(chosen.lower())

            buttons = tk.Frame(dlg, bg=BG)
            buttons.pack(fill="x", padx=20, pady=(8, 16))
            small_button(buttons, "More colours...", more).pack(side="left")
            small_button(buttons, "Cancel", dlg.destroy).pack(side="right")
            center_dialog(dlg, win)

        btn_icon_colour = small_button(ed_bg, "Icon colour...",
                                       choose_icon_colour)
        ed_bg.create_window(SWATCH_X + 9 * 40 + 8, 128, anchor="nw",
                            window=btn_icon_colour)

        # Picture row.
        ed_label(CTRL_X, 183, "Picture")
        btn_pic = small_button(ed_bg, "Choose picture...", choose_picture)
        ed_bg.create_window(SWATCH_X, 168, anchor="nw", window=btn_pic)
        btn_rem = small_button(ed_bg, "Remove picture", remove_picture)
        btn_pic.update_idletasks()
        pic2_x = SWATCH_X + btn_pic.winfo_reqwidth() + 8
        ed_bg.create_window(pic2_x, 168, anchor="nw", window=btn_rem)
        btn_rem.update_idletasks()
        ed_bg.create_text(pic2_x + btn_rem.winfo_reqwidth() + 10, 182,
                          text="PNG, JPG, GIF or BMP", anchor="w", fill=MUTED,
                          font=(FONT_UI, 9), tags=("edlabel", "muted"))

        # ----- Apps in order -----
        ed_label(PAD, 216, "APPS, IN THE ORDER THEY OPEN", size=8, muted=True,
                 bold=True)
        ed_label(PAD, 234, "Each app starts after the one above its window"
                 " is ready.", size=9, muted=True)

        rows_canvas = tk.Canvas(ed_bg, bg=BG, highlightthickness=0,
                                width=600, height=300)
        scroll = tk.Scrollbar(ed_bg, orient="vertical",
                              command=rows_canvas.yview)
        rows_canvas.configure(yscrollcommand=scroll.set)
        rows_item = ed_bg.create_window(PAD, ROWS_Y, anchor="nw",
                                        window=rows_canvas, width=600,
                                        height=300)
        scroll_item = ed_bg.create_window(PAD + 602, ROWS_Y, anchor="nw",
                                          window=scroll, height=300)

        MARGIN = 14
        ROW_GAP = 10

        def editor_colour():
            if PR.is_valid_colour(style.get("color", "")):
                return style.get("color")
            return None

        def editor_texture():
            texture = style.get("texture", "")
            if not isinstance(texture, str) or texture not in PR.TEXTURE_KEYS:
                return ""
            return texture

        def draw_editor_background():
            for item in ed_bg.find_withtag("edbg"):
                ed_bg.delete(item)
            ed_tex["image"] = None
            texture = editor_texture()
            if not texture:
                return
            width = ed_bg.winfo_width()
            height = ed_bg.winfo_height()
            if width < 10 or height < 10:
                return
            pal = editor_palette()
            image = textured_photo(texture, pal["bg"], width, height)
            if image is None:
                return
            ed_tex["image"] = image
            item = ed_bg.create_image(0, 0, anchor="nw", image=image,
                                      tags=("edbg",))
            ed_bg.tag_lower(item)

        def redraw_background_later():
            job = ed_tex["job"]
            if job is not None:
                try:
                    win.after_cancel(job)
                except Exception:
                    pass
            ed_tex["job"] = win.after(180, draw_editor_background)

        def set_scrollregion():
            width = rows_canvas.winfo_width()
            height = rows_canvas.winfo_height()
            if width < 10:
                width = 700
            if height < 10:
                height = 220
            bottom = max(height, editor_tex["content_bottom"])
            rows_canvas.configure(scrollregion=(0, 0, width, bottom))

        def draw_rows_texture():
            for item in rows_canvas.find_withtag("edbg"):
                rows_canvas.delete(item)
            editor_tex["item"] = None
            editor_tex["image"] = None
            texture = editor_texture()
            if not texture:
                return
            pal = editor_palette()
            width = rows_canvas.winfo_width()
            height = rows_canvas.winfo_height()
            if width < 10:
                width = 700
            if height < 10:
                height = 220
            height = max(height, editor_tex["content_bottom"])
            image = textured_photo(texture, pal["bg"], width, height)
            if image is None:
                return
            editor_tex["image"] = image
            editor_tex["item"] = rows_canvas.create_image(
                0, 0, anchor="nw", image=image, tags=("edbg",))
            rows_canvas.tag_lower("edbg")

        def wheel_rows(event):
            delta = getattr(event, "delta", 0)
            if delta:
                rows_canvas.yview_scroll(-1 if delta > 0 else 1, "units")
            return "break"

        def bind_wheel_tree(widget):
            widget.bind("<MouseWheel>", wheel_rows, add="+")
            for child in widget.winfo_children():
                bind_wheel_tree(child)

        def resize_editor_texture(_event=None):
            job = editor_tex["job"]
            if job is not None:
                try:
                    win.after_cancel(job)
                except Exception:
                    pass
            editor_tex["job"] = win.after(150, draw_rows_texture)

        def rows_resized(event):
            inner = max(180, event.width - 2 * MARGIN)
            for item in rows_canvas.find_withtag("rowwin"):
                rows_canvas.itemconfigure(item, width=inner)
            set_scrollregion()
            resize_editor_texture()

        rows_canvas.bind("<Configure>", rows_resized)
        rows_canvas.bind("<MouseWheel>", wheel_rows, add="+")

        def refresh_rows():
            rows_canvas.delete("row")
            editor_tex["content_bottom"] = 0
            y = 8
            width = rows_canvas.winfo_width()
            inner = max(180, (width if width > 10 else 700) - 2 * MARGIN)
            if not model.items:
                rows_canvas.create_text(
                    12, 12, anchor="nw", tags=("row", "rowtext"),
                    text="No apps yet. Use Add app to pick one.",
                    fill=editor_palette()["muted"], font=(FONT_UI, 9))
                y = 44
            for index, card in enumerate(model.items):
                row = tk.Frame(rows_canvas, bg=PANEL,
                               highlightbackground=BORDER, highlightthickness=1)
                icon_key = PR.app_icon_key(card)
                image = app_icon_coloured(icon_key, 28,
                                          PR.card_colour(card), PANEL)
                if image is not None:
                    icon_label = tk.Label(row, image=image, bg=PANEL,
                                          cursor="hand2")
                    icon_label.pack(side="left", padx=(8, 0), pady=6)
                    icon_label.bind(
                        "<Button-1>",
                        lambda _event, i=index: choose_card_colour(i))
                tk.Label(row, text=str(index + 1), bg=PANEL, fg=MUTED,
                         width=2, anchor="n",
                         font=(FONT_UI, 10, "bold")).pack(side="left",
                                                          padx=(4, 2), pady=8)
                words = tk.Frame(row, bg=PANEL)
                words.pack(side="left", fill="x", expand=True, pady=6)
                tk.Label(words, text=card.label or "(no name)", bg=PANEL,
                         fg=TEXT, font=(FONT_UI, 10, "bold"),
                         anchor="w").pack(fill="x")
                tk.Label(words, text=card_summary(card), bg=PANEL, fg=MUTED,
                         font=(FONT_UI, 9), anchor="w", justify="left",
                         wraplength=470).pack(fill="x")
                tools = tk.Frame(row, bg=PANEL)
                tools.pack(side="right", padx=6, pady=6)
                for text, command, ok in (
                        ("Up", lambda i=index: move(i, -1), index > 0),
                        ("Down", lambda i=index: move(i, 1),
                         index < len(model.items) - 1),
                        ("Colour", lambda i=index: choose_card_colour(i),
                         True),
                        ("Edit", lambda i=index: edit_card(i), True),
                        ("Remove", lambda i=index: remove(i), True)):
                    tk.Button(tools, text=text, command=command, bg=SIDEBAR,
                              fg=TEXT, activebackground=ACCENT,
                              activeforeground="white", relief="flat", bd=0,
                              highlightthickness=0, padx=8, pady=3,
                              font=(FONT_UI, 8),
                              state="normal" if ok else "disabled").pack(
                                  side="left", padx=2)
                bind_wheel_tree(row)
                rows_canvas.update_idletasks()
                rows_canvas.create_window(
                    MARGIN, y, anchor="nw", window=row, width=inner,
                    tags=("row", "rowwin"))
                y += max(row.winfo_reqheight(), 40) + ROW_GAP
            editor_tex["content_bottom"] = y
            rows_canvas.update_idletasks()
            set_scrollregion()
            hook = editor_hooks.get("apply")
            if hook is not None:
                hook()

        def apply_editor_look():
            pal = editor_palette()
            restyle(win, pal)
            ed_bg.configure(bg=pal["bg"], highlightthickness=0)
            for item in ed_bg.find_withtag("edlabel"):
                role = "muted" if "muted" in ed_bg.gettags(item) else "text"
                ed_bg.itemconfigure(item, fill=pal[role])
            colour = editor_colour()
            for rect, value in swatches:
                if value is None:
                    ed_bg.itemconfigure(rect, fill=pal["panel"])
                ed_bg.itemconfigure(
                    rect, outline=ACCENT if value == colour else pal["line"])
            icon = style.get("icon", "play")
            for rect, key in symbol_picks:
                active = (key == icon and not style.get("picture"))
                ed_bg.itemconfigure(rect, fill=pal["panel"],
                                    outline=ACCENT if active else pal["line"])
            icon_colour = style.get("icon_color")
            if not isinstance(icon_colour, str) or not PR.is_valid_colour(
                    icon_colour):
                icon_colour = ""
            draw_symbol_icons(icon_colour, pal)
            draw_texture_swatches(colour, editor_texture(), pal)
            rows_canvas.itemconfigure("rowtext", fill=pal["muted"])
            rows_canvas.configure(highlightthickness=0)
            draw_rows_texture()
            set_scrollregion()
            draw_editor_background()

        editor_hooks["apply"] = apply_editor_look

        # ----- Footer and tools (placed on the same canvas) -----
        cascade_var = tk.BooleanVar(value=model.cascade)
        chk = tk.Checkbutton(ed_bg, text="Cascade any windows left over",
                             variable=cascade_var, bg=BG, fg=TEXT,
                             selectcolor=PANEL, activebackground=BG,
                             activeforeground=TEXT, highlightthickness=0,
                             font=(FONT_UI, 9))
        chk_item = ed_bg.create_window(PAD, 540, anchor="nw", window=chk)

        def save():
            model.style = PR.clean_style(style)
            model.cascade = bool(cascade_var.get())
            try:
                PR.save_profile(path, model)
            except Exception as exc:
                messagebox.showerror("StreamGo",
                                     "Could not save the profile:\n"
                                     + str(exc), parent=win)
                return
            win.destroy()
            refresh()
            ok, detail = refresh_shortcuts()
            if ok:
                say("Profile saved. Shortcuts refreshed.")
            else:
                say("Profile saved. Shortcuts not refreshed: "
                    + (detail or "see the log")[:80])

        save_button = small_button(ed_bg, "Save profile", save, accent=True)
        save_button.configure(font=(FONT_UI, 10, "bold"), padx=16, pady=6)
        save_item = ed_bg.create_window(700, 540, anchor="nw",
                                        window=save_button)
        btn_cancel = small_button(ed_bg, "Cancel", win.destroy)
        cancel_item = ed_bg.create_window(600, 540, anchor="nw",
                                          window=btn_cancel)
        btn_add = small_button(ed_bg, "Add app...", lambda: add_app(),
                               accent=True)
        btn_keep = small_button(ed_bg, "Don't move a window...",
                                lambda: add_keep())
        add_item = ed_bg.create_window(PAD, 500, anchor="nw", window=btn_add)
        keep_item = ed_bg.create_window(PAD + 120, 500, anchor="nw",
                                        window=btn_keep)

        def ed_layout(_event=None):
            width = ed_bg.winfo_width()
            height = ed_bg.winfo_height()
            if width < 80 or height < 80:
                return
            footer_y = height - 54
            tools_y = footer_y - 46
            rows_h = max(110, tools_y - 12 - ROWS_Y)
            rows_w = max(200, width - 2 * PAD - 20)
            ed_bg.coords(rows_item, PAD, ROWS_Y)
            ed_bg.itemconfigure(rows_item, width=rows_w, height=rows_h)
            ed_bg.coords(scroll_item, PAD + rows_w + 4, ROWS_Y)
            ed_bg.itemconfigure(scroll_item, height=rows_h)
            btn_add.update_idletasks()
            ed_bg.coords(add_item, PAD, tools_y)
            ed_bg.coords(keep_item, PAD + btn_add.winfo_reqwidth() + 8,
                         tools_y)
            ed_bg.coords(chk_item, PAD, footer_y + 4)
            save_w = save_button.winfo_reqwidth()
            cancel_w = btn_cancel.winfo_reqwidth()
            ed_bg.coords(save_item, width - PAD - save_w, footer_y)
            ed_bg.coords(cancel_item,
                         width - PAD - save_w - 10 - cancel_w, footer_y)
            redraw_background_later()

        def ed_bg_configure(event):
            if event.widget is ed_bg:
                ed_layout()

        ed_bg.bind("<Configure>", ed_bg_configure)

        def choose_card_colour(index):
            if not (0 <= index < len(model.items)):
                return
            card = model.items[index]
            key = PR.app_icon_key(card)
            current = PR.card_colour(card)
            dlg = tk.Toplevel(win)
            dlg.title("Icon colour")
            dlg.configure(bg=BG)
            dlg.transient(win)
            dlg.resizable(False, False)
            tk.Label(dlg, text="Icon colour", bg=BG, fg=TEXT,
                     font=(FONT_UI, 11, "bold"), anchor="w").pack(
                         fill="x", padx=20, pady=(16, 2))
            tk.Label(dlg, text="Pick a colour for this app's icon."
                     " The app list becomes easy to scan.",
                     bg=BG, fg=MUTED, font=(FONT_UI, 9), anchor="w").pack(
                         fill="x", padx=20, pady=(0, 8))
            picks_box = tk.Frame(dlg, bg=BG)
            picks_box.pack(padx=20, pady=(0, 4))

            def apply(value):
                PR.set_card_colour(card, value)
                dlg.destroy()
                refresh_rows()

            picks = [("White", "")] + [
                (name, value) for name, value in PR.COLOURS]
            for at, (name, value) in enumerate(picks):
                at_row, at_col = divmod(at, 5)
                frame = tk.Frame(picks_box, bg=BG, highlightthickness=2,
                                 highlightbackground=(
                                     ACCENT if value == current
                                     else BORDER))
                frame.grid(row=at_row, column=at_col, padx=4, pady=4)
                cv = tk.Canvas(frame, width=40, height=40, bg=BG, bd=0,
                               highlightthickness=0, cursor="hand2")
                cv.pack(padx=1, pady=1)
                cv.create_rectangle(0, 0, 40, 40, fill=PANEL,
                                    outline=PANEL)
                image = app_icon_coloured(key, 30, value, PANEL)
                if image is not None:
                    cv.create_image(20, 20, image=image)
                elif value:
                    cv.create_rectangle(8, 8, 32, 32, fill=value,
                                        outline=value)
                cv.bind("<Button-1>", lambda _event, v=value: apply(v))

            def more():
                _rgb, chosen = colorchooser.askcolor(
                    color=current or "#1d4ed8", parent=dlg,
                    title="Pick an icon colour")
                if chosen and PR.is_valid_colour(chosen):
                    apply(chosen.lower())

            buttons = tk.Frame(dlg, bg=BG)
            buttons.pack(fill="x", padx=20, pady=(8, 16))
            small_button(buttons, "More colours...", more).pack(side="left")
            small_button(buttons, "Cancel", dlg.destroy).pack(side="right")
            center_dialog(dlg, win)

        def move(index, delta):
            other = index + delta
            if 0 <= other < len(model.items):
                items = model.items
                items[index], items[other] = items[other], items[index]
                refresh_rows()

        def remove(index):
            if 0 <= index < len(model.items):
                del model.items[index]
                refresh_rows()

        def edit_card(index):
            card = model.items[index]
            keep = card.kind == "keep"
            dlg = tk.Toplevel(win)
            dlg.title("Keep a window where it is" if keep else "Edit app")
            dlg.configure(bg=BG)
            dlg.transient(win)
            dlg.resizable(False, False)
            form = tk.Frame(dlg, bg=BG)
            form.pack(fill="both", expand=True, padx=22, pady=18)
            error = tk.Label(form, text="", bg=BG, fg=DANGER,
                             font=(FONT_UI, 9), anchor="w", wraplength=440,
                             justify="left")

            def label_at(text, row):
                tk.Label(form, text=text, bg=BG, fg=TEXT, anchor="w",
                         font=(FONT_UI, 10)).grid(row=row, column=0,
                                                  sticky="w", pady=(6, 2))

            def hint_at(text, row, columnspan=3):
                tk.Label(form, text=text, bg=BG, fg=MUTED, anchor="w",
                         font=(FONT_UI, 8), wraplength=440,
                         justify="left").grid(row=row, column=0,
                                              columnspan=columnspan,
                                              sticky="w", pady=(0, 4))

            def dialog_buttons(row, accept):
                buttons = tk.Frame(form, bg=BG)
                buttons.grid(row=row, column=0, columnspan=3, sticky="e",
                             pady=(14, 0))
                small_button(buttons, "Cancel", dlg.destroy).pack(
                    side="right", padx=(8, 0))
                small_button(buttons, "OK", accept, accent=True).pack(
                    side="right")
                error.grid(row=row + 1, column=0, columnspan=3, sticky="w",
                           pady=(8, 0))
                dlg.bind("<Return>", lambda _event: accept())
                dlg.bind("<Escape>", lambda _event: dlg.destroy())

            if keep:
                label_at("Word from the window title or program name:", 0)
                word_var = tk.StringVar(value=card.match or card.label)
                word_entry = make_entry(form, word_var, 32)
                word_entry.grid(row=1, column=0, sticky="w")
                hint_at("For example: youtube", 2)

                def accept_keep(_event=None):
                    text = word_var.get().strip()
                    if not text:
                        error.config(text="Type a word, for example: youtube")
                        return
                    card.label = text
                    card.match = text
                    dlg.destroy()
                    refresh_rows()

                word_entry.focus_set()
                dialog_buttons(3, accept_keep)
                center_dialog(dlg, win)
                return

            name_var = tk.StringVar(value=card.label)
            cmd_var = tk.StringVar(
                value=" ".join(PR.quote_arg(part) for part in card.command))
            once_var = tk.StringVar(value=card.once)
            wait_var = tk.StringVar(value=card.wait)
            match_var = tk.StringVar(value=card.match)
            pause_var = tk.StringVar(value=str(card.pause))
            where_var = tk.StringVar(
                value=KEY_WHERE.get(card.action, WHERE_CHOICES[0]))
            corner_value = PR.CELL_LABELS.get(card.cell, "Top-left cell")
            corner_value = corner_value.lower().replace(" cell", "") + " corner"
            if corner_value not in CORNER_KEYS:
                corner_value = "top-left corner"
            corner_var = tk.StringVar(value=corner_value.capitalize())
            fresh_var = tk.BooleanVar(value=bool(card.fresh))

            row = 0
            label_at("Name", row)
            name_entry = make_entry(form, name_var, 40)
            name_entry.grid(row=row + 1, column=0, columnspan=2, sticky="w")
            row += 2

            label_at("OBS program" if card.kind == "obs"
                     else "Program or link", row)
            cmd_entry = make_entry(form, cmd_var, 48)
            cmd_entry.grid(row=row + 1, column=0, columnspan=2, sticky="w")

            def browse():
                picked = filedialog.askopenfilename(
                    parent=dlg, title="Choose the program",
                    filetypes=[("Programs", "*.exe *.bat *.cmd"),
                               ("All files", "*.*")])
                if not picked:
                    return
                try:
                    parts = PR.split_line(cmd_var.get().strip())
                except ValueError:
                    parts = []
                if parts and card.kind != "obs":
                    parts[0] = picked
                else:
                    parts = [picked]
                cmd_var.set(" ".join(PR.quote_arg(p) for p in parts))

            small_button(form, "Browse...", browse).grid(
                row=row + 1, column=2, sticky="w", padx=(8, 0))
            row += 2
            if card.kind == "obs":
                hint_at("StreamGo opens OBS and waits for its window.", row)
                row += 1
            else:
                hint_at('A program file, or "start" and a web address.'
                        ' Example: start "https://www.youtube.com/"', row)
                row += 1

            label_at("Where its window goes", row)
            where_combo = ttk.Combobox(
                form, textvariable=where_var, values=WHERE_CHOICES,
                state="readonly", width=34, font=(FONT_UI, 10))
            where_combo.grid(row=row + 1, column=0, columnspan=2, sticky="w")
            row += 2

            corner_label = tk.Label(form, text="Which corner", bg=BG, fg=TEXT,
                                    anchor="w", font=(FONT_UI, 10))
            corner_label.grid(row=row, column=0, sticky="w", pady=(6, 2))
            corner_combo = ttk.Combobox(
                form, textvariable=corner_var,
                values=[key.capitalize() for key in CORNER_KEYS],
                state="readonly", width=34, font=(FONT_UI, 10))
            corner_combo.grid(row=row + 1, column=0, columnspan=2, sticky="w")
            fresh_chk = tk.Checkbutton(
                form, text="Only move the new window (use for Chrome links)",
                variable=fresh_var, bg=BG, fg=TEXT, selectcolor=PANEL,
                activebackground=BG, activeforeground=TEXT,
                highlightthickness=0, font=(FONT_UI, 9))
            fresh_chk.grid(row=row + 2, column=0, columnspan=3, sticky="w",
                           pady=(6, 0))
            row += 3

            label_at("Seconds to wait before moving it or opening the next app",
                     row)
            pause_row = tk.Frame(form, bg=BG)
            pause_row.grid(row=row + 1, column=0, columnspan=3, sticky="w")
            pause_box = tk.Spinbox(pause_row, from_=0, to=600, width=5,
                                   textvariable=pause_var, bg=PANEL, fg=TEXT,
                                   buttonbackground=PANEL, insertbackground=TEXT,
                                   relief="flat", font=(FONT_UI, 10))
            pause_box.pack(side="left")
            tk.Label(pause_row, text="seconds (0 is fine for most apps)",
                     bg=BG, fg=MUTED, font=(FONT_UI, 9)).pack(side="left",
                                                              padx=6)
            row += 2

            def where_changed(_event=None):
                if WHERE_KEYS.get(where_var.get()) == "place":
                    corner_label.grid()
                    corner_combo.grid()
                    fresh_chk.grid()
                else:
                    corner_label.grid_remove()
                    corner_combo.grid_remove()
                    fresh_chk.grid_remove()

            where_combo.bind("<<ComboboxSelected>>", where_changed)
            where_changed()

            adv_open = {"on": False}
            adv = tk.Frame(form, bg=BG)
            adv_button = small_button(form, "Show advanced options",
                                      lambda: toggle_adv())
            adv_button.grid(row=row, column=0, columnspan=3, sticky="w",
                            pady=(14, 0))
            row += 1
            adv.grid(row=row, column=0, columnspan=3, sticky="w", pady=(6, 0))
            adv.grid_remove()
            row += 1
            tk.Label(adv, text="Most people can leave these empty.", bg=BG,
                     fg=MUTED, font=(FONT_UI, 8), anchor="w").grid(
                         row=0, column=0, sticky="w", pady=(0, 4))
            adv_row = 1
            for text, variable, tip in (
                    ("Skip this app if it is already open (program name,"
                     " for example Discord.exe)", once_var,
                     "Leave empty to open it every time."),
                    ("Word to look for in its window (for example discord)",
                     wait_var,
                     "StreamGo goes on when a window with this word appears."
                     " Leave empty for an app with no window."),
                    ("Word in its window title to move or minimise"
                     " (for example twitch)", match_var,
                     "Leave empty to use the word above or the app name.")):
                tk.Label(adv, text=text, bg=BG, fg=TEXT, anchor="w",
                         font=(FONT_UI, 9), wraplength=460,
                         justify="left").grid(row=adv_row, column=0,
                                              sticky="w", pady=(6, 2))
                make_entry(adv, variable, 24).grid(row=adv_row + 1, column=0,
                                                   sticky="w")
                tk.Label(adv, text=tip, bg=BG, fg=MUTED, anchor="w",
                         font=(FONT_UI, 8), wraplength=460,
                         justify="left").grid(row=adv_row + 2, column=0,
                                              sticky="w")
                adv_row += 3

            def toggle_adv():
                adv_open["on"] = not adv_open["on"]
                if adv_open["on"]:
                    adv.grid()
                    adv_button.config(text="Hide advanced options")
                else:
                    adv.grid_remove()
                    adv_button.config(text="Show advanced options")

            name_entry.focus_set()

            def accept_card(_event=None):
                label = name_var.get().strip()
                if not label:
                    error.config(text="Give the app a name.")
                    return
                try:
                    parts = PR.split_line(cmd_var.get().strip())
                except ValueError:
                    parts = []
                if not parts:
                    error.config(text="Enter the program or web address.")
                    return
                once = once_var.get().strip()
                if any(ch.isspace() for ch in once):
                    error.config(text="The program name is one word, for"
                                 " example Discord.exe.")
                    return
                wait = wait_var.get().strip()
                if '"' in wait:
                    error.config(text="Do not use quote marks in the window"
                                 " word.")
                    return
                match = match_var.get().strip()
                if '"' in match:
                    error.config(text="Do not use quote marks in the window"
                                 " title word.")
                    return
                try:
                    pause = int(str(pause_var.get()).strip() or "0")
                    if pause < 0 or pause > 600:
                        raise ValueError
                except ValueError:
                    error.config(text="Wait must be a whole number of seconds"
                                 " (0 to 600).")
                    return
                action = WHERE_KEYS.get(where_var.get(), "cascade")
                cell = CORNER_KEYS.get(corner_var.get().lower(),
                                       card.cell or "top-right")
                fresh = bool(fresh_var.get()) if action == "place" else False
                match = match or card.match
                if card.wait and card.match \
                        and card.match.lower() == card.wait.lower():
                    match = wait or card.match
                if action in ("place", "minimise") and not match:
                    match = wait or label.lower()
                if card.kind == "obs":
                    once = ""
                    wait = ""
                    match = match or "obs"
                new = PR.Card(card.kind, label, parts, once=once, wait=wait,
                              pause=pause, action=action,
                              cell=cell if action == "place" else "",
                              match=match, fresh=fresh)
                new.lead = card.lead
                model.items[index] = new
                dlg.destroy()
                refresh_rows()

            dialog_buttons(row, accept_card)
            center_dialog(dlg, win)

        def add_app():
            dlg = tk.Toplevel(win)
            dlg.title("Add app")
            dlg.configure(bg=BG)
            dlg.transient(win)
            dlg.resizable(False, False)
            tk.Label(dlg, text="App or site", bg=BG, fg=TEXT,
                     font=(FONT_UI, 11, "bold"), anchor="w").pack(
                         fill="x", padx=22, pady=(18, 2))
            choices = tuple(PR.PRESETS) + tuple(PR.EXTRA_CHOICES)
            choice_var = tk.StringVar()
            entry = tk.Entry(dlg, textvariable=choice_var, width=44,
                             bg=PANEL, fg=TEXT, insertbackground=TEXT,
                             relief="flat", font=(FONT_UI, 10))
            entry.pack(padx=22, pady=(0, 8), fill="x", ipady=5)

            listing = tk.Frame(dlg, bg=BG, highlightbackground=BORDER,
                               highlightthickness=1)
            listing.pack(padx=22, fill="x")
            rows = []
            for key, name, _tip, _icon in choices:
                button = tk.Button(
                    listing, text="  " + name, image=app_icon(key, 24),
                    compound="left", anchor="w", bg=BG, fg=TEXT,
                    activebackground=ACCENT, activeforeground="white",
                    relief="flat", bd=0, highlightthickness=0, padx=8,
                    pady=4, font=(FONT_UI, 10), cursor="hand2",
                    command=lambda n=name: pick_choice(n))
                button.pack(fill="x", padx=4, pady=1)
                rows.append((key, name, button))
            hint = tk.Label(dlg, text=ADD_HINT, bg=BG, fg=MUTED,
                            font=(FONT_UI, 9), anchor="w", wraplength=400,
                            justify="left")
            hint.pack(fill="x", padx=22, pady=(8, 0))
            dlg.update_idletasks()
            listing.configure(
                width=max(listing.winfo_reqwidth(), hint.winfo_reqwidth()),
                height=listing.winfo_reqheight())
            listing.pack_propagate(False)
            error = tk.Label(dlg, text="", bg=BG, fg=DANGER, font=(FONT_UI, 9),
                             anchor="w", wraplength=400, justify="left")
            error.pack(fill="x", padx=22, pady=(2, 0))
            buttons = tk.Frame(dlg, bg=BG)
            buttons.pack(fill="x", padx=22, pady=(12, 18))

            def describe(_event=None):
                text = choice_var.get().strip().lower()
                for key, name, tip, _icon in choices:
                    if text == name.lower():
                        hint.config(text=tip)
                        return
                hint.config(text=ADD_HINT)

            def pick_choice(name):
                choice_var.set(name)
                error.config(text="")
                describe()

            def filter_choices(_event=None):
                typed = choice_var.get().strip().lower()
                for _key, _name, button in rows:
                    button.pack_forget()
                for key, name, button in rows:
                    if not typed or typed in name.lower() \
                            or typed == key.lower():
                        button.pack(fill="x", padx=4, pady=1)
                describe()

            def finish(card):
                if card is None:
                    return
                model.items.append(card)
                dlg.destroy()
                refresh_rows()

            def choose_program(title):
                return filedialog.askopenfilename(
                    parent=dlg, title=title,
                    filetypes=[("Programs", "*.exe *.bat *.cmd"),
                               ("All files", "*.*")])

            def add_link(key, address=None):
                chrome = key == "website-chrome"
                if address is None:
                    title = "Website in Chrome" if chrome else "Website or link"
                    address = simpledialog.askstring(
                        title, "Web address:",
                        initialvalue=("https://www.youtube.com/"
                                      if key == "youtube" else "https://"),
                        parent=dlg)
                    if not address:
                        return
                    if not PR.looks_like_link(address):
                        error.config(text="Type a web address, for example"
                                     " youtube.com or https://www.youtube.com/")
                        return
                url = PR.clean_link(address)
                default = ("YouTube" if key == "youtube" else
                           PR.link_label(url))
                label = simpledialog.askstring(
                    "Name", "Name shown in the app list:",
                    initialvalue=default, parent=dlg)
                if label is None:
                    return
                finish(PR.link_card(url, label.strip() or default,
                                    chrome=chrome))

            def add_preset(key):
                try:
                    if key == "twitch":
                        channel = simpledialog.askstring(
                            "Twitch stream manager",
                            "Your Twitch channel name (for example:"
                            " yourname):", parent=dlg)
                        if channel is None:
                            return
                        finish(PR.card_from_preset("twitch", channel=channel))
                    elif key in ("youtube", "website", "website-chrome"):
                        add_link(key)
                    elif key == "obs":
                        path = PR.find_obs_path()
                        if not os.path.isfile(path):
                            path = choose_program("Find obs64.exe")
                        if path:
                            finish(PR.card_from_preset("obs", program=path))
                    elif key == "virtual-desktop":
                        path = PR.find_vd_path()
                        if not os.path.isfile(path):
                            path = choose_program(
                                "Find VirtualDesktop.Streamer.exe")
                        if path:
                            finish(PR.card_from_preset("virtual-desktop",
                                                       program=path))
                    elif key == "pngtuber":
                        path = PR.find_pngtuber_path()
                        if not path:
                            path = choose_program("Find PNGTuberAnimator.exe")
                        if path:
                            finish(PR.card_from_preset("pngtuber",
                                                       program=path))
                    elif key == "steamvr":
                        has_steam = any(
                            item.kind == "app" and (
                                item.label.strip().lower() == "steam"
                                or any("steam://open/main" in part
                                       for part in item.command))
                            for item in model.items)
                        if not has_steam:
                            steam = PR.card_from_preset("steam")
                            steam.lead = ["", "# Steam opens first so SteamVR"
                                          " has Steam to start."]
                            model.items.append(steam)
                        finish(PR.card_from_preset("steamvr"))
                    else:
                        finish(PR.card_from_preset(key))
                except ValueError as exc:
                    error.config(text=str(exc))

            def resolve(_event=None):
                text = choice_var.get().strip()
                if not text:
                    error.config(text="Pick an app from the list, or type its"
                                 " name or a web address.")
                    return
                low = text.lower()
                key = None
                for pkey, name, _tip, _icon in PR.PRESETS:
                    if low == name.lower() or low == pkey:
                        key = pkey
                        break
                if key is None:
                    for pkey, name, _tip, _icon in PR.PRESETS:
                        if low in name.lower():
                            key = pkey
                            break
                if key is not None:
                    add_preset(key)
                    return
                special = None
                for skey, name, _tip, _icon in PR.EXTRA_CHOICES:
                    if low == name.lower() or low == skey:
                        special = skey
                        break
                if special is None:
                    if low.startswith("other"):
                        special = "other"
                    elif low.startswith("web") or low.startswith("link"):
                        special = "website"
                if special in ("website", "website-chrome"):
                    add_link(special)
                    return
                if special is None and PR.looks_like_link(text):
                    add_link("website", address=text)
                    return
                if special == "other":
                    path = choose_program("Choose the program")
                else:
                    path = choose_program('Choose the program for "'
                                          + text + '"')
                if path:
                    finish(PR.card_from_program(path))

            entry.bind("<KeyRelease>", filter_choices)
            entry.bind("<Return>", resolve)
            entry.focus_set()
            small_button(buttons, "Add", resolve, accent=True).pack(
                side="right")
            small_button(buttons, "Cancel", dlg.destroy).pack(
                side="right", padx=8)
            dlg.update_idletasks()
            full_size = (dlg.winfo_reqwidth(), dlg.winfo_reqheight())
            center_dialog(dlg, win)
            # The hint line gets shorter when a preset is picked. Keep the
            # window at one size so it does not jump while typing.
            dlg.minsize(*full_size)

        def add_keep():
            word = simpledialog.askstring(
                "Keep a window where it is",
                "Word from the window title or program name (for example:"
                " youtube):", parent=win)
            if word is None:
                return
            word = word.strip()
            if not word:
                return
            model.items.append(PR.Card("keep", word, match=word))
            refresh_rows()

        refresh_rows()
        repaint()

    def fit_window():
        """Make the window fit its content, so no dead space is left."""
        root.update_idletasks()
        width = max(root.winfo_reqwidth(), 620)
        height = max(root.winfo_reqheight(), 400)
        root.geometry("%dx%d" % (width, height))

    def refresh():
        for cell, _widget, _name in tiles:
            cell.destroy()
        stage.delete("tiles")
        stage.delete("notes")
        tiles.clear()
        del tile_images[:]
        note_items.clear()
        keep = selected["index"]
        items = profiles()
        default = [item for item in items if item[1] is None]
        named = [item for item in items if item[1] is not None]
        shown = default + named[:P.PROFILE_CAP]
        extra = len(named) - len(named[:P.PROFILE_CAP])
        for index, (label, name) in enumerate(shown):
            row, col = divmod(index, 3)
            cell = tk.Frame(stage, width=TILE_SIZE + 6,
                            height=TILE_SIZE + 6, bg=BG,
                            highlightbackground=BORDER, highlightthickness=3)
            cell.pack_propagate(False)
            stage.create_window(TILES_X + col * TILE_STEP,
                                TILES_Y + row * TILE_STEP,
                                anchor="nw", window=cell,
                                width=TILE_SIZE + 12, height=TILE_SIZE + 12,
                                tags=("tiles",))
            tile_canvas = tk.Canvas(cell, width=TILE_SIZE, height=TILE_SIZE,
                                    bg=BG, bd=0, highlightthickness=0,
                                    takefocus=1)
            tile_canvas.pack()
            style = PR.style_for(conf_path(name))
            paint_tile(tile_canvas, TILE_SIZE, label, style, tile_images)
            position = len(tiles)
            tile_canvas.bind("<Button-1>",
                             lambda _event, at=position: pick(at))
            tile_canvas.bind("<Double-Button-1>",
                             lambda _event, n=name: go(n))
            tile_canvas.bind("<Button-3>",
                             lambda _event, n=name: edit_profile(n))
            tiles.append((cell, tile_canvas, name))

        rows = max(1, (len(shown) + 2) // 3)
        grid_bottom = TILES_Y + rows * TILE_STEP - 16
        notes = []
        if extra > 0:
            notes.append("Only the first " + str(P.PROFILE_CAP)
                         + " named profiles are shown. Extra lists stay on"
                         " disk.")
        if not items:
            notes.append("No list file yet. Run install.ps1, or add "
                         "streamgo.conf next to the hub.")
        elif len(shown) == 1:
            notes.append("Add more lists in the list folder.")
        blocked = blocked_names()
        if blocked:
            notes.append("A list file needs a new name: it may only use"
                         " letters, numbers, spaces, - and _ ("
                         + ", ".join(blocked[:3]) + ").")
        for line, note in enumerate(notes):
            note_items.append(stage.create_text(
                TILES_X + 9, grid_bottom + 8 + line * 26, text=note,
                anchor="nw", fill=MUTED, font=(FONT_UI, 9), width=392,
                justify="left", tags=("notes",)))

        bottom = grid_bottom + 10 + len(notes) * 26
        if gaming_logo is not None:
            bottom += 100 + 18
        else:
            bottom += 8
        stage.config(width=max(463, sub_width), height=max(340, bottom))

        if tiles:
            select(min(keep, len(tiles) - 1))
        root.after_idle(fit_window)

    def edit_selected():
        if tiles:
            edit_profile(tiles[selected["index"]][2])

    def scroll_box(title, body):
        win = tk.Toplevel(root)
        win.title(title)
        win.geometry("780x520")
        win.configure(bg=BG)
        win.transient(root)
        frame = tk.Frame(win, bg=BG)
        frame.pack(fill="both", expand=True, padx=12, pady=12)
        scroll = tk.Scrollbar(frame)
        scroll.pack(side="right", fill="y")
        box = tk.Text(frame, wrap="word", yscrollcommand=scroll.set,
                      bg="#0b1220", fg=TEXT, insertbackground=TEXT,
                      relief="flat", font=(FONT_MONO, 9))
        box.pack(side="left", fill="both", expand=True)
        scroll.config(command=box.yview)

        def wheel_box(event):
            delta = getattr(event, "delta", 0)
            if delta:
                box.yview_scroll(-1 if delta > 0 else 1, "units")
            return "break"

        box.bind("<MouseWheel>", wheel_box)
        box.insert("1.0", body)
        box.config(state="disabled")
        tk.Button(win, text="Close", command=win.destroy, bg=PANEL,
                  fg=TEXT, activebackground=ACCENT, activeforeground="white",
                  relief="flat", bd=0, padx=18, pady=6).pack(pady=(0, 12))
        win.bind("<Escape>", lambda _event: win.destroy())

    def show_check():
        scroll_box("StreamGo check", check_text())

    def show_log():
        if not open_path(P.LOG):
            messagebox.showinfo("StreamGo", "No log yet. Start a profile"
                                " first.")

    def open_folder():
        if not open_path(P.LIST_DIR):
            if not open_path(P.APP_DIR):
                messagebox.showerror("StreamGo",
                                     "Cannot open the list folder.")

    def edit_default():
        if not open_path(P.CONFIG):
            messagebox.showerror("StreamGo", "The default list is missing.")

    def backup():
        try:
            path = backup_profiles()
        except Exception as exc:
            messagebox.showerror("StreamGo", "Backup failed:\n" + str(exc))
            return
        messagebox.showinfo("StreamGo", "Backup saved:\n" + path)

    def after_change(summary):
        refresh()
        ok, detail = refresh_shortcuts()
        text = summary
        if ok:
            text += "\n\nShortcuts refreshed."
            if detail:
                text += "\n" + detail
        else:
            text += "\n\nShortcuts were not refreshed:\n" + detail
        messagebox.showinfo("StreamGo", text)
        say("Shortcuts refreshed." if ok else "Shortcuts not refreshed.")

    def restore():
        if not os.path.isdir(P.BACKUP_DIR):
            messagebox.showinfo("StreamGo", "No backups yet. Use Backup"
                                " profiles first.")
            return
        path = filedialog.askopenfilename(
            title="Restore profiles",
            initialdir=P.BACKUP_DIR,
            filetypes=[("StreamGo backup", "*.zip"), ("All files", "*")])
        if not path:
            return
        if not messagebox.askyesno(
                "StreamGo",
                "This replaces your default list and all named lists."
                " Continue?"):
            return
        try:
            count, safety, safety_error = restore_profiles(path)
        except Exception as exc:
            messagebox.showerror("StreamGo", "Restore failed:\n" + str(exc))
            return
        summary = "Profiles restored: " + str(count)
        if safety:
            summary += "\n\nSafety backup:\n" + safety
        elif safety_error:
            summary += "\n\nThe safety backup failed:\n" + safety_error
        after_change(summary)

    def new_profile():
        win = tk.Toplevel(root)
        win.title("New profile")
        win.configure(bg=BG)
        win.transient(root)
        win.resizable(False, False)
        tk.Label(win, text="Name of the new profile", bg=BG, fg=TEXT,
                 font=(FONT_UI, 11, "bold"), anchor="w").pack(
                     fill="x", padx=20, pady=(18, 2))
        tk.Label(win, text="Letters, numbers, spaces, - and _ only.",
                 bg=BG, fg=MUTED, font=(FONT_UI, 9), anchor="w").pack(
                     fill="x", padx=20, pady=(0, 8))
        name_var = tk.StringVar()
        entry = tk.Entry(win, textvariable=name_var, bg=PANEL, fg=TEXT,
                         insertbackground=TEXT, relief="flat",
                         font=(FONT_UI, 11), width=28)
        entry.pack(padx=20, pady=(0, 6), ipady=5)
        entry.focus_set()
        hint = tk.Label(win, text="", bg=BG, fg=DANGER, font=(FONT_UI, 9),
                        anchor="w", wraplength=300, justify="left")
        hint.pack(fill="x", padx=20)

        def accept(_event=None):
            name = name_var.get().strip()
            try:
                create_profile(name)
            except Exception as exc:
                hint.config(text=str(exc))
                return
            win.destroy()
            refresh()
            edit_profile(name)

        buttons = tk.Frame(win, bg=BG)
        buttons.pack(fill="x", padx=20, pady=(8, 18))
        tk.Button(buttons, text="Create", command=accept, bg=ACCENT,
                  fg="white", activebackground=ACCENT,
                  activeforeground="white", relief="flat", bd=0,
                  padx=18, pady=6, font=(FONT_UI, 10, "bold")).pack(
                      side="right")
        tk.Button(buttons, text="Cancel", command=win.destroy, bg=PANEL,
                  fg=TEXT, activebackground=SIDEBAR, activeforeground=TEXT,
                  relief="flat", bd=0, padx=18, pady=6,
                  font=(FONT_UI, 10)).pack(side="right", padx=8)
        entry.bind("<Return>", accept)
        win.bind("<Escape>", lambda _event: win.destroy())
        center_dialog(win, root)

    def section(title):
        tk.Label(side, text=title, bg=SIDEBAR, fg=MUTED,
                 font=(FONT_UI, 8, "bold"), anchor="w").pack(
                     fill="x", padx=20, pady=(6, 1))

    def side_button(text, command):
        tk.Button(side, text=text, command=command, anchor="w",
                  bg=SIDEBAR, fg=TEXT, activebackground=PANEL,
                  activeforeground=TEXT, relief="flat", bd=0,
                  highlightthickness=0, padx=20, pady=3,
                  font=(FONT_UI, 10)).pack(fill="x")

    section("PROFILES")
    side_button("New profile", new_profile)
    side_button("Edit profile", edit_selected)
    section("OPTIONS")
    side_button("Check commands", show_check)
    side_button("Show log", show_log)
    side_button("Refresh", refresh)
    section("SETUP")
    side_button("Open list folder", open_folder)
    side_button("Edit default list", edit_default)
    side_button("Backup profiles", backup)
    side_button("Restore profiles", restore)

    section("PROFILE SHORTCUTS")
    mode_var = tk.StringVar(value=P.profile_mode())
    for label, value in (("App menu only", "menu"),
                         ("App menu and desktop", "both")):
        tk.Radiobutton(side, text=label, value=value, variable=mode_var,
                       command=change_mode, anchor="w", bg=SIDEBAR,
                       fg=TEXT, selectcolor=PANEL, activebackground=SIDEBAR,
                       activeforeground=TEXT, relief="flat", bd=0,
                       highlightthickness=0, padx=16, pady=2,
                       font=(FONT_UI, 9)).pack(fill="x")

    refresh()
    watch_logo_cursor()
    root.bind("<Return>", start_selected)
    root.bind("<KP_Enter>", start_selected)
    root.bind("<Left>", lambda _event: move_selection(-1))
    root.bind("<Right>", lambda _event: move_selection(1))
    root.bind("<Up>", lambda _event: move_selection(-3))
    root.bind("<Down>", lambda _event: move_selection(3))
    # The window needs a moment before it can hold the focus.
    root.after(120, lambda: select(selected["index"]))
    root.mainloop()


if __name__ == "__main__":
    main()
