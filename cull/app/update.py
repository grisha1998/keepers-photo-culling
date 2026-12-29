"""Newer versions of the program, from its page on GitHub. An update is only the code and the small models of Keepers, a few megabytes. It gets a folder of its own, updates/1.2.0,
beside the program that was installed; start.py opens the newest one that works. So nothing that was installed is changed, no installer is needed, and there is always a way back.
Nothing about the user or the photos is sent: the program reads one small file, update.json, which installer/pack.py makes for every release."""
import contextlib
import hashlib
import io
import json
import logging
import os
import pathlib
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [p for p in (str(HERE), str(HERE.parent)) if p not in sys.path]
import first
import place
import system

PAGE = "https://github.com/grisha1998/keepers-photo-culling/releases"
TRIAL = os.environ.get("KEEPERS_UPDATES")                 # another address, to try an update before it is published
FOLDER = place.HOME / "updates"
NOTE = FOLDER / "state.json"                              # start.py reads it: {"now", "before", "bad", "tries", "last"}
DAY, LARGEST = 24 * 3600, 100e6


def number(version):
    m = re.fullmatch(r"(\d{1,4})\.(\d{1,4})\.(\d{1,4})", str(version or "").strip())
    return tuple(map(int, m.groups())) if m else (0, 0, 0)


def base():
    """The program that was installed, with its Python, its window and ExifTool. An update cannot change those, so it says which of them it needs."""
    root = pathlib.Path(os.environ.get("KEEPERS_BASE") or place.ROOT)
    f = root / "base.txt"
    return int(f.read_text("utf-8")) if f.exists() else 0


def read():
    try:
        s = json.loads(NOTE.read_text("utf-8"))
        return s if isinstance(s, dict) else {}
    except (OSError, ValueError):
        return {}


def write(s):
    FOLDER.mkdir(parents=True, exist_ok=True)
    new = NOTE.with_suffix(".new")
    new.write_text(json.dumps(s), "utf-8")
    system.swap(new, NOTE)


def good():
    """This version opened. What is older than the one before it is removed."""
    os.environ["KEEPERS_OPENED"] = system.build()
    if not system.build() or not FOLDER.exists():
        return
    s = read()
    mine, bad = system.build(), s.get("bad", [])
    if HERE.is_relative_to(FOLDER.resolve()):
        s |= dict(tries=0, last=0)
    elif number(s.get("now")) <= number(mine):            # a newer Keepers was installed over it
        s = dict(bad=bad)
    keep = {v for v in (mine, s.get("now"), s.get("before")) if v not in bad}
    with contextlib.suppress(OSError):
        write(s)
        for d in FOLDER.iterdir():
            if d.is_dir() and d.name not in keep:
                shutil.rmtree(d, ignore_errors=True)


def fetch(name, version, most):
    at = f"{TRIAL.rstrip('/')}/{name}" if TRIAL else f"{PAGE}/download/v{version}/{name}" if version else f"{PAGE}/latest/download/{name}"
    with urllib.request.urlopen(urllib.request.Request(at, headers={"User-Agent": "Keepers"}), timeout=20, context=first.context()) as r:
        size, parts, got = int(r.headers.get("Content-Length") or 0), [], 0
        while part := r.read(1 << 18):
            parts.append(part)
            got += len(part)
            if got > most:
                raise ValueError(f"{name} is larger than it should be")
            yield got, size, None
    yield got, size, b"".join(parts)


def whole(name, version=None, most=1e6, tell=lambda share: None):
    for got, size, all_ in fetch(name, version, most):
        tell(got / max(size, got, 1))
    return all_


