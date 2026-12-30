"""Keepers: a small server for this computer only, and a window that shows it.
usage: server.py [--port N] [--no-window]"""
import argparse
import http.server
import json
import logging
import os
import pathlib
import re
import sys
import threading
import time
import urllib.parse

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import cull
import finish
import library
import place
import scan
import search
import system
import update

KINDS = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8", ".png": "image/png"}
IDLE_CHECKS = 20                                          # the page calls every 10 s; after this many silent 15 s checks the server closes
NAME = "keepers"
LOG = place.HOME / ("cull/app.log" if place.HOME == place.ROOT else "app.log")


class App:
    def __init__(self):
        self.scans, self.projects, self.finishes, self.silent, self.asking = scan.Scans(), {}, {}, 0, threading.Lock()
        self.finder, self.closed, self.update = search.Finder(), False, update.Update()
        self.version = max(f.stat().st_mtime_ns for f in [*HERE.glob("*.py"), *HERE.glob("static/**/*")]) // 10 ** 6

    def project(self, id):
        if id not in self.projects:
            data = next((d for d in cull.known() if library.number(d) == id), None)
            if data is None:
                raise FileNotFoundError(id)
            self.projects[id] = library.Project(data)
        return self.projects[id]

    def busy(self):
        return self.scans.busy() or any(not f.over for f in self.finishes.values())

    def renew(self, body):
        """What the page asks about updates: {"go"}: get the new version, {"stop"}: not now, {"open"}: open it, {"back"}: open the version before this one, {"look"}: look for one now, {"on"}: whether to look by itself."""
        if body.get("go") is True:
            if self.busy():
                raise finish.No("Keepers is still working. Update when it has finished.")
            self.update.go()
        elif body.get("look") is True:
            self.update.look(now=True)
        elif body.get("stop") is True:
            self.update.stop()
        elif body.get("open") is True or body.get("back") is True:
            if self.busy():
                raise finish.No("Keepers is still working. Try again when it has finished.")
            if body.get("back"):
                self.update.back()                        # it says by itself whether there is something to open
            else:
                self.update.opening = self.update.ready
        elif body.get("on") in (True, False):
            place.choose(updates=body["on"])
        return self.update.state()

    # ---------- the first page
    def home(self):
        rows = []
        for d in cull.known():
            p = self.project(library.number(d))
            info = p.info
            if info["hidden"]:
                continue
            row = dict(id=p.id, title=info["title"], later=later(p), source=info["source"], online=p.online, scan=self.scans.state(d), behind=cull.behind(d))
            if (f := d / "unread.json").exists():
                row["unread"] = json.loads(f.read_text("utf-8"))
            if p.ready:
                try:
                    row |= p.summary()
                except (ValueError, KeyError):
                    logging.exception("cannot read %s", d)
                    row["broken"] = True
            rows.append(row | dict(at=max(f.stat().st_mtime for n in ("review.jsonl", "catalog.json", "project.json", "meta.jsonl") if (f := d / n).exists())))
        return dict(projects=sorted(rows, key=lambda r: -r["at"]), cards=cards({r["source"].lower() for r in rows}), update=self.update.state())

    def open(self, path):
        """The collection of a folder; a new one is made for a folder that was never scanned."""
        text = str(path or "").strip().strip('"')
        folder = pathlib.Path(text)
        if not text or not folder.is_absolute() or not folder.is_dir():
            raise finish.No(f"There is no folder at {text or 'this path'}.")
        folder = folder.resolve()
        if any(finish.inside(folder, p) or folder == pathlib.Path(folder.anchor) and p.drive.lower() == folder.drive.lower() for p in (*system.own(), cull.ROOT, place.HOME)):
            raise finish.No("Choose the folder of the photos, not a system folder.")
        there = place.sizes(folder)
        data = cull.collection(folder, there=there)
        cull.note(data, hidden=False)
        p = self.project(library.number(data))
        if not p.ready:
            self.scans.start(data)
        return dict(id=p.id, new=cull.fresh(data, folder, there) if p.ready else 0)

    def begin(self, id, body):
        p = self.project(id)
        if self.scans.state(p.data)["state"] in ("scanning", "waiting") or (now := self.finishes.get(id)) and not now.over:
            raise finish.No("Keepers is still working on this folder.")
        self.finishes[id] = finish.begin(p, body.get("options") or {}, body.get("token"), body.get("word"))
        return self.finishes[id].state()

    def show(self, id, what):
        """Opens a folder of this collection, or the list of what was done."""
        p = self.project(id)
        runs = p.finished()["runs"]
        path = dict(source=p.source, saved=runs and runs[-1]["to"], aside=runs and runs[-1]["aside"], log=runs and p.data / runs[-1]["log"]).get(what)
        if not path or not pathlib.Path(path).exists():
            raise finish.No("This folder does not exist now.")
        system.show(path)
        return dict(done=True)

    def ask(self, title):
        """The folder window of the computer, in a program of its own."""
        if not self.asking.acquire(blocking=False):
            raise finish.No("The folder window is already open. Look behind this window.")
        try:
            return dict(path=system.ask(title))
        finally:
            self.asking.release()


