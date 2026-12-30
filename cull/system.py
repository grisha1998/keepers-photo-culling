"""Everything that Windows and a Mac do differently, in one place. Only what comes with Python is used here, so this also works before anything is installed."""
import contextlib
import ctypes
import json
import os
import pathlib
import platform
import re
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

WINDOWS, MAC = sys.platform == "win32", sys.platform == "darwin"
QUIET = dict(creationflags=subprocess.CREATE_NO_WINDOW) if WINDOWS else dict(start_new_session=True)      # a helper program without a black window; on a Mac the leader of a group, see end
PYTHON = str(pathlib.Path(sys.executable).with_name("python.exe")) if WINDOWS else sys.executable             # never pythonw: its helpers could not say what went wrong
BIN = "Recycle Bin" if WINDOWS else "Trash"
EXAMPLE = r"D:\Photos\Holiday 2026" if WINDOWS else "/Users/me/Pictures/Holiday 2026"


# ---------- this computer
def memory():
    """How much memory the computer has, in bytes."""
    if WINDOWS:
        class Status(ctypes.Structure):
            _fields_ = [("size", ctypes.c_ulong), ("load", ctypes.c_ulong), *((n, ctypes.c_ulonglong) for n in ("all", "free", "page", "page_free", "virtual", "virtual_free", "more"))]
        s = Status(ctypes.sizeof(Status))
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s))
        return s.all
    return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")


def stay_awake():
    """Keeps the computer from sleeping until the function that comes back is called."""
    if WINDOWS:
        tell = ctypes.windll.kernel32.SetThreadExecutionState
        tell(0x80000001)
        return lambda: tell(0x80000000)
    if MAC:
        p = subprocess.Popen(["/usr/bin/caffeinate", "-i", "-w", str(os.getpid())])      # ends by itself if this program does
        return p.terminate
    return lambda: None


def end(p):
    """Ends a program together with the helpers that it started. Ending it alone would leave them open, without anything to do, until the computer is restarted."""
    if p.poll() is not None:
        return
    if WINDOWS:
        subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True, **QUIET)
    else:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(p.pid, 9)                           # it leads a group of its own, see QUIET
    p.kill()


# ---------- the Keepers that is already open
def build():
    """Which version this is; empty where it is developed."""
    f = pathlib.Path(__file__).resolve().parents[1] / "version.txt"
    return f.read_text("utf-8").strip() if f.exists() else ""


def installed():
    """How Keepers is started: with the Python and the start.py that were installed. That one opens the newest version that works."""
    base = pathlib.Path(os.environ.get("KEEPERS_BASE") or pathlib.Path(__file__).resolve().parents[1])
    own = base.parent / ("python/pythonw.exe" if WINDOWS else "python/bin/python3")
    return [str(own) if own.exists() else sys.executable, "-X", "utf8", str(base / "cull/app/start.py")]


def launch(command, drop=()):
    """Starts a program that stays open when this one ends."""
    quiet = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return subprocess.Popen(command, env={k: v for k, v in os.environ.items() if k not in drop}, **quiet, **QUIET)


def release():
    """The version of Windows or macOS, as numbers."""
    said = platform.mac_ver()[0] if MAC else platform.version()
    return tuple(int(x) for x in re.findall(r"\d+", said)[:3])


def there(port, home):
    """What the Keepers of this folder says about itself, if it is open there. False: something else is, or a Keepers of another folder. None: nothing."""
    with contextlib.suppress(OSError), socket.socket() as s:
        s.bind(("127.0.0.1", port))                       # at once, while asking an empty port takes Windows two seconds
        return None
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/ping", timeout=3) as r:
            said = json.load(r)
            return said if said.get("app") == "keepers" and said.get("home") == str(home) else False
    except urllib.error.URLError as e:
        return None if isinstance(e.reason, ConnectionRefusedError) else False
    except (OSError, ValueError):
        return False


def port(first, home):
    """Where the Keepers of this folder is open, or else the first port that is free."""
    return next((p for p in range(first, first + 20) if there(p, home) is not False), first)


# ---------- folders and windows
def show(path):
    """Opens a folder or a file the way a double click does."""
    if WINDOWS:
        os.startfile(path)
    else:
        subprocess.run(["/usr/bin/open" if MAC else "xdg-open", str(path)], check=False)


def ask(title):
    """The folder window of the computer. Returns the chosen path, or None."""
    if MAC:
        script = 'on run a\nactivate\nreturn POSIX path of (choose folder with prompt (item 1 of a))\nend run'
        done = subprocess.run(["/usr/bin/osascript", "-e", script, title], capture_output=True, text=True, encoding="utf-8")
    else:
        code = "import sys,tkinter as t;from tkinter import filedialog as f;r=t.Tk();r.withdraw();r.attributes('-topmost',True);r.update();print(f.askdirectory(parent=r,title=sys.argv[1],mustexist=False))"
        done = subprocess.run([PYTHON, "-X", "utf8", "-c", code, title], capture_output=True, text=True, encoding="utf-8", **QUIET)
    return str(pathlib.Path(done.stdout.strip())) if done.stdout.strip() else None


