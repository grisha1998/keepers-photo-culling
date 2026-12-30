"""Makes an update in which everything that can change is different, to try how an installed Keepers takes it. The files go into a folder that a small server offers:
KEEPERS_UPDATES=http://127.0.0.1:9100 makes Keepers look there instead of on GitHub.
usage: newer.py make FOLDER VERSION [python] [exiftool] [library] [model] [design] [window] [broken] [gone] [huge]
                                       what is different: another Python, another ExifTool, one library, a model instead of another one, colors, the window of the Mac (window.json is made from
                                       FOLDER/Keepers.dmg); broken: it does not open; gone: a model that is not offered any more; huge: one that fits on no disk
       newer.py tree FOLDER SHELF      gives the program in FOLDER the needs of the update in SHELF, with the newer window, to build a Keepers.app of it
       newer.py serve FOLDER [port]    the server. The files "speed" (MB in a second) and "cut" (after how many MB every connection breaks) beside FOLDER make it a bad line"""
import hashlib
import http.server
import json
import pathlib
import re
import shutil
import sys
import time
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import pack

URL = "http://127.0.0.1:9100"
PYTHON = "https://github.com/astral-sh/python-build-standalone/releases/download/20261201/cpython-3.14.10%2B20261201-{}-install_only_stripped.tar.gz"
OTHER = dict(windows=dict(python=(PYTHON.format("x86_64-pc-windows-msvc"), "9da2532eff1a9e6615487c342e62dfc023ade01e7c1d55e87ad68b2a034599d3"), exiftool=("https://sourceforge.net/projects/exiftool/files/exiftool-13.70_64.zip/download", "e57d6ad01bbfe958f42fecdf9d5ff9aaa8ab6307910fc7a9fef0a34454fabd77")),
             mac=dict(python=(PYTHON.format("aarch64-apple-darwin"), "3106ec6408d5b9ebbb759ca09a1206e5191223d571af57de5fb34fe8c30fa703"),
                      exiftool=("https://sourceforge.net/projects/exiftool/files/Image-ExifTool-13.70.tar.gz/download", "ccbdf91d0d1ce9e2178f543eade27fc68353b9ee9f69f153d97506a4705484b9")))
LIBRARY = ("https://files.pythonhosted.org/packages/a7/03/921a3d3c75785aca9ebfbfcabfbc3a1be12e2ab5265deb026d55a5a3f83e/tqdm-4.70.1-py3-none-any.whl", "c293e525e6fef9c20e8728fd4612df02a0aa31bb5fe91ecd93e123b1b7bffa73")
SYSTEM = "windows" if sys.platform == "win32" else "mac"
print_of = lambda f: hashlib.sha256(f.read_bytes()).hexdigest()


def offer(out, name, url=None, sha=None, data=None):
    """A file on the shelf, the way needs.json names it."""
    f = out / name
    if not f.exists():
        f.write_bytes(data if url is None else urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Keepers"}), timeout=120).read())
    if sha and print_of(f) != sha:
        raise SystemExit(f"{name} is not the file that was expected: {print_of(f)}")
    return dict(url=f"{URL}/{name}", size=f.stat().st_size, sha256=print_of(f))


def make(out, version, *what):
    out = pathlib.Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    n = json.loads(json.dumps(pack.NEEDS))
    for x in ("python", "exiftool"):
        if x in what:
            url, sha = OTHER[SYSTEM][x]
            n["parts"][SYSTEM][x] = offer(out, f"other-{x}.zip" if url.endswith("zip/download") else f"other-{x}.tar.gz", url, sha)
    if "library" in what:
        w = offer(out, LIBRARY[0].rsplit("/", 1)[1], *LIBRARY)
        n["libraries"] = {k: [w if "/tqdm-" in x["url"] else x for x in rows] for k, rows in n["libraries"].items()}
    if "model" in what:
        n["models"] = [m for m in n["models"] if not m["to"].startswith("models/geocalib")] + [offer(out, "new-model.bin", data=bytes(range(256)) * 200000) | dict(to="models/trial/new.bin")]
    for x, size in (("gone", 1000), ("huge", 10 ** 13)):
        if x in what:
            n["models"].append(dict(url=f"{URL}/{x}.bin", size=size, sha256="0" * 64, to=f"models/trial/{x}.bin"))
    if "window" in what:
        n["parts"]["mac"]["window"] += 1
    (out / "needs.json").write_text(json.dumps(n | dict(made=what)), "utf-8")
    pack.NEEDS, real = n, pack.gather

    def gather(program, v):
        real(program, v)
        if "design" in what:
            with open(program / "cull/app/static/app.css", "a", encoding="utf-8") as f:
                f.write("\nheader#top { background: #5b2a86 !important; }\n")
        if "broken" in what:
            f = program / "cull/app/server.py"
            f.write_text("import a_library_that_is_not_there\n" + f.read_text("utf-8"), "utf-8")
    pack.gather = gather
    pack.update(out, version, *([out / "Keepers.dmg"] if "window" in what else []))
    shutil.rmtree(out / "update")


def tree(folder, shelf):
    n = json.loads(pathlib.Path(shelf, "needs.json").read_text("utf-8"))
    n["parts"]["mac"]["window"] += "window" not in n["made"]
    pathlib.Path(folder, "cull/app/needs.json").write_text(json.dumps(n), "utf-8")


def serve(folder, port=9100):
    folder = pathlib.Path(folder).resolve()

    def line(name):
        f = folder.parent / name
        return float(f.read_text()) if f.exists() else 0

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            f = folder / self.path.lstrip("/")
            print(self.path, self.headers.get("Range"), self.headers.get("User-Agent"), flush=True)
            if not f.is_file() or f.parent != folder:
                return self.send_error(404)
            n, m = f.stat().st_size, re.match(r"bytes=(\d+)-(\d*)", self.headers.get("Range") or "")
            a, b = (int(m[1]), min(int(m[2] or n), n - 1)) if m else (0, n - 1)
            self.send_response(206 if m else 200)
            self.send_header("Content-Length", str(b - a + 1))
            if m:
                self.send_header("Content-Range", f"bytes {a}-{b}/{n}")
            self.end_headers()
            sent = 0
            with open(f, "rb") as src:
                src.seek(a)
                while a <= b:
                    x = src.read(min(1 << 16, b - a + 1))
                    self.wfile.write(x)
                    a, sent = a + len(x), sent + len(x)
                    if speed := line("speed"):
                        time.sleep(len(x) / speed / 1e6)
                    if (cut := line("cut")) and sent > cut * 1e6:
                        self.close_connection = True
                        return

        def log_message(self, *_):
            pass
    http.server.ThreadingHTTPServer(("127.0.0.1", int(port)), Handler).serve_forever()


if __name__ == "__main__":
    {"make": make, "tree": tree, "serve": serve}[sys.argv[1]](*sys.argv[2:])
