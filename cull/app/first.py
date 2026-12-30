"""What happens the first time Keepers is opened: it finds out what this computer has, downloads the libraries that fit it and the models from their publishers,
and checks that everything works. Goes on from where it stopped. needs.json says what is needed (installer/pins.py makes it); only what comes with Python is used here.
A newer version does the same for whatever it needs and the one before it did not: models, single libraries, another Python, another ExifTool, and on a Mac another window. All of
it gets a place of its own in the folder "updates", and nothing of the version before it is changed. So this file also has to run on the Python of older versions.
usage: first.py --prepare   for update.py: gets everything that this version needs while the one before it is still open. Says how far it is, a line of JSON at a time
       first.py --models    puts the downloaded models that are named in the input in their places
       first.py --check     tries the libraries and the models' place, and prints what they run on"""
import collections
import concurrent.futures as cf
import contextlib
import csv
import functools
import hashlib
import http.client
import http.server
import json
import logging
import os
import pathlib
import queue
import re
import shutil
import ssl
import struct
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [p for p in (str(HERE), str(HERE.parent)) if p not in sys.path]
import place
import system

NEEDS = json.loads((HERE / "needs.json").read_text("utf-8"))
HOME, LOADS, UPDATES = place.HOME, place.HOME / "downloads", place.HOME / "updates"
READY = (place.ROOT if place.ROOT.parent.name == "updates" else HOME) / "ready.json"      # what was found when everything of this version was tried
BASE = pathlib.Path(os.environ.get("KEEPERS_BASE") or place.ROOT)       # the program that was installed
SYSTEM = "mac" if system.MAC else "windows"
PAGE = "https://github.com/grisha1998/keepers-photo-culling/releases"
TRIAL = os.environ.get("KEEPERS_UPDATES")                 # another address, to try an update before it is published
OLD = dict(windows=dict(python="2f672c11688b2da2", exiftool="5f3fbd6803f8e585"), mac=dict(python="31560ea435133f1f", exiftool="1311af6c025f3bb9", window=1))      # what the installers before 1.3 had
PIECE, HANDS = 16 << 20, 8                                # a file is fetched in pieces of this size, so many at once
OPENED = dict(nvidia=5.2e9, processor=1.3e9, mac=1.2e9)   # the room that the libraries take when they are unpacked
DRIVER = 580                                              # the oldest NVIDIA driver that the libraries work with
CARD = 3.9e9                                              # the least memory of a graphics card that holds the models


class Bad(Exception):
    """Something that trying again does not mend. The text is for the user."""


# ---------- what this computer has
def computer():
    """{"chip", "memory", "card", "kind": the libraries that fit, "why": why not the card}"""
    card, why = system.nvidia(), ""
    kind = "mac" if system.MAC else "processor"
    if card and (card["level"] < 7.5 or card["memory"] < CARD):
        why = f"The graphics card {card['name']} is too old or too small for the models, so they run on the processor. That works, but takes several times longer."
    elif card and int(card["driver"].split(".")[0]) < DRIVER:
        why = f"The driver of the graphics card {card['name']} is too old ({card['driver']}). Update it from nvidia.com and open Keepers again, and a scan will be many times faster."
    elif card:
        kind = "nvidia"
    elif not system.MAC:
        why = "Keepers did not find an NVIDIA graphics card, so the models run on the processor. That works, but takes several times longer."
    return dict(chip=system.chip(), memory=system.memory(), card=card and card["name"], kind=os.environ.get("KEEPERS_KIND") or kind, why=why)


def mark(kind):
    """Stands for exactly these libraries and models, and for a Python and an ExifTool that are not the first ones."""
    rows, other = [NEEDS["libraries"][kind], NEEDS["models"]], [NEEDS["parts"][SYSTEM][x]["sha256"][:16] for x in ("python", "exiftool")]
    if other != [OLD[SYSTEM][x] for x in ("python", "exiftool")]:
        rows.append(other)
    return hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()[:16]


def sizes(needs):
    """What a version needs, in short, so that another version can tell what it would have to download: [bytes, a mark that changes with the files] of the libraries of every kind of
    computer together, of every model, of every single library, and of Python and ExifTool. Versions before 1.3 read the first two, so they stay as they are."""
    short = lambda rows: [sum(w["size"] for w in rows), hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()[:16]]
    return dict(libraries={kind: short(rows) for kind, rows in needs["libraries"].items()}, models=[short([m]) for m in needs["models"]],
                files={kind: [[w["size"], w["sha256"][:16]] for w in rows] for kind, rows in needs["libraries"].items()},
                parts={s: {k: [w["size"], w["sha256"][:16]] if isinstance(w, dict) else w for k, w in rows.items()} for s, rows in needs["parts"].items()})


