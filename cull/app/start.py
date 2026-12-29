"""Opens Keepers on a computer where it was installed; the shortcut and the program for the Mac run this. The first time it opens the page that downloads what is needed.
usage: start.py [--port N] [--no-window]
       start.py --close     ends this Keepers if it is open, before it is updated or removed"""
import argparse
import contextlib
import importlib
import logging
import os
import pathlib
import sys
import time
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
HOME = pathlib.Path(os.environ.setdefault("KEEPERS_HOME", str(ROOT.parent)))       # on Windows, the folder that was chosen in the installer
os.environ["PYTHONPYCACHEPREFIX"] = sys.pycache_prefix = str(HOME / "cache/python")       # nothing is written beside the program: on a Mac that would break its signature
os.environ["PYTHONPATH"] = str(HOME / "libraries")
sys.path[:0] = [str(HERE), str(HERE.parent), str(HOME / "libraries")]
import system


def close(port):
    r = urllib.request.Request(f"http://127.0.0.1:{port}/api/close", data=b"{}", headers={"X-Keepers": "1"}, method="POST")
    with contextlib.suppress(OSError):
        urllib.request.urlopen(r, timeout=10).read()
    for _ in range(40):
        if system.there(port, HOME) is None:
            return time.sleep(1)                          # its files are free again a moment later
        time.sleep(0.5)


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--port", type=int, default=8377)
    a.add_argument("--no-window", action="store_true")
    a.add_argument("--close", action="store_true")
    a = a.parse_args()
    a.port = system.port(a.port, HOME)
    now = system.there(a.port, HOME)
    if now and (a.close or now.get("build") != system.build() and not now.get("busy")):      # an update was put in its place while the old one was still open
        close(a.port)
    if a.close:
        return
    HOME.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(filename=HOME / "app.log", level=logging.INFO, format="%(asctime)s %(message)s", encoding="utf-8")
    import first
    first.exiftool()
    show = lambda: None if a.no_window else system.window(f"http://127.0.0.1:{a.port}/")
    more = []
    if not first.ready():
        if system.there(a.port, HOME):
            return show()
        if not first.main(a.port, show):
            return
        importlib.invalidate_caches()
        more = ["--shown"]
    import server
    server.main(["--port", str(a.port), *(["--no-window"] if a.no_window else []), *more])


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logging.exception("could not start")
        raise
