"""Opens Keepers on a computer where it was installed; the shortcut and the program for the Mac run this. The first time it opens the page that downloads what is needed.
The start.py that was installed opens the newest update that works instead of itself, see later().
usage: start.py [--port N] [--no-window] [--shown]
       start.py --close     ends this Keepers if it is open, before it is updated or removed"""
import argparse
import contextlib
import importlib
import json
import logging
import os
import pathlib
import re
import runpy
import subprocess
import sys
import time
import urllib.request

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
HOME = pathlib.Path(os.environ.setdefault("KEEPERS_HOME", str(ROOT.parent)))       # on Windows, the folder that was chosen in the installer
UPDATES = HOME / "updates"                                 # filled by update.py
INSTALLED = ROOT.parent.name != "updates"                 # this is the program that was installed, and not an update that it opened


# ---------- which version is opened. Only what comes with Python is used here: the modules of Keepers belong to one version, and must not be loaded before it is chosen.
def number(version):
    m = re.fullmatch(r"(\d{1,4})\.(\d{1,4})\.(\d{1,4})", str(version or "").strip())
    return tuple(map(int, m.groups())) if m else (0, 0, 0)


def state(**more):
    f = UPDATES / "state.json"
    try:
        s = json.loads(f.read_text("utf-8"))
        s = s if isinstance(s, dict) else {}
    except (OSError, ValueError):
        s = {}
    if more:
        with contextlib.suppress(OSError):
            f.write_text(json.dumps(s | more), "utf-8")
    return s | more


def later():
    """The version to open instead of this one, or None. An update that did not open is not opened again: then it is the one before it, or the one that was installed."""
    s, mine = state(), number((ROOT / "version.txt").read_text("utf-8")) if (ROOT / "version.txt").exists() else (9999,)
    for v in (s.get("now"), s.get("before")):
        if number(v) <= mine or v in s.get("bad", []) or not (UPDATES / v / "cull/app/start.py").exists():
            continue
        if time.time() - s.get("last", 0) > 30:           # counted until it is open, see good() in update.py. It can end before that without an error that could be caught: three times is enough
            s = state(tries=s.get("tries", 0) + 1, last=time.time())
            if s["tries"] > 3:
                state(bad=[*s.get("bad", []), v], tries=0)
                continue
        return v


def open_later(v):
    os.environ.pop("KEEPERS_OPENED", None)
    sys.path[:] = [x for x in sys.path if pathlib.Path(x).resolve() != HERE]      # it uses only its own modules, never one of the installed program
    try:
        runpy.run_path(str(UPDATES / v / "cull/app/start.py"), run_name="__main__")
    except Exception:
        if os.environ.get("KEEPERS_OPENED"):              # it was open, so this is another problem
            raise
        state(bad=[*state().get("bad", []), v], tries=0)
        env = {k: x for k, x in os.environ.items() if k not in ("KEEPERS_BASE", "KEEPERS_EXIFTOOL")}      # a new Python, without the modules of that version
        subprocess.Popen([sys.executable, "-X", "utf8", str(HERE / "start.py"), *sys.argv[1:]], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


if __name__ == "__main__" and INSTALLED:
    os.environ["KEEPERS_BASE"] = str(ROOT)
    if "--close" not in sys.argv and (_v := later()):
        open_later(_v)
        sys.exit()

os.environ["PYTHONPYCACHEPREFIX"] = sys.pycache_prefix = str(HOME / "cache/python")       # nothing is written beside the program: on a Mac that would break its signature
sys.path[:0] = [str(HERE), str(HERE.parent)]
import system


def hand_over(first, a, *more):
    """This version needs another Python than the one that was installed: it goes on in that one. This one looks on until it is open, because one that ends without a word would not be missed."""
    p = system.launch([first.python(quiet=True), "-X", "utf8", str(HERE / "start.py"), "--port", str(a.port), *(["--no-window"] if a.no_window else []), *(["--shown"] if a.shown else []), *more], drop=("PYTHONPATH", "KEEPERS_OPENED"))
    for turn in range(600):
        time.sleep(0.2)
        if p.poll() is not None:
            return back(*more) if p.returncode else None
        if turn % 10 == 9 and system.there(a.port, HOME):      # seldom: asking takes the port for a moment
            return


def back(*words):
    """This version does not open: the one before it is opened, by the program that was installed."""
    state(bad=[*state().get("bad", []), (ROOT / "version.txt").read_text("utf-8").strip()], tries=0)
    system.launch([*system.installed(), *sys.argv[1:], *words], drop=("KEEPERS_BASE", "KEEPERS_EXIFTOOL", "KEEPERS_OPENED", "PYTHONPATH"))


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
    a.add_argument("--shown", action="store_true", help="its window is already open")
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
    import update
    if first.other():
        return hand_over(first, a)
    if first.window_waits() and not a.no_window and system.there(a.port, HOME) is None:      # and not while a scan goes on in the old one
        update.tidy()                                     # before it: which models the older app used is written only in that app
        return first.renew_window()
    show = lambda: None if a.no_window or a.shown else system.window(f"http://127.0.0.1:{a.port}/")
    more = ["--shown"] if a.shown else []
    if not first.ready():
        if system.there(a.port, HOME):
            return show()
        over = first.main(a.port, show, lambda: update.good(whole=False))
        if over == "back":
            return back(*([] if a.no_window else ["--shown"]))
        if not over:
            return
        if first.other():
            return hand_over(first, a, "--shown")
        importlib.invalidate_caches()                     # Python remembers that the folder was not there a minute ago
        more = ["--shown"]
    if system.there(a.port, HOME) is None:                # and not while another one is open, which may be getting an update
        update.tidy()
        update.renew_icon()
    first.exiftool()
    os.environ["PYTHONPATH"] = str(first.libraries(first.was()["kind"]))
    sys.path.insert(2, os.environ["PYTHONPATH"])
    import server
    server.main(["--port", str(a.port), *(["--no-window"] if a.no_window else []), *more])


if __name__ == "__main__":
    try:
        main()
    except Exception:
        logging.exception("could not start")
        raise