def was():
    """What was found when these libraries and models were tried, by this version or by another one that needs the same: {"mark", "kind", "on"}. Else what the installed version found, or {}."""
    found = {}
    for f in (HOME / "ready.json", READY, *UPDATES.glob("*/ready.json")):
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError):
            r = json.loads(f.read_text("utf-8"))
            if r["mark"] == mark(r["kind"]):
                return r
            found = found or r
    return found


def ready():
    r = was()
    return bool(r) and r["mark"] == mark(r["kind"]) and not missing(r["kind"])


def missing(kind):
    """What is still to be downloaded: [(what, the file that it is downloaded to)]"""
    out = [(w, LOADS / f"{x} {w['sha256'][:8]}") for x in ("python", "exiftool") if (at := beside(x)) and not at.exists() for w in [NEEDS["parts"][SYSTEM][x]]]
    if not libraries_there(kind):
        have = kept(kind)
        out += [(w, wheel(w)) for w in NEEDS["libraries"][kind] if w["sha256"] not in have]
    out += [(m, LOADS / re.sub(r"\W+", "_", m["to"])) for m in NEEDS["models"] if not model_there(m)]
    return out + ([(w, LOADS / f"Keepers {w['sha256'][:8]}.dmg")] if (w := window_needed()) else [])


# ---------- where the parts of this version are. What was installed is used when it is the same; anything else is in the folder of the updates
def came(what):
    """The Python or the ExifTool that was installed, by the beginning of its fingerprint, and the window of a Mac by its number."""
    with contextlib.suppress(OSError, ValueError, KeyError):
        w = json.loads((BASE / "cull/app/needs.json").read_text("utf-8"))["parts"][SYSTEM][what]
        return w["sha256"][:16] if isinstance(w, dict) else w
    return OLD[SYSTEM].get(what)


def beside(what):
    """The folder of the Python or of the ExifTool of this version, when it is not the one that was installed; else None."""
    good = NEEDS["parts"][SYSTEM][what]["sha256"]
    return UPDATES / f"{what}-{good[:8]}" if system.build() and good[:16] != came(what) else None


def python(quiet=False):
    """The Python of this version. quiet: the one without a window of its own, on Windows."""
    at = beside("python") or BASE.parent / "python"
    if not system.build() or not beside("python") and not at.exists():      # where it is developed, it is the one that runs now
        return sys.executable if quiet else system.PYTHON
    return str(at / (("pythonw.exe" if quiet else "python.exe") if system.WINDOWS else "bin/python3"))


def other():
    """Whether this version has a Python of its own that is ready, and this is not it."""
    own = pathlib.Path(python())
    return own.exists() and own.parent.resolve() != pathlib.Path(sys.executable).parent.resolve()


def libraries(kind):
    """The folder with the libraries of this version. The first ones are in "libraries"; an update that needs others leaves those alone, so that there is a way back."""
    first_, own = HOME / "libraries", UPDATES / f"lib-{hashlib.sha256(json.dumps(wanted(kind)).encode()).hexdigest()[:8]}"
    return own if held(first_) != wanted(kind) and (first_.exists() or own.exists()) else first_


def wanted(kind):
    return [w["sha256"] for w in NEEDS["libraries"][kind]]


def held(at):
    """The fingerprints of the libraries in a folder."""
    with contextlib.suppress(OSError, ValueError):
        return json.loads((at / "keepers.json").read_text("utf-8"))
    return []


def libraries_there(kind):
    return held(libraries(kind)) == wanted(kind)


def wheel(w):
    return LOADS / urllib.parse.unquote(w["url"].rsplit("/", 1)[-1])


def way(name):
    """Where a file of a wheel belongs in the folder of the libraries, in parts; () when it is not needed. A wheel is a zip file whose folders are already the right ones, but for those in name.data."""
    out = pathlib.PurePosixPath(name).parts
    if ".." in out or pathlib.PurePosixPath(name).is_absolute() or ":" in name:
        raise Bad(f"{name} does not belong in a library")
    if out and out[0].endswith(".data"):
        return out[2:] if out[1] in ("purelib", "platlib") else ()
    return out


@functools.cache
def listed(at, name):
    """The files of one library in a folder, from the list that every library brings with it. None if one of them is not there as it should be."""
    out = []
    try:
        with open(at / f"{name}.dist-info/RECORD", encoding="utf-8", newline="") as f:
            for path, _, size in csv.reader(f):
                if to := way(path):
                    if (at.joinpath(*to)).stat().st_size != int(size or -1) and size:
                        return None
                    out.append(to)
    except (OSError, ValueError, Bad):
        return None
    return out


