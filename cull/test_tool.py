"""Checks of the way in: reading a folder of photos, and running the steps on it."""
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

from PIL import Image
from PIL.TiffImagePlugin import IFDRational

import cull
import decide
import meta
import place
import system


class Folder(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = pathlib.Path(d.name).resolve()
        self.src = self.dir / "source"

    def photo(self, name, raw=True, size=(60, 40), exif=None):
        f = self.src / name
        f.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", size, "gray").save(f, "JPEG", **(dict(exif=exif) if exif else {}))
        if raw:
            f.with_suffix(".CR3").write_bytes(name.encode() * 10)
        return f


class Reading(Folder):
    def test_every_photo_gets_a_name_of_its_own(self):
        for n in ("100/IMG_1.JPG", "101/IMG_1.JPG", "101/תמונה (2).jpg", "101/._IMG_1.JPG", "x/note.txt.jpeg", "100 - Rejected/IMG_9.JPG"):
            self.photo(n, raw=False)
        got = meta.collect(self.src)
        self.assertEqual(len(got), 4)                                                    # not the hidden one, and not what was put aside
        self.assertEqual(len({n.lower() for n, _ in got}), 4)
        self.assertTrue(all(n.replace("_", "").replace("-", "").isascii() for n, _ in got))
        self.assertEqual(got[0][0], "IMG_1")

    def test_a_photo_without_data_still_has_a_time(self):
        r = meta.read(self.photo("a.jpg"))
        self.assertRegex(r["time"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d+$")
        self.assertEqual((r["foc"], r["orient"]), ([], 1))

    def test_the_time_and_the_exposure_are_read(self):
        x = Image.Exif()
        x[274] = 6
        x.get_ifd(0x8769).update({36867: "2026:12:19 11:14:05", 37521: "42", 33434: IFDRational(1, 500), 33437: IFDRational(28, 10), 34855: 400, 37386: IFDRational(70, 1)})
        r = meta.read(self.photo("b.jpg", exif=x))
        self.assertEqual((r["time"], r["orient"], r["iso"]), ("2026-12-19T11:14:05.42", 6, 400))
        self.assertAlmostEqual(r["shutter"], 0.002)

    def test_numbers_of_an_unusual_kind_do_not_stop_the_scan(self):
        x = Image.Exif()
        x[274] = 1
        x.get_ifd(0x8769).update({33434: 0.004, 33437: 5.6, 37386: "50 mm", 37380: -1.5})
        r = meta.read(self.photo("c.jpg", exif=x))
        self.assertAlmostEqual(r["shutter"], 0.004)
        self.assertEqual((r["f"], r["focal"], r["bias"]), (5.6, 0, -1.5))

    def test_the_same_folder_goes_on_and_another_one_starts_anew(self):
        self.photo("a.jpg")
        with mock.patch.object(cull, "HOME", self.dir / "collections"):
            one = cull.collection(self.src)
            self.assertEqual(cull.collection(self.src), one)
            other = self.dir / "more" / "source"
            other.mkdir(parents=True)
            self.assertNotEqual(cull.collection(other), one)
            self.assertEqual(cull.about(one)["source"], str(self.src))

    def test_a_card_that_was_used_again_is_another_collection(self):
        def shot(name, second):
            x = Image.Exif()
            x.get_ifd(0x8769).update({36867: f"2026:12:19 11:14:{second:02}"})
            return self.photo(name, raw=False, exif=x)
        with mock.patch.object(cull, "HOME", self.dir / "collections"):
            shot("a.jpg", 1), shot("b.jpg", 2)
            one = cull.collection(self.src)
            (one / "meta.jsonl").write_text("".join(json.dumps(dict(name=n, file=f.name) | meta.read(f)) + "\n" for n, f in meta.collect(self.src)))
            shot("c.jpg", 3)
            self.assertEqual(cull.collection(self.src), one)                             # one more photo: the same card
            self.assertEqual(cull.fresh(one, self.src, place.sizes(self.src)), 1)
            shot("a.jpg", 41), shot("b.jpg", 42)
            two = cull.collection(self.src)
            self.assertNotEqual(two, one)                                                # the same names, other photos
            for n in ("a.jpg", "b.jpg", "c.jpg"):
                (self.src / n).rename(self.dir / n)
            self.assertEqual(cull.collection(self.src), one)                             # an empty card: what was there last is shown

    def test_a_collection_reads_its_own_source(self):
        self.photo("sub/a.JPG")
        data = self.dir / "data"
        data.mkdir()
        (data / "project.json").write_text(json.dumps(dict(source=str(self.src))))
        run = lambda *a: subprocess.run([sys.executable, *a], cwd=pathlib.Path(place.__file__).parent, env=os.environ | dict(CULL_DATA=str(data), PYTHONUTF8="1"), capture_output=True, text=True, encoding="utf-8")
        self.assertIn("1 photos, 1 with", run("meta.py").stdout)
        self.assertEqual(run("-c", "import place; print(place.jpg('a').exists(), place.raw('a').name, place.CACHE.parent == place.DATA)").stdout.split(), ["True", "a.CR3", "True"])

    def test_the_name_of_a_collection_comes_from_a_folder_with_a_name(self):
        for path, name in (("E:/Rome 2025/DCIM/100EOSR6", "Rome 2025"), ("H:/DCIM/100EOSR6", "Card H:") if system.WINDOWS else ("/Volumes/EOS_DIGITAL/DCIM/100EOSR6", "EOS_DIGITAL"), ("D:/Photos/Snow", "Snow")):
            self.assertEqual(cull.named(pathlib.Path(path)), name)

    def test_every_step_is_there(self):
        for _, script, python, _ in cull.STEPS:
            self.assertTrue((cull.HERE / script.split()[0]).exists() and python.exists(), script)

    def test_a_step_that_fails_stops_the_rest(self):
        self.photo("a.jpg")
        said, data = [], self.dir / "data"
        data.mkdir()
        (data / "project.json").write_text(json.dumps(dict(source=str(self.src))))
        bad = self.dir / "bad.py"
        bad.write_text("raise SystemExit(3)")
        with mock.patch.object(cull, "STEPS", [cull.STEPS[0], ("x", str(bad), cull.MAIN, None), cull.STEPS[0]]):
            self.assertFalse(cull.run(data, lambda *a: said.append(a)))
        self.assertEqual([i for i, _ in said], [0, 1, None])                              # the third one was not started
        self.assertIn("stopped while: x", said[-1][1])

    def steps(self, *rows):
        """A scan of small programs: (name, what it runs, what it waits for or None for all before it, whether it uses the graphics card). Returns (whether it was done, {name: (begun, ended)})."""
        data = self.dir / "data"
        data.mkdir(exist_ok=True)
        (data / "meta.jsonl").write_text("{}\n")
        out, after, card = [], {}, set()
        for name, text, needs, graphics in rows:
            f = self.dir / f"{name}.py"
            f.write_text(f"import time, pathlib, os\nd = pathlib.Path(os.environ['CULL_DATA'])\na = time.time()\n{text}\n(d / '{name}.time').write_text(f'{{a}} {{time.time()}}')")
            out.append((name, str(f), cull.MAIN, None))
            if needs is not None:
                after[str(f)] = [str(self.dir / f"{n}.py") for n in needs]
            if graphics:
                card.add(str(f))
        with mock.patch.object(cull, "STEPS", out), mock.patch.object(cull, "AFTER", after), mock.patch.object(cull, "GRAPHICS", card):
            done = cull.run(data, lambda *a: None)
        return done, {r[0]: tuple(map(float, f.read_text().split())) for r in rows if (f := data / f"{r[0]}.time").exists()}

    def test_the_card_and_the_processor_work_side_by_side(self):
        done, t = self.steps(("one", "time.sleep(.6)", [], True), ("two", "time.sleep(.6)", [], True), ("three", "time.sleep(.6)", [], False), ("four", "", None, False))
        self.assertTrue(done)
        self.assertLess(max(t["one"][0], t["three"][0]), min(t["one"][1], t["three"][1]))          # together
        self.assertGreaterEqual(t["two"][0], t["one"][1])                                          # one at a time on the card
        self.assertGreaterEqual(t["four"][0], max(t[n][1] for n in ("one", "two", "three")))       # waits for everything

    def test_a_step_that_fails_ends_the_one_beside_it(self):
        start = time.time()
        done, t = self.steps(("one", "time.sleep(20)", [], True), ("two", "raise SystemExit(1)", [], False))
        self.assertEqual((done, t), (False, {}))
        self.assertLess(time.time() - start, 10)

    def test_the_helpers_of_a_step_end_with_it(self):
        helper = "import subprocess, sys\nh = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n(d / 'helper').write_text(str(h.pid))\ntime.sleep(60)"
        wait = "while not (d / 'helper').exists() or not (d / 'helper').read_text(): time.sleep(.05)\nraise SystemExit(1)"
        self.assertFalse(self.steps(("one", helper, [], True), ("two", wait, [], False))[0])
        pid = (self.dir / "data/helper").read_text()
        for _ in range(40):
            if pid not in subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"] if system.WINDOWS else ["ps", "-o", "pid=,stat=", "-p", pid], capture_output=True, text=True).stdout:
                return
            time.sleep(0.1)
        subprocess.run(["taskkill", "/PID", pid, "/F"], capture_output=True)
        self.fail("the helper of the step was left open")

    def test_every_step_that_is_waited_for_comes_before(self):
        order = [s[1] for s in cull.STEPS]
        for script, needs in cull.AFTER.items():
            self.assertTrue(all(order.index(n) < order.index(script) for n in needs), script)
        self.assertLessEqual(cull.GRAPHICS, set(order))

    def test_work_ahead_keeps_the_order_and_its_limit(self):
        begun, lock, most = [], threading.Lock(), []

        def work(x):
            with lock:
                begun.append(x)
            time.sleep(0.01 * (x % 3))
            return x * x
        with ThreadPoolExecutor(4) as pool:
            out = []
            for y in place.ahead(pool, work, range(30), 5):
                out.append(y)
                most.append(len(begun) - len(out))
            self.assertEqual(list(place.ahead(pool, work, [], 5)), [])
        self.assertEqual(out, [x * x for x in range(30)])
        self.assertLessEqual(max(most), 5)

    def test_half_a_row_is_cut_off(self):
        f = self.dir / "depth.jsonl"
        f.write_text('{"name": "a"}\n{"name": "b", "x": {"y": 1}')
        with mock.patch.object(decide, "DATA", self.dir):
            self.assertEqual(decide.lines("depth.jsonl"), [dict(name="a")])
            cull.mend(self.dir)
            self.assertEqual(f.read_text(), '{"name": "a"}\n')


if __name__ == "__main__":
    unittest.main()
