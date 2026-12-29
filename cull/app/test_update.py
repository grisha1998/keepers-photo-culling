"""Updates: finding a newer version, checking the file, putting it in its place, and the way back when it does not open. A small server on this computer plays GitHub."""
import functools
import http.server
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(HERE.parent), str(ROOT / "installer")]
import pack
import system
import update


MADE = {}                                                 # every version is packed once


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
        for p in (mock.patch.object(update, "FOLDER", self.home / "updates"), mock.patch.object(update, "NOTE", self.home / "updates/state.json"), mock.patch.object(update, "TRIAL", self.url),
                  mock.patch.object(update.place, "HOME", self.home), mock.patch.object(system, "build", lambda: "1.1.0"), mock.patch("builtins.print")):
            p.start()
            self.addCleanup(p.stop)

    def publish(self, made, **more):
        if made not in MADE:
            pack.update(self.all / made, made)
            MADE[made] = {n: (self.all / made / n).read_bytes() for n in ("Keepers-update.zip", "update.json")}
        self.shelf.mkdir(exist_ok=True)
        for n, b in MADE[made].items():
            (self.shelf / n).write_bytes(b)
        f = self.shelf / "update.json"
        f.write_text(json.dumps(json.loads(f.read_text("utf-8")) | more), "utf-8")

    def looked(self):
        u = update.Update()
        u.look(now=True)
        return u

    def install(self, u):
        u.install(u.new())
        return u

    def test_only_a_newer_version_is_offered(self):
        for v, offered in (("1.0.9", False), ("1.1.0", False), ("1.1.1", True), ("1.10.0", True), ("2.0.0", True)):
            self.publish("1.2.0", version=v)
            self.assertEqual(self.looked().state()["new"] is not None, offered, v)
        self.assertEqual([update.number(x) for x in ("1.2.3", "v1.2.3", "1.2", "../1.2.3", None)], [(1, 2, 3)] + [(0, 0, 0)] * 4)

    def test_without_internet_nothing_happens(self):
        u = self.looked()                                 # there is no update.json
        self.assertIsNone(u.state()["new"])
        self.assertIn("internet", u.state()["error"])

    def test_an_update_gets_its_own_folder(self):
        self.publish("1.2.0")
        u = self.install(self.looked())
        self.assertTrue(u.ready, u.error)
        self.assertEqual((self.home / "updates/1.2.0/version.txt").read_text("utf-8"), "1.2.0")
        self.assertEqual((self.home / "updates/1.2.0/cull/decide.py").read_bytes(), (ROOT / "cull/decide.py").read_bytes())
        self.assertEqual(update.read()["now"], "1.2.0")

    def test_another_file_is_refused(self):
        self.publish("1.2.0")
        u = self.looked()
        z = self.shelf / "Keepers-update.zip"
        z.write_bytes(z.read_bytes()[:-1] + b"x")
        self.install(u)
        self.assertEqual((u.ready, u.share), (False, None))
        self.assertIn("Nothing was changed", u.error)
        self.assertEqual(update.read(), {})

    def test_what_else_is_downloaded(self):
        self.publish("1.2.0")
        u = self.looked()
        (self.home / "ready.json").write_text(json.dumps(dict(kind="mac")), "utf-8")
        with mock.patch.object(update.first, "READY", self.home / "ready.json"):
            self.assertEqual(u.more(u.note), 0)
            u.note["needs"]["models"].append([5000, "new"])
            self.assertEqual(u.more(u.note), 5000)
            u.note["needs"]["libraries"]["mac"] = [70000, "new"]
            self.assertEqual(u.more(u.note), 75000)

    def test_some_updates_need_the_installer(self):
        self.publish("1.2.0", base=pack.BASE + 1)
        u = self.looked()
        self.assertTrue(u.state()["new"]["installer"])
        u.go()
        self.assertIsNone(u.share)

    def test_a_version_that_did_not_open_is_not_offered_again(self):
        self.publish("1.2.0")
        update.write(dict(bad=["1.2.0"]))
        s = self.looked().state()
        self.assertEqual((s["new"], s["failed"]), (None, "1.2.0"))
        self.publish("1.2.0", version="1.2.1")
        self.assertEqual(self.looked().state()["new"]["version"], "1.2.1")

    def test_old_versions_are_removed(self):
        for v in ("1.0.5", "1.0.8", "1.0.9"):
            (self.home / "updates" / v).mkdir(parents=True)
        update.write(dict(now="1.0.9", before="1.0.8", bad=[]))
        update.good()                                     # 1.1.0 was installed over them
        self.assertEqual([d.name for d in (self.home / "updates").iterdir()], ["state.json"])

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


class Opening(Updates):
    """The start.py that was installed, with its own Python, as the icon runs it. Nothing was downloaded, so it stops at the page of the first time, which says its version."""
    def setUp(self):
        super().setUp()
        self.program = self.home / "program"
        pack.gather(self.program, "1.1.0")
        (self.program / "base.txt").write_text(str(pack.BASE), "utf-8")
        self.port = next(p for p in range(8460, 8500) if system.there(p, self.home) is None)

    def add(self, version, broken=None):
        d = self.home / "updates" / version
        pack.gather(d, version)
        if broken is not None:
            (d / "cull/app/first.py").write_text(broken, "utf-8")

    def open(self):
        """The version that answers."""
        env = {k: v for k, v in os.environ.items() if not k.startswith(("KEEPERS_", "CULL_", "PYTHON"))} | dict(KEEPERS_HOME=str(self.home), PYTHONDONTWRITEBYTECODE="1")
        run = lambda *a: subprocess.Popen([sys.executable, "-X", "utf8", str(self.program / "cull/app/start.py"), "--port", str(self.port), *a], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **system.QUIET)
        run("--no-window")
        said = None
        for _ in range(100):
            time.sleep(0.2)
            try:
                said = json.load(urllib.request.urlopen(f"http://127.0.0.1:{self.port}/api/ping", timeout=2))["build"]
                break
            except OSError:
                continue
        time.sleep(0.3)
        run("--close").wait(40)
        return said

    def test_the_newest_that_works_is_opened(self):
        self.assertEqual(self.open(), "1.1.0")            # no update
        self.add("1.2.0")
        update.write(dict(now="1.2.0", before=None, bad=[], tries=0))
        self.assertEqual(self.open(), "1.2.0")
        self.assertEqual(update.read()["tries"], 0)       # it is not counted against it that it was opened
        self.add("1.3.0", broken="import a_library_that_is_not_there")
        update.write(dict(now="1.3.0", before="1.2.0", bad=[], tries=0))
        self.assertEqual(self.open(), "1.2.0")            # the one before it
        self.assertEqual(update.read()["bad"], ["1.3.0"])
        (self.home / "updates/1.2.0/cull/app/first.py").unlink()
        self.assertEqual(self.open(), "1.1.0")            # it opened before, and is damaged now

    def test_one_that_dies_silently_is_given_up(self):
        self.add("1.2.0", broken="import os; os._exit(3)")
        update.write(dict(now="1.2.0", before=None, bad=[], tries=3, last=0))
        self.assertEqual(self.open(), "1.1.0")
        self.assertEqual(update.read()["bad"], ["1.2.0"])


for name in [n for n in vars(Updates) if n.startswith("test_")]:      # they were already run
    setattr(Opening, name, None)


if __name__ == "__main__":
    unittest.main()
