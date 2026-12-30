"""Updates: finding a newer version, checking the file, getting what else it needs, putting it in its place, and the way back when it does not open. A small server on this computer plays
GitHub and all the publishers: the versions here need one tiny library and one tiny model each."""
import functools
import hashlib
import http.server
import io
import json
import os
import pathlib
import re
import shutil
import socket
import subprocess
import sys
import sysconfig
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
import zipfile
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(HERE.parent), str(ROOT / "installer")]
import first
import pack
import system
import update

KIND = "mac" if system.MAC else "processor"


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


class Updates(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(t.cleanup)
        self.all = pathlib.Path(t.name)
        self.home, self.shelf = self.all / "\u05d1\u05d9\u05ea", self.all / "github"      # a name that is not in English
        self.home.mkdir()
        s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Quiet, directory=str(self.shelf)))
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        self.url = f"http://127.0.0.1:{s.server_port}"
        for p in (mock.patch.object(update, "FOLDER", self.home / "updates"), mock.patch.object(update, "NOTE", self.home / "updates/state.json"), mock.patch.object(first, "TRIAL", self.url), mock.patch.object(first, "UPDATES", self.home / "updates"), mock.patch.object(first, "HOME", self.home), mock.patch.object(first, "READY", self.home / "ready.json"),
                  mock.patch.dict(os.environ, dict(KEEPERS_HOME=str(self.home), KEEPERS_KIND=KIND)),
                  mock.patch.object(update.place, "HOME", self.home), mock.patch.object(system, "build", lambda: "1.1.0"), mock.patch("builtins.print")):
            p.start()
            self.addCleanup(p.stop)

    def offer(self, name, body, **more):
        """A file of a publisher."""
        self.shelf.mkdir(exist_ok=True)
        (self.shelf / name).write_bytes(body)
        return dict(url=f"{self.url}/{name}", size=len(body), sha256=hashlib.sha256(body).hexdigest()) | more

    def needs(self, library="1.0", model=b"model one", to="models/one.bin", **more):
        b, name = io.BytesIO(), f"tiny_library-{library}"
        with zipfile.ZipFile(b, "w") as z:
            for f, text in (("tiny_library.py", f"V = '{library}'"), (f"{name}.dist-info/RECORD", f"tiny_library.py,,{len(library) + 6}\n{name}.dist-info/RECORD,,\n")):
                z.writestr(zipfile.ZipInfo(f), text)      # the same file every time
        w = self.offer(f"{name}-py3-none-any.whl", b.getvalue())
        return pack.NEEDS | dict(libraries=dict.fromkeys(("nvidia", "processor", "mac"), [w]), models=[self.offer(f"{hashlib.md5(model).hexdigest()}.bin", model, to=to)]) | more

    def made(self, version, needs):
        """The files of a version. Whether real libraries work on this computer is not tried: there are none."""
        shutil.rmtree(self.all / version, ignore_errors=True)
        with mock.patch.object(pack, "NEEDS", needs):
            pack.gather(self.all / version, version)
        f = self.all / version / "cull/app/first.py"
        around = "PYTHONPATH=str(libraries(self.kind))"      # nor are they enough to open the program: it also gets those of the tests
        f.write_text(f.read_text("utf-8").replace('"--check": check', """"--check": lambda: print('{"device": "test"}')""").replace(around, f"{around} + {os.pathsep + os.pathsep.join(sys.path)!r}"), "utf-8")
        return self.all / version

    def publish(self, version="1.2.0", needs=None, **more):
        needs = needs or self.needs()
        self.zipped(self.made(version, needs), version, needs, **more)

    def zipped(self, at, version, needs, **more):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            for f in at.rglob("*"):
                if f.is_file():
                    z.write(f, f.relative_to(at).as_posix())
        w = self.offer("Keepers-update.zip", b.getvalue())
        (self.shelf / "update.json").write_text(json.dumps(dict(version=version, size=w["size"], sha256=w["sha256"], needs=first.sizes(needs), least=needs["least"], news=["New"]) | more), "utf-8")

    def looked(self):
        u = update.Update()
        u.look(now=True)
        return u

    def install(self, u):
        u.install(u.new())
        return u

    def test_only_a_newer_version_is_offered(self):
        self.publish()
        f = self.shelf / "update.json"
        for v, offered in (("1.0.9", False), ("1.1.0", False), ("1.1.1", True), ("1.10.0", True), ("2.0.0", True)):
            f.write_text(json.dumps(json.loads(f.read_text("utf-8")) | dict(version=v)), "utf-8")
            self.assertEqual(self.looked().state()["new"] is not None, offered, v)
        self.assertEqual([update.number(x) for x in ("1.2.3", "v1.2.3", "1.2", "../1.2.3", None)], [(1, 2, 3)] + [(0, 0, 0)] * 4)

    def test_without_internet_nothing_happens(self):
        u = self.looked()                                 # there is no update.json
        self.assertIsNone(u.state()["new"])
        self.assertIn("internet", u.state()["error"])

    def test_an_update_gets_its_own_folder(self):
        self.publish()
        u = self.install(self.looked())
        self.assertTrue(u.ready, u.error)
        self.assertEqual((self.home / "updates/1.2.0/version.txt").read_text("utf-8"), "1.2.0")
        self.assertEqual((self.home / "updates/1.2.0/cull/decide.py").read_bytes(), (ROOT / "cull/decide.py").read_bytes())
        self.assertEqual(update.read()["now"], "1.2.0")

    def test_another_file_is_refused(self):
        self.publish()
        u = self.looked()
        z = self.shelf / "Keepers-update.zip"
        z.write_bytes(z.read_bytes()[:-1] + b"x")
        self.install(u)
        self.assertEqual((u.ready, u.doing), (False, None))
        self.assertIn("Nothing was changed", u.error)
        self.assertEqual(update.read(), {})

    def test_what_else_it_needs_is_there_before_it_opens(self):
        self.publish(needs=self.needs("2.0", b"model two", "models/two.bin"))
        u = self.install(self.looked())
        self.assertTrue(u.ready, u.error)
        self.assertEqual((self.home / "models/two.bin").read_bytes(), b"model two")
        self.assertEqual([f.read_text("utf-8") for f in self.home.rglob("tiny_library.py")], ["V = '2.0'"])
        self.assertEqual(json.loads((self.home / "updates/1.2.0/ready.json").read_text("utf-8"))["on"], dict(device="test"))
        self.assertFalse((self.home / "downloads").exists())

    def test_when_something_is_gone_nothing_changes(self):
        needs = self.needs("2.0")
        self.publish(needs=needs)
        (self.shelf / "tiny_library-2.0-py3-none-any.whl").unlink()
        u = self.install(self.looked())
        self.assertEqual((u.ready, u.doing), (False, None))
        self.assertRegex(u.error, "no longer offers tiny_library.*Nothing was changed")
        self.assertEqual(update.read(), {})
        self.needs("2.0")                                 # it is there again: the next time it goes on
        self.assertTrue(self.install(u).ready, u.error)

    def test_one_that_does_not_open_is_not_taken(self):
        mine = self.needs()
        with mock.patch.object(first, "NEEDS", mine):
            u = Updates.looked(self)
            self.publish(needs=mine)
            self.assertTrue(self.install(self.looked()).ready)      # everything is there now
        self.publish("1.3.0", mine)
        d = self.all / "1.3.0"
        (d / "cull/app/server.py").write_text("import a_library_that_is_not_there")
        self.zipped(d, "1.3.0", mine)
        u = self.install(self.looked())
        self.assertEqual((u.ready, u.error), (False, "The new version does not start on this computer. Nothing was changed."))
        self.assertEqual(update.read()["now"], "1.2.0")

    def test_a_line_that_is_cut(self):
        body, asked = os.urandom(5000), []

        class Answer(io.BytesIO):
            def __init__(self, begin, rest, status):
                super().__init__(body[begin:begin + rest])
                self.status, self.headers = status, {"Content-Length": str(len(body) - begin)}

        def line(*plan):                                  # how much comes each time, and whether it is all from the beginning again
            def urlopen(r, **_):
                begin = int((r.get_header("Range") or "bytes=0-")[6:-1])
                asked.append(begin)
                rest, plain = plan[len(asked) - 1]
                if not rest:
                    raise urllib.error.URLError("no line")
                return Answer(0 if plain else begin, rest, 206 if begin and not plain else 200)
            asked.clear()
            return mock.patch.object(update.urllib.request, "urlopen", urlopen)
        with mock.patch.object(update.time, "sleep"):
            with line((2000, False), (0, False), (0, False), (1500, False), (9999, False)):
                self.assertEqual((update.whole("a", tries=3), asked), (body, [0, 2000, 2000, 2000, 3500]))
            with line((2000, False), (3000, True), (9999, False)):
                self.assertEqual((update.whole("a", tries=3), asked), (body, [0, 2000, 3000]))
            with line((2000, False), (0, False), (0, False), (0, False)), self.assertRaises(OSError):
                update.whole("a", tries=3)
            with line((2000, False), (9999, False)), self.assertRaises(OSError):
                update.whole("a")
            with line((9999, False)), self.assertRaises(ValueError):
                update.whole("a", most=4000)

    def test_it_can_be_stopped(self):
        self.publish()
        u = self.looked()
        real = update.whole

        def slow(*a, **more):
            u.stop()
            return real(*a, **more)
        with mock.patch.object(update, "whole", slow):
            self.install(u)
        self.assertEqual((u.ready, u.doing, u.error, update.read()), (False, None, None, {}))
        u.stopped = False
        self.assertTrue(self.install(u).ready, u.error)

    def test_how_much_is_downloaded_is_said(self):
        mine = self.needs("1.0")
        (self.home / "libraries").mkdir()
        (self.home / "libraries/keepers.json").write_text(json.dumps([w["sha256"] for w in mine["libraries"][KIND]]), "utf-8")
        with mock.patch.object(first, "NEEDS", mine):
            (self.home / "ready.json").write_text(json.dumps(dict(kind=KIND, mark=first.mark(KIND))), "utf-8")
            more = lambda needs: self.looked().more(dict(needs=first.sizes(needs), dmg=dict(size=36)))
            self.assertEqual(more(mine), 0)
            two = self.needs("2.0", b"another model", "models/two.bin")
            self.assertEqual(more(two), two["libraries"][KIND][0]["size"] + 13)
            parts = json.loads(json.dumps(mine["parts"]))
            parts[first.SYSTEM]["python"] |= dict(size=5000, sha256="0" * 64)
            self.assertEqual(more(mine | dict(parts=parts)), 5000)
            parts["mac"]["window"] = 2
            self.assertEqual(more(mine | dict(parts=parts)), 5036 if system.MAC else 5000)

    def test_an_older_windows_or_macos(self):
        self.publish(needs=self.needs(least=dict(windows="99.0", mac="99.0")))
        u = self.looked()
        self.assertEqual(u.state()["new"]["least"], "99.0")
        u.go()
        self.assertIsNone(u.doing)
        self.publish()
        self.assertIsNone(self.looked().state()["new"]["least"])

    def test_every_version_since_the_first_can_read_it(self):
        """What 1.1 and 1.2 read of update.json, as they read it."""
        pack.update(self.all / "out", "9.9.9")
        n = json.loads((self.all / "out/update.json").read_text("utf-8"))
        self.assertEqual((n["base"], n["version"], n["size"]), (1, "9.9.9", (self.all / "out/Keepers-update.zip").stat().st_size))
        self.assertTrue(all(isinstance(size, int) and isinstance(mark, str) for size, mark in (*n["needs"]["models"], *n["needs"]["libraries"].values())))
        with zipfile.ZipFile(self.all / "out/Keepers-update.zip") as z:
            self.assertEqual(z.read("version.txt"), b"9.9.9")
            self.assertLessEqual({"cull/app/start.py", "cull/app/icon.ico", "cull/app/needs.json", "cull/app/static/setup.html"}, set(z.namelist()))

    def test_a_version_that_did_not_open_is_not_offered_again(self):
        self.publish()
        update.write(dict(bad=["1.2.0"]))
        u = update.Update()
        u.look()                                          # by itself. When the user asks, it is: see test_one_that_was_given_up_can_be_asked_for_again
        u.reader.join()
        s = u.state()
        self.assertEqual((s["new"], s["failed"]), (None, "1.2.0"))
        self.publish("1.2.1")
        self.assertEqual(self.looked().state()["new"]["version"], "1.2.1")

    def test_old_versions_are_removed(self):
        for v in ("1.0.5", "1.0.8", "1.0.9"):
            (self.home / "updates" / v).mkdir(parents=True)
        update.write(dict(now="1.0.9", before="1.0.8", bad=[]))
        (self.home / "models").mkdir()
        with mock.patch.object(first, "NEEDS", self.needs() | dict(models=[], libraries=dict.fromkeys(("nvidia", "processor", "mac"), []))):
            (self.home / "ready.json").write_text(json.dumps(dict(kind=KIND, mark=first.mark(KIND))), "utf-8")
            update.good()                                 # 1.1.0 was installed over them
            self.assertEqual(update.read(), dict(bad=[], opened="1.1.0"))
            update.tidy()
        self.assertEqual([d.name for d in (self.home / "updates").iterdir()], ["state.json"])

    def test_what_only_older_versions_used_is_removed_later(self):
        mine, old = self.needs("2.0", b"model two", "models/two.bin"), self.needs("1.0", b"model one", "models/one.bin")
        with mock.patch.object(first, "NEEDS", mine):
            own = self.home / "updates" / f"lib-{hashlib.sha256(json.dumps(first.wanted(KIND)).encode()).hexdigest()[:8]}"
            for d in (self.home / "libraries", own, self.home / "models", self.home / "updates/python-12345678", self.home / "updates/1.0.9/cull/app", self.home / "collections/Holiday"):
                d.mkdir(parents=True)
            (own / "keepers.json").write_text(json.dumps(first.wanted(KIND)), "utf-8")
            (self.home / "libraries/keepers.json").write_text("[]", "utf-8")
            (self.home / "ready.json").write_text(json.dumps(dict(kind=KIND, mark=first.mark(KIND))), "utf-8")
            (self.home / "updates/1.0.9/cull/app/needs.json").write_text(json.dumps(old), "utf-8")
            for f in ("one", "two", "mine"):              # the last one is not of Keepers
                (self.home / f"models/{f}.bin").write_bytes(b"model " + f.encode())
            before = sorted(p.relative_to(self.home).as_posix() for p in self.home.rglob("*") if p.name != "state.json")
            update.tidy()                                 # the first time that this version opens: all of it is the way back
            update.good(whole=False)
            update.tidy()
            self.assertEqual(sorted(p.relative_to(self.home).as_posix() for p in self.home.rglob("*") if p.name != "state.json"), before)
            update.good()
            update.tidy()
            self.assertEqual(sorted(p.name for p in self.home.iterdir()), ["collections", "models", "ready.json", "updates"])
            self.assertEqual(sorted(p.name for p in (self.home / "models").iterdir()), ["mine.bin", "two.bin"])
            self.assertEqual(sorted(p.name for p in (self.home / "updates").iterdir()), [own.name, "state.json"])
            self.assertTrue(first.ready())

    def test_going_back(self):
        base = self.home / "program"
        for there, installed, then in ((None, "1.2.0", dict(now=None, before=None, bad=[])), ("1.2.0", "1.0.0", dict(now="1.2.0", before=None, bad=[])),
                                       (None, "1.3.0", dict(now="1.4.0", before=None, bad=["1.4.0"], left="1.4.0")), ("1.3.1", "1.3.0", dict(now="1.4.0", before="1.3.1", bad=["1.4.0"], left="1.4.0"))):
            with self.subTest(there=there, installed=installed), mock.patch.object(update, "HERE", self.home.resolve() / "updates/1.4.0/cull/app"), mock.patch.object(system, "build", lambda: "1.4.0"), \
                    mock.patch.dict(os.environ, KEEPERS_BASE=str(base)):
                base.mkdir(exist_ok=True)
                (base / "version.txt").write_text(installed)
                if there:
                    (self.home / "updates" / there).mkdir(parents=True)
                update.write(dict(now="1.4.0", before=there, bad=[]))
                u = update.Update()
                self.assertEqual(u.before(), there or installed)
                u.back()
                self.assertEqual((u.opening, update.read()), (True, then | dict(tries=0)))

    def test_one_that_was_given_up_can_be_asked_for_again(self):
        for there, given in ((None, dict(now="1.4.0", before=None, bad=["1.2.5", "1.4.0"], left="1.4.0")), ("1.3.1", dict(now="1.4.0", before="1.3.1", bad=["1.4.0"], tries=0))):
            mine = there or "1.3.0"
            with self.subTest(there=there), mock.patch.object(system, "build", lambda: mine), mock.patch.object(update, "whole", lambda *a, **k: json.dumps(dict(version="1.4.0", sha256="0" * 64, size=1))):
                for v in filter(None, (there, "1.4.0")):
                    (self.home / "updates" / v / "cull/app").mkdir(parents=True, exist_ok=True)
                update.write(given)
                u = update.Update()
                u.look()                                  # by itself: nothing is offered
                u.reader.join()
                self.assertEqual((u.new(), update.read()), (None, given))
                u.look(now=True)
                self.assertEqual(u.new()["version"], "1.4.0")
                s = update.read()
                self.assertEqual((s["now"], s["before"], s["bad"], "left" in s), (there, None, [b for b in given["bad"] if b != "1.4.0"], False))      # and it does not open without a click

    def test_the_icon_of_the_shortcuts(self):
        (self.home / "Keepers.ico").write_bytes(b"old")
        update.renew_icon()
        self.assertEqual((self.home / "Keepers.ico").read_bytes(), (HERE / "icon.ico").read_bytes() if system.WINDOWS else b"old")

    def test_it_can_be_switched_off(self):
        u = update.Update()
        self.assertTrue(u.on())
        update.place.choose(updates=False)
        with mock.patch.object(update, "whole", side_effect=AssertionError("it looked")):
            u.look()
            self.assertEqual((u.on(), u.looking, u.asked), (False, False, 0.0))

    def test_the_news_come_from_the_changelog(self):
        date, said = pack.news((ROOT / "installer/version.txt").read_text("utf-8").strip())
        self.assertTrue(date and said)
        self.assertFalse([t for t in said if "**" in t or "](" in t])

    def test_every_version_is_in_the_documentation(self):
        version, log = (ROOT / "installer/version.txt").read_text("utf-8").strip(), (ROOT / "CHANGELOG.md").read_text("utf-8")
        sections = re.findall(r"^## (\d+\.\d+\.\d+) \((.+)\)$", log, re.M)
        self.assertEqual(sections[0][0], version)
        self.assertEqual(re.findall(r"^\| \[(\d+\.\d+\.\d+)\]\(#[\w-]+\) \| (.+?) \|", log, re.M), sections)      # the table at the top
        self.assertIn(f"**{version}** ({sections[0][1]})", (ROOT / "README.md").read_text("utf-8"))
        self.assertEqual(re.findall(r"^\| \u200f?(\d+\.\d+\.\d+) \|", (ROOT / "docs/he/QUICK_START.md").read_text("utf-8"), re.M), [v for v, _ in sections])