def kept(kind):
    """The libraries of this version that another version already has, so that only what changed is downloaded: {fingerprint: (the folder, the files)}"""
    out = {}
    for at in (HOME / "libraries", *sorted(UPDATES.glob("lib-*"))):
        there = set(held(at))
        for w in NEEDS["libraries"][kind]:
            if w["sha256"] in there and w["sha256"] not in out and (files := listed(at, "-".join(wheel(w).name.split("-")[:2]))):
                out[w["sha256"]] = at, files
    return out


def model_there(m):
    to = HOME / m["to"]
    if "take" in m:
        return all((to / f).exists() for f in m["take"])
    return to.exists() and to.stat().st_size == m.get("made", m["size"])      # a file gets its name only after it was checked


# ---------- downloading
def context():
    c = ssl.create_default_context()
    if not c.cert_store_stats()["x509_ca"] and pathlib.Path("/etc/ssl/cert.pem").exists():
        c.load_verify_locations("/etc/ssl/cert.pem")
    return c


class Load:
    """Downloads files in pieces, several at once. What is there is written down, so that it can go on another day."""
    def __init__(self, files):
        self.files, self.stopped, self.waiting, self.error = files, False, False, None
        self.size, self.got, self.lock, self.tls = sum(w["size"] for w, _ in files), 0, threading.Lock(), context()
        self.pieces, self.left, self.last = queue.SimpleQueue(), {}, time.time()
        for w, to in files:
            to.parent.mkdir(parents=True, exist_ok=True)
            part, note = self.part(to)
            done = set(json.loads(note.read_text("utf-8"))) if note.exists() and part.exists() else set()
            if to.exists():
                self.got += w["size"]
                continue
            part.touch()                                  # it grows as the pieces come; making it as large as it will be would first write gigabytes of zeros
            todo, at = [], 0
            for a, b in w.get("ranges") or [[0, w["size"] - 1]]:
                for start in range(a, b + 1, PIECE):
                    end = min(b, start + PIECE - 1)
                    if at in done:
                        self.got += end - start + 1
                    else:
                        todo.append((w, to, start, end, at))
                    at += end - start + 1
            self.left[to] = [len(todo), done]
            for p in todo:
                self.pieces.put(p)
            if not todo:
                self.close(w, to)

    def part(self, to):
        return to.with_name(to.name + ".part"), to.with_name(to.name + ".pieces")

    def run(self):
        with cf.ThreadPoolExecutor(HANDS) as pool:
            list(pool.map(lambda _: self.hand(), range(HANDS)))
        if self.error:
            raise self.error
        return not self.stopped

    def hand(self):
        while not self.stopped and not self.error:
            try:
                piece = self.pieces.get_nowait()
            except queue.Empty:
                return
            try:
                self.fetch(*piece)
            except Exception as e:
                self.error = e if isinstance(e, Bad) else Bad(f"{piece[1].name}: {e}")
                logging.exception("download")

    def fetch(self, w, to, start, end, at):
        tries, here, part, short = 0, 0, self.part(to)[0], urllib.parse.urlsplit(w["url"]).hostname
        while not self.stopped:
            before, whole = here, False                   # after a cut it goes on from where it was, also in the middle of a piece
            try:
                r = urllib.request.Request(w["url"], headers={"User-Agent": "Keepers", "Range": f"bytes={start + here}-{end}"})
                with urllib.request.urlopen(r, timeout=30, context=self.tls) as f, open(part, "r+b") as out:
                    if f.status == 200:                   # it sends the whole file
                        left = start + here
                        while left:
                            left -= len(f.read(min(left, 1 << 18)) or self.cut())
                    out.seek(at + here)
                    while here < end - start + 1 and not self.stopped:
                        b = f.read(min(end - start + 1 - here, 1 << 18)) or self.cut()
                        out.write(b)
                        here += len(b)
                        with self.lock:
                            self.got += len(b)
                            self.last, self.waiting = time.time(), False
                whole = here == end - start + 1           # said only after the file was closed: until then the last of it may not be on the disk
            except (OSError, EOFError, http.client.HTTPException) as e:
                if isinstance(e, urllib.error.HTTPError) and e.code in (401, 403, 404, 410) and tries >= 3:
                    raise Bad(f"{short} no longer offers {urllib.parse.unquote(w['url'].rsplit('/', 1)[-1])} (error {e.code}). A newer version of Keepers is needed.")
                if isinstance(e, OSError) and e.errno == 28:
                    raise Bad("The disk is full. Make room and try again.")
                tries = tries + 1 if here == before else 1
                self.waiting = time.time() - self.last > 15
                logging.info("again (%s): %s %r", tries, to.name, e)
            if whole:
                return self.done(w, to, at)               # not inside the try: a piece that is there is never counted twice
            for _ in range(min(30, 2 ** min(tries, 5))):
                if self.stopped:
                    return
                time.sleep(1)

    def cut(self):
        raise EOFError("the connection was cut")

    def done(self, w, to, at):
        with self.lock:
            entry = self.left[to]
            entry[0] -= 1
            entry[1].add(at)
            note = self.part(to)[1]
            note.with_suffix(".new").write_text(json.dumps(sorted(entry[1])), "utf-8")
            system.swap(note.with_suffix(".new"), note)
            last = not entry[0]
        if last:
            self.close(w, to)

    def close(self, w, to):
        part, note = self.part(to)
        if "sha256" in w and print_of(part) != w["sha256"]:
            note.unlink(missing_ok=True)
            part.unlink()
            raise Bad(f"{to.name} did not arrive as it was published. Try again.")
        system.swap(part, to)
        note.unlink(missing_ok=True)


