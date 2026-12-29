"""What happens the first time Keepers is opened: it finds out what this computer has, downloads the libraries that fit it and the models from their publishers,
and checks that everything works. Goes on from where it stopped. needs.json says what is needed (installer/pins.py makes it); only what comes with Python is used here.
usage: first.py --check     tries the libraries and the models' place, and prints what they run on"""
import collections
import concurrent.futures as cf
import contextlib
import hashlib
import http.client
import http.server
import importlib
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
HOME, LIBRARIES, READY, LOADS = place.HOME, place.HOME / "libraries", place.HOME / "ready.json", place.HOME / "downloads"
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
    """Stands for exactly these libraries and models."""
    return hashlib.sha256(json.dumps([NEEDS["libraries"][kind], NEEDS["models"]], sort_keys=True).encode()).hexdigest()[:16]


def sizes(needs):
    """What a version needs, in short, so that another version can tell what it would have to download: [bytes, a mark that changes with the files] of the libraries of every kind of computer, and of every model"""
    short = lambda rows: [sum(w["size"] for w in rows), hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()[:16]]
    return dict(libraries={kind: short(rows) for kind, rows in needs["libraries"].items()}, models=[short([m]) for m in needs["models"]])


def ready():
    try:
        r = json.loads(READY.read_text("utf-8"))
        return r["mark"] == mark(r["kind"])
    except (OSError, ValueError, KeyError):
        return False


def missing(kind):
    """What is still to be downloaded: [(what, the file that it is downloaded to)]"""
    out = [] if libraries_there(kind) else [(w, LOADS / urllib.parse.unquote(w["url"].rsplit("/", 1)[-1])) for w in NEEDS["libraries"][kind]]
    return out + [(m, LOADS / re.sub(r"\W+", "_", m["to"])) for m in NEEDS["models"] if not model_there(m)]


def libraries_there(kind):
    f = LIBRARIES / "keepers.json"
    return f.exists() and json.loads(f.read_text("utf-8")) == [w["sha256"] for w in NEEDS["libraries"][kind]]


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
        tries, part, short = 0, self.part(to)[0], urllib.parse.urlsplit(w["url"]).hostname
        while not self.stopped:
            here, whole = 0, False
            try:
                r = urllib.request.Request(w["url"], headers={"User-Agent": "Mozilla/5.0", "Range": f"bytes={start}-{end}"})
                with urllib.request.urlopen(r, timeout=30, context=self.tls) as f, open(part, "r+b") as out:
                    if f.status == 200:                   # it sends the whole file
                        left = start
                        while left:
                            left -= len(f.read(min(left, 1 << 18)) or self.cut())
                    out.seek(at)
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
                tries += 1
                self.waiting = time.time() - self.last > 15
                logging.info("again (%s): %s %r", tries, to.name, e)
            if whole:
                return self.done(w, to, at)               # not inside the try: a piece that is there is never counted twice
            with self.lock:
                self.got -= here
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
def unpack(kind, tell):
    """The libraries into one folder. A wheel is a zip file whose folders are already the right ones, but for those in name.data."""
    new = HOME / "libraries.new"
    shutil.rmtree(new, ignore_errors=True)
    files = [LOADS / urllib.parse.unquote(w["url"].rsplit("/", 1)[-1]) for w in NEEDS["libraries"][kind]]
    all_, done = sum(f.stat().st_size for f in files), 0

    def one(f):
        nonlocal done
        with zipfile.ZipFile(f) as z:
            for i in z.infolist():
                way = pathlib.PurePosixPath(i.filename).parts
                if way and way[0].endswith(".data"):
                    if way[1] not in ("purelib", "platlib"):
                        continue
                    way = way[2:]
                if not way or i.is_dir():
                    continue
                if ".." in way or pathlib.PurePosixPath(i.filename).is_absolute() or ":" in i.filename:
                    raise Bad(f"{f.name} is not a library")
                to = new.joinpath(*way)
                to.parent.mkdir(parents=True, exist_ok=True)
                with z.open(i) as a, open(to, "wb") as b:
                    shutil.copyfileobj(a, b, 1 << 20)
                if not system.WINDOWS and i.external_attr >> 16 & 0o111:
                    to.chmod(0o755)
        done += f.stat().st_size
        tell(done / all_)
    with cf.ThreadPoolExecutor(4) as pool:
        list(pool.map(one, files))
    (new / "keepers.json").write_text(json.dumps([w["sha256"] for w in NEEDS["libraries"][kind]]), "utf-8")
    shutil.rmtree(LIBRARIES, ignore_errors=True)
    if LIBRARIES.exists():
        raise Bad("The old libraries are in use. Restart the computer and open Keepers again.")
    system.swap(new, LIBRARIES)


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


