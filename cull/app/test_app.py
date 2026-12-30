"""Checks of the program: the log of decisions, the library, the last page (only on made-up files in a temporary folder) and the server."""
import http.client
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

from PIL import Image

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import cull
import finish
import library
import place
import previews
import scan
import server
import store

REAL = HERE.parent / "data/decisions.json"               # only where the program is developed
SCENES = json.loads(REAL.read_text()) if REAL.exists() else []


def ev(i, name, verdict, **k):
    return dict(id=f"event-{i:04}", kind="choice", round=1, set={name: verdict}, **k)


def other(i, kind, **k):
    return dict(id=f"event-{i:04}", kind=kind, round=1, **k)


class Log(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = pathlib.Path(self.dir.name, "choices.jsonl")

    def write(self, *events):
        c = store.Choices(self.path)
        for e in events:
            c.add(e)
        return store.Choices(self.path)  # as after a restart

    def test_undo_goes_back_step_by_step_also_after_a_restart(self):
        s = self.write(ev(1, "a", "3"), ev(2, "b", "bad"), ev(3, "a", "5")).replay(1)
        self.assertEqual(s["verdicts"], {"a": "5", "b": "bad"})
        self.assertEqual([x["prev"] for x in s["steps"]], [{"a": None}, {"b": None}, {"a": "3"}])
        s = self.write(other(4, "undo", of="event-0003"), other(5, "undo", of="event-0002")).replay(1)
        self.assertEqual((s["verdicts"], [x["id"] for x in s["steps"]]), ({"a": "3"}, ["event-0001"]))
        self.assertEqual(len(self.path.read_text().splitlines()), 5)

    def test_duel_changes_the_loser_and_can_be_undone(self):
        events = [ev(1, "a", "3"), ev(2, "b", "5"), other(3, "duel", pair=["a", "b"], result="first", set={"b": "bad"})]
        self.assertEqual(self.write(*events).replay(1)["verdicts"], {"a": "3", "b": "bad"})
        self.assertEqual(self.write(other(4, "undo", of="event-0003")).replay(1)["verdicts"], {"a": "3", "b": "5"})

    def test_reason_belongs_to_its_verdict(self):
        s = self.write(ev(1, "a", "bad"), other(2, "why", of="event-0001", name="a", reasons=["soft"], text="")).replay(1)
        self.assertEqual(s["why"]["event-0001"]["reasons"], ["soft"])
        self.assertEqual(self.write(ev(3, "a", "3")).replay(1)["why"], {})

    def test_blind_view_ignores_what_came_after_the_opinion_was_shown(self):
        c = self.write(ev(1, "a", "3"), other(2, "reveal"), ev(3, "a", "bad"), other(4, "undo", of="event-0001"))
        self.assertEqual(c.replay(1, blind=True)["verdicts"], {"a": "3"})
        self.assertEqual(c.replay(1)["verdicts"], {"a": "bad"})

    def test_finishing_a_scene_marks_the_rest_and_is_undone_in_one_step(self):
        rest = other(2, "rest", set={"b": "equal", "c": "equal"})
        s = self.write(ev(1, "a", "5"), rest).replay(1)
        self.assertEqual((s["verdicts"], s["implied"]), ({"a": "5", "b": "equal", "c": "equal"}, ["b", "c"]))
        self.assertEqual(self.write(ev(3, "b", "equal")).replay(1)["implied"], ["c"])      # now marked by itself
        s = self.write(other(4, "undo", of="event-0003"), other(5, "undo", of="event-0002")).replay(1)
        self.assertEqual((s["verdicts"], s["implied"]), ({"a": "5"}, []))

    def test_words_of_the_first_rounds_are_translated(self):
        c = self.write(ev(1, "a", "best"), ev(2, "b", "good"), ev(3, "c", "aside"), ev(4, "d", "skip"), ev(5, "e", "bad"))
        self.assertEqual(c.replay(1)["verdicts"], {"a": "5", "b": "3", "e": "bad"})        # c and d are to be decided again
        self.assertTrue(c.forced(1))
        self.assertFalse(c.forced(2))
        c = self.write(ev(6, "b", "equal"))        # gone over again since "equal" exists
        self.assertFalse(c.forced(1))
        self.assertTrue(c.forced(1, blind=True))

    def test_same_event_twice_is_saved_once(self):
        self.write(ev(1, "a", "3"), ev(1, "a", "3"))
        self.assertEqual(len(self.path.read_text().splitlines()), 1)

    def test_half_written_line_loses_only_itself(self):
        store.Choices(self.path).add(ev(1, "a", "3"))
        with open(self.path, "ab") as f:
            f.write(b'{"id": "event-0002", "na')
        store.Choices(self.path).add(ev(3, "b", "bad"))
        self.assertEqual(store.Choices(self.path).replay(1)["verdicts"], {"a": "3", "b": "bad"})

    @unittest.skipUnless(SCENES, "there is no scanned folder in cull/data")
    def test_rounds_are_new_scenes_and_stay_fixed(self):
        path = pathlib.Path(self.dir.name, "rounds.json")
        r = store.Rounds(path, SCENES, HERE.parents[1] / "labels.csv")
        for n in range(5):
            scenes = r.add(n)["scenes"]
            self.assertEqual(len(scenes), store.ROUND if n else store.FIRST_ROUND)
            self.assertTrue(all(2 <= len(s["photos"]) <= store.WINDOW and s["photos"] == sorted(s["photos"]) for s in scenes))
        self.assertEqual(r.add(4)["round"], 5)
        self.assertEqual(len(r.names()), len(set(r.names())))
        self.assertFalse(r.judged & set(r.names()))
        self.assertEqual(store.Rounds(path, SCENES).rounds, r.rounds)


class Folder(unittest.TestCase):
    """A folder with five photos in three scenes, a video and a note, and what a scan would have written about it.
    A is kept and B rejected in scene 1; C is alone in scene 2; D (without a raw file) is kept and E rejected in scene 3."""
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = pathlib.Path(d.name).resolve()
        self.src, self.to, self.data = self.dir / "photos", self.dir / "kept", self.dir / "home" / "one"
        self.src.mkdir()
        self.data.mkdir(parents=True)
        rows = []
        for i, (n, keep, scene, raw) in enumerate((("A", True, 1, 1), ("B", False, 1, 1), ("C", True, 2, 1), ("D", True, 3, 0), ("E", False, 3, 1))):
            Image.new("RGB", (90, 60), (40 * i, 90, 90)).save(self.src / f"{n}.JPG", "JPEG")
            if raw:
                (self.src / f"{n}.CR3").write_bytes(n.encode() * 5000)
            size = lambda f: f.stat().st_size if f.exists() else None
            rows.append(dict(name=n, bytes=dict(jpg=size(self.src / f"{n}.JPG"), raw=size(self.src / f"{n}.CR3")), file=f"{n}.JPG", raw=f"{n}.CR3" if raw else None, w=90, h=60, time=f"2026-12-1{scene}T10:00:0{i}.00", type="view", final=[keep, "best" if keep else "view", None if keep else "A"],
                             auto=[keep, "best", None], said=None, twin=None, stars=None, set=None, score=50 + i, parts=[], against=[], ahead=[], focus=["sharp", 0.5], measures={}, found={}, af=[], close=None, aimed=None, shot={}))
        (self.src / "film.MP4").write_bytes(b"film")
        (self.src / "note.txt").write_bytes(b"note")
        (self.src / "A.xmp").write_text("from Lightroom")
        self.joined = self.dir / "A-B_hdr.jpg"
        Image.new("RGB", (90, 60)).save(self.joined)
        scenes = [dict(number=k, sure=1.0, unsure=False, photos=[r["name"] for r in rows if r["time"][9] == str(k)]) for k in (1, 2, 3)]
        (self.data / "catalog.json").write_text(json.dumps(dict(version=1, scenes=scenes, photos=rows, joined=[dict(name="A-B_hdr", kind="hdr", photos=["A", "B"], file=str(self.joined), w=90, h=60)])))
        (self.data / "project.json").write_text(json.dumps(dict(source=str(self.src), title="One")))
        self.enterContext(mock.patch.object(cull, "HOME", self.dir / "home"))
        self.enterContext(mock.patch.object(place, "MAIN", self.dir / "none"))
        self.p = library.Project(self.data).load()

    def files(self, d=None):
        d = d or self.src
        return {f.relative_to(d).as_posix(): f.read_bytes() for f in d.rglob("*") if f.is_file()}

    def options(self, **more):
        return dict(kept=dict(jpg="save", raw="save"), rejected=dict(jpg="remove", raw="remove"), how="copy", arrange="flat", bin="folder", stars=True, joined=False, to=str(self.to)) | more

    def change(self, i, **what):
        """As if the folder was scanned again."""
        c = json.loads((self.data / "catalog.json").read_text())
        c["photos"][i] |= what
        c["made"] = "2099-01-01T00:00:00"
        (self.data / "catalog.json").write_text(json.dumps(c))
        self.p.load()

    def finish(self, **more):
        o = self.options(**more)
        f = finish.Finish(self.p, finish.plan(self.p, o), o)
        f.run()
        return f

    def pick(self, name, keep, stars=None, i=[0]):
        i[0] += 1
        self.p.decide(dict(id=f"decision-{i[0]}", kind="photo", name=name, keep=keep, stars=stars))


class Older(Folder):
    """A folder that was scanned by an older version, after a newer one came."""
    def scan(self, done=True):
        def run(data, tell, hold):
            return done or tell(None, "wrong")
        s = scan.Scans()
        with mock.patch.object(cull, "run", run):
            s.start(self.data)
            while s.busy():
                time.sleep(0.01)

    def test_a_second_scan_is_offered_when_it_finds_out_more(self):
        self.assertTrue(cull.behind(self.data))           # from the first version, which did not write down what it measures
        (self.data / "horizon.jsonl").write_text("")
        with mock.patch.object(cull, "MEASURES", 2):
            self.assertFalse(cull.behind(self.data))      # from 1.1 or 1.2
        with mock.patch.object(cull, "MEASURES", 7):
            self.assertTrue(cull.behind(self.data))
            self.scan(done=False)
            self.assertTrue(cull.behind(self.data))       # it did not get to the end
            self.scan()
            self.assertFalse(cull.behind(self.data))
            self.scan(done=False)
            self.assertFalse(cull.behind(self.data))      # what was found out before is still there
        with mock.patch.object(cull, "MEASURES", 8):
            self.assertTrue(cull.behind(self.data))

    def test_one_that_was_never_scanned_is_not_behind(self):
        (self.data / "catalog.json").unlink()
        self.assertFalse(cull.behind(self.data))


class Library(Folder):
    def test_the_software_decides_until_the_user_does(self):
        look = lambda p: {r["name"]: (r["keep"], r["mine"], r["changed"]) for r in p.catalog()["photos"]}
        self.assertEqual(look(self.p)["B"], (False, False, False))
        self.pick("B", True, 4)
        self.pick("A", True)
        again = library.Project(self.data)                # as after a restart
        self.assertEqual((look(again)["B"], look(again)["A"]), ((True, True, True), (True, True, False)))
        self.assertEqual(next(r["stars"] for r in again.catalog()["photos"] if r["name"] == "B"), 4)
        self.pick("B", None)
        self.assertEqual(look(library.Project(self.data))["B"], (False, False, False))

    def test_what_the_user_said_before_the_program_existed_counts(self):
        self.change(1, final=[True, "user", None], auto=[False, "view", "A"], said=True)
        b = self.p.catalog()["photos"][1]
        self.assertEqual((b["keep"], b["mine"], b["changed"], b["ours"]), (True, True, True, [False, "view", "A"]))
        self.pick("B", None)
        self.assertFalse(self.p.catalog()["photos"][1]["keep"])

    def test_a_scene_is_approved_and_opened_again(self):
        self.pick("B", True)
        done = lambda p: {s["number"]: s["done"] for s in p.catalog()["scenes"]}
        self.p.decide(dict(id="decision-x1", kind="scene", number=1, done=True))
        self.assertEqual(done(library.Project(self.data)), {1: True, 2: False, 3: False})
        saved = json.loads((self.data / "review.jsonl").read_text("utf-8").splitlines()[-1])
        self.assertEqual((saved["kept"], saved["was"]), (dict(A=True, B=True), dict(A=True, B=False)))
        self.p.decide(dict(id="decision-x2", kind="scene", number=1, done=False))
        self.assertFalse(done(library.Project(self.data))[1])
        self.assertTrue(library.Project(self.data).load().choice("B")[0])

    def test_a_scene_that_grew_is_looked_at_again(self):
        self.p.decide(dict(id="decision-x3", kind="scene", number=1, done=True))
        s = self.p.scenes[1]
        self.assertTrue(self.p.done(s))
        self.assertFalse(self.p.done(s | dict(photos=[*s["photos"], "C"])))        # after a new scan the scene beside it belongs to it
        self.assertTrue(self.p.choice("A")[1])                                     # what was decided stands

    def test_half_a_decision_is_refused(self):
        good = dict(id="decision-y1", kind="photo", name="A", keep=False, stars=None)
        for change in (dict(id="x"), dict(kind="delete"), dict(name="Z"), dict(keep="no"), dict(stars=6), dict(stars=True), dict(kind="scene"), dict(kind="scene", number=9, done=True), dict(kind="scene", number=1, done="yes")):
            with self.assertRaises(ValueError):
                self.p.decide(good | change)
        self.assertFalse((self.data / "review.jsonl").exists())

    def test_a_photo_out_of_focus_is_worth_a_look_even_alone(self):
        s = self.p.scenes[2]
        self.assertFalse(self.p.asks(s))
        self.p.rows["C"]["focus"] = ["soft", 3.0]
        self.assertTrue(self.p.asks(s))

    def test_pictures_come_from_the_photo_or_from_its_copy(self):
        self.assertEqual(self.p.picture("full", "A"), self.src / "A.JPG")
        copy = self.p.picture("view", "A")
        self.assertTrue(copy.exists() and copy.is_relative_to(self.data / "cache"))
        (self.src / "A.JPG").rename(self.dir / "gone.jpg")
        self.assertEqual(self.p.picture("full", "A"), copy)


class Slider(Folder):
    """How many to keep. In the made-up folder A stays longest, then D, then C; B comes back before E."""
    def slide(self, n, i=[0]):
        i[0] += 1
        self.p.decide(dict(id=f"decision-s{i[0]}", kind="amount", amount=n))
        return self.look()

    def look(self, p=None):
        c = (p or self.p).catalog()
        return "".join(r["name"] for r in c["photos"] if r["keep"])

    def test_it_adds_and_takes_away(self):
        self.assertEqual((self.p.catalog()["amount"], self.look()), (50, "ACD"))
        self.assertEqual([self.slide(n) for n in (0, 25, 50, 75, 100)], ["A", "AD", "ACD", "ABCD", "ABCDE"])
        self.slide(25)
        again = library.Project(self.data)                # as after a restart
        self.assertEqual((again.catalog()["amount"], self.look(again), again.summary()["kept"]), (25, "AD", 2))
        self.assertFalse((self.data / "review.jsonl").exists())      # a setting, and not a decision about photos

    def test_it_says_why(self):
        self.slide(0)
        ours = lambda: {r["name"]: r["ours"] for r in self.p.catalog()["photos"]}
        self.assertEqual((ours()["C"], ours()["A"], ours()["B"]), ([False, "scene", None], [True, "best", None], [False, "view", "A"]))
        self.slide(100)
        self.assertEqual((ours()["B"], ours()["A"]), ([True, "more", None], [True, "best", None]))

    def test_what_the_user_decided_stays(self):
        self.pick("C", True)
        self.pick("A", False)
        self.p.decide(dict(id="decision-s-3", kind="scene", number=3, done=True))
        for at, want in ((0, "CD"), (50, "CD"), (100, "BCD")):
            self.assertEqual(self.slide(at), want)
        r = {r["name"]: r for r in self.p.catalog()["photos"]}
        self.assertEqual((r["D"]["mine"], r["D"]["changed"], r["E"]["ours"]), (True, False, [False, "view", "A"]))      # an approved scene is compared with what is recommended
        self.slide(0)
        self.p.decide(dict(id="decision-s-4", kind="scene", number=3, done=False))
        self.assertEqual(self.look(), "C")                # opened again, the slider reaches it
        self.pick("C", None)
        self.assertEqual(self.look(), "")

    def test_only_a_place_on_the_slider_is_taken(self):
        for bad in (-1, 101, 50.5, "50", True, None):
            with self.assertRaises(ValueError):
                self.p.decide(dict(id="decision-s-5", kind="amount", amount=bad))
        for bad in (-1, 1000, "x", True, None):
            cull.note(self.data, amount=bad)
            self.assertEqual(library.Project(self.data).catalog()["amount"], 50)

    def test_a_folder_from_before_there_was_a_slider(self):
        (self.data / "order.json").unlink()
        p = library.Project(self.data)
        self.assertEqual(p.catalog()["amount"], 50)
        self.assertTrue((self.data / "order.json").exists())
        self.change(1, final=[True, "best", None], auto=[True, "best", None])      # scanned again: the order is a new one
        self.assertEqual(self.p.order["B"][1][:2], [False, "fewer"])

    def test_without_an_order_all_else_works(self):
        (self.data / "order.json").unlink()
        with mock.patch.object(library.amount, "write", side_effect=OSError("no room")), self.assertLogs(level="ERROR"):
            c = library.Project(self.data).catalog()
        self.assertEqual((c["amount"], "".join(r["name"] for r in c["photos"] if r["keep"])), (None, "ACD"))

    def test_the_last_page_does_what_the_slider_says(self):
        self.slide(25)
        self.finish(joined=True)
        self.assertEqual({f[0] for f in self.files(self.to)}, {"A", "D"})
        self.assertIn(self.joined.name, self.files(self.to))
        self.assertEqual({f[0] for f in self.files()}, set("ADfn"))
        self.assertEqual(self.slide(100), "AD")           # what is not there any more does not come back
        self.assertEqual({r["name"] for r in self.p.catalog()["photos"] if r["gone"]}, set("BCE"))

    def test_the_picture_of_a_set_that_was_left_out_is_not_saved(self):
        for i in (0, 1):
            self.change(i, final=[True, "set", None], auto=[True, "set", None], set=dict(kind="hdr", photos=["A", "B"]))
        self.change(3, score=60, parts=[["liked", 10, []]])
        self.assertEqual(len(self.p.merges()), 1)
        t = self.p.order["A"][0]
        self.assertEqual(t, self.p.order["B"][0])
        self.assertGreater(t, 0)
        self.slide(t - 1)
        self.p.load()
        self.assertEqual(self.p.merges(), [])

    def test_a_plan_from_before_a_move_is_not_carried_out(self):
        plan = finish.plan(self.p, self.options())
        self.slide(0)
        self.assertNotEqual(plan["token"], finish.plan(self.p, self.options())["token"])


class Finishing(Folder):
    def test_a_plan_changes_nothing(self):
        before = self.files(self.dir)
        for how in ("copy", "move"):
            for bin in ("folder", "delete"):
                finish.plan(self.p, self.options(how=how, bin=bin, joined=True))
        finish.facts(self.p)
        self.assertEqual(self.files(self.dir), before)

    def test_the_kept_are_copied_and_the_rejected_put_aside(self):
        before = self.files()
        f = self.finish(joined=True)
        self.assertIsNone(f.error)
        self.assertEqual(set(self.files(self.to)), {"A.JPG", "A.CR3", "A.xmp", "C.JPG", "C.CR3", "C.xmp", "D.JPG", "A-B_hdr.jpg"})
        self.assertEqual((self.to / "A.xmp").read_text(), "from Lightroom")
        self.assertIn('xmp:Rating="3"', (self.to / "C.xmp").read_text("utf-8"))
        aside = self.files(self.dir / "photos - Rejected")
        self.assertEqual(aside, {n: before[n] for n in ("B.JPG", "B.CR3", "E.JPG", "E.CR3")})
        self.assertEqual(self.files(), {n: b for n, b in before.items() if n not in aside})
        for n in ("A.JPG", "A.CR3", "C.CR3", "D.JPG"):
            self.assertEqual((self.to / n).read_bytes(), before[n])
        self.assertTrue(self.joined.exists())

    def test_labels_for_lightroom(self):
        before = self.files()
        f = self.finish(labels=True, stars=False, rejected=dict(jpg="remove", raw="remove"))
        self.assertIsNone(f.error)
        c, e = (self.to / "C.xmp").read_text("utf-8"), (self.dir / "photos - Rejected/E.xmp").read_text("utf-8")
        self.assertIn('xmp:Label="Green"', c)
        self.assertNotIn("Rating", c)
        self.assertIn("<rdf:li>Scene 002</rdf:li><rdf:li>Place</rdf:li>", c)
        self.assertIn('xmp:Label="Red"', e)
        self.assertEqual((self.to / "A.xmp").read_text(), "from Lightroom")
        self.assertEqual(set(self.files()), {n for n in before if n[0] not in "BE"})
        for text in (c, e):
            __import__("xml.dom.minidom").dom.minidom.parseString(text.encode("utf-8"))

    def test_labels_beside_files_that_stay(self):
        before, stay = self.files(), dict(jpg="leave", raw="leave")
        self.finish(labels=True, kept=stay, rejected=stay, to="")
        after = self.files()
        self.assertEqual({n: after[n] for n in before}, before)                          # nothing that was there is touched
        self.assertEqual(set(after) - set(before), {"B.xmp", "C.xmp", "E.xmp"})
        self.assertIn(b'"Red"', after["B.xmp"])
        self.assertIn(b'"Green"', after["C.xmp"])

    def test_a_close_call_is_yellow_until_the_user_decides(self):
        c = json.loads((self.data / "catalog.json").read_text())
        c["scenes"][0]["unsure"], c["photos"][0]["raw"] = True, "A.CR3"
        (self.src / "A.xmp").unlink()
        (self.data / "catalog.json").write_text(json.dumps(c | dict(made="2099-01-01T00:00:00")))
        self.p.load()
        self.finish(labels=True, rejected=dict(jpg="leave", raw="leave"))
        self.assertIn("Yellow", (self.to / "A.xmp").read_text("utf-8"))
        self.pick("A", True)
        self.finish(labels=True, rejected=dict(jpg="leave", raw="leave"), to=str(self.dir / "again"))
        self.assertIn("Green", (self.dir / "again/A.xmp").read_text("utf-8"))

    def test_a_photo_that_is_only_a_raw_file(self):
        (self.src / "C.JPG").unlink()
        self.change(2, file=None, bytes=dict(jpg=None, raw=5000))
        self.assertEqual(self.p.files("C"), dict(raw="C.CR3"))
        self.assertEqual(next(p["formats"] for p in self.p.catalog()["photos"] if p["name"] == "C"), ["CR3"])
        copy = self.p.cache / "raw/C.jpg"
        copy.parent.mkdir(parents=True)
        Image.new("RGB", (90, 60)).save(copy)
        self.assertEqual(self.p.picture("full", "C"), copy)
        self.assertTrue(self.p.picture("thumb", "C").exists())
        self.finish(kept=dict(jpg="save", raw="remove"))
        self.assertTrue({"C.CR3"} <= set(self.files(self.to)))                           # its only file is saved, not removed

    def test_the_users_decision_is_what_counts(self):
        self.pick("B", True)
        self.pick("C", False)
        self.finish()
        self.assertEqual({n[0] for n in self.files(self.to)}, set("ABD"))
        self.assertEqual({n[0] for n in self.files(self.dir / "photos - Rejected")}, set("CE"))

    def test_by_date_and_by_scene(self):
        for how, want in (("date", "2026-12-12/C.JPG"), ("scene", "Scene 002/C.JPG"), ("date-scene", "2026-12-12/Scene 002/C.JPG")):
            to = self.dir / how
            self.finish(arrange=how, to=str(to), rejected=dict(jpg="leave", raw="leave"))
            self.assertIn(want, self.files(to))

    def test_only_the_formats_that_were_chosen(self):
        self.finish(kept=dict(jpg="save", raw="leave"), rejected=dict(jpg="leave", raw="remove"))
        self.assertEqual(set(self.files(self.to)), {"A.JPG", "C.JPG", "D.JPG"})
        self.assertEqual(set(self.files(self.dir / "photos - Rejected")), {"B.CR3", "E.CR3"})

    def test_a_kept_photo_never_loses_its_last_file(self):
        before = self.files()
        f = self.finish(kept=dict(jpg="remove", raw="save"), rejected=dict(jpg="leave", raw="leave"))
        self.assertEqual(f.sum["only"], 1)                                              # D has no raw file
        self.assertEqual((self.to / "D.JPG").read_bytes(), before["D.JPG"])
        self.assertIn("D.JPG", self.files())
        self.assertNotIn("A.JPG", self.files())
        self.finish(kept=dict(jpg="remove", raw="remove"), rejected=dict(jpg="leave", raw="leave"), to="")
        left = self.files()
        self.assertTrue({"A.CR3", "C.CR3", "D.JPG"} <= set(left))

    def test_moving_and_going_on_later(self):
        before = self.files()
        f = self.finish(how="move", kept=dict(jpg="save", raw="leave"), rejected=dict(jpg="leave", raw="leave"))
        self.assertIsNone(f.error)
        self.assertEqual(set(self.files()), set(before) - {"A.JPG", "C.JPG", "D.JPG"})
        self.assertEqual(self.p.picture("full", "A"), self.to / "A.JPG")                 # it is still shown, from its new place
        self.assertFalse(self.p.catalog()["photos"][0]["gone"])
        f = self.finish(kept=dict(jpg="remove", raw="leave"), bin="delete")             # what was saved is not the scanned folder any more
        self.assertTrue({"A.JPG", "C.JPG", "D.JPG"} <= set(self.files(self.to)))
        self.assertTrue(self.p.catalog()["photos"][1]["gone"])

    def test_deleting_for_good(self):
        f = self.finish(bin="delete")
        self.assertIsNone(f.error)
        self.assertEqual({n[0] for n in self.files()}, set("ACDfn"))
        log = (self.data / self.p.finished()["runs"][-1]["log"]).read_text("utf-8-sig")
        self.assertEqual(log.count("Deleted for good"), 4)
        self.assertTrue(all(str(self.src / n) in log for n in ("B.JPG", "B.CR3", "E.JPG", "E.CR3")))

    def test_the_recycle_bin(self):
        taken = []
        def recycle(files):
            taken.extend(f.name for f in files)
            for f in files:
                f.rename(self.dir / f"bin {f.name}")
        with mock.patch.object(finish, "recycle", recycle), mock.patch.object(finish, "binned", lambda d: len(taken)), mock.patch.object(finish, "bin_of", lambda f: dict(ok=True, room=10 ** 9, why="")):
            self.assertIsNone(self.finish(bin="recycle").error)
        self.assertEqual(sorted(taken), ["B.CR3", "B.JPG", "E.CR3", "E.JPG"])

    def test_no_recycle_bin_no_plan(self):
        for bin in (dict(ok=False, room=0, why="It is a memory card."), dict(ok=True, room=10, why="")):
            with mock.patch.object(finish, "bin_of", lambda f: bin), self.assertRaises(finish.No):
                finish.plan(self.p, self.options(bin="recycle"))

    def test_files_that_do_not_reach_the_bin_stop_the_work(self):
        gone = lambda files: [f.rename(self.dir / f"lost {f.name}") for f in files]
        with mock.patch.object(finish, "recycle", gone), mock.patch.object(finish, "binned", lambda d: 0), mock.patch.object(finish, "bin_of", lambda f: dict(ok=True, room=10 ** 9, why="")):
            self.assertIn("did not reach", self.finish(bin="recycle").error)

    def test_a_bad_copy_removes_nothing(self):
        before, real = self.files(), finish.digest
        with mock.patch.object(finish, "digest", lambda f, go=None: b"wrong" if f.name == "C.CR3.part" else real(f)):
            f = self.finish(bin="delete")
        self.assertIn("C.CR3", f.error)
        self.assertEqual(self.files(), before)
        self.assertFalse(list(self.to.rglob("*.part")))
        self.assertFalse((self.to / "C.CR3").exists())

    def test_a_photo_that_changed_meanwhile_stops_everything(self):
        o = self.options(bin="delete")
        made = finish.plan(self.p, o)
        (self.src / "B.CR3").write_bytes(b"new")
        before = self.files()
        f = finish.Finish(self.p, made, o)
        f.run()
        self.assertIn("B.CR3", f.error)
        self.assertEqual(self.files(), before)

    def test_stopping_before_the_end_removes_nothing(self):
        o, before = self.options(bin="delete"), self.files()
        f = finish.Finish(self.p, finish.plan(self.p, o), o)
        f.stopped = True
        f.run()
        self.assertEqual(self.files(), before)
        f = self.finish(bin="delete")                    # and it can go on
        self.assertIsNone(f.error)

    def test_nothing_is_ever_overwritten(self):
        self.to.mkdir()
        (self.to / "C.CR3").write_bytes(b"something else")
        with self.assertRaises(finish.No):
            finish.plan(self.p, self.options())
        (self.to / "C.CR3").write_bytes(b"x" * (self.src / "C.CR3").stat().st_size)      # as large, and yet another file
        before = self.files()
        self.assertIn("C.CR3", self.finish(bin="delete").error)
        self.assertEqual((self.files(), (self.to / "C.CR3").read_bytes()[:3]), (before, b"xxx"))

    def test_the_same_names_again_are_put_aside_beside_the_first(self):
        self.finish()
        (self.src / "B.JPG").write_bytes(b"another photo")                               # the card was used again, and scanned anew
        self.change(1, bytes=dict(jpg=13, raw=None), raw=None)
        self.assertIsNone(self.finish().error)
        aside = self.files(self.dir / "photos - Rejected")
        self.assertEqual((aside["B_2.JPG"], len(aside["B.JPG"]) > 20), (b"another photo", True))

    def test_other_photos_under_the_same_names_are_left_alone(self):
        for n in ("B.JPG", "E.CR3"):
            (self.src / n).write_bytes(b"a new photo on the same card")
        f = self.finish(bin="delete")
        self.assertIsNone(f.error)
        self.assertEqual(f.sum["strange"], 2)
        self.assertEqual({n for n in self.files() if n[0] in "BE"}, {"B.JPG", "E.CR3"})
        self.assertNotEqual(self.p.picture("full", "B"), self.src / "B.JPG")

    def test_the_target_may_not_touch_the_source(self):
        for to in (self.src, self.src / "in", self.dir, "photos", "", "Q:/nowhere"):
            with self.assertRaises(finish.No):
                finish.plan(self.p, self.options(to=str(to)))

    def test_not_enough_room(self):
        with mock.patch.object(finish.shutil, "disk_usage", lambda p: mock.Mock(free=1000, total=2000)), self.assertRaises(finish.No):
            finish.plan(self.p, self.options())

    def test_only_what_was_confirmed_is_done(self):
        o = self.options(bin="delete")
        token, before = finish.plan(self.p, o)["token"], self.files()
        with self.assertRaises(finish.No):
            finish.begin(self.p, o, token, "delete")                                     # not the word
        with self.assertRaises(finish.No):
            finish.begin(self.p, o | dict(how="move"), token, "DELETE")                  # other options
        self.pick("A", False)
        with self.assertRaises(finish.No):
            finish.begin(self.p, o, token, "DELETE")                                     # another decision since
        self.assertEqual(self.files(), before)
        f = finish.begin(self.p, o, finish.plan(self.p, o)["token"], "DELETE")
        while not f.over:
            time.sleep(0.02)
        self.assertEqual({n[0] for n in self.files()}, set("CDfn"))

    def test_a_folder_that_is_not_connected(self):
        self.src.rename(self.dir / "away")
        with self.assertRaises(finish.No):
            finish.plan(self.p, self.options())
        self.assertFalse(finish.facts(self.p)["online"])


class Scanning(Folder):
    def wait(self, s, data):
        for _ in range(400):
            if s.state(data)["state"] not in ("scanning", "waiting"):
                return s.state(data)
            time.sleep(0.05)

    def steps(self, *code):
        out = []
        for i, text in enumerate(code):
            f = self.dir / f"step{i}.py"
            f.write_text(text)
            out.append((f"Step {i}", str(f), cull.MAIN, None))
        return mock.patch.object(cull, "STEPS", out), mock.patch.dict(scan.COST, {str(self.dir / f"step{i}.py").split("/")[-1]: (1, .1) for i in range(len(code))})

    def test_one_after_the_other_and_what_went_wrong_is_told(self):
        one, two = self.data, self.dir / "home" / "two"
        two.mkdir()
        (two / "project.json").write_text(json.dumps(dict(source=str(self.dir))))
        a, b = self.steps("import time; print('3 of 4'); time.sleep(.4)", "import os, sys; sys.exit('two' in os.environ['CULL_DATA'])")
        with a, b:
            s = scan.Scans()
            s.start(one), s.start(two), s.start(two)
            time.sleep(0.3)
            self.assertEqual((s.state(one)["state"], s.state(two)["state"], s.busy()), ("scanning", "waiting", True))
            self.assertEqual((self.wait(s, one)["state"], self.wait(s, two)["state"]), ("ready", "failed"))
            self.assertIn("Step 1", s.state(two)["error"])
            self.assertFalse(s.busy())

    def test_a_scan_can_be_stopped_and_goes_on(self):
        (self.data / "catalog.json").unlink()
        a, b = self.steps("import time, os; time.sleep(0 if os.path.exists(os.environ['CULL_DATA'] + '/catalog.json') else 30)")
        with a, b:
            s = scan.Scans()
            s.start(self.data)
            time.sleep(0.4)
            s.stop(self.data)
            self.assertEqual(self.wait(s, self.data)["state"], "stopped")
            (self.data / "catalog.json").write_text("{}")
            s.start(self.data)
            self.assertEqual(self.wait(s, self.data)["state"], "ready")

    def test_every_step_has_a_cost(self):
        for i in range(len(cull.STEPS)):
            self.assertGreater(scan.cost(i, 100), 0)


class Web(Folder):
    def setUp(self):
        super().setUp()
        self.app = server.App()
        self.http = server.Server(("127.0.0.1", 0), None)
        self.port = self.http.server_port
        self.http.RequestHandlerClass = server.handler(self.app, self.port)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)
        self.id = library.number(self.data)

    def ask(self, method, path, body=None, **headers):
        if method == "POST":
            headers = {"X-Keepers": "1"} | headers
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        c.request(method, path, json.dumps(body) if body is not None else None, headers)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r.status, json.loads(data) if r.headers["Content-Type"] == "application/json" and data else data

    def test_from_the_first_page_to_the_last(self):
        h = self.ask("GET", "/api/home")[1]["projects"]
        self.assertEqual([(p["id"], p["photos"], p["kept"], p["done"], p["scan"]["state"]) for p in h], [(self.id, 5, 3, 0, "ready")])
        self.assertEqual(len(self.ask("GET", f"/api/catalog/{self.id}")[1]["photos"]), 5)
        self.assertEqual(self.ask("POST", f"/api/decide/{self.id}", dict(id="decision-w1", kind="photo", name="B", keep=True, stars=5))[0], 200)
        self.assertEqual(set(self.ask("GET", f"/api/scene/{self.id}/1")[1]), {"A", "B"})
        self.assertEqual([f["name"] for f in self.ask("GET", f"/api/photo/{self.id}/B")[1]["files"]], ["B.JPG", "B.CR3"])
        o = self.options(bin="delete")
        code, plan = self.ask("POST", f"/api/plan/{self.id}", o)
        self.assertEqual((code, plan["sum"]["remove"]["files"], "steps" in plan), (200, 2, False))
        self.assertEqual(self.ask("POST", f"/api/finish/{self.id}", dict(options=o, token="other", word="DELETE"))[0], 409)
        self.assertEqual(self.ask("POST", f"/api/finish/{self.id}", dict(options=o, token=plan["token"], word=""))[0], 409)
        self.assertEqual(len(self.files()), 12)
        self.assertEqual(self.ask("POST", f"/api/finish/{self.id}", dict(options=o, token=plan["token"], word="DELETE"))[0], 200)
        while not (now := self.ask("GET", f"/api/finish/{self.id}?now")[1]["now"])["over"]:
            time.sleep(0.02)
        self.assertIsNone(now["error"])
        self.assertEqual({n[0] for n in self.files()}, set("ABCDfn"))
        self.assertIn('xmp:Rating="5"', (self.to / "B.xmp").read_text("utf-8"))
        self.assertEqual({p["name"]: p["gone"] for p in self.ask("GET", f"/api/catalog/{self.id}")[1]["photos"]}, dict(A=False, B=False, C=False, D=False, E=True))

    def test_pictures(self):
        for size in ("thumb", "view", "full"):
            code, data = self.ask("GET", f"/img/{self.id}/{size}/A.jpg")
            self.assertEqual((code, data[:2]), (200, b"\xff\xd8"))
        self.assertEqual(self.ask("GET", f"/merged/{self.id}/view/A-B_hdr.jpg")[0], 200)

    def test_only_what_belongs_to_it_is_served(self):
        for p in (f"/img/{self.id}/full/Z.jpg", f"/img/{self.id}/full/..%2fnote.jpg", "/img/00000000/full/A.jpg", "/js/../server.py", "/server.py", "/js/%2e%2e/x.js", "/api/catalog/00000000", "/none.js"):
            self.assertEqual(self.ask("GET", p)[0], 404, p)
        self.assertEqual(self.ask("GET", "/")[0], 200)

    def test_the_slider_is_moved_while_others_read(self):
        over, bad = threading.Event(), []
        def look():
            while not over.is_set():
                bad.extend(r for r in (self.ask("GET", f"/api/catalog/{self.id}"), self.ask("GET", "/api/home")) if r[0] != 200)
        others = [threading.Thread(target=look) for _ in range(3)]
        [t.start() for t in others]
        bad += [r for i in range(80) if (r := self.ask("POST", f"/api/decide/{self.id}", dict(id=f"decision-m{i}", kind="amount", amount=i)))[0] != 200]
        over.set()
        [t.join() for t in others]
        self.assertEqual((bad, self.ask("GET", f"/api/catalog/{self.id}")[1]["amount"]), ([], 79))

    def test_other_sites_cannot_use_it(self):
        self.assertEqual(self.ask("GET", "/api/home", Host="evil.example")[0], 403)
        self.assertEqual(self.ask("POST", f"/api/decide/{self.id}", dict(id="decision-z1", kind="photo", name="A", keep=False), **{"X-Keepers": "0"})[0], 403)

    def test_opening_a_folder(self):
        with mock.patch.object(self.app.scans, "start") as start:
            self.assertEqual(self.ask("POST", "/api/open", dict(path=str(self.src)))[1]["id"], self.id)       # known: nothing is scanned
            start.assert_not_called()
            new = self.dir / "more"
            new.mkdir()
            self.assertEqual(self.ask("POST", "/api/open", dict(path=f'"{new}"'))[0], 200)
            start.assert_called_once()
        for bad in ("", "photos", str(self.dir / "no such"), "C:/Windows", str(place.ROOT), None):
            self.assertEqual(self.ask("POST", "/api/open", dict(path=bad))[0], 409, bad)
        self.assertEqual(len(self.ask("GET", "/api/home")[1]["projects"]), 2)
        with mock.patch.object(self.app.scans, "start") as start, mock.patch.object(place, "HOME", self.dir):
            self.assertFalse(next(p for p in self.ask("GET", "/api/home")[1]["projects"] if p["id"] == self.id)["later"])
            self.assertEqual(self.ask("POST", f"/api/title/{self.id}", dict(title="One", later=False))[1], dict(saved=True))
            self.assertEqual(self.ask("POST", f"/api/title/{self.id}", dict(title="One", later=True))[1], dict(saved=True, again=True))
            start.assert_called_once()                                                                        # the choice is made again
            self.assertTrue(place.settings()["later"])
            self.assertEqual(self.ask("POST", f"/api/title/{self.id}", dict(later="yes"))[1], dict(saved=True))
        self.ask("POST", f"/api/title/{self.id}", dict(hidden=True))
        self.assertEqual([p["title"] for p in self.ask("GET", "/api/home")[1]["projects"]], ["more"])
        self.assertEqual(self.ask("POST", "/api/open", dict(path=str(self.src)))[1]["new"], 5)                # meta.jsonl is missing here
        self.ask("POST", "/api/open", dict(path=str(self.src)))                                               # back in the list, with its decisions
        self.assertEqual(len(self.ask("GET", "/api/home")[1]["projects"]), 2)


