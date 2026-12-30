"""Newer versions of the program, from its page on GitHub. The code and the small models of Keepers are a few megabytes. They get a folder of their own, updates/1.2.0, beside the program that
was installed; start.py opens the newest one that works. What else a version needs, from a model to another Python, the new version itself downloads (first.py --prepare) while this one
is still open, and only when all of it is there and was tried, the new version takes over. So nothing that was installed is changed, no installer is ever needed, and there is always a way back.
Nothing about the user or the photos is sent: the program reads one small file, update.json, which installer/pack.py makes for every release. Older versions read it too, so what is in it is only added to."""
import contextlib
import hashlib
import http.client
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
import urllib.error
import urllib.request
import zipfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [p for p in (str(HERE), str(HERE.parent)) if p not in sys.path]
import first
import place
import system

FOLDER = place.HOME / "updates"
NOTE = FOLDER / "state.json"                              # start.py reads it: {"now", "before", "bad", "tries", "last", "opened": the version that was open the last time}
DAY, LARGEST = 24 * 3600, 100e6


class Stopped(Exception):
    """The user does not want the update now."""


def number(version):
    m = re.fullmatch(r"(\d{1,4})\.(\d{1,4})\.(\d{1,4})", str(version or "").strip())
    return tuple(map(int, m.groups())) if m else (0, 0, 0)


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


def good(whole=True):
    """This version opened. whole: it is the program itself, and not only the page that gets what is missing."""
    os.environ["KEEPERS_OPENED"] = system.build()
    if not system.build() or not FOLDER.exists():
        return
    s = read()
    mine, bad = system.build(), s.get("bad", [])
    if HERE.is_relative_to(FOLDER.resolve()):
        s |= dict(tries=0, last=0)
    elif number(s.get("now")) <= number(mine):            # a newer Keepers was installed over it
        s = dict(bad=bad, opened=s.get("opened"))
    if whole:
        s |= dict(opened=mine)
    with contextlib.suppress(OSError):
        write(s)


def tidy():
    """The second time that a version opens, what only older ones used is removed: their code but for the one before this, other libraries, another Python, models. Until then all of it is
    the way back."""
    s, mine = read(), system.build()
    if not mine or s.get("opened") != mine:
        return
    kind = first.was().get("kind")
    if not kind or not first.ready():
        return
    base = pathlib.Path(os.environ.get("KEEPERS_BASE") or place.ROOT)
    keep = {first.libraries(kind), first.beside("python"), first.beside("exiftool"), first.window_folder() if first.came("window") != first.NEEDS["parts"]["mac"]["window"] else None}
    old = [d for d in [place.HOME / "libraries", *FOLDER.iterdir()] if d.is_dir() and (d.name == "libraries" or re.fullmatch(r"(lib|python|exiftool|window)-\w+(\.new|\.old)?|new", d.name)) and d not in keep and not base.is_relative_to(d)]
    models = {m["to"] for m in first.NEEDS["models"]}
    for f in (base / "cull/app/needs.json", *FOLDER.glob("*/cull/app/needs.json")):
        with contextlib.suppress(OSError, ValueError, KeyError):
            old += [place.HOME / m["to"] for m in json.loads(f.read_text("utf-8"))["models"] if m["to"].startswith("models/") and ".." not in m["to"] and not any(x == m["to"] or x.startswith(m["to"] + "/") or m["to"].startswith(x + "/") for x in models)]
    codes = {v for v in (mine, s.get("now"), s.get("before")) if v not in s.get("bad", [])}
    old += [d for d in FOLDER.iterdir() if d.is_dir() and number(d.name) > (0, 0, 0) and d.name not in codes]
    if first.LOADS.exists() and time.time() - first.LOADS.stat().st_mtime > 30 * DAY:
        old.append(first.LOADS)                           # of an update that was stopped, and never went on
    for d in {d for d in old if d.exists()}:
        gone = d.with_name(f"{d.name}.old")
        with contextlib.suppress(OSError):                # still in use: the next time
            os.replace(d, gone)
            shutil.rmtree(gone, ignore_errors=True) if gone.is_dir() else gone.unlink()
            if d.parent.parent == place.HOME / "models":
                d.parent.rmdir()                          # when nothing else is in it