class Setup:
    """All of it, one step after the other. The page asks for state()."""
    STEPS = ("Downloading", "Installing the libraries", "Preparing the models", "Checking that everything works")

    def __init__(self):
        self.computer = computer()
        self.kind, self.step, self.share, self.error, self.on, self.over, self.load, self.rates = self.computer["kind"], 0, 0.0, None, False, False, None, collections.deque(maxlen=20)
        self.asked, self.closed = 0, False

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
        return dict(app="keepers", build=system.build(), setup=True, home=str(HOME), computer=self.computer, kind=self.kind, size=size, room=self.room() if not self.on else 0, free=shutil.disk_usage(HOME).free, steps=self.STEPS, step=self.step,
                    share=self.share, got=self.load.got if self.load else 0, speed=speed, left=left, waiting=bool(self.load and self.load.waiting), begun=LOADS.exists(), error=self.error, on=self.on, over=self.over)

    def room(self):
        """How many bytes must be free: the downloads, the unpacked libraries, and the largest model twice while it is prepared."""
        there = sum(p.stat().st_size for p in LOADS.glob("*")) if LOADS.exists() else 0
        return max(0, int(sum(w["size"] for w, _ in missing(self.kind)) - there + (0 if libraries_there(self.kind) else OPENED[self.kind]) + 2e9))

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
            self.error = str(e) if isinstance(e, Bad) else f"{type(e).__name__}: {e}"
        self.on = False

    def work(self):
        files = missing(self.kind)
        self.load = None
        self.load = Load(files)
        if not self.load.run():
            return
        self.step, self.share = 1, 0.0
        if not libraries_there(self.kind):
            unpack(self.kind, self.tell)
        self.step, self.share = 2, 0.0
        if str(LIBRARIES) not in sys.path:
            sys.path.insert(0, str(LIBRARIES))
        importlib.invalidate_caches()                     # Python remembers that the folder was not there a minute ago
        models = [(m, f) for m, f in files if "to" in m]
        for i, (m, f) in enumerate(models):
            put(m, f)
            self.share = (i + 1) / len(models)
        self.step, self.share = 3, 0.0
        r = subprocess.run([system.PYTHON, str(pathlib.Path(__file__)), "--check"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900, env=os.environ | dict(PYTHONPATH=str(LIBRARIES), PYTHONUTF8="1"), **system.QUIET)
        logging.info("check: %s %s", r.stdout[-2000:], r.stderr[-4000:])
        if r.returncode:
            raise Bad("The libraries do not start on this computer. The details are in app.log.")
        shutil.rmtree(LOADS, ignore_errors=True)
        READY.write_text(json.dumps(dict(mark=mark(self.kind), kind=self.kind, on=json.loads(r.stdout.strip().splitlines()[-1]))), "utf-8")
        self.over = True


def exiftool():
    """ExifTool on Windows does not start from a folder whose name has letters outside English, such as one in Hebrew. There it gets a copy in a folder that all users share."""
    here = place.TOOLS / "exiftool"
    if not system.WINDOWS or str(here).isascii() or not here.exists():
        return
    to = pathlib.Path(os.environ.get("ProgramData", "C:/ProgramData"), "Keepers", f"exiftool {system.build()}")
    if not to.exists():
        new = to.with_name(f"{to.name} {os.getpid()}")
        shutil.copytree(here, new)
        with contextlib.suppress(OSError):                # another Keepers was faster
            os.replace(new, to)
    os.environ["KEEPERS_EXIFTOOL"] = str(to / "exiftool.exe")


def check():
    """Every library is loaded, and the place for the models adds and multiplies like the processor does."""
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
                (setup.start if json.loads(self.rfile.read(size)).get("go") else setup.stop)()
            except Bad as e:
                return self.send(409, dict(error=str(e)))
            self.send(200, setup.state())

    return Handler


def main(port, window, opened=lambda: None):
    """Shows the page until everything is in place. Returns whether it is."""
    HOME.mkdir(parents=True, exist_ok=True)
    setup = Setup()
    logging.info("first time: %s", setup.computer)
    if READY.exists():                                    # it was set up before, and this version needs something more: that is fetched without asking again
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
    return setup.over


if __name__ == "__main__" and "--check" in sys.argv:
    check()