@unittest.skipUnless(SCENES, "there is no scanned folder in cull/data")
class Closeups(unittest.TestCase):
    """On a real folder that was scanned."""
    @classmethod
    def setUpClass(cls):
        cls.rows = {p["name"]: p for p in json.loads((HERE.parent / "data/catalog.json").read_text("utf-8"))["photos"]}

    def test_they_are_where_the_eyes_and_the_focus_are(self):
        for n in ("IMG_8385", "IMG_7491", "IMG_8918"):    # a hidden head, a building, a passer-by in a crowd
            self.assertIsNone(self.rows[n]["close"])
        x, y, side = self.rows["IMG_8432"]["close"]
        self.assertTrue(x < 3514 < x + side and y < 2075 < y + side)
        people = [p for s in SCENES for p in s["photos"] if p["eyes"]]
        self.assertGreater(len(people), 200)              # people, also inside a wider view: all the eyes that were found are in the close-up
        for p in people:
            x, y, side = self.rows[p["name"]]["close"]
            self.assertTrue(all(x <= ex <= x + side and y <= ey <= y + side for ex, ey in p["eyes"]), p["name"])
        for p in self.rows.values():                      # every photo of the trip has a focus area, inside the photo
            x, y, side = p["aimed"]
            self.assertTrue(x >= 0 and y >= 0 and side >= 480 and x + side <= p["w"] and y + side <= p["h"], p["name"])

    def test_points_far_apart_are_shown_around_a_real_one(self):
        x, y, side = previews.focus_area([(500, 500, 200, 200), (3000, 2000, 200, 200), (5500, 3500, 200, 200)], 6000, 4000)
        self.assertEqual((x + side / 2, y + side / 2, side), (3000, 2000, 1100))

    def test_a_score_is_the_sum_of_its_parts(self):
        for p in self.rows.values():
            self.assertEqual(p["score"], min(100, max(0, 50 + sum(x[1] for x in p["parts"]))), p["name"])
            for _, points, small in p["parts"]:
                self.assertTrue(not small or points == sum(v for _, v in small), p["name"])