def renew_icon():
    """On Windows the shortcuts show the file Keepers.ico beside the program. A new version may bring another one."""
    new, there = HERE / "icon.ico", place.HOME / "Keepers.ico"
    if system.WINDOWS and system.build() and new.exists() and there.exists() and new.read_bytes() != there.read_bytes():
        with contextlib.suppress(OSError):
            there.write_bytes(new.read_bytes())


def whole(name, version=None, most=1e6, tell=lambda share: None, tries=0):
    """A small file of a release. tries: how often it goes on after the line was cut, without anything that came in between."""
    data, failed = bytearray(), 0
    while True:
        before = len(data)
        try:
            ask = {"User-Agent": "Keepers"} | ({"Range": f"bytes={before}-"} if before else {})
            with urllib.request.urlopen(urllib.request.Request(first.published(name, version), headers=ask), timeout=20, context=first.context()) as r:
                if r.status == 200:                       # from the beginning, whatever was asked for
                    data.clear()
                size = len(data) + int(r.headers.get("Content-Length") or 0)
                while part := r.read(1 << 18):
                    data += part
                    if len(data) > most:
                        raise ValueError(f"{name} is larger than it should be")
                    tell(len(data) / max(size, len(data), 1))
            if len(data) >= size:
                return bytes(data)
            raise ConnectionError(f"{name} was cut after {len(data)} bytes")
        except (OSError, http.client.HTTPException) as e:
            failed = failed + 1 if len(data) <= before else 1
            if failed > tries or isinstance(e, urllib.error.HTTPError) and e.code < 500:
                raise
            logging.info("again (%s): %r", failed, e)
            for _ in range(2 ** failed - 1):
                time.sleep(1)
                tell(len(data) / max(size, len(data), 1) if data else 0.0)      # it may have been stopped meanwhile


