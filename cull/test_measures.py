"""Fast checks of the measures, the decision tree, the soft measure of mistakes and the joining of photos. No photos are needed."""
import json
import pathlib
import tempfile
import unittest
from unittest import mock

import cv2
import numpy as np

import align
import bench
import decide
import fuse
import horizon
import merge
import place
import sharp
import signals
import strangers
import tree
from test_cull import comparison, laid, photo


def view(name, t, **k):
    p = photo(name, t, 1.0) | dict(type="view", main=None, birds=[], subjects=[], focus=("sharp", 1.0, "sharp"), merge=False, things=[], faint=[], pairs={}, score=0.5)
    return p | k


def textured(seed=0, h=800, w=1200):
    im = np.random.default_rng(seed).integers(0, 255, (h // 8, w // 8), np.uint8)
    return cv2.GaussianBlur(cv2.resize(im, (w, h), interpolation=cv2.INTER_CUBIC), (0, 0), 2)


class Measures(unittest.TestCase):
    def test_a_tower_that_leaves_the_frame_crosses_its_top(self):
        im = np.full((600, 900), 200, np.uint8)
        im[200:, 400:480] = 40
        whole = signals.rim(im)[0]
        im[:, 400:480] = 40
        self.assertEqual(whole, 0)
        self.assertGreater(signals.rim(im)[0], 0)

    def test_leaning_lines_are_measured_in_degrees(self):
        im = np.full((600, 900), 220, np.uint8)
        for x in range(100, 850, 90):
            cv2.line(im, (x, 20), (x, 580), 30, 3)
        self.assertLess(signals.tilt(im), 0.6)
        turned = cv2.warpAffine(im, cv2.getRotationMatrix2D((450, 300), 5, 1), (900, 600), borderValue=220)
        self.assertAlmostEqual(signals.tilt(turned), 5, delta=0.8)
        self.assertIsNone(signals.tilt(np.full((600, 900), 100, np.uint8)))

    def test_loose_hair_is_seen_on_a_plain_sky_only(self):
        sky, face = np.full((1200, 1200), 190, np.uint8), dict(box=[400, 600, 700, 1000])
        self.assertEqual(signals.hair(sky, face, 1), 0)
        for x in range(420, 700, 20):
            cv2.line(sky, (x, 380), (x + 40, 200), 178, 2)
        self.assertGreater(signals.hair(sky, face, 1), 0.01)
        self.assertIsNone(signals.hair(textured(1, 1200, 1200), face, 1))

    def test_whoever_the_photo_is_about_is_no_stranger(self):
        p = view("a", 0, main=dict(box=[3000, 500, 5000, 4000]))
        spot = lambda x0, x1, outline=2.0: [0.02, [x0, 0.3, x1, 1.0], "b", 3, 3, outline]
        self.assertEqual(signals.strange(p, [spot(0.55, 0.75)]), 0)
        self.assertEqual(signals.strange(p, [spot(0.0, 0.1)]), 0.02)
        self.assertEqual(signals.strange(p, [spot(0.0, 0.1, 1.1)]), 0)

    def test_a_thing_that_came_in_at_the_edge_is_found(self):
        def seen(im):
            points, marks = cv2.SIFT_create(2500, contrastThreshold=.015).detectAndCompute(im, None)
            return dict(small=im, points=np.float32([p.pt for p in points]), marks=marks, shape=im.shape)
        clean, with_bag = textured(), textured()
        cv2.rectangle(with_bag, (0, 500), (150, 799), 10, -1)
        a, b, c = seen(with_bag), seen(clean), seen(clean.copy())
        found, company = strangers.came_in(a, [(x, align.lay(a, x)) for x in (b, c)])
        self.assertEqual(company, 2)
        self.assertTrue(found)
        self.assertLess(found[0][1][2], 0.2)
        self.assertGreater(found[0][1][1], 0.5)

    def test_a_large_scene_is_shared_out(self):
        names = [f"p{i:02}" for i in range(12)]
        looked = []
        with mock.patch.object(strangers, "look", lambda n: looked.append(n) or dict(small=n)), mock.patch.object(strangers, "came_in", lambda a, others: ([], sorted(x["small"] for x, _ in others))), \
                mock.patch.object(align, "lay", lambda a, b: None):
            whole = {r["name"]: r["company"] for r in strangers.scene(names)}
            looked.clear()
            part = {r["name"]: r["company"] for r in strangers.scene(names, names[:3])}
        self.assertEqual(part, {n: whole[n] for n in names[:3]})             # the same answer as with the whole scene at once
        self.assertLess(len(looked), 12)
        self.assertEqual(len(whole["p05"]), strangers.COMPANY)

    def test_the_level_of_a_picture_is_found_again(self):
        h, w = 160, 240
        y, x = np.mgrid[0:h, 0:w]
        for turn in (0, 4, -9):
            m = horizon.expected(np.radians(turn), 0.1, 200.0, x.ravel() + 0.5 - w / 2, y.ravel() + 0.5 - h / 2).reshape(3, h, w)
            found, unsure = horizon.fit(m[:2], m[2], np.ones((h, w)), np.ones((h, w)))
            self.assertAlmostEqual(found, turn, delta=0.1)
            self.assertLess(unsure, 1)
        self.assertEqual([horizon.level(dict(roll=r)) for r in (0, 2.5, -90, 87, None)], [0, 2.5, 0, -3, None])

    def test_small_photos_scale_the_distances(self):
        self.assertEqual(place.small((4000, 6000)), 1)
        self.assertAlmostEqual(place.small((600, 900)), 0.15)


class Tree(unittest.TestCase):
    class Model:                                          # prefers the photo with more of the first measure
        def predict_proba(self, x):
            p = 1 / (1 + np.exp(-np.nan_to_num(x[:, 0])))
            return np.stack([1 - p, p], 1)

    def model(self, **models):
        return dict(trees=[self.Model()], use=[0], models=models.get("models", {}))

    def test_the_order_of_the_two_does_not_matter(self):
        X, a, b = np.float32([[0, 1], [2, 1], [5, np.nan]]), np.array([0, 1]), np.array([1, 2])
        m = self.model(models={1: 0.5})
        np.testing.assert_allclose(tree.chances(m, X, a, b) + tree.chances(m, X, b, a), 1, atol=1e-6)

    def test_a_model_moves_the_odds_beside_the_trees(self):
        X = np.float32([[0, 3], [0, 1]])
        self.assertAlmostEqual(tree.chances(self.model(), X, np.array([0]), np.array([1]))[0], 0.5)
        self.assertAlmostEqual(tree.chances(self.model(models={1: 0.5}), X, np.array([0]), np.array([1]))[0], 1 / (1 + np.exp(-1)), places=5)

    def test_a_photo_is_weighed_against_its_own_scene(self):
        X = np.float32([[0], [2], [100], [101]])
        n = tree.numbers(self.model(), X, [[0, 1], [2, 3]])
        self.assertLess(n[0], n[1])
        self.assertLess(n[2], n[3])
        self.assertGreater(n[1], n[2])                    # the best of one scene, though the other scene has more of it
        self.assertEqual(tree.numbers(self.model(), X, [[0], [1]])[0], 0)

    def test_what_only_one_of_the_two_has_is_unknown_and_not_zero(self):
        d = tree.compare(np.float32([[1, 3], [np.nan, 5]]), [0], [1])
        self.assertTrue(np.isnan(d[0, 0]))
        self.assertEqual(d[0, 1], -2)


class Mistakes(unittest.TestCase):
    def test_a_lost_photo_with_a_twin_that_stays_hardly_counts(self):
        a, b, c = (view(n, i) for i, n in enumerate("abc"))
        other = np.zeros(8, np.float32)
        other[0] = 1
        c |= dict(seen=other)
        laid(a, b)
        b["pairs"]["a"] = comparison()
        scenes = [(0, [a, b, c], dict(a="3", b="bad", c="bad"))]
        near, far = bench.soft(lambda g: ["b"], scenes), bench.soft(lambda g: ["c"], scenes)
        lost = lambda rows: next(x for x in rows if x[0] == "lost")
        self.assertEqual(lost(near)[1:3], ("a", "b"))
        self.assertGreater(lost(near)[3], 0.5)
        self.assertLess(lost(far)[3], 0.1)
        self.assertEqual(bench.soft(lambda g: ["a"], scenes), [])


class Edges(unittest.TestCase):
    def test_looking_only_where_there_are_edges_gives_the_same_widths(self):
        def plainly(gray, floor, mask):
            """Every place of the photo is looked at, as the measuring was first written."""
            (_, _, fine), (x, y, coarse) = sharp.gradients(gray)
            direction, ridge = ((np.degrees(np.arctan2(y, x)) % 180 + 22.5) // 45).astype(np.int8) % 4, np.zeros(coarse.shape, bool)
            for k, shift in enumerate(((0, 1), (1, 1), (1, 0), (1, -1))):
                ridge |= (direction == k) & (coarse >= np.roll(coarse, shift, (0, 1))) & (coarse > np.roll(coarse, (-shift[0], -shift[1]), (0, 1)))
            ridge &= (coarse > floor) & (mask > 0)
            ridge[:3], ridge[-3:], ridge[:, :3], ridge[:, -3:] = False, False, False, False
            r = fine[ridge] / np.maximum(coarse[ridge], 1e-6)
            return np.sqrt(np.clip((4 - r * r) / np.maximum(r * r - 1, 1e-3), 0, 64)), coarse[ridge]
        for seed in range(3):
            gray, mask = textured(seed), np.zeros(textured(seed).shape, np.uint8)
            mask[20:-5, :-30] = 1
            for a, b in zip(plainly(gray, 2.5, mask), sharp.edge_widths(gray, 2.5, mask)):
                self.assertGreater(len(b), 50)
                np.testing.assert_array_equal(a, b)
            self.assertEqual(sharp.sigma(gray, 2.5), sharp.sigma(gray, 2.5, slopes=sharp.gradients(gray)))


class Joining(unittest.TestCase):
    def test_the_cameras_own_picture_goes_when_there_is_a_better_one(self):
        g = [view(n, i) for i, n in enumerate("abcd")]
        g[3]["own"] = True
        hdr = {n: "d" for n in "abcd"}
        kept = decide.choose_calm(g, decide.decide_calm(g, hdr), {}, hdr, {})[0]
        self.assertEqual([kept[n][0] for n in "abcd"], [True, True, True, False])
        self.assertTrue(decide.choose_calm(g, decide.decide_calm(g, hdr), {}, hdr, {"d": True})[0]["d"][0])

    def test_a_camera_that_goes_along_with_somebody_makes_no_panorama(self):
        who = lambda x, near=1.0: dict(main=dict(box=[x, 1000, x + 600, 2000], area=6e5, near=near))
        a = view("a", 0, **who(2700))
        self.assertTrue(merge.follows(a, view("b", 1, **who(2800))))
        self.assertFalse(merge.follows(a, view("b", 1, **who(800))))
        self.assertFalse(merge.follows(a, view("b", 1, **who(2800, 0.2))))
        self.assertFalse(merge.follows(a, view("b", 1)))

    def test_what_moved_between_the_exposures_is_taken_from_one(self):
        light = cv2.cvtColor((textured(2) * 0.6 + 30).astype(np.uint8), cv2.COLOR_GRAY2BGR)
        dark = (light * 0.5).astype(np.uint8)
        dark[300:500, 500:700] = 200                      # somebody walked in
        out, share = fuse.still(light, dark, np.ones(light.shape[:2], bool))
        self.assertGreater(share, 0.02)
        self.assertLess(abs(float(out[400, 600].mean()) - float(light[400, 600].mean()) * 0.5), 12)

    def test_the_colours_come_from_the_cameras_own_photos(self):
        gray = textured(3)
        red = cv2.merge([gray // 6, gray // 5, (gray * 0.7 + 40).astype(np.uint8)])
        wrong = cv2.cvtColor(red, cv2.COLOR_BGR2GRAY)
        with tempfile.TemporaryDirectory() as t:
            for n, k in (("a", 1.0), ("b", 0.6), ("c", 1.1)):
                cv2.imencode(".jpg", np.clip(red * k, 0, 255).astype(np.uint8))[1].tofile(pathlib.Path(t) / f"{n}.jpg")
            with mock.patch.object(place, "jpg", lambda n: pathlib.Path(t) / f"{n}.jpg"):
                out = fuse.colours(cv2.merge([wrong] * 3), ["a", "b", "c"], red)
        b, _, r = out.reshape(-1, 3).mean(0)
        self.assertGreater(r - b, 40)

    def test_a_missing_corner_is_cut_off(self):
        im = np.full((100, 200, 4), 255, np.uint8)
        im[:30, 0, 3] = 0
        im[95:, 50:120, 3] = 0
        self.assertEqual(fuse.trim(im).shape, (95, 199, 4))
        self.assertEqual(fuse.trim(im[..., :3]).shape, (100, 200, 3))

    def test_the_tones_never_turn_dark_things_gray(self):
        light = np.tile(np.geomspace(1e-4, 1, 1200, dtype=np.float32), (600, 1))
        tones = fuse.look_of(light, (255 * light ** (1 / 2.2)).astype(np.uint8))
        self.assertTrue((np.diff(tones) >= -1e-6).all())
        self.assertLess(tones[0], 8)
        self.assertGreater(tones[-1], 240)

    def test_a_panorama_that_shows_no_more_than_one_photo_is_no_set(self):
        rows = {"x_pano.jpg": dict(kind="pano", photos=["a", "b"], file=None), "y_pano.jpg": dict(kind="pano", photos=["c", "d"], file="y")}
        sets = [dict(kind="pano", photos=["a", "b"]), dict(kind="pano", photos=["c", "d"]), dict(kind="focus", photos=["e", "f"])]
        with tempfile.TemporaryDirectory() as t:
            t = pathlib.Path(t)
            (t / "merge.json").write_text(json.dumps(sets))
            (t / "joined.json").write_text(json.dumps(rows))
            photos = [photo(n, 60 * i, 1.0) for i, n in enumerate("abcdef")]
            with mock.patch.object(decide, "DATA", t), mock.patch.object(decide, "load", lambda: photos):
                got = decide.prepared()[0]
        self.assertEqual([p["merge"] for p in got], [False, False, True, True, True, True])

    def test_scenes_that_are_known_are_not_guessed(self):
        photos = [photo(n, i, 1.0) | dict(meta=dict(shutter=0.01, scene=s)) for i, (n, s) in enumerate(zip("abcd", (1, 1, 2, 2)))]
        self.assertEqual([[p["name"] for p in g] for g in decide.scenes(photos, {})], [["a", "b"], ["c", "d"]])

    def test_a_photo_of_an_earlier_day_does_not_join_the_scene_before_it(self):
        late, early = photo("a", 90000, 1.0), photo("b", 10, 1.0)          # the next folder can go back in time
        self.assertEqual([[p["name"] for p in g] for g in decide.scenes([late, early], {})], [["a"], ["b"]])


if __name__ == "__main__":
    unittest.main()