def cards(seen=()):
    """Memory cards with photos on them that are in the computer now."""
    return [dict(path=path, drive=drive) for path, drive in system.cards() if path.lower() not in seen]


def later(p):
    """Whether "Prefer later shots" is on for a folder, see place.py."""
    return bool(p.info.get("later", p.data == place.MAIN))


def handler(app, port):
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *_):
            pass

        def send(self, code, body=b"", kind="application/json", cache="no-store"):
            if not isinstance(body, bytes):
                body = json.dumps(body, separators=(",", ":")).encode()
            self.send_response(code)
            for k, v in {"Content-Type": kind, "Content-Length": len(body), "Cache-Control": cache, "Cross-Origin-Resource-Policy": "same-origin", "X-Content-Type-Options": "nosniff",
                         "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'"}.items():
                self.send_header(k, str(v))
            self.end_headers()
            self.wfile.write(body)

        def answer(self, work):
            app.silent = 0
            if self.headers.get("Host") not in hosts:     # only this page, on this computer
                self.close_connection = True
                return self.send(403)
            try:
                work()
            except (ConnectionError, TimeoutError):
                self.close_connection = True
            except finish.No as e:
                self.send(409, dict(error=str(e)))
            except (ValueError, KeyError, TypeError, AttributeError) as e:
                logging.info("refused %s: %r", self.path, e)
                self.send(400, dict(error=str(e)))
            except FileNotFoundError:
                self.send(404, dict(error="Not found"))
            except Exception as e:
                logging.exception("request failed")
                self.send(500, dict(error=type(e).__name__))

        def do_GET(self):
            self.answer(self.get)

        def do_POST(self):
            self.answer(self.post)

        def get(self):
            route = urllib.parse.unquote(self.path.split("?")[0])
            if route == "/" or re.fullmatch(r"/(js/)?[\w-]+\.(js|css|png)", route):
                f = HERE / "static" / (route[1:] or "index.html")
                return self.send(200, f.read_bytes(), KINDS[f.suffix])
            if m := re.fullmatch(r"/img/(\w{8})/(thumb|view|full)/([\w-]+)\.jpg", route):
                p = app.project(m[1]).load()
                return self.send(200, p.picture(m[2], m[3]).read_bytes(), "image/jpeg", "private, max-age=86400") if m[3] in p.rows else self.send(404)
            if m := re.fullmatch(r"/merged/(\w{8})/(view|full)/([\w-]+)\.jpg", route):
                p = app.project(m[1]).load()
                return self.send(200, p.merged(m[2], m[3]).read_bytes(), "image/jpeg", "private, max-age=600") if m[3] in p.joined else self.send(404)
            if m := re.fullmatch(r"/face/(\w{8})/(\d{1,4})\.jpg", route):
                p = app.project(m[1]).load()
                return self.send(200, p.face(int(m[2])).read_bytes(), "image/jpeg", "private, max-age=600") if int(m[2]) < len(p.persons) else self.send(404)
            if route == "/api/ping":
                return self.send(200, dict(app=NAME, build=system.build(), home=str(place.HOME), version=app.version, busy=app.busy(), mac=system.MAC, bin=system.BIN, example=system.EXAMPLE))
            if route == "/api/home":
                return self.send(200, app.home())
            if route == "/api/update":
                return self.send(200, app.update.state())
            if m := re.fullmatch(r"/api/(scan|catalog|finish)/(\w{8})", route):
                p = app.project(m[2])
                if m[1] == "scan":
                    titles = [s[0] for s in cull.STEPS]
                    return self.send(200, app.scans.state(p.data) | dict(id=p.id, title=p.info["title"], source=p.info["source"], online=p.online, ready=p.ready, steps=titles))
                if m[1] == "catalog":
                    return self.send(200, p.catalog() | dict(search=app.finder.there and (p.data / "embed_siglip.npz").exists()))
                now = app.finishes.get(p.id)
                return self.send(200, dict(now=now.state() if now else None) if "?now" in self.path else dict(finish.facts(p), now=now.state() if now else None))
            if m := re.fullmatch(r"/api/scene/(\w{8})/(\d+)", route):
                return self.send(200, app.project(m[1]).load().details(int(m[2])))
            if m := re.fullmatch(r"/api/photo/(\w{8})/([\w-]+)", route):
                return self.send(200, app.project(m[1]).load().on_disk(m[2]))
            self.send(404)

        def post(self):
            size = int(self.headers.get("Content-Length") or 0)
            if not 0 < size <= 20_000 or self.headers.get("X-Keepers") != "1":
                self.close_connection = True
                return self.send(403)
            body = json.loads(self.rfile.read(size))
            if self.path == "/api/ask":
                return self.send(200, app.ask(str(body.get("title") or "Choose a folder")))
            if self.path == "/api/close":                 # the installer asks for this before it replaces or removes the program
                app.closed = True
                return self.send(200, dict(closed=True))
            if self.path == "/api/update":
                return self.send(200, app.renew(body))
            if self.path == "/api/open":
                return self.send(200, app.open(body.get("path")))
            m = re.fullmatch(r"/api/(decide|scan|plan|finish|show|title|search)/(\w{8})", self.path)
            if not m:
                return self.send(404)
            p = app.project(m[2])
            if m[1] == "decide":
                p.decide(body)
            elif m[1] == "scan":
                (app.scans.start if body["go"] else app.scans.stop)(p.data)
            elif m[1] == "title":
                title = str(body.get("title") or "").strip()[:80]
                cull.note(p.data, **(dict(title=title) if title else {}), **(dict(hidden=True) if body.get("hidden") is True else {}))
                new = {k: body[k] for k, now, can in (("later", later(p), (True, False)),) if body.get(k) in can and body[k] != now}
                if new:
                    cull.note(p.data, **new)
                    place.choose(**new)                   # folders that are opened from now on start the same way
                    if p.ready and p.online:
                        app.scans.start(p.data)           # what was measured stays; only the choice is made again
                        return self.send(200, dict(saved=True, again=True))
            elif m[1] == "plan":
                return self.send(200, {k: v for k, v in finish.plan(p, body).items() if k != "steps"})
            elif m[1] == "finish":
                if body.get("stop") is True:
                    app.finishes[p.id].stopped = True
                    return self.send(200, app.finishes[p.id].state())
                return self.send(200, app.begin(p.id, body))
            elif m[1] == "search":
                text = " ".join(str(body.get("text") or "").split())[:200]
                if not text:
                    raise ValueError("no words")
                found = app.finder.find(p.data, text)
                if "error" in found:
                    logging.warning("search: %s", found["error"])
                    raise finish.No("The search did not work. Details are in app.log.")
                rows = p.load().rows
                return self.send(200, dict(photos=[n for n in found["photos"] if n in rows]))
            elif m[1] == "show":
                return self.send(200, app.show(p.id, body.get("what")))
            self.send(200, dict(saved=True))

    return Handler


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = not system.WINDOWS              # on Windows, reuse would let two copies share the port