def print_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while b := f.read(1 << 22):
            h.update(b)
    return h.hexdigest()


# ---------- putting it in place
def python_from(f, to):
    """A Python of its own, as astral-sh publishes it: an archive with one folder, python."""
    box = to.with_name(f"{to.name}.new")
    shutil.rmtree(box, ignore_errors=True)
    with tarfile.open(f) as t:
        t.extractall(box, filter="tar")
    system.swap(box / "python", to)
    box.rmdir()


def exiftool_from(f, to):
    """ExifTool, from the file for Windows or from the one for all others. What it does not need to read photos is left out."""
    box = to.with_name(f"{to.name}.new")
    shutil.rmtree(box, ignore_errors=True)
    if zipfile.is_zipfile(f):
        with zipfile.ZipFile(f) as z:
            z.extractall(box)
        inner = next(box.glob("exiftool-*"))
        os.replace(inner / "exiftool(-k).exe", inner / "exiftool.exe")
    else:
        with tarfile.open(f) as t:
            t.extractall(box, filter="data")
        inner = next(box.glob("Image-ExifTool-*"))
        for x in ("t", "html", "config_files", "arg_files", "build_geolocation", "windows_exiftool"):
            shutil.rmtree(inner / x, ignore_errors=True)
    system.swap(inner, to)
    shutil.rmtree(box, ignore_errors=True)


def link(a, b):
    """The same file in a second folder: it takes no room and no time. A drive that cannot do that, such as one for both Windows and a Mac, gets a copy."""
    try:
        os.link(a, b)
    except FileExistsError:                               # two libraries bring the same file
        pass
    except OSError:
        shutil.copy2(a, b)


def unpack(kind, tell):
    """The libraries into one folder: what another version already has, and what was downloaded."""
    new, to_, have = HOME / "libraries.new", libraries(kind), kept(kind)
    shutil.rmtree(new, ignore_errors=True)
    new.mkdir(parents=True)
    files = [wheel(w) for w in NEEDS["libraries"][kind] if w["sha256"] not in have]
    all_, done = sum(f.stat().st_size for f in files), 0
    for at, rows in have.values():
        for x in rows:
            to = new.joinpath(*x)
            to.parent.mkdir(parents=True, exist_ok=True)
            link(at.joinpath(*x), to)

    def one(f):
        nonlocal done
        with zipfile.ZipFile(f) as z:
            for i in z.infolist():
                if i.is_dir() or not (x := way(i.filename)):
                    continue
                to = new.joinpath(*x)
                to.parent.mkdir(parents=True, exist_ok=True)
                to.unlink(missing_ok=True)                # never into a file that another version has too
                with z.open(i) as a, open(to, "wb") as b:
                    shutil.copyfileobj(a, b, 1 << 20)
                if not system.WINDOWS and i.external_attr >> 16 & 0o111:
                    to.chmod(0o755)
        done += f.stat().st_size
        tell(done / all_)
    with cf.ThreadPoolExecutor(4) as pool:
        list(pool.map(one, files))
    (new / "keepers.json").write_text(json.dumps(wanted(kind)), "utf-8")
    shutil.rmtree(to_, ignore_errors=True)                # only one that was not finished
    if to_.exists():
        raise Bad("The old libraries are in use. Restart the computer and open Keepers again.")
    to_.parent.mkdir(parents=True, exist_ok=True)
    system.swap(new, to_)