def swap(new, old):
    """Puts a file in the place of another. On Windows a virus scanner can hold either of them for a moment."""
    for wait in (0.1, 0.2, 0.5, 1, 2, 4, 8, None):
        try:
            return os.replace(new, old)
        except PermissionError:
            if wait is None:
                raise
            time.sleep(wait)


def save(file, text):
    """Writes a file of notes so that it is always whole: beside it first, and then in its place. It takes only text for a .json file, so it cannot touch a photo."""
    if file.suffix != ".json":
        raise ValueError(f"{file.name} is not a file of notes")
    part = file.with_suffix(".part")
    part.write_text(text, "utf-8")
    swap(part, file)


def window(url):
    """The window of the program. On a Mac the program Keepers is the window: it waits for the file open.json, and only without it the browser is opened."""
    if os.environ.get("KEEPERS_SHELL"):
        note = pathlib.Path(os.environ["KEEPERS_HOME"], "open.json")
        note.with_suffix(".new").write_text(json.dumps(dict(port=int(url.rstrip("/").rsplit(":", 1)[1]))), "utf-8")
        return note.with_suffix(".new").replace(note)
    for base in (os.environ.get("ProgramFiles(x86)", ""), os.environ.get("ProgramFiles", "")) if WINDOWS else ():
        edge = pathlib.Path(base, "Microsoft/Edge/Application/msedge.exe")
        if edge.exists():
            return subprocess.Popen([str(edge), f"--app={url}", "--window-size=1700,1050"])
    show(url)


def cards():
    """[(folder of the photos, name of the drive)] of the memory cards that are in the computer now."""
    out = []
    if WINDOWS:
        drives = ctypes.windll.kernel32.GetLogicalDrives()
        roots = [pathlib.Path(f"{chr(65 + i)}:\\") for i in range(26) if drives >> i & 1 and ctypes.windll.kernel32.GetDriveTypeW(f"{chr(65 + i)}:\\") == 2]
    else:
        roots = sorted(pathlib.Path("/Volumes").glob("*")) if MAC else []
    for r in roots:
        with contextlib.suppress(OSError):                # an empty card reader
            if (r / "DCIM").is_dir():
                out.append((str(r / "DCIM"), f"drive {r.drive}" if WINDOWS else r.name))
    return out


def own():
    """Folders of the computer itself, in which nobody keeps photos."""
    return [pathlib.Path(os.environ.get("SystemRoot", "C:/Windows"))] if WINDOWS else [pathlib.Path(p) for p in ("/System", "/Library", "/Applications", "/usr", "/bin")]


def drive(path):
    """What two paths on the same drive have in common: moving a file between them is instant, and between others it is a copy."""
    path = pathlib.Path(path)
    if WINDOWS:
        return path.drive.lower()
    return str(next(p for p in (path, *path.parents) if p.exists()).stat().st_dev)


def called(path):
    """The name of the drive of a path, for a sentence on the screen."""
    p = pathlib.Path(path)
    return p.drive if WINDOWS else p.parts[2] if p.parts[1:2] == ("Volumes",) and len(p.parts) > 2 else "of this Mac"


def missing(path):
    """Whether the drive of a path is not connected."""
    p = pathlib.Path(path)
    return not pathlib.Path(p.anchor).exists() if WINDOWS else p.parts[1:2] == ("Volumes",) and not pathlib.Path(*p.parts[:3]).exists()


# ---------- the graphics card
def nvidia():
    """{"name", "memory" in bytes, "driver", "level"} of the best NVIDIA card, or None. level: what it can do, 7.5 for the GTX 16 and RTX 20 cards and more for later ones."""
    if not WINDOWS:
        return None
    said, cards = "", []
    for tool in ("nvidia-smi", str(pathlib.Path(os.environ.get("SystemRoot", "C:/Windows"), "System32/nvidia-smi.exe"))):
        with contextlib.suppress(OSError, subprocess.TimeoutExpired):
            said = said or subprocess.run([tool, "--query-gpu=name,memory.total,driver_version,compute_cap", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=20, **QUIET).stdout
    for line in said.splitlines():
        with contextlib.suppress(ValueError):
            name, room, driver, level = (x.strip() for x in line.split(","))
            cards.append(dict(name=name, memory=int(float(room)) * 2 ** 20, driver=driver, level=float(level)))
    return max(cards, key=lambda c: c["memory"], default=None)


def chip():
    """The name of the processor."""
    if MAC:
        return subprocess.run(["/usr/sbin/sysctl", "-n", "machdep.cpu.brand_string"], capture_output=True, text=True).stdout.strip() or "Mac"
    if WINDOWS:
        import winreg
        with contextlib.suppress(OSError), winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
            return " ".join(winreg.QueryValueEx(k, "ProcessorNameString")[0].split())
    return "this computer's processor"


if __name__ == "__main__":
    print(json.dumps(dict(chip=chip(), memory=round(memory() / 1e9), nvidia=nvidia(), cards=cards())))