class Words(unittest.TestCase):
    """What the page says about a decision and about a measure exists for everything that the software can say."""
    @unittest.skipUnless(SCENES, "there is no scanned folder in cull/data")
    def test_nothing_is_without_a_name(self):
        text, c = (HERE / "static/js/words.js").read_text("utf-8"), json.loads((HERE.parent / "data/catalog.json").read_text("utf-8"))
        named = lambda k: re.search(rf"^\s+{k}: ", text, re.M) or f'why === "{k}"' in text or re.search(rf"[{{ ]{k}: ", text)
        said = {v[1] for p in c["photos"] for v in (p["auto"], p["final"]) if v} - {"user"}
        said |= library.amount.LEFT | {"more"}
        said |= {k for p in c["photos"] for k in p["measures"]} | {x[0] for p in c["photos"] for x in p["parts"]} | {m[0] for p in c["photos"] for x in p["parts"] for m in x[2]}
        said |= {p["type"] for p in c["photos"]} | {p["focus"][0] for p in c["photos"]} | {w for p in c["photos"] for w, _ in p["against"] + p["ahead"]}
        self.assertEqual([k for k in sorted(said) if not named(k)], [])

    def test_the_program_speaks_english(self):
        for f in [*(HERE / "static").rglob("*.*"), HERE.parent / "cull.py", *(f for f in HERE.glob("*.py") if f.name != "store.py")]:
            if f.suffix in (".js", ".css", ".html", ".py"):
                self.assertIsNone(re.search(r"[\u0590-\u05ff]", f.read_text("utf-8")), f.name)