def build(m, f, to):
    """The part of a model that was cut out of the published file, as a file of its own (safetensors: a table, then the numbers)."""
    import numpy as np
    kinds, table, at = dict(F32=np.float32, F16=np.float16), {}, 0
    for k, (_, shape, _, kind) in m["tensors"].items():
        size = int(np.prod(shape, dtype=np.int64)) * kinds[kind]().itemsize
        table[k] = dict(dtype=kind, shape=shape, data_offsets=[at, at + size])
        at += size
    head = json.dumps(table, separators=(",", ":")).encode()
    head += b" " * (-len(head) % 8)
    starts, total = [], 0                                 # where each range of the published file begins in the downloaded one
    for a, b in m["ranges"]:
        starts.append((a, b, total - a))
        total += b - a + 1
    part, h = to.with_name(to.name + ".part"), hashlib.sha256()
    with open(f, "rb") as src, open(part, "wb") as out:
        out.write(struct.pack("<Q", len(head)) + head)
        for k, (was, shape, offset, kind) in m["tensors"].items():
            src.seek(offset + next(s for a, b, s in starts if a <= offset <= b))
            x = np.frombuffer(src.read(int(np.prod(shape, dtype=np.int64)) * kinds[was]().itemsize), kinds[was]).astype(kinds[kind]).tobytes()
            h.update(k.encode() + x)
            out.write(x)
    if h.hexdigest() != m["sum"]:
        part.unlink()
        f.unlink()
        raise Bad(f"{to.name} did not arrive as it was published. Try again.")
    system.swap(part, to)


def put(m, f):
    """A downloaded model to its place."""
    to = HOME / m["to"]
    to.parent.mkdir(parents=True, exist_ok=True)
    if "take" in m:
        to.mkdir(exist_ok=True)
        with zipfile.ZipFile(f) as z:
            for name, good in m["take"].items():
                i = next(i for i in z.infolist() if pathlib.PurePosixPath(i.filename).name == name)
                part = to / f"{name}.part"
                with z.open(i) as a, open(part, "wb") as b:
                    shutil.copyfileobj(a, b, 1 << 20)
                if print_of(part) != good:
                    raise Bad(f"{name} did not arrive as it was published. Try again.")
                system.swap(part, to / name)
    elif "tensors" in m:
        build(m, f, to)
    else:
        return system.swap(f, to)
    f.unlink()


# ---------- the window of a Mac is a program of its own, Keepers.app. A newer one comes in the disk image of the release
def window_folder():
    return UPDATES / f"window-{NEEDS['parts']['mac']['window']}"


def window_needed():
    """What to download when this version was made for a newer window than the one that is open. It also works in the older one, so without internet it just stays."""
    f = HERE / "window.json"                              # written by installer/pack.py: the size and the fingerprint of Keepers.dmg
    if not system.MAC or not os.environ.get("KEEPERS_SHELL") or came("window") >= NEEDS["parts"]["mac"]["window"] or window_folder().exists() or not f.exists():
        return None
    return json.loads(f.read_text("utf-8")) | dict(url=published("Keepers.dmg", system.build()))


def published(name, version=None):
    """The address of a file of a release, or of the newest one."""
    return f"{TRIAL.rstrip('/')}/{name}" if TRIAL else f"{PAGE}/download/v{version}/{name}" if version else f"{PAGE}/latest/download/{name}"


def window_from(f):
    """Takes Keepers.app out of the disk image. If that does not work, the folder stays empty, and the window that is there goes on."""
    to, at = window_folder(), LOADS / "disk"
    new = to.with_name(f"{to.name}.new")
    shutil.rmtree(new, ignore_errors=True)
    new.mkdir(parents=True)
    at.mkdir(exist_ok=True)
    say = lambda *words: subprocess.run(words, check=True, capture_output=True, timeout=300)
    try:
        say("/usr/bin/hdiutil", "attach", "-nobrowse", "-readonly", "-noautoopen", "-mountpoint", str(at), str(f))
        try:
            say("/usr/bin/ditto", str(at / "Keepers.app"), str(new / "Keepers.app"))
        finally:
            say("/usr/bin/hdiutil", "detach", "-force", str(at))
        say("/usr/bin/codesign", "--verify", "--strict", str(new / "Keepers.app"))
    except (OSError, subprocess.SubprocessError) as e:
        logging.exception("window: %s", getattr(e, "stderr", ""))
        shutil.rmtree(new, ignore_errors=True)
        new.mkdir(parents=True, exist_ok=True)
    system.swap(new, to)


def window_waits():
    """Whether there is a newer window than the one that is open. It takes over the second time that this version opens: until then the old app is the way back."""
    with contextlib.suppress(OSError, ValueError, AttributeError):
        if json.loads((UPDATES / "state.json").read_text("utf-8")).get("opened") != system.build():
            return False
    return system.MAC and bool(os.environ.get("KEEPERS_SHELL")) and came("window") < NEEDS["parts"]["mac"]["window"] and (window_folder() / "Keepers.app").exists()