class Update:
    """What the page shows about updates, and the one that is being installed."""
    def __init__(self):
        self.note, self.asked, self.share, self.error, self.ready, self.looking = None, 0.0, None, None, False, False

    def on(self):
        return bool(system.build()) and place.settings()["updates"]

    def look(self, now=False):
        """Reads update.json, at most once a day unless it is asked for."""
        if not system.build() or self.looking or not now and (not self.on() or time.time() - self.asked < DAY):
            return
        self.looking, self.asked = True, time.time()
        t = threading.Thread(target=self.read, daemon=True)
        t.start()
        if now:
            t.join(25)

    def read(self):
        try:
            n = json.loads(whole("update.json"))
            self.note = n if number(n["version"]) > (0, 0, 0) and re.fullmatch(r"[0-9a-f]{64}", n["sha256"]) else None
            self.error = None
        except Exception as e:                            # no internet, or no such file: the next day is soon enough
            logging.info("updates: %r", e)
            self.error = "Keepers could not look for updates. Check the internet connection."
        self.looking = False

    def new(self):
        """The newer version that can be offered, or None."""
        n = self.note
        return n if n and number(n["version"]) > number(system.build()) and n["version"] not in read().get("bad", []) else None

    def more(self, n):
        """How many bytes of models and libraries will be downloaded besides the program itself, because this computer does not have them."""
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
            kind = json.loads(first.READY.read_text("utf-8"))["kind"]
            have, need = first.sizes(first.NEEDS), n["needs"]
            return sum(size for size, mark in need["models"] if [size, mark] not in have["models"]) + (need["libraries"][kind][0] if need["libraries"][kind] != have["libraries"][kind] else 0)
        return 0

    def state(self):
        n, bad = self.new(), read().get("bad", [])
        out = dict(build=system.build(), on=self.on(), looking=self.looking, share=self.share, error=self.error, failed=bad[-1] if bad and number(bad[-1]) > number(system.build()) else None, new=None)
        if n:
            out["new"] = dict(version=n["version"], date=str(n.get("date", "")), size=n["size"] + self.more(n), news=[str(t) for t in n.get("news", [])][:20], installer=n.get("base", 0) > base())
        return out

    def go(self):
        """Downloads the update and puts it in its folder. Then the program ends, and opens again with it."""
        n = self.new()
        if not n or n.get("base", 0) > base() or self.share is not None:
            return
        self.share, self.error = 0.0, None
        threading.Thread(target=self.install, args=(n,), daemon=True).start()

    def install(self, n):
        try:
            v = ".".join(map(str, number(n["version"])))      # it becomes the name of a folder
            data = whole("Keepers-update.zip", v, LARGEST, lambda share: setattr(self, "share", 0.95 * share))
            if len(data) != n["size"] or hashlib.sha256(data).hexdigest() != n["sha256"]:
                raise ValueError("the file is not the one that was published")
            new, to = FOLDER / "new", FOLDER / v
            for d in (new, to):
                if d.exists():
                    shutil.rmtree(d)
            new.mkdir(parents=True)
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                z.extractall(new)                         # it never writes outside the folder
            if (new / "version.txt").read_text("utf-8").strip() != v or not (new / "cull/app/start.py").exists():
                raise ValueError("the file is not complete")
            system.swap(new, to)
            s = read()
            mine = system.build() if (FOLDER / system.build()).is_dir() else None
            write(dict(now=v, before=mine, bad=s.get("bad", []), tries=0, last=0))
            self.share, self.ready = 1.0, True
        except Exception as e:
            logging.exception("update")
            self.share, self.error = None, "There is not enough room on the drive for the update." if getattr(e, "errno", None) == 28 else "The update could not be downloaded. Nothing was changed. Try again later."


def again(port, window):
    """Opens the program again, after this one has given its port back. The page that is already open finds it there."""
    env = {k: v for k, v in os.environ.items() if k not in ("KEEPERS_BASE", "KEEPERS_EXIFTOOL")}
    start = pathlib.Path(os.environ.get("KEEPERS_BASE") or place.ROOT) / "cull/app/start.py"
    quiet = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.Popen([sys.executable, "-X", "utf8", str(start), "--port", str(port), "--shown" if window else "--no-window"], env=env, **quiet, **system.QUIET)