@unittest.skipUnless(shutil.which("node"), "needs Node.js")
class Rival(unittest.TestCase):
    """One of two photos side by side is kept and the other is not, also after the user changed decisions, and what is said about them is true."""
    def ask(self, name, *photos):
        """[the photo it is compared with, title, explanation]. photos: (name, kept?, the software's choice, score, photos without its flaw)"""
        rows = [dict(name=n, keep=k, ours=ours, plain=[False, "dark", "A"], changed=k != ours[0], score=score, set=None, better=None, chosen=False, focus="sharp", d=dict(against=[[ours[1], c] for c in clean])) for n, k, ours, score, clean in photos]
        code = f"""import {{rival, reason}} from {json.dumps((HERE / "static/js/words.js").as_uri())}; const all = new Map({json.dumps(rows)}.map(p => [p.name, p])), photo = n => all.get(n), p = photo({json.dumps(name)});
            const to = rival(p, photo, [...all.keys()]); console.log(JSON.stringify([to, ...reason(p, photo, p.keep ? p.ours[2] : to)]));"""
        return json.loads(subprocess.run(["node", "--input-type=module", "-e", code], capture_output=True, text=True, encoding="utf-8", check=True).stdout)

    def test_the_one_that_beat_it(self):
        to, _, text = self.ask("B", ("A", True, [True, "best", None], 80, []), ("B", False, [False, "view", "A"], 60, []), ("C", True, [True, "best", None], 90, []))
        self.assertEqual((to, text), ("A", "A has the same framing and a higher score."))

    def test_the_winner_was_rejected_by_the_user(self):
        to, title, text = self.ask("B", ("A", False, [True, "best", None], 80, []), ("B", False, [False, "view", "A"], 60, []), ("C", True, [False, "view", "A"], 50, []), ("D", True, [True, "best", None], 90, []))
        self.assertEqual((to, title, text), ("C", "A better photo has this framing", "A has the same framing and a higher score. You rejected A, and C is kept."))

    def test_the_winner_lost_to_another(self):
        to, _, text = self.ask("C", ("A", True, [True, "best", None], 80, []), ("B", False, [False, "twin", "A"], 70, []), ("C", False, [False, "view", "B"], 60, []), ("D", True, [True, "best", None], 90, []))
        self.assertEqual((to, text), ("A", "B has the same framing and a higher score. B was rejected too, and A is kept."))

    def test_a_flaw_is_shown_against_a_photo_without_it(self):
        scene = ("A", True, [True, "best", None], 77, []), ("B", False, [False, "view", "A"], 74, []), ("C", False, [False, "cut", "B"], 32, ["B", "A"]), ("D", True, [True, "best", None], 90, [])
        self.assertEqual(self.ask("C", *scene), ["A", "Something cut off at the edge", "The edge of the frame cuts a person or a vehicle. A does not have this."])

    def test_no_promise_about_a_photo_that_is_not_kept(self):
        for why in ("moment", "hidden", "twin"):
            for keep in (True, False):
                to, _, text = self.ask("B", ("A", False, [True, "best", None], 60, []), ("B", False, [False, why, "A"], 60, []), ("C", keep, [True, "again", None], 50, []))
                self.assertEqual(to, "C" if keep else None)
                self.assertNotRegex(text, r"kept photo is A|similar one is A|which is kept")

    def test_a_kept_photo_is_shown_against_one_that_lost_to_it(self):
        scene = ("A", True, [True, "best", None], 80, []), ("B", False, [False, "view", "A"], 60, []), ("C", True, [True, "best", None], 90, []), ("D", False, [False, "view", "C"], 70, [])
        self.assertEqual([self.ask(n, *scene)[0] for n in "AC"], ["B", "D"])

    def test_the_slider_is_named_as_the_reason(self):
        scene = lambda keep: (("A", keep, [keep, "best" if keep else "scene", None], 80, []), ("B", False, [False, "fewer", "A"], 60, []), ("C", True, [True, "more", None], 50, []))
        self.assertEqual(self.ask("B", *scene(True)), ["A", "You chose to keep fewer photos", "At the recommended amount it is kept. With fewer photos, A stays for this scene."])
        self.assertNotIn("stays", self.ask("B", *scene(False)[:2])[2])                                        # A was left out as well
        self.assertEqual(self.ask("C", *scene(True))[1:], ["You chose to keep more photos", "At the recommended amount it is rejected: “Darker”."])

    def test_it_is_said_above_the_photos(self):
        self.assertIn("reason(p, P)[0]", (HERE / "static/js/review.js").read_text("utf-8"))