def renew_window():
    """Puts the newer Keepers.app in the place of the old one, and opens it. macOS may not let an app be replaced; then the newer one is opened from where it is, now and every time."""
    new, stays = window_folder() / "Keepers.app", window_folder() / "stays"
    app = next((p for p in BASE.parents if p.suffix == ".app"), None)
    rows = [line.strip().split(None, 1) for line in subprocess.run(["/bin/ps", "-axo", "pid=,comm="], capture_output=True, text=True).stdout.splitlines()]
    open_ = [r[0] for r in rows if len(r) == 2 and r[1].endswith("/Keepers.app/Contents/MacOS/Keepers")]
    at, old = new, None
    if app and not stays.exists():
        ready_, old = app.with_name(".Keepers new.app"), app.with_name(".Keepers old.app")
        try:
            for x in (ready_, old):
                if x.exists():
                    shutil.rmtree(x)
            subprocess.run(["/usr/bin/ditto", str(new), str(ready_)], check=True, capture_output=True, timeout=300)
            os.rename(app, old)
            try:
                os.rename(ready_, app)
            except OSError:
                os.rename(old, app)
                raise
            at = app
        except (OSError, subprocess.SubprocessError) as e:
            logging.exception("the app was not replaced: %s", getattr(e, "stderr", ""))
            shutil.rmtree(ready_, ignore_errors=True)
            old = None
            stays.touch()
    # a small helper goes on when this Python, which may lie in the old app, has ended
    script = 'old=$1; app=$2; shift 2; while [ "$1" != -- ]; do kill "$1"; n=0; while kill -0 "$1" 2> /dev/null && [ $n -lt 50 ]; do sleep 0.2; n=$((n+1)); done; shift; done; shift; ' \
             '[ -n "$old" ] && rm -rf "$old"; exec /usr/bin/open "$@" "$app"'
    trial = [w for k in ("KEEPERS_HOME", "KEEPERS_UPDATES", "KEEPERS_PICTURE") if TRIAL and k in os.environ for w in ("--env", f"{k}={os.environ[k]}")]
    logging.info("the window is opened again: %s", at)
    system.launch(["/bin/sh", "-c", script, "sh", str(old or ""), str(at), *open_, "--", *trial], drop=[k for k in os.environ if k.startswith(("KEEPERS_", "PYTHON"))])


