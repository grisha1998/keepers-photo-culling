"""The first time: downloading in pieces, going on after a break, unpacking, and cutting a part out of a model. A small server on this computer plays the publishers."""
import hashlib
import http.server
import io
import json
import pathlib
import re
import struct
import sys
import tempfile
import threading
import unittest
import zipfile
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
import numpy as np

import first


class Publisher(http.server.BaseHTTPRequestHandler):
    files, asked, cut, plain = {}, [], 0, False

    def log_message(self, *_):
        pass

    def do_GET(self):
        body, cls = self.files.get(self.path[1:]), type(self)
        if body is None:
            return self.send_error(404)
        a, b = map(int, re.fullmatch(r"bytes=(\d+)-(\d+)", self.headers["Range"]).groups())
        cls.asked.append((self.path[1:], a))
        out = body if cls.plain else body[a:b + 1]
        self.send_response(200 if cls.plain else 206)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        if cls.cut and len(out) > 100:
            cls.cut -= 1
            out = out[:len(out) // 2]                     # the line goes dead in the middle
        self.wfile.write(out)


class First(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.home = pathlib.Path(t.name) / "\u05d1\u05d9\u05ea"      # a name that is not in English
        self.home.mkdir()
        Publisher.files, Publisher.asked, Publisher.cut, Publisher.plain = {}, [], 0, False
        s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Publisher)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        self.url = f"http://127.0.0.1:{s.server_port}/"
        for p in (mock.patch.object(first, "PIECE", 1000), mock.patch.object(first, "HOME", self.home), mock.patch.object(first, "LOADS", self.home / "downloads"),
                  mock.patch.object(first, "LIBRARIES", self.home / "libraries"), mock.patch.object(first, "READY", self.home / "ready.json"), mock.patch.object(first.time, "sleep", lambda s: None)):
            p.start()
            self.addCleanup(p.stop)

    def offer(self, name, body, **more):
        Publisher.files[name] = body
        return dict(url=self.url + name, size=len(body), sha256=hashlib.sha256(body).hexdigest()) | more

    def test_a_file_arrives_whole(self):
        body = np.random.default_rng(1).bytes(25_300)
        for plain in (False, True):                       # also from a publisher that always sends the whole file
            Publisher.plain = plain
            to = self.home / f"downloads/a{plain}.bin"
            load = first.Load([(self.offer("a.bin", body), to)])
            self.assertTrue(load.run())
            self.assertEqual((to.read_bytes(), load.got), (body, len(body)))
            self.assertEqual([p.name for p in to.parent.iterdir() if p.suffix in (".part", ".pieces")], [])

    def test_it_goes_on_after_a_break(self):
        body = np.random.default_rng(2).bytes(20_000)
        w, to, real = self.offer("a.bin", body), self.home / "downloads/a.bin", first.Load.done
        load = first.Load([(w, to)])

        def done(me, *a):
            real(me, *a)
            me.stopped = len(me.left[to][1]) >= 7
        with mock.patch.object(first.Load, "done", done):
            self.assertFalse(load.run())
        self.assertFalse(to.exists())
        Publisher.asked.clear()
        load = first.Load([(w, to)])
        self.assertGreaterEqual(load.got, 7000)
        self.assertTrue(load.run())
        self.assertLessEqual(len(Publisher.asked), 13)
        self.assertEqual(to.read_bytes(), body)

    def test_a_line_that_is_cut_is_tried_again(self):
        body = np.random.default_rng(3).bytes(9_000)
        Publisher.cut = 5
        load = first.Load([(self.offer("a.bin", body), self.home / "downloads/a.bin")])
        self.assertTrue(load.run())
        self.assertEqual((load.got, (self.home / "downloads/a.bin").read_bytes()), (len(body), body))

    def test_a_virus_scanner_that_holds_a_file(self):
        """No piece may be counted twice: the file would be closed before all of it is there."""
        body, real, held = np.random.default_rng(4).bytes(20_000), first.os.replace, iter(range(10**6))

        def replace(a, b):
            if next(held) % 3 == 1:
                raise PermissionError(13, "in use")
            real(a, b)
        to = self.home / "downloads/a.bin"
        with mock.patch.object(first.os, "replace", replace):
            load = first.Load([(self.offer("a.bin", body), to)])
            self.assertTrue(load.run())
        self.assertEqual((to.read_bytes(), load.got, len(Publisher.asked)), (body, len(body), 20))
        self.assertEqual([p.name for p in to.parent.iterdir()], ["a.bin"])

    def test_another_file_than_expected_is_refused(self):
        w = self.offer("a.bin", b"x" * 5000)
        Publisher.files["a.bin"] = b"y" * 5000
        with self.assertRaises(first.Bad):
            first.Load([(w, self.home / "downloads/a.bin")]).run()
        self.assertEqual(list((self.home / "downloads").iterdir()), [])

    def test_a_file_that_is_gone_is_said(self):
        with self.assertRaisesRegex(first.Bad, "newer version"):
            first.Load([(dict(url=self.url + "gone.bin", size=10, sha256=""), self.home / "downloads/gone.bin")]).run()

    def library(self, name, **files):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            for k, v in files.items():
                z.writestr(k, v)
        return name, b.getvalue()

    def test_everything_from_nothing(self):
        """The whole way, with two small libraries and one model of each kind."""
        x, y = np.arange(600, dtype=np.float32).reshape(20, 30) / 7, np.arange(50, dtype=np.float32)
        head = json.dumps({"other": dict(dtype="F32", shape=[9], data_offsets=[0, 36]), "eye.a": dict(dtype="F32", shape=[20, 30], data_offsets=[36, 2436]), "eye.b": dict(dtype="F32", shape=[50], data_offsets=[2436, 2636])}).encode()
        whole = struct.pack("<Q", len(head)) + head + bytes(36) + x.tobytes() + y.tobytes()
        n, out = 8 + len(head), x.astype(np.float16)
        table = json.dumps({"eye.a": dict(dtype="F16", shape=[20, 30], data_offsets=[0, 1200]), "eye.b": dict(dtype="F32", shape=[50], data_offsets=[1200, 1400])}, separators=(",", ":")).encode()
        Publisher.files["m.safetensors"] = whole
        cut = dict(to="models/eye/eye.safetensors", url=self.url + "m.safetensors", size=2600, ranges=[[n + 36, n + 2635]], made=8 + len(table) + -len(table) % 8 + 1400,
                   sum=hashlib.sha256(b"eye.a" + out.tobytes() + b"eye.b" + y.tobytes()).hexdigest(), tensors={"eye.a": ["F32", [20, 30], n + 36, "F16"], "eye.b": ["F32", [50], n + 2436, "F32"]})
        name, body = self.library("faces.zip", **{"in/one.onnx": b"1" * 3000, "in/two.onnx": b"2", "in/no.onnx": b"3"})
        faces = self.offer(name, body, to="models/faces", take={"one.onnx": hashlib.sha256(b"1" * 3000).hexdigest(), "two.onnx": hashlib.sha256(b"2").hexdigest()})
        del faces["sha256"]
        libs = [self.offer(*self.library("a-1.0-py3-none-any.whl", **{"a/__init__.py": b"A = 1", "a-1.0.data/purelib/b.py": b"B = 2", "a-1.0.data/scripts/run": b"no"})), self.offer(*self.library("c%2Bx-1.0-py3-none-any.whl", **{"c.py": b"C = 3"}))]
        Publisher.files["c%2Bx-1.0-py3-none-any.whl"] = Publisher.files.pop("c%2Bx-1.0-py3-none-any.whl")
        needs = dict(libraries=dict(mac=libs), models=[cut, faces, self.offer("plain.pt", b"p" * 4000, to="models/plain.pt")])
        done = mock.Mock(returncode=0, stdout='{"device": "cpu"}\n', stderr="")
        with mock.patch.object(first, "NEEDS", needs), mock.patch.object(first, "computer", lambda: dict(kind="mac")), mock.patch.object(first.subprocess, "run", lambda *a, **k: done), mock.patch.object(sys, "path", list(sys.path)):
            self.assertFalse(first.ready())
            s = first.Setup()
            s.on = True
            s.run()
            self.assertEqual((s.error, s.over), (None, True))
            self.assertTrue(first.ready())
            self.assertEqual(first.missing("mac"), [])
            from safetensors.numpy import load_file
            got = load_file(self.home / "models/eye/eye.safetensors")
            self.assertEqual({k: (v.dtype.name, v.shape) for k, v in got.items()}, {"eye.a": ("float16", (20, 30)), "eye.b": ("float32", (50,))})
            np.testing.assert_array_equal(got["eye.a"], out)
            self.assertEqual(sorted(p.relative_to(self.home).as_posix() for p in self.home.rglob("*") if p.is_file()),
                             ["libraries/a/__init__.py", "libraries/b.py", "libraries/c.py", "libraries/keepers.json", "models/eye/eye.safetensors", "models/faces/one.onnx", "models/faces/two.onnx", "models/plain.pt", "ready.json"])
            needs["models"].append(self.offer("new.pt", b"n" * 10, to="models/new.pt"))
            self.assertFalse(first.ready())               # a newer version of the program needs one more
            self.assertEqual([w["to"] for w, _ in first.missing("mac")], ["models/new.pt"])

    def test_the_card_decides_which_libraries(self):
        card = dict(name="Card", memory=8 << 30, driver="610.88", level=8.6)
        for change, kind in (({}, "nvidia"), (dict(driver="552.10"), "processor"), (dict(level=6.1), "processor"), (dict(memory=2 << 30), "processor")):
            with mock.patch.object(first.system, "MAC", False), mock.patch.object(first.system, "nvidia", lambda: card | change):
                c = first.computer()
                self.assertEqual((c["kind"], bool(c["why"])), (kind, kind != "nvidia"), change)
        with mock.patch.object(first.system, "MAC", True), mock.patch.object(first.system, "nvidia", lambda: None), mock.patch.object(first.system, "chip", lambda: "Apple M5"):
            self.assertEqual((first.computer()["kind"], first.computer()["why"]), ("mac", ""))

    def test_the_list_is_complete(self):
        for kind, files in first.NEEDS["libraries"].items():
            names = {re.split(r"-\d", first.urllib.parse.unquote(w["url"].rsplit("/", 1)[-1]))[0].lower().replace("-", "_") for w in files}
            self.assertLessEqual({"torch", "torchvision", "numpy", "opencv_python", "pillow", "rawpy", "scikit_learn", "scipy", "timm", "transformers", "tokenizers", "safetensors", "ultralytics"}, names, kind)
            self.assertTrue({"onnxruntime", "onnxruntime_gpu"} & names)
            self.assertTrue(all(w["url"].startswith("https://") and len(w["sha256"]) == 64 for w in files))
        self.assertTrue(all(m["url"].startswith("https://") and (len(m.get("sha256") or m.get("sum") or "") == 64 or m["take"]) for m in first.NEEDS["models"]))

    def test_nothing_of_the_developer_is_in_the_package(self):
        sys.path.insert(0, str(HERE.parents[1] / "installer"))
        import pack
        for f in [*pack.modules(), HERE / "static/setup.html", *HERE.glob("static/js/*.js"), HERE / "needs.json"]:
            self.assertIsNone(re.search(r"Users[\\/]+(?!me\b)\w|[\w.]+@\w+\.com|[A-Z]:[\\/]+Downloads|SD_backup", f.read_text("utf-8"), re.I), f.name)
            self.assertFalse(f.name.startswith("test_"))


if __name__ == "__main__":
    unittest.main()