class Update:
    """What the page shows about updates, and the one that is being installed."""
    def __init__(self):
        self.note, self.asked, self.doing, self.error, self.ready, self.looking, self.opening = None, 0.0, None, None, False, False, False
        self.reader = None
        self.helper, self.stopped = None, False

    def on(self):
        return bool(system.build()) and place.settings()["updates"]

    def look(self, now=False):
        """Reads update.json, at most once a day unless it is asked for."""
        if not system.build() or self.doing or not now and (self.looking or not self.on() or time.time() - self.asked < DAY):
            return
        if not self.looking:                              # it may be looking by itself just now
            self.looking, self.asked = True, time.time()
            self.reader = threading.Thread(target=self.read, daemon=True)
            self.reader.start()
        if now:
            self.reader.join(25)
            self.forgive()

    def forgive(self):
        """The user asks for a new version: then one that did not open, or that the user went back from, is offered again. It opens only after a click."""
        s, v = read(), self.note and self.note["version"]
        if v in s.get("bad", []) and not self.ready:
            mine = system.build() if (FOLDER / system.build()).is_dir() else None
            write({k: x for k, x in s.items() if k != "left"} | dict(bad=[b for b in s["bad"] if b != v], tries=0, last=0) | (dict(now=mine, before=None) if s.get("now") == v else {}))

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

    def least(self, n):
        """The version of Windows or macOS that the new version needs, when this one is older; else None."""
        with contextlib.suppress(ValueError, TypeError, KeyError):
            need = n["least"][first.SYSTEM]
            return need if system.release() < tuple(map(int, need.split("."))) else None

    def more(self, n):
        """How many bytes will be downloaded besides the program itself, because this computer does not have them: models, libraries that changed, Python, ExifTool and the window of a Mac."""
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
            kind, need, mine = first.was()["kind"], n["needs"], first.sizes(first.NEEDS)
            there, have = {x[:16] for x in first.held(first.libraries(kind))}, mine["parts"][first.SYSTEM]
            parts = {k: w for k, w in need["parts"][first.SYSTEM].items() if k != "window" and w != have.get(k)}
            window = n["dmg"]["size"] if system.MAC and need["parts"]["mac"]["window"] > first.came("window") else 0
            return sum(size for size, mark in need["models"] if [size, mark] not in mine["models"]) + sum(size for size, mark in need["files"][kind] if mark not in there) + sum(size for size, _ in parts.values()) + window
        return 0

    def before(self):
        """The version that opens when this one is given up, or None: this is the one that was installed."""
        if not system.build() or not HERE.is_relative_to(FOLDER.resolve()):
            return None
        s, base = read(), pathlib.Path(os.environ.get("KEEPERS_BASE") or place.ROOT) / "version.txt"
        v = s.get("before")
        return v if v and v != system.build() and v not in s.get("bad", []) and (FOLDER / v).is_dir() else base.read_text("utf-8").strip() if base.exists() else None

    def state(self):
        n, s = self.new(), read()
        bad = [v for v in s.get("bad", []) if v != s.get("left")]      # those that did not open, without the one that the user went back from
        out = dict(build=system.build(), on=self.on(), looking=self.looking, doing=self.doing, ready=self.ready, error=self.error, before=self.before(), failed=bad[-1] if bad and number(bad[-1]) > number(system.build()) else None, new=None)
        if n:
            out["new"] = dict(version=n["version"], date=str(n.get("date", "")), size=n["size"] + self.more(n), news=[str(t) for t in n.get("news", [])][:20], least=self.least(n))
        return out

    def go(self):
        """Gets the update and everything that it needs. The program stays open, and the new version is opened when open() says so, or the next time."""
        n = self.new()
        if not n or self.least(n) or self.doing or self.ready:
            return
        self.doing, self.error, self.stopped = dict(step=0, share=0.0, got=0, size=n["size"] + self.more(n)), None, False
        threading.Thread(target=self.install, args=(n,), daemon=True).start()

    def stop(self):
        """What was already downloaded stays, and it goes on from there the next time."""
        self.stopped = True
        if self.helper:
            system.end(self.helper)

    def install(self, n):
        try:
            v = ".".join(map(str, number(n["version"])))      # it becomes the name of a folder
            size = self.doing["size"] if self.doing else n["size"]
            data = whole("Keepers-update.zip", v, LARGEST, lambda share: self.tell(step=0, share=share * n["size"] / size, got=round(share * n["size"]), size=size), tries=4)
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
            self.prepare(to, n["size"])
            s = read()
            mine = system.build() if (FOLDER / system.build()).is_dir() else None
            write(dict(now=v, before=mine, bad=s.get("bad", []), tries=0, last=0, opened=s.get("opened")))
            self.ready = True
        except Exception as e:
            logging.exception("update")
            self.error = None if self.stopped else f"{e} Nothing was changed." if isinstance(e, first.Bad) else "There is not enough room on the drive for the update." if getattr(e, "errno", None) == 28 else "The update could not be downloaded. Nothing was changed. Try again later."
        self.doing = None

    def tell(self, **now):
        if self.stopped:
            raise Stopped
        self.doing = now

    def prepare(self, to, had):
        """The new version gets what it needs, in the Python that is here now. It says how far it is."""
        env = {k: v for k, v in os.environ.items() if k not in ("KEEPERS_EXIFTOOL", "PYTHONPATH")} | dict(KEEPERS_HOME=str(place.HOME), KEEPERS_BASE=os.environ.get("KEEPERS_BASE") or str(place.ROOT))
        self.helper = subprocess.Popen([system.PYTHON, "-X", "utf8", str(to / "cull/app/first.py"), "--prepare"], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8", env=env, **system.QUIET)
        last = {}
        try:
            for line in self.helper.stdout:
                last = json.loads(line)
                if "step" in last:
                    first_ = last["step"] == 0
                    self.tell(**last | (dict(got=last["got"] + had, size=last["size"] + had, share=(last["got"] + had) / (last["size"] + had)) if first_ else {}))
        finally:
            system.end(self.helper)
            self.helper = None
        if self.stopped:
            raise Stopped
        if not last.get("over"):
            raise first.Bad(last.get("error") or "The new version could not be prepared.")

    def back(self):
        """Gives this version up for the one before it. It is offered again only when the user asks for new versions; a newer one is offered by itself. Versions before 1.3 would say that it did not open, so they just offer it again."""
        if v := self.before():
            s, old = read(), number(v) < (1, 3, 0)
            write(s | (dict(now=v if (FOLDER / v).is_dir() else None, before=None) if old else dict(bad=[*s.get("bad", []), system.build()], left=system.build())) | dict(tries=0))
            self.ready = self.opening = True


def again(port, window):
    """Opens the program again, after this one has given its port back. The page that is already open finds it there."""
    system.launch([*system.installed(), "--port", str(port), "--shown" if window else "--no-window"], drop=("KEEPERS_BASE", "KEEPERS_EXIFTOOL", "KEEPERS_OPENED", "PYTHONPATH"))