class Setup:
    """All of it, one step after the other. The page asks for state()."""
    STEPS = ("Downloading", "Installing the libraries", "Preparing the models", "Checking that everything works")

    def __init__(self):
        self.computer = computer()
        self.kind, self.step, self.share, self.error, self.on, self.over, self.load, self.rates = self.computer["kind"], 0, 0.0, None, False, False, None, collections.deque(maxlen=20)
        self.asked, self.closed, self.back = 0, False, False

    def busy(self):
        return self.on

    def state(self):
        need, left = missing(self.kind) if not self.on else [], 0
        if self.load and self.on and self.step == 0:
            self.rates.append((time.time(), self.load.got))
            (t0, a), (t1, b) = self.rates[0], self.rates[-1]
            speed = max(0, b - a) / max(1, t1 - t0)
            left = (self.load.size - self.load.got) / speed if speed > 1e4 and t1 - t0 > 3 else None
            self.share = self.load.got / max(1, self.load.size)
        else:
            speed = 0
        size = self.load.size if self.load and self.on else sum(w["size"] for w, _ in need)
        return dict(app="keepers", build=system.build(), setup=True, home=str(HOME), computer=self.computer, kind=self.kind, size=size, room=self.room() if not self.on else 0, free=shutil.disk_usage(HOME).free, steps=self.STEPS, step=self.step, again=bool(was()), back=place.ROOT.parent.name == "updates",
                    share=self.share, got=self.load.got if self.load else 0, speed=speed, left=left, waiting=bool(self.load and self.load.waiting), begun=LOADS.exists(), error=self.error, on=self.on, over=self.over)

    def room(self):
        """How many bytes must be free: the downloads, the unpacked libraries, and the largest model twice while it is prepared."""
        there = sum(p.stat().st_size for p in LOADS.glob("*") if p.is_file()) if LOADS.exists() else 0
        need, all_ = missing(self.kind), NEEDS["libraries"][self.kind]
        new = {w["sha256"] for w, _ in need if "sha256" in w}
        part = sum(w["size"] for w in all_ if w["sha256"] in new) / sum(w["size"] for w in all_)      # the others are only linked
        return max(0, int(sum(w["size"] for w, _ in need) - there + part * OPENED[self.kind] + 2e9)) if need else 0

    def start(self):
        if self.on or self.over:
            return
        if self.room() > shutil.disk_usage(HOME).free:
            raise Bad(f"There is not enough room: {self.room() / 1e9:.0f} GB are needed, and {shutil.disk_usage(HOME).free / 1e9:.0f} GB are free.")
        self.on, self.error, self.step, self.share = True, None, 0, 0.0
        self.rates.clear()
        threading.Thread(target=self.run, daemon=True).start()

    def stop(self):
        if self.load and self.step == 0:
            self.load.stopped = True

    def tell(self, share):
        self.share = share

    def run(self):
        try:
            with place.awake():
                self.work()
        except Exception as e:
            logging.exception("setup")
            self.error = str(e) if isinstance(e, Bad) else "The disk is full. Make room and try again." if getattr(e, "errno", None) == 28 else f"{type(e).__name__}: {e}"
        self.on = False

    def work(self):
        files = missing(self.kind)
        self.load = None
        self.load = Load(files)
        if not self.load.run():
            return
        self.step, self.share = 1, 0.0
        for x, make in (("python", python_from), ("exiftool", exiftool_from)):
            for w, f in files:
                if w is NEEDS["parts"][SYSTEM][x]:
                    make(f, beside(x))
        for w, f in files:
            if f.suffix == ".dmg":
                window_from(f)
        if not libraries_there(self.kind):
            unpack(self.kind, self.tell)
        self.step, self.share = 2, 0.0
        if models := [[m, str(f)] for m, f in files if "to" in m]:
            self.put(models)
        self.step, self.share = 3, 0.0
        r = self.tried("--check")
        if r.returncode:
            raise Bad("The libraries do not start on this computer. The details are in app.log.")
        shutil.rmtree(LOADS, ignore_errors=True)
        READY.write_text(json.dumps(dict(mark=mark(self.kind), kind=self.kind, on=json.loads(r.stdout.strip().splitlines()[-1]))), "utf-8")
        self.over = True

    def tried(self, what):
        """Runs check() or opens() in the Python of this version."""
        r = subprocess.run([python(), str(pathlib.Path(__file__)), what], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900, env=self.around(), **system.QUIET)
        logging.info("%s: %s %s", what.strip("-"), r.stdout[-2000:], r.stderr[-4000:])
        return r

    def around(self):
        """What a step that runs in the Python of this version finds around it."""
        return {k: v for k, v in os.environ.items() if k != "KEEPERS_EXIFTOOL"} | dict(PYTHONPATH=str(libraries(self.kind)), PYTHONUTF8="1", KEEPERS_HOME=str(HOME), KEEPERS_BASE=str(BASE))

    def put(self, models):
        """The models are prepared with the libraries of this version, which may be made for another Python than the one that runs now."""
        p = subprocess.Popen([python(), str(pathlib.Path(__file__)), "--models"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace", env=self.around(), **system.QUIET)
        p.stdin.write(json.dumps(models))
        p.stdin.close()
        last = ""
        for line in p.stdout:
            last = line.strip() or last
            if line.startswith("done "):
                self.share = int(line.split()[1]) / len(models)
            else:
                logging.info("models: %s", line.rstrip())
        if p.wait():
            raise Bad(last.removeprefix("bad ") if last.startswith("bad ") else f"The models could not be prepared: {last}")


def put_all():
    """--models: [[model, its downloaded file], ...] is in the input."""
    for i, (m, f) in enumerate(json.load(sys.stdin)):
        try:
            put(m, pathlib.Path(f))
        except Bad as e:
            sys.exit(print(f"bad {e}", flush=True) or 1)
        print(f"done {i + 1}", flush=True)


def prepare():
    """--prepare: the last line says whether everything is there: {"over": true}, or {"error": why not}."""
    logging.basicConfig(filename=HOME / "app.log", level=logging.INFO, format="%(asctime)s %(message)s", encoding="utf-8")
    say = lambda **more: print(json.dumps(more), flush=True)      # when nobody listens any more, this ends the program
    s = Setup()
    if ready():
        fine = s.tried("--opens")
        return say(over=not fine.returncode, error="The new version does not start on this computer." if fine.returncode else None)
    try:
        s.start()
    except Bad as e:
        return say(error=str(e))
    while s.on:
        time.sleep(0.4)
        now = s.state()
        say(**{k: now[k] for k in ("step", "steps", "share", "got", "size", "speed", "left", "waiting")})
    say(over=s.over, error=s.error)


def exiftool():
    """Tells the others where the ExifTool of this version is. On Windows it does not start from a folder whose name has letters outside English, such as one in Hebrew. There it gets a copy in a folder that all users share."""
    os.environ.pop("KEEPERS_EXIFTOOL", None)
    here, name = beside("exiftool") or place.TOOLS / "exiftool", "exiftool.exe" if system.WINDOWS else "exiftool"
    if system.WINDOWS and not str(here).isascii() and here.exists():
        to = pathlib.Path(os.environ.get("ProgramData", "C:/ProgramData"), "Keepers", f"exiftool {NEEDS['parts'][SYSTEM]['exiftool']['sha256'][:8]}")
        if not to.exists():
            new = to.with_name(f"{to.name} {os.getpid()}")
            shutil.copytree(here, new)
            with contextlib.suppress(OSError):            # another Keepers was faster
                os.replace(new, to)
        here = to
    if beside("exiftool") or here != place.TOOLS / "exiftool":
        os.environ["KEEPERS_EXIFTOOL"] = str(here / name)


def opens():
    """The program itself is loaded, as far as it can be without opening it."""
    import server                                         # noqa: F401


def check():
    """Every library is loaded, and the place for the models adds and multiplies like the processor does."""
    exiftool()                                            # first of all: the others look for it when they are loaded
    opens()
    import cv2, numpy, onnxruntime, PIL, rawpy, safetensors, scipy, sklearn, timm, tokenizers, torch, torchvision, transformers, ultralytics      # noqa: F401, E401
    import camera
    import device
    said = subprocess.run([*camera.EXIFTOOL, "-ver"], capture_output=True, text=True, errors="replace", **system.QUIET)
    if said.returncode or not said.stdout.strip():
        raise SystemExit(f"ExifTool does not start: {said.stderr.strip()[:300]}")
    x = torch.linspace(-1, 1, 256 * 256).view(1, 1, 256, 256)
    a = torch.nn.functional.conv2d(x, x[..., :9, :9]).softmax(-1)
    b = torch.nn.functional.conv2d(x.to(device.name()), x[..., :9, :9].to(device.name())).softmax(-1).cpu()
    if not torch.allclose(a, b, atol=1e-3):
        raise SystemExit("the graphics card gives other answers than the processor")
    print(json.dumps(dict(device=device.name(), exiftool=said.stdout.strip(), providers=onnxruntime.get_available_providers(), torch=torch.__version__)))


# ---------- the page
def handler(setup, port):
    hosts, kinds = {f"127.0.0.1:{port}", f"localhost:{port}"}, {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".png": "image/png"}

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def send(self, code, body=b"", kind="application/json"):
            if not isinstance(body, bytes):
                body = json.dumps(body).encode()
            self.send_response(code)
            for k, v in {"Content-Type": kind, "Content-Length": len(body), "Cache-Control": "no-store", "Cross-Origin-Resource-Policy": "same-origin", "X-Content-Type-Options": "nosniff",
                         "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'"}.items():
                self.send_header(k, str(v))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            setup.asked = time.time()
            route = self.path.split("?")[0]
            if self.headers.get("Host") not in hosts:     # only this page, on this computer
                return self.send(403)
            if route in ("/api/setup", "/api/ping"):
                return self.send(200, setup.state())
            if route == "/" or re.fullmatch(r"/(js/)?[\w-]+\.(js|css|png)", route):
                f = HERE / "static" / (route[1:] or "setup.html")
                return self.send(200, f.read_bytes(), kinds[f.suffix]) if f.exists() else self.send(404)
            self.send(404)

        def do_POST(self):
            size = int(self.headers.get("Content-Length") or 0)
            if self.headers.get("Host") not in hosts or not 0 < size < 1000 or self.headers.get("X-Keepers") != "1" or self.path not in ("/api/setup", "/api/close"):
                return self.send(403)
            if self.path == "/api/close":
                setup.stop()
                setup.closed = True
                return self.send(200, dict(closed=True))
            try:
                asked = json.loads(self.rfile.read(size))
                if asked.get("back"):                     # to the version before this one
                    setup.stop()
                    setup.back = setup.closed = True
                else:
                    (setup.start if asked.get("go") else setup.stop)()
            except Bad as e:
                return self.send(409, dict(error=str(e)))
            self.send(200, setup.state())

    return Handler


def main(port, window, opened=lambda: None):
    """Shows the page until everything is in place. Returns whether it is; or "back" when the version before this one was asked for."""
    HOME.mkdir(parents=True, exist_ok=True)
    setup = Setup()
    logging.info("first time: %s", setup.computer)
    if was():                                             # it was set up before, and this version needs something more: that is fetched without asking again
        with contextlib.suppress(Bad):
            setup.start()

    class Server(http.server.ThreadingHTTPServer):
        daemon_threads, allow_reuse_address = True, not system.WINDOWS
    server = Server(("127.0.0.1", port), handler(setup, port))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    opened()
    setup.asked = time.time()
    window()
    while not setup.over and not setup.closed and (setup.on or time.time() - setup.asked < 300):      # the window was closed, and nothing is being downloaded
        time.sleep(0.5)
    time.sleep(2.5)                                       # the page sees that it is over, and waits for the program
    server.shutdown()
    server.server_close()
    return "back" if setup.back else setup.over


if __name__ == "__main__":
    for word, what in {"--check": check, "--opens": opens, "--models": put_all, "--prepare": prepare}.items():
        if word in sys.argv:
            what()