def window(port):
    system.window(f"http://127.0.0.1:{port}/")


def main(args=None):
    a = argparse.ArgumentParser()
    a.add_argument("--port", type=int, default=8377)
    a.add_argument("--no-window", action="store_true")
    a.add_argument("--shown", action="store_true", help="its window is already open")
    a = a.parse_args(args)
    logging.basicConfig(filename=LOG, level=logging.INFO, format="%(asctime)s %(message)s", encoding="utf-8")
    a.port = system.port(a.port, place.HOME)
    try:
        app = App()
        for wait in (0.2, 0.5, 1, 2, 4, None):
            if system.there(a.port, place.HOME):          # already open: only bring up another window
                return None if a.no_window or a.shown else window(a.port)
            try:
                server = Server(("127.0.0.1", a.port), handler(app, a.port))
                break
            except OSError:                               # the one before this has just ended, and its port is not free yet
                if wait is None:
                    raise
                time.sleep(wait)
    except Exception:
        logging.exception("could not start")
        raise
    threading.Thread(target=server.serve_forever, daemon=True).start()
    update.good()
    app.update.look()
    logging.info("started on %s", a.port)
    if not a.no_window and not a.shown:
        window(a.port)
    turn = 0
    while app.silent < IDLE_CHECKS and not app.closed and (not app.update.opening or app.busy()):      # counts checks, not hours, so waking from sleep does not close it
        time.sleep(0.5)
        turn += 1
        if turn % 30:
            continue
        app.silent = 0 if a.no_window or app.busy() or app.update.doing else app.silent + 1
        app.update.look()                                 # once a day, for a window that stays open
    app.scans.end()
    app.finder.end()
    app.update.stop()
    if app.update.opening:
        time.sleep(1)                                     # the page sees that it is over, and waits for the new version
    server.shutdown()
    server.server_close()
    logging.info("closed")
    if app.update.opening:
        update.again(a.port, not a.no_window)


if __name__ == "__main__":
    main()