class Opening(Updates):
    """The start.py that was installed, with its own Python, as the icon runs it."""
    def setUp(self):
        super().setUp()
        self.program = self.home / "program"
        self.made("2.1.0", self.needs()).rename(self.program)
        with socket.create_server(("127.0.0.1", 0)) as free:       # its own, so that these tests can run side by side
            self.port = free.getsockname()[1]
        self.addCleanup(lambda: self.run_("--close").wait(40))

    def add(self, version, broken=None):
        d = self.home / "updates" / version
        d.parent.mkdir(exist_ok=True)
        self.made(version, self.needs()).rename(d)
        if broken is not None:
            (d / "cull/app/first.py").write_text(broken, "utf-8")

    def run_(self, *a):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("KEEPERS_", "CULL_", "PYTHON"))} | dict(KEEPERS_HOME=str(self.home), KEEPERS_KIND=KIND, KEEPERS_UPDATES=self.url, PYTHONDONTWRITEBYTECODE="1")
        # The program uses only the libraries that it downloaded; here they are those of the tests. It sets PYTHONPATH by itself and drops it when it opens again, so they come another way
        if there := os.environ.get("PYTHONPATH"):
            site = pathlib.Path(sysconfig.get_path("purelib", sysconfig.get_preferred_scheme("user"), dict(userbase=str(self.all / "user"))))
            site.mkdir(parents=True, exist_ok=True)
            (site / "tests.pth").write_text("\n".join(there.split(os.pathsep)), "utf-8")
            env |= dict(PYTHONUSERBASE=str(self.all / "user"))
        return subprocess.Popen([sys.executable, "-X", "utf8", str(self.program / "cull/app/start.py"), "--port", str(self.port), *a], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **system.QUIET)

    def ask(self, route, body=None):
        r = urllib.request.Request(f"http://127.0.0.1:{self.port}{route}", data=None if body is None else json.dumps(body).encode(), headers={"X-Keepers": "1"})
        return json.load(urllib.request.urlopen(r, timeout=5))

    def until(self, what, seconds=40):
        """What the program says about itself, as soon as it is so."""
        end, said = time.time() + seconds, None
        while time.time() < end:
            try:
                said = self.ask("/api/ping")
                if what(said):
                    return said
            except (OSError, ValueError):                 # between two versions
                pass
            time.sleep(0.1)
        log = self.home / "app.log"
        self.fail(f"{said}\n{log.read_text('utf-8')[-3000:] if log.exists() else ''}")

    def looked_at(self):
        while (s := self.ask("/api/update", dict(look=True)))["looking"]:      # it also looks by itself when it opens
            time.sleep(0.2)
        return s

    def open(self):
        """The version that answers."""
        self.run_("--no-window")
        said = self.until(lambda s: True)["build"]
        time.sleep(0.3)
        self.run_("--close").wait(40)
        return said

    def test_the_newest_that_works_is_opened(self):
        self.assertEqual(self.open(), "2.1.0")            # no update
        self.add("2.2.0")
        update.write(dict(now="2.2.0", before=None, bad=[], tries=0))
        self.assertEqual(self.open(), "2.2.0")
        self.assertEqual(update.read()["tries"], 0)       # it is not counted against it that it was opened
        self.add("2.3.0", broken="import a_library_that_is_not_there")
        update.write(dict(now="2.3.0", before="2.2.0", bad=[], tries=0))
        self.assertEqual(self.open(), "2.2.0")            # the one before it
        self.assertEqual(update.read()["bad"], ["2.3.0"])
        (self.home / "updates/2.2.0/cull/app/first.py").unlink()
        self.assertEqual(self.open(), "2.1.0")            # it opened before, and is damaged now

    def test_one_that_dies_silently_is_given_up(self):
        self.add("2.2.0", broken="import os; os._exit(3)")
        update.write(dict(now="2.2.0", before=None, bad=[], tries=3, last=0))
        self.assertEqual(self.open(), "2.1.0")
        self.assertEqual(update.read()["bad"], ["2.2.0"])

    def test_the_whole_way(self):
        """Set up for the first time, updated to a version that needs another library and another model, and back again."""
        self.publish("2.2.0", self.needs("2.0", b"model two", "models/two.bin"))
        self.run_("--no-window")
        self.assertTrue(self.until(lambda s: s.get("setup"))["build"] == "2.1.0")
        self.ask("/api/setup", dict(go=True))
        self.until(lambda s: not s.get("setup"))
        s = self.looked_at()
        self.assertEqual((s["new"]["version"], s["before"], s["ready"]), ("2.2.0", None, False))
        self.ask("/api/update", dict(go=True))
        while not (s := self.ask("/api/update"))["ready"]:
            self.assertIsNone(s["error"])
            self.assertEqual(self.ask("/api/ping")["build"], "2.1.0")      # it stays open meanwhile
            time.sleep(0.2)
        self.ask("/api/update", dict(open=True))
        self.assertFalse(self.until(lambda s: s["build"] == "2.2.0").get("setup"))      # at once, without a page that waits
        self.assertEqual(self.ask("/api/update")["before"], "2.1.0")
        self.assertEqual(sorted(p.name for p in (self.home / "models").iterdir()), ["one.bin", "two.bin"])
        self.ask("/api/update", dict(back=True))
        self.assertFalse(self.until(lambda s: s["build"] == "2.1.0").get("setup"))
        while (s := self.ask("/api/update"))["looking"]:
            time.sleep(0.2)
        self.assertEqual((s["new"], s["failed"]), (None, None))      # it is not offered again, and nobody says that it failed
        self.assertEqual(self.looked_at()["new"]["version"], "2.2.0")      # only to someone who asks

    def test_an_update_by_an_older_version(self):
        """1.1 and 1.2 only unpacked the code. Then the new version gets what it needs when it opens, and there is a way back also from there."""
        self.run_("--no-window")
        self.until(lambda s: s.get("setup"))
        self.ask("/api/setup", dict(go=True))
        self.until(lambda s: not s.get("setup"))
        self.run_("--close").wait(40)
        needs = self.needs("2.0", b"model two", "models/two.bin")
        (self.home / "updates").mkdir()
        self.made("2.2.0", needs).rename(self.home / "updates/2.2.0")
        gone = self.shelf / needs["models"][0]["url"].rsplit("/", 1)[1]
        gone.rename(gone.with_suffix(".away"))
        update.write(dict(now="2.2.0", before=None, bad=[], tries=0, last=0))
        self.run_("--no-window")
        s = self.until(lambda s: s["build"] == "2.2.0" and s.get("error"))
        self.assertEqual((s["again"], s["back"]), (True, True))
        self.ask("/api/setup", dict(back=True))
        self.assertFalse(self.until(lambda s: s["build"] == "2.1.0").get("setup"))
        self.run_("--close").wait(40)
        gone.with_suffix(".away").rename(gone)
        update.write(dict(now="2.2.0", before=None, bad=[], tries=0, last=0))
        self.run_("--no-window")
        self.until(lambda s: s["build"] == "2.2.0" and not s.get("setup"))      # without a question


for name in [n for n in vars(Updates) if n.startswith("test_")]:      # they were already run
    setattr(Opening, name, None)


if __name__ == "__main__":
    unittest.main()
