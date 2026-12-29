"""Checks of the slider "How many to keep" (amount.py) on made-up scenes."""
import json
import pathlib
import random
import tempfile
import unittest

import numpy as np

import amount


def photo(name, keep, why, points=0, focus="sharp", type="view", set=None):
    said = [keep, why, None]
    return dict(name=name, auto=said, final=said, type=type, parts=[["liked", points, []]], focus=[focus, 1.0], set=dict(kind="hdr", photos=set) if set else None)


class Slider(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = pathlib.Path(d.name)

    def order(self, *scenes, looks=None, liked=None):
        rows = [p for s in scenes for p in s]
        names = np.array([p["name"] for p in rows])
        if looks:                                         # fingerprints: photos with the same letter look the same
            rng = np.random.default_rng(1)
            base = {k: rng.normal(size=1152) for k in sorted(set(looks.values()))}
            np.savez(self.dir / "embed_siglip.npz", names=names, whole=np.array([[base[looks[n]] + rng.normal(size=1152) * 0.01] * 2 for n in names.tolist()], np.float32))
        if liked:
            for file, column in (("finegrain.npz", "score"), ("taste.npz", "taste")):
                np.savez(self.dir / file, names=names, **{column: np.array([liked[n] for n in names.tolist()], float)})
        return amount.order(rows, [dict(number=i, photos=[p["name"] for p in s]) for i, s in enumerate(scenes, 1)], self.dir)

    def kept(self, order, at):
        return {n for n, (t, _) in order.items() if t is not None and t <= at}

    def many(self, scenes=40, seed=3):
        """Scenes of 1 to 9 photos, about as decide.py leaves them."""
        r, out = random.Random(seed), []
        for i in range(scenes):
            size = r.choice((1, 1, 2, 3, 5, 9))
            out.append([photo(f"S{i}-{k}", k == 0 or r.random() < 0.4, "only" if size == 1 else "best", r.randint(-30, 30)) for k in range(size)])
            for p in out[-1]:
                if not p["final"][0]:
                    p["final"][1] = r.choice(("view", "place", "moment", "twin", "blur", "hidden", "own", "eyes"))
        return out

    def test_the_middle_is_what_is_recommended(self):
        scenes = self.many()
        order = self.order(*scenes)
        self.assertEqual(self.kept(order, 50), {p["name"] for s in scenes for p in s if p["final"][0]})
        self.assertEqual(set(order), {p["name"] for s in scenes for p in s})

    def test_every_move_only_adds_or_only_takes_away_and_does_something(self):
        order = self.order(*self.many())
        steps = [self.kept(order, at) for at in range(101)]
        self.assertTrue(all(a <= b for a, b in zip(steps, steps[1:])))
        sizes = [len(s) for s in steps]
        self.assertLessEqual(max(b - a for a, b in zip(sizes, sizes[1:])), 3)      # no jumps: the numbers grow evenly on both sides
        self.assertEqual(sizes[0], round(0.1 * sizes[50]))
        self.assertGreater(sizes[100], sizes[50])

    def test_a_scene_keeps_one_photo_until_all_have_only_one(self):
        scenes = self.many()
        order = self.order(*scenes)
        for at in range(51):
            left = [sum(p["name"] in self.kept(order, at) for p in s) for s in scenes]
            if max(left) > 1:
                self.assertGreater(min(left), 0, at)

    def test_what_is_never_wanted_does_not_come_back(self):
        scenes = self.many()
        at_the_end = self.kept(self.order(*scenes), 100)
        for p in (p for s in scenes for p in s):
            self.assertEqual(p["name"] in at_the_end, p["final"][0] or p["final"][1] not in ("twin", "blur", "hidden", "own"), p["final"])

    def test_the_weaker_ones_go_first_and_it_is_said_what_stays(self):
        order = self.order([photo("A", True, "best", 20), photo("B", True, "best", -20), photo("C", True, "best", 10)], [photo("D", True, "only")])
        t = {n: v[0] for n, v in order.items()}
        self.assertGreater(t["B"], t["C"])                # higher: it needs more room on the slider
        self.assertGreater(t["C"], max(t["A"], t["D"]))
        self.assertEqual(order["B"][1], [False, "fewer", "A"])
        self.assertEqual(order["A"][1], [False, "scene", None])

    def test_of_two_that_look_the_same_one_goes_before_another_picture_does(self):
        order = self.order([photo("A", True, "best", 20), photo("B", True, "best", 5), photo("C", True, "best", 0)], looks=dict(A="x", B="x", C="y"))
        self.assertGreater(order["B"][0], order["C"][0])
        self.assertEqual(order["B"][1][2], "A")

    def test_whole_scenes_go_by_how_much_people_like_them(self):
        liked = dict(A=1.0, B=5.0, C=3.0)
        order = self.order(*[[photo(n, True, "only")] for n in liked], liked=liked)
        self.assertEqual(sorted(liked, key=lambda n: order[n][0]), ["B", "C", "A"])

    def test_a_photo_out_of_focus_that_is_alone_goes_first(self):
        order = self.order([photo("A", True, "only", focus="soft")], [photo("B", True, "best", 9), photo("C", True, "best", -9)], [photo("D", True, "only")])
        self.assertEqual(max(order, key=lambda n: order[n][0]), "A")

    def test_a_set_goes_as_one(self):
        three = ["A", "B", "C"]
        order = self.order([*(photo(n, True, "set", set=three) for n in three), photo("D", True, "best", 30)], [photo("E", True, "only")])
        self.assertEqual(len({order[n][0] for n in three}), 1)
        self.assertGreater(order["A"][0], order["D"][0])
        self.assertEqual(order["A"][1], [False, "fewer", "D"])

    def test_the_smallest_folders(self):
        self.assertEqual(self.order([photo("A", True, "only")]), {"A": [0, [False, "scene", None]]})      # one photo always stays
        self.assertEqual(self.order(), {})
        self.assertEqual(self.order([photo("A", False, "blur")]), {"A": [None, None]})

    def test_a_large_landscape(self):
        r = random.Random(5)
        names = [f"L{i}" for i in range(300)]
        order = self.order([photo(n, i % 10 == 0, "best" if i % 10 == 0 else "place", r.randint(-20, 20)) for i, n in enumerate(names)], looks={n: str(i % 7) for i, n in enumerate(names)})
        self.assertEqual([len(self.kept(order, at)) for at in (0, 50, 100)], [3, 30, 300])

    def test_the_users_own_decision_does_not_move_it(self):
        p = photo("A", True, "best") | dict(final=[False, "user", None])
        self.assertEqual(amount.software(p), [True, "best", None])

    def test_it_is_written_beside_the_catalog(self):
        (self.dir / "catalog.json").write_text(json.dumps(dict(photos=[photo("A", True, "only")], scenes=[dict(number=1, photos=["A"])])), "utf-8")
        self.assertEqual(json.loads((self.dir / "order.json").read_text("utf-8")) if amount.write(self.dir) else None, {"A": [0, [False, "scene", None]]})


if __name__ == "__main__":
    unittest.main()