class Safety(unittest.TestCase):
    RISKY = r"\.unlink|rmtree|os\.remove|os\.replace|\bswap\(|os\.rename|shutil\.\w+|\.rename\(|SHFileOperationW|H:/"

    def test_only_the_last_page_can_move_or_delete(self):
        for f in HERE.glob("*.py"):
            if f.name not in ("test_app.py", "finish.py", "bins.py", "first.py", "update.py", "test_update.py"):
                self.assertFalse(set(re.findall(self.RISKY, f.read_text("utf-8"))) - {"os.replace"}, f.name)      # os.replace: a file of the program itself

    def test_the_last_page_does_it_only_where_it_is_meant_to(self):
        text = (HERE / "finish.py").read_text("utf-8")
        got = [re.sub(r"\s+", " ", line.strip()) for line in text.splitlines() if re.search(r"\.unlink|\.rename\(|SHFileOperationW|os\.replace|\bswap\(|shutil\.(?!disk_usage)", line)]
        self.assertEqual(got, ["part.unlink()", "shutil.copystat(f, part)", "part.rename(to)", "f.rename(to)", "f.unlink()", "pathlib.Path(s[1]).unlink()", 'system.swap(part, data / "finished.json")'])

    def test_an_update_removes_only_older_versions_of_the_program(self):
        text = (HERE / "update.py").read_text("utf-8")
        got = [line.strip() for line in text.splitlines() if re.search(self.RISKY, line)]
        self.assertEqual(got, ["system.swap(new, NOTE)", "os.replace(d, gone)", "shutil.rmtree(gone, ignore_errors=True) if gone.is_dir() else gone.unlink()", "shutil.rmtree(d)", "system.swap(new, to)"])
        for where in ('FOLDER = place.HOME / "updates"', "old += [d for d in FOLDER.iterdir() if d.is_dir() and number(d.name) > (0, 0, 0) and d.name not in codes]", 'new, to = FOLDER / "new", FOLDER / v', "for d in (new, to):",
                      # what only older versions used: folders with these names, and models that the list of a version names
                      'old = [d for d in [place.HOME / "libraries", *FOLDER.iterdir()] if d.is_dir() and (d.name == "libraries" or re.fullmatch(r"(lib|python|exiftool|window)-\\w+(\\.new|\\.old)?|new", d.name))',
                      'if m["to"].startswith("models/") and ".." not in m["to"]', "old.append(first.LOADS)", "for d in {d for d in old if d.exists()}:", 'gone = d.with_name(f"{d.name}.old")'):
            self.assertEqual(text.count(where), 1, where)
        self.assertEqual(text.count("FOLDER ="), 1)

    def test_the_first_time_removes_only_what_it_downloaded(self):
        text = (HERE / "first.py").read_text("utf-8")
        got = {}
        for part in re.split(r"\n(?=def |class |    def )", text):
            if lines := [line.split("#")[0].strip() for line in part.splitlines() if re.search(r"rmtree|\.unlink|os\.remove|\.rename\(|os\.rename|SHFileOperationW", line)]:
                got[re.search(r"def (\w+)", part)[1]] = lines
        box, new = ["shutil.rmtree(box, ignore_errors=True)"], ["shutil.rmtree(new, ignore_errors=True)"]
        self.assertEqual(got, dict(close=["note.unlink(missing_ok=True)", "part.unlink()", "note.unlink(missing_ok=True)"], python_from=box, exiftool_from=[*box, "shutil.rmtree(inner / x, ignore_errors=True)", *box],
                                   unpack=new, one=["to.unlink(missing_ok=True)", "shutil.rmtree(to_, ignore_errors=True)"], build=["part.unlink()", "f.unlink()"], put=["f.unlink()"], window_from=[*new, *new],
                                   renew_window=["shutil.rmtree(x)", "os.rename(app, old)", "os.rename(ready_, app)", "os.rename(old, app)", "shutil.rmtree(ready_, ignore_errors=True)"], work=["shutil.rmtree(LOADS, ignore_errors=True)"]))
        for where in ('HOME, LOADS, UPDATES = place.HOME, place.HOME / "downloads", place.HOME / "updates"', 'box = to.with_name(f"{to.name}.new")', 'new, to_, have = HOME / "libraries.new", libraries(kind), kept(kind)', 'new = to.with_name(f"{to.name}.new")',
                      'first_, own = HOME / "libraries", UPDATES / f"lib-', 'to = new.joinpath(*x)', 'ready_, old = app.with_name(".Keepers new.app"), app.with_name(".Keepers old.app")', "for x in (ready_, old):"):
            self.assertIn(where, text)

    def test_only_the_last_page_uses_the_recycle_bin(self):
        text = (HERE / "bins.py").read_text("utf-8")
        self.assertEqual(re.findall(r"SHFileOperationW|trashItemAtURL:|" + self.RISKY, text), ["shutil.disk_usage", "shutil.disk_usage", "SHFileOperationW", "trashItemAtURL:"])
        for f in [*HERE.glob("*.py"), *HERE.parent.glob("*.py")]:
            if f.name not in ("finish.py", "test_app.py"):
                self.assertIsNone(re.search(r"(import|from) +bins", f.read_text("utf-8")), f.name)

    def test_nothing_starts_it_but_the_page(self):
        for f in [*HERE.glob("*.py"), *HERE.parent.glob("*.py")]:
            if not f.name.startswith("test_") and f.name not in ("finish.py", "server.py"):
                self.assertIsNone(re.search(r"(import|from) +finish", f.read_text("utf-8")), f.name)


if __name__ == "__main__":
    unittest.main()
