#!/usr/bin/env python3
"""StreamGo standalone launcher.

The packed StreamGo.exe starts here:

- With --engine it runs the profile engine (streamgo.py) in this process.
- Without it, the hub opens. On the first run from a download folder, the
  program copies itself to %LOCALAPPDATA%\\StreamGo, adds the Start menu and
  Desktop shortcuts, then starts the copied program.

When run from the project folder with python, it does the same as hub.py so
you can test the source without packing.
"""

import os
import shutil
import subprocess
import sys


def reset_dll_search_path():
    """Stop child apps from using StreamGo's temporary folder.

    The one-file exe points Windows library lookup at the folder it unpacks
    into. Child processes inherit that, load DLLs from the folder, and keep
    it locked when StreamGo exits. Then the unpack folder cannot be removed
    and PyInstaller shows a warning. Reset it to the normal Windows path.
    """
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    except Exception:
        pass


def bootstrap():
    """Copy a downloaded StreamGo.exe into place and make shortcuts.

    Returns True when a new copy was started, so this process should stop.
    """
    import paths as P

    if not P.FROZEN:
        return False
    here = os.path.abspath(sys.executable)
    target = os.path.abspath(P.EXE)
    if os.path.normcase(here) == os.path.normcase(target):
        if not os.path.isfile(P.CONFIG) and os.path.isfile(P.STARTER):
            shutil.copy2(P.STARTER, P.CONFIG)
        return False
    copied = False
    try:
        os.makedirs(P.APP_DIR, exist_ok=True)
        temp = target + ".new"
        shutil.copy2(here, temp)
        try:
            os.replace(temp, target)
        except OSError:
            if os.path.isfile(temp):
                os.remove(temp)
            shutil.copy2(here, target)
        copied = True
        if not os.path.isfile(P.CONFIG) and os.path.isfile(P.STARTER):
            shutil.copy2(P.STARTER, P.CONFIG)
    except OSError:
        copied = False
    if not copied:
        # The copy is locked (often an older copy is still running). If an
        # installed copy is there, start that one; never re-point shortcuts
        # at the download folder.
        if not os.path.isfile(target):
            return False
    else:
        if os.environ.get("STREAMGO_NO_SHORTCUTS") != "1":
            import hub
            hub.refresh_shortcuts(main=True, target=target)
    flags = (getattr(subprocess, "DETACHED_PROCESS", 0)
             | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0))
    subprocess.Popen([target], cwd=P.APP_DIR, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     creationflags=flags, close_fds=True)
    return True


def main():
    reset_dll_search_path()
    args = sys.argv[1:]
    if "--engine" in args:
        args.remove("--engine")
        import streamgo
        return streamgo.main(args)
    import paths as P
    os.makedirs(P.APP_DIR, exist_ok=True)
    try:
        if bootstrap():
            return 0
    except Exception:
        pass
    import hub
    hub.main()
    return 0


if __name__ == "__main__":
    sys.exit(main())
