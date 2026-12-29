"""Checks of what is read from cameras of every make, of photos that are only raw files, and of finding sets that belong together. No photos are needed."""
import json
import pathlib
import tempfile
import unittest
from unittest import mock

import cv2
import numpy as np

import bench
import camera
import decide
import depth
import fuse
import joining
import merge
import meta
import place
from test_cull import photo
from test_measures import textured


class Cameras(unittest.TestCase):
    def test_where_each_make_focused(self):
        nikon = dict(Make="NIKON", AFAreaXPosition=1000, AFAreaYPosition=500, AFAreaWidth=200, AFAreaHeight=100, AFImageWidth=6000, AFImageHeight=4000)
        self.assertEqual(camera.focus(nikon, 6000, 4000), [[-2000, 1500, 200, 100]])
        self.assertEqual(camera.focus(dict(FocusLocation="6000 4000 3000 1000", FocusFrameSize="300 300 257"), 6000, 4000), [[0, 1000, 300, 300]])
        self.assertEqual(camera.focus(dict(FocusPixel="1500 3000", ExifImageWidth=6000), 6000, 4000)[0][:2], [-1500, -1000])
        self.assertEqual(camera.focus(dict(AFPointPosition="0.5 0.25"), 6000, 4000)[0][:2], [0, 1000])
        self.assertEqual(camera.focus(dict(AFPointsInFocus="1 0 0"), 6000, 4000), [])

    def test_a_smaller_picture_moves_the_box_along(self):
        nikon = dict(AFAreaXPosition=1000, AFAreaYPosition=500, AFAreaWidth=200, AFAreaHeight=100, AFImageWidth=6000, AFImageHeight=4000)
        self.assertEqual(camera.focus(nikon, 3000, 2000), [[-1000, 750, 100, 50]])

    def test_a_bracket_is_known_by_its_mark(self):
        self.assertIsNone(camera.bracket(dict(BracketMode=0, AEBBracketValue=0)))
        for mark in (dict(BracketMode=1), dict(AEBBracketValue=-1), dict(ReleaseMode2=2), dict(AutoBracketing=1), dict(BurstMode=2), dict(ExposureBracketValue=0.7)):
            self.assertTrue(camera.bracket(mark), mark)
        self.assertIs(camera.bracket(dict(ExposureBracketValue=0)), False)

    def test_a_raw_file_beside_its_jpg_is_the_same_photo(self):
        with tempfile.TemporaryDirectory() as t:
            t = pathlib.Path(t)
            for n in ("a.JPG", "a.CR3", "b.NEF", "c.jpg", "film.mp4"):
                (t / n).write_bytes(b"x")
            with mock.patch.object(place, "SRC", t):
                self.assertEqual(sorted(f.name for _, f in meta.collect(t)), ["a.JPG", "b.NEF", "c.jpg"])

    def test_photos_come_in_the_order_in_which_they_were_taken(self):
        row = lambda file, s: dict(file=file, time=f"2026-05-02T10:00:{s:06.3f}")
        wrapped = [row("a/IMG_0001.JPG", 9), row("a/IMG_0002.JPG", 10), row("a/IMG_9998.JPG", 5), row("a/IMG_9999.JPG", 6), row("b/X.JPG", 1), row("b/Y.JPG", 7)]
        self.assertEqual([r["file"][:-4].removeprefix("a/IMG_") for r in meta.in_time(wrapped)], ["b/X", "b/Y", "9998", "9999", "0001", "0002"])
        merged = [row("1.JPG", 1), row("2.JPG", 1.1), row("3.JPG", 1.2), row("4.JPG", 1.13), row("5.JPG", 3)]
        self.assertEqual([r["file"][0] for r in meta.in_time(merged)], ["1", "2", "3", "4", "5"])

    def test_a_damaged_file_is_left_out(self):
        with tempfile.TemporaryDirectory() as t:
            t = pathlib.Path(t)
            whole = cv2.imencode(".jpg", textured(400, 300))[1].tobytes()
            for n, b in (("good.jpg", whole), ("short.jpg", whole[:len(whole) // 2]), ("empty.jpg", b""), ("text.jpg", b"hello")):
                (t / n).write_bytes(b)
            with mock.patch.object(place, "SRC", t), mock.patch("builtins.print"):
                rows = {n: meta.row(n, t / f"{n}.jpg", {}) for n in ("good", "short", "empty", "text")}
            self.assertEqual([n for n, r in rows.items() if r], ["good"])

    def test_a_photo_without_a_jpg_is_looked_at_through_a_copy(self):
        with mock.patch.dict(place._files, {"x": "day/x.ARW", "y": "day/y.JPG"}, clear=True):
            self.assertEqual(place.jpg("x"), place.CACHE / "raw/x.jpg")
            self.assertEqual(place.file("x"), place.SRC / "day/x.ARW")
            self.assertEqual(place.raw("x"), place.SRC / "day/x.ARW")
            self.assertEqual(place.jpg("y"), place.SRC / "day/y.JPG")


def shot(name, t, stops=0, **k):
    p = photo(name, t, 1.0)
    p["meta"] = dict(p["meta"], shutter=0.01 * 2 ** stops, iso=100, f=4, focal=50) | k
    return p | dict(cr3=True)


class Sets(unittest.TestCase):
    def test_a_photo_without_camera_settings_does_not_stop_the_search(self):
        a, b = (shot(n, t, iso=0, f=0, focal=0) | dict(type="view", main=None, vec=np.array([1.0])) for n, t in (("A", 0), ("B", 2)))
        self.assertTrue(merge.candidates(a, b))
        self.assertEqual(decide.light_of(a), decide.light_of(b))
        self.assertAlmostEqual(decide.light_of(shot("C", 0, 1, iso=0)) - decide.light_of(shot("D", 0, iso=0)), 1)

    def test_three_marked_exposures_are_one_set(self):
        ps = [shot("a", 0), *(shot(n, 5 + i / 10, s, bracket=True) for i, (n, s) in enumerate((("b", 0), ("c", -2), ("d", 2)))), shot("e", 9)]
        self.assertEqual(decide.hdr_sets(ps), dict(b="b", c="b", d="b"))

    def test_two_brackets_in_a_row_are_two_sets(self):
        ps = [shot(f"{r}{i}", r + i / 10, s, bracket=True) for r in (1, 2) for i, s in enumerate((0, -2, 2))]
        self.assertEqual(len(set(decide.hdr_sets(ps).values())), 2)

    def test_nikon_leaves_the_middle_one_unmarked(self):
        ps = [shot(n, i / 10, s, bracket=bool(s)) for i, (n, s) in enumerate((("a", 0), ("b", -2), ("c", 2)))]
        self.assertEqual(len(decide.hdr_sets(ps)), 3)
        self.assertEqual(decide.hdr_sets([shot(n, i / 10, s, bracket=False) for i, (n, s) in enumerate((("a", 0), ("b", -2), ("c", 2)))]), {})

    def test_changing_light_is_no_bracket(self):
        self.assertEqual(decide.hdr_sets([shot(n, i / 2, s) for i, (n, s) in enumerate((("a", 0), ("b", -2), ("c", 2)))]), {})
        self.assertEqual(decide.hdr_sets([shot(n, i / 25, s) for i, (n, s) in enumerate((("a", 0), ("b", 0.3), ("c", 0.7)))]), {})

    def test_three_exposures_of_one_press_are_a_set_without_any_mark(self):
        ps = [shot("a", 0), *(shot(n, 5 + i / 25, s) for i, (n, s) in enumerate((("b", 0), ("c", -1), ("d", 1)))), shot("e", 9)]
        self.assertEqual(decide.hdr_sets(ps), dict(b="b", c="b", d="b"))
        self.assertEqual(decide.hdr_sets(ps[:3]), {})

    def test_no_exposure_is_taken_for_the_cameras_picture(self):
        made = [dict(kind="hdr", file="x.jpg", photos=["b", "c", "d"])]
        self.assertEqual(decide.improved(made, dict(b="m", c="m", d="m", m="m")), {"m"})
        self.assertEqual(decide.improved(made, dict(b="b", c="b", d="b")), set())
        self.assertEqual(decide.improved([dict(made[0], file=None)], dict(b="m", c="m", d="m", m="m")), set())

    def test_canon_boxes_from_a_raw_file(self):
        t = dict(AFAreaXPositions="-85 7 0", AFAreaYPositions="-422 8 0", AFAreaWidths="543 9 0", AFAreaHeights="676 9 0", AFPointsInFocus="1 0", AFPointsSelected="3 0")
        self.assertEqual(camera.canon(t), ([[-85, -422, 543, 676]], [[-85, -422, 543, 676], [7, 8, 9, 9]]))
        self.assertEqual(camera.canon({}), ([], []))

    def test_a_burst_in_a_folder_of_jpgs_is_no_hdr_set(self):
        self.assertEqual(decide.hdr_sets([shot(n, 7.0) | dict(cr3=False) for n in "abcd"]), {})

    def test_people_who_walked_are_not_joined(self):
        a = np.dstack([textured(1)] * 3)
        self.assertLess(fuse.stirred(a, cv2.GaussianBlur(a, (0, 0), 6), np.ones(a.shape[:2], bool)), fuse.STIRRED)
        b = a.copy()
        b[200:600, 300:800] = (250, 250, 250)
        self.assertGreater(fuse.stirred(a, b, np.ones(a.shape[:2], bool)), fuse.STIRRED)

    def test_the_middle_exposure_leads(self):
        self.assertEqual(fuse.lead([1, 2, 3]), [2, 1, 3])
        self.assertEqual(fuse.lead([1, 2, 3, 4, 5]), [3, 1, 2, 4, 5])


class Joining(unittest.TestCase):
    """The joining without Hugin, on a made-up town that is seen through a made-up camera."""
    @classmethod
    def setUpClass(cls):
        rng = np.random.default_rng(3)
        cls.town = np.full((900, 2600, 3), 190, np.uint8)
        for x in range(0, 2600, 40):                      # houses with windows
            tall = int(rng.integers(150, 500))
            cv2.rectangle(cls.town, (x, 700 - tall), (x + 38, 700), tuple(map(int, rng.integers(30, 220, 3))), -1)
            for y in range(710 - tall, 690, 24):
                cv2.rectangle(cls.town, (x + 6, y), (x + 6 + int(rng.integers(6, 22)), y + 12), tuple(map(int, rng.integers(0, 255, 3))), -1)
        cls.town[700:] = (60, 90, 80)

    def shot(self, yaw, roll=0.0, f=1000, size=(900, 600)):
        """What a camera sees that is turned by these degrees; the town is a flat wall in front of it."""
        y, r = np.radians([yaw, roll])
        R = np.array([[np.cos(y), 0, np.sin(y)], [0, 1, 0], [-np.sin(y), 0, np.cos(y)]]) @ np.array([[np.cos(r), -np.sin(r), 0], [np.sin(r), np.cos(r), 0], [0, 0, 1]])
        K, wall = np.array([[f, 0, size[0] / 2], [0, f, size[1] / 2], [0, 0, 1]]), np.array([[f, 0, 1300], [0, f, 450], [0, 0, 1.0]])
        return cv2.warpPerspective(self.town, np.linalg.inv(wall @ R @ np.linalg.inv(K)), size, flags=cv2.INTER_LINEAR)

    def test_a_panorama_is_level_and_whole(self):
        for f in (1000, None):                            # with and without what the camera wrote about its lens
            im, miss = joining.panorama([self.shot(-14, 2), self.shot(0, 2), self.shot(14, 2)], f)
            self.assertLess(miss, 3)
            im = fuse.trim(im)
            self.assertGreater(im.shape[1], 1250)
            ground = [int(np.argmax((np.abs(im[:, x, :3].astype(int) - (60, 90, 80)).max(1) < 12))) for x in (60, im.shape[1] // 2, im.shape[1] - 60)]
            self.assertLess(np.ptp(ground), 8, f)         # the photos were taken two degrees askew

    def test_photos_that_have_nothing_in_common(self):
        with self.assertRaises(RuntimeError):
            joining.panorama([self.shot(0), np.random.default_rng(1).integers(0, 255, (600, 900, 3), np.uint8)], 1000)

    def test_a_focus_stack_is_sharp_everywhere(self):
        whole = self.shot(0)
        far = cv2.GaussianBlur(whole, (0, 0), 4)
        left, right = whole.copy(), whole.copy()
        left[:, 450:], right[:, :450] = far[:, 450:], far[:, :450]
        out = joining.sharpest([left, right])
        self.assertLess(np.abs(out.astype(int) - whole).mean(), 1.5)
        self.assertGreater(np.abs(left.astype(int) - whole).mean(), 4)

    def test_the_light_stays_the_same_up_to_the_edge(self):
        im = np.full((400, 700, 3), 120, np.uint8)
        a, b = np.zeros((400, 700), np.float32), np.zeros((400, 700), np.float32)
        a[40:360, 40:350], b[40:360, 350:660] = 1, 1
        self.assertLess(np.abs(joining.fused([im, im], [a, b])[40:360, 40:660].astype(int) - 120).max(), 2)


class Measuring(unittest.TestCase):
    pairs = [(s, f"{s}a", f"{s}b", None) for s in range(30)]

    def test_a_better_way_is_seen_and_the_same_way_is_not(self):
        good = {n: float(n.endswith("a")) for _, a, b, _ in self.pairs for n in (a, b)}
        poor = {n: v if int(n[:-1]) % 2 else 1 - v for n, v in good.items()}
        v = bench.versus(good, poor, self.pairs)
        self.assertAlmostEqual(v["gain"], 0.5)
        self.assertGreater(v["low"], 0.2)
        self.assertLess(max(v["luck"], v["mcnemar"]), 0.01)
        same = bench.versus(good, good, self.pairs)
        self.assertEqual((same["gain"], same["won"], same["lost"], same["mcnemar"]), (0, 0, 0, 1))

    def test_the_order_of_a_scene_is_graded(self):
        worth = [dict(a=1.0, b=0.5, c=0.0)]
        self.assertEqual(bench.ndcg(dict(a=3, b=2, c=1), worth, 3), 1)
        self.assertLess(bench.ndcg(dict(a=1, b=2, c=3), worth, 1), 0.01)

    def test_how_often_the_best_photo_stays(self):
        worth = [dict(a=1.0, b=0.0), dict(c=1.0, d=0.0)]
        score = dict(a=1, b=0, c=0, d=0.1)
        self.assertEqual(bench.recall(score, worth, 0.5), 0.5)
        self.assertEqual(bench.recall(score, worth, 0.75), 1)     # the one that lost by least comes back first
        self.assertIsNone(bench.recall(score, worth, 0.25))


if __name__ == "__main__":
    unittest.main()
