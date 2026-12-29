"""Fast checks that need no photos: the sharpness measure, scene rules and the safety rules of the decision."""
import pathlib
import re
import tempfile
import unittest
from unittest import mock

import cv2
import numpy as np

import align
import decide
import system
from sharp import sigma


def edges(blur, contrast=120):
    im = np.full((400, 400), 60, np.float32)
    im[:, 200:] += contrast
    im[200:] += contrast / 3
    return np.clip(cv2.GaussianBlur(im, (0, 0), blur) + np.random.default_rng(0).normal(0, 1, im.shape), 0, 255).astype(np.uint8)


def photo(name, t, sig, pose=0, **extra):
    mask = np.zeros((64, 64), bool)
    mask[(slice(10, 50), slice(20, 30)) if pose == 0 else (slice(25, 35), slice(2, 62))] = True
    bird = dict(box=[2000, 1500, 3000, 2300], conf=0.9, cls="bird", area=4e5, cut=[False] * 4, mask=mask, sig=sig,
                eye=[2200, 1700], beak=[2100, 1700], eye_conf=0.9, beak_conf=0.9, head=sig, head_tight=sig)
    rng = np.random.default_rng(1)
    th = rng.normal(size=(43, 64)).astype(np.float32)
    v = np.ones(8, np.float32) / np.sqrt(8)
    return dict(name=name, t=t, w=6000, h=4000, subjects=[bird], birds=[bird["box"]], faces=[], luma=120, grid=[1.2] * 20, clip_hi=0, clip_lo=0,
                kinds=dict(chaos=0, flock=0, bird=1), af=[(2300, 1700, 200, 200)], cr3=True, vec=v, seen=v, shows=v, nature=False, taste=0.0, liked=0.0, thumb=(th - th.mean()) / th.std(),
                meta=dict(shutter=0.001), blink=0) | extra


def comparison(**k):
    return dict(zoom=1.0, shift=[0.0, 0.0], blob=0.0, sharp=0.0, p10=0.0, p90=0.0, ev=0.0, movers=[]) | k


def laid(a, b, **k):
    """Two photos with what align.py found, in favour of a."""
    a.setdefault("pairs", {})[b["name"]] = comparison(**k)
    b.setdefault("pairs", {})[a["name"]] = decide.turned_round(comparison(**k))
    return [a, b]


def decided(group, hdr=None):
    decide.pick_subjects(group)
    for p in group:
        p["type"] = decide.kind(p)
        p["focus"] = decide.focus(p)
        p["score"] = decide.score(p)
    return decide.decide(group, hdr or {})


class Sharpness(unittest.TestCase):
    def test_width_follows_blur_not_contrast(self):
        for blur in (1.0, 1.5, 2.2, 3.0):
            self.assertAlmostEqual(sigma(edges(blur)), blur, delta=0.3)
        self.assertAlmostEqual(sigma(edges(1.5, 40)), sigma(edges(1.5, 150)), delta=0.25)


class Decisions(unittest.TestCase):
    def test_sharper_twin_wins(self):
        d = decided([photo("a", 0, 1.3), photo("b", 0.1, 1.0), photo("c", 0.2, 1.4)])
        self.assertEqual([d[n][0] for n in "abc"], ["reject", "keep", "reject"])

    def test_different_wings_are_not_duplicates(self):
        d = decided([photo("a", 0, 1.0), photo("b", 0.03, 1.1, pose=1)])
        self.assertNotIn("reject", (d["a"][0], d["b"][0]))

    def test_soft_photo_never_kept_and_never_empties_a_scene(self):
        self.assertEqual(decided([photo("a", 0, 1.0), photo("b", 0.1, 3.0, pose=1)])["b"][0], "reject")
        self.assertIn("review", [v[0] for v in decided([photo("a", 0, 3.0), photo("b", 0.1, 3.2)]).values()])
        self.assertEqual(decided([photo("a", 0, 3.0)])["a"][0], "review")

    def test_hidden_head_is_never_kept_or_rejected_by_rule(self):
        hidden = photo("b", 0.1, 0.9, pose=1)
        hidden["subjects"][0]["eye_conf"] = 0.1
        self.assertEqual(decided([photo("a", 0, 1.0), hidden])["b"][0], "look")
        self.assertEqual(decided([hidden])["b"][0], "look")

    def test_different_zoom_is_a_different_photo(self):
        view = lambda n, t, f: photo(n, t, 1.0, subjects=[], birds=[], meta=dict(shutter=0.001, focal=f))
        self.assertEqual(decided(laid(view("a", 0, 35), view("b", 1, 35)))["b"][0], "reject")
        self.assertNotEqual(decided(laid(view("a", 0, 35), view("b", 1, 50), zoom=1.4))["b"][0], "reject")
        self.assertNotEqual(decided([view("a", 0, 35), view("b", 1, 35)])["b"][0], "reject")     # never laid over each other: not sure

    def test_what_cannot_be_repaired_weighs_more(self):
        a, b = (photo(n, 0, 1.0, subjects=[], birds=[]) for n in "ab")
        def better(a=a, b=b, **k):
            value, why = decide.versus(*laid(a, b, **k)[:2])
            self.assertAlmostEqual(value, -decide.versus(b, a)[0])           # the same from both sides
            return ("a" if value > 0 else "b") if abs(value) > 0.05 else "", why
        self.assertEqual(better(ev=0.2, focus=-0.1, sharp=-0.1), ("a", "better exposed"))         # clearly brighter and hardly softer
        self.assertEqual(better(ev=0.2, focus=-0.25, sharp=-0.2), ("b", "sharper in focus"))      # a little brighter, and softer
        self.assertEqual(better(ev=1.0, focus=-0.6, sharp=-0.5), ("b", "sharper in focus"))       # out of focus: no light makes up for it
        self.assertEqual(better(ev=0.1, turn=0.0), ("a", "a little brighter"))
        self.assertEqual(better(a | dict(turn=(4.0, 0.5)), b | dict(turn=(0.0, 0.5))), ("b", "straighter"))
        self.assertEqual(better(a | dict(turn=(4.0, 0.5)), b | dict(turn=(0.0, 0.5)), focus=0.3), ("a", "sharper in focus"))      # straightened in a second
        self.assertEqual(better(a | dict(turn=(4.0, 6.0)), b | dict(turn=(0.0, 6.0)))[0], "")     # not sure which one is level
        self.assertEqual(better(a | dict(turn=(24.0, 0.5)), b | dict(turn=(0.0, 0.5)))[0], "")    # turned on purpose

    def test_more_light_is_not_always_better(self):
        a, b = (photo(n, 0, 1.0, subjects=[], birds=[]) for n in "ab")
        value = lambda a=a, b=b, **k: decide.versus(*laid(a, b, **k)[:2])[0]
        self.assertGreater(value(ev=0.3), 0.25)
        self.assertLess(value(a | dict(luma=230), b | dict(luma=195), ev=0.3), 0)                 # too bright already
        self.assertLess(value(a | dict(clip_hi=0.08), ev=0.3), 0)                                 # the sky is burnt
        self.assertGreater(value(a | dict(clip_hi=0.08, lost=0.0), b | dict(lost=0.0), ev=0.3), 0.25)      # only in the JPG: the raw file still has it
        self.assertGreater(value(a | dict(clip_hi=0.02), ev=1.5), 0)                              # a few lights are burnt, but the other one is black
        self.assertLess(value(ev=0.2, veil=0.15), 0.05)                                           # not light but haze

    def test_a_burnt_sky_is_a_flaw_and_a_darker_photo_beside_it_is_not(self):
        a, b = laid(photo("a", 0, 1.0, subjects=[], birds=[], type="view", main=None, clip_hi=0.1), photo("b", 0, 1.0, subjects=[], birds=[], type="view", main=None), ev=0.5)
        self.assertEqual((decide.worse(a, b)[1], decide.worse(b, a)), ("burnt", None))
        a, b = laid(photo("a", 0, 1.0, subjects=[], birds=[], type="view", main=None), photo("b", 0, 1.0, subjects=[], birds=[], type="view", main=None), ev=0.5)
        self.assertEqual((decide.worse(a, b), decide.worse(b, a)[1]), (None, "dark"))

    def test_the_flaw_that_is_easiest_to_repair_stays(self):
        flaws = dict(a=["soft"], b=["dark"], c=["eyes"], d=["cut", "soft"])
        self.assertEqual(sorted(flaws, key=lambda n: sum(decide.PRICE[w] for w in flaws[n])), ["b", "a", "d", "c"])

    def test_landscapes_of_one_place_are_one_scene(self):
        e = np.eye(8, dtype=np.float32)
        def groups(*photos):
            return ["".join(p["name"] for p in g) for g in decide.places([[dict(name=n, t=t, vec=v, nature=k)] for n, t, v, k in photos])]
        near = (0.9 * e[0] + 0.436 * e[1]).astype(np.float32)
        self.assertEqual(groups(("a", 0, e[0], True), ("b", 240, near, True), ("c", 600, e[0], True)), ["abc"])       # minutes apart, one place
        self.assertEqual(groups(("a", 0, e[0], True), ("b", 240, e[2], True)), ["a", "b"])                             # another place
        self.assertEqual(groups(("a", 0, e[0], True), ("b", 4000, e[0], True)), ["a", "b"])                            # came back later
        self.assertEqual(groups(("a", 0, e[0], False), ("b", 240, e[0], False)), ["a", "b"])                           # a street: as before

    def test_only_a_few_different_photos_of_a_landscape_stay(self):
        rng = np.random.default_rng(5)
        def scene(n, spread, nature=True):
            look = np.ones(64) / 8 + spread * rng.normal(size=(n, 64)) / 8
            look = (look / np.linalg.norm(look, axis=1, keepdims=True)).astype(np.float32)
            return [photo(f"p{i}", 60 * i, 1.0, subjects=[], birds=[], shows=look[i], nature=nature, liked=float(rng.normal() / 2), pairs={}) for i in range(n)]
        def kept(group, said=None):
            f, _ = decide.choose(group, d := decided(group), {}, (), said)
            return [n for n, v in f.items() if v[0]], f
        one = scene(16, 0.5)
        k, f = kept(one)
        self.assertEqual((len(k), {v[1] for n, v in f.items() if n not in k}), (5, {"place"}))
        self.assertTrue(all(f[n][2] in k for n in f if n not in k))                   # each one names the kept photo that is most like it
        self.assertEqual(len(kept(scene(16, 0.1))[0]), 1)                             # all the same: one is enough
        self.assertEqual(len(kept(scene(6, 9.0))[0]), 6)                              # all different: none is thrown
        self.assertEqual(len(kept(scene(16, 0.5, nature=False))[0]), 16)              # not a landscape
        k, f = kept(one, {k[0]: False, "p3": True})
        self.assertTrue("p3" in k and f["p3"][1] == "user" and len(k) == 5)           # what the user said stands, and counts

    def test_the_tilt_is_told_by_all_photos_of_the_view(self):
        a, b = laid(photo("a", 0, 1.0, turn=(5.0, 3.0)), photo("b", 0, 1.0, turn=(0.2, 0.5)), turn=4.0)
        decide.levels([a, b])
        self.assertAlmostEqual(a["turn"][0], 4.2, delta=0.2)                             # b knows better, and how far they are apart is known exactly
        self.assertAlmostEqual(b["turn"][0], 0.2, delta=0.2)
        self.assertGreater(decide.straighter(b, a), 3.5)

    def out(self, **compared):
        """The photos that are thrown when a and b are two views of one place, compared in favour of a."""
        view = lambda n, **k: photo(n, 0, 1.0, subjects=[], birds=[], meta=dict(shutter=0.001, focal=35), **k)
        burnt = compared.pop("burnt", 0)
        return "".join(n for n, (d, _) in decided(laid(view("a", clip_hi=burnt), view("b"), **compared)).items() if d == "reject")

    def test_in_the_same_frame_the_sharper_or_brighter_one_stays(self):
        self.assertEqual(self.out(sharp=0.2, p10=0.0, p90=0.5), "b")
        self.assertEqual(self.out(sharp=-0.2, p10=-0.5, p90=0.0), "a")
        self.assertEqual(self.out(ev=0.2), "b")
        self.assertEqual(self.out(ev=-0.2), "a")
        self.assertEqual(self.out(ev=0.2, burnt=0.05), "a")          # brighter, but burnt
        self.assertEqual(self.out(ev=0.2, sharp=-0.4, p10=-0.6), "a")        # a little brighter, but softer
        self.assertEqual(self.out(ev=0.5, sharp=-0.1, p10=-0.2), "b")        # much brighter, and hardly softer
        self.assertEqual(len(self.out()), 1)                         # no difference: only one is needed

    def test_a_photo_with_something_of_its_own_is_never_thrown(self):
        self.assertEqual(self.out(sharp=0.0, p10=-0.5, p90=0.5), "")         # each is sharp in another place
        self.assertEqual(self.out(shift=[0.03, 0.0]), "")                    # another crop
        self.assertEqual(self.out(zoom=1.05), "")
        self.assertEqual(self.out(blob=0.004), "")                           # something came in or went out
        self.assertEqual(self.out(movers=[[0.12, 0.1, 0.19]]), "")           # a person moved
        self.assertEqual(self.out(movers=[[0.05, 0.1, 0.3]]), "b")           # somebody far away in the crowd
        self.assertEqual(self.out(movers=[[0.3, 0.2, 0.0]]), "b")            # outlined differently, but nothing changed there

    def test_sharpness_in_focus_beats_a_little_more_light(self):
        self.assertEqual(self.out(ev=0.1, focus=-0.1), "a")
        self.assertEqual(self.out(ev=0.1, focus=0.1), "b")
        self.assertEqual(self.out(sharp=0.05, p90=0.2, focus=-0.1), "a")     # sharper around, softer where it was focused
        self.assertEqual(self.out(ev=0.3, focus=-0.1), "b")                  # much more light
        self.assertEqual(self.out(ev=0.1, focus=-0.03), "b")                 # no visible difference in sharpness: the brighter one

    def test_a_small_change_is_for_the_user(self):
        self.assertEqual(self.out(blob=0.001), "")                           # a car drove in, a flag waved
        self.assertEqual(len(self.out(ev=0.03, blob=0.0004)), 1)

    def suspect(self, a={}, b={}, **compared):
        """{thrown: why} for two photos of about the same view, compared in favour of a."""
        view = lambda n, k: photo(n, 0, 1.0, birds=[], meta=dict(shutter=0.001, focal=35), **dict(subjects=[]) | k)
        group = laid(view("a", a), view("b", b), **dict(blob=0.05) | compared)
        return {n: why for n, (_, why) in decide.suspects(group, decided(group)).items()}

    def test_something_large_at_the_edge_makes_a_suspect(self):
        car = lambda area, *cut: ["car", 0.9, [0.0, 0.8, 0.2, 1.0], area, [bool(cut), False, False, bool(cut)]]
        self.assertEqual(self.suspect(b=dict(things=[car(0.02, 1)])), dict(b="cut"))
        self.assertEqual(self.suspect(a=dict(things=[car(0.02, 1)])), dict(a="cut"))
        self.assertEqual(self.suspect(b=dict(things=[car(0.02)])), {})                                     # whole, inside the frame
        self.assertEqual(self.suspect(a=dict(things=[car(0.019, 1)]), b=dict(things=[car(0.022, 1)])), {})  # in both
        self.assertEqual(self.suspect(b=dict(things=[car(0.02, 1)]), shift=[0.2, 0.0]), {})                # another view
        self.assertEqual(self.suspect(a=dict(things=[car(0.02, 1)]), focus=0.5), dict(a="cut"))            # one direction only

    def test_a_face_at_the_edge_is_worse_than_cut_bodies(self):
        face = dict(box=[4900, 3700, 5200, 4000], score=0.8, eyes=((4990, 3800), (5110, 3800)), sig=[1.0, 1.0], open=[0.3, 0.3])
        crowd = [["person", 0.9, [0.05 * i, 0.9, 0.05 * i + 0.04, 1.0], 0.003, [False, False, False, True]] for i in range(13)]
        big = lambda area: [["person", 0.9, [0.8, 0.8, 1.0, 1.0], area, [False, False, True, True]]]
        self.assertEqual(self.suspect(a=dict(faces=[face], things=crowd), b=dict(things=crowd + big(0.012))), dict(a="face"))
        self.assertEqual(self.suspect(a=dict(faces=[face]), b=dict(faces=[face], things=big(0.05))), {})      # in both: the user chooses
        self.assertEqual(self.suspect(b=dict(things=crowd + big(0.012)), a=dict(things=crowd)), {})           # one more among many
        self.assertEqual(self.suspect(b=dict(things=crowd + big(0.03)), a=dict(things=crowd)), dict(b="cut"))
        small = dict(face, box=[5000, 3880, 5100, 4000])
        self.assertEqual(self.suspect(a=dict(faces=[small])), {})

    def test_what_is_only_seen_brightened_clears_but_does_not_blame(self):
        legs = lambda area: [["person", 0.15, [0.02, 0.0, 0.24, 0.5], area, [False, True, False, False]]]
        self.assertEqual(self.suspect(a=dict(faint=legs(0.03))), {})
        self.assertEqual(self.suspect(a=dict(faint=legs(0.03)), ev=0.5), {})     # b is darker, but a may have somebody in the way
        self.assertEqual(self.suspect(ev=0.5), dict(b="dark"))

    def test_a_person_out_of_focus_on_purpose(self):
        def why(at):
            body = lambda sig: [dict(box=[3500, 0, 5500, 2400], conf=0.9, cls="person", area=2e6, cut=[False] * 4, mask=np.ones((64, 64), bool), sig=sig)]
            return self.suspect(a=dict(subjects=body(1.0), af=[at]), b=dict(subjects=body(2.6), af=[at]))
        self.assertEqual(why((4500, 1000, 200, 200)), dict(b="person"))
        self.assertEqual(why((2500, 3000, 200, 200)), {})                        # focused on the fire beside them

    def test_much_softer_or_darker_makes_a_suspect(self):
        self.assertEqual(self.suspect(focus=0.5, p10=0.1), dict(b="soft"))
        self.assertEqual(self.suspect(focus=0.5, p10=-0.6), {})              # sharp in another place: focused on something else
        self.assertEqual(self.suspect(focus=0.1), {})
        self.assertEqual(self.suspect(ev=0.5), dict(b="dark"))

    def test_the_person_in_the_photo_does_not_disturb_it(self):
        me = self.person("a", 0, [1.0, 1.0], things=[["person", 0.9, [0.45, 0.6, 0.55, 1.0], 0.05, [False, False, False, True]]])
        self.assertEqual((decided([me]) and None) or decide.disturbs(me), 0)
        x0, y0, x1, y1 = (v / s for v, s in zip(me["main"]["box"], (6000, 4000) * 2))
        legs = ["person", 0.3, [x0 - 0.02, y1 - 0.1, x1, 1.0], 0.05, [False, False, False, True]]                  # below the coat, found as somebody else
        self.assertEqual(decide.disturbs(me | dict(things=[legs])), 0)
        self.assertEqual(decide.disturbs(me | dict(things=[legs[:2] + [[0.9, 0.5, 1.0, 1.0]] + legs[3:]])), 0.05)   # beside them: a stranger

    def test_closed_eyes_make_a_suspect_only_beside_open_ones(self):
        def why(a, b, sharp=(1.0, 1.0), opens=0.3):
            group = [self.person("a", 0, [sharp[0]] * 2), self.person("b", 0.2, [sharp[1]] * 2)]
            for p, v in zip(group, (a, b)):
                p["faces"][0].update(shut=v, open=[opens, opens])
                p["blink"] = 0.16
            return decide.suspects(group, decided(group))
        self.assertEqual(why(0.45, 0.15), dict(a=("b", "eyes")))
        self.assertEqual(why(0.15, 0.45), dict(b=("a", "eyes")))
        self.assertEqual(why(0.24, 0.10), {})                       # a smile narrows the eyes too
        self.assertEqual(why(0.45, 0.40), {})                       # closed in both
        self.assertEqual(why(0.45, None), {})                       # not measured
        self.assertEqual(why(0.45, 0.15, sharp=(0.9, 1.6)), {})     # open but soft: the user chooses
        self.assertEqual(why(0.45, 0.15, opens=0.12), {})           # looks down in both

    def test_a_parked_car_is_no_difference(self):
        car = lambda area, x=0.0: [["car", 0.9, [x, 0.9, x + 0.28, 1.0], area, [True, False, False, True]]]
        view = lambda n, t, things: photo(n, t, 1.0, birds=[], subjects=[], things=things, meta=dict(shutter=0.001, focal=35))
        def why(a, b):
            group = laid(view("a", 0, a), view("b", 9, b), blob=0.05)
            return {n: v[1] for n, v in decide.suspects(group, decided(group)).items()}
        self.assertEqual(why(car(0.022), car(0.016)), {})           # somebody in front hides a part of it
        self.assertEqual(why(car(0.022), []), dict(a="cut"))        # it drove away
        self.assertEqual(why(car(0.022), car(0.005, 0.5)), dict(a="cut"))

    def test_every_photo_gets_an_answer(self):
        view = lambda n, t, **k: photo(n, t, 1.0, birds=[], meta=dict(shutter=0.001, focal=35), **dict(subjects=[]) | k)
        def final(group, said=None, hdr=()):
            d = decided(group)
            return decide.choose(group, d, decide.suspects(group, d, hdr), hdr, said)[0]
        self.assertEqual(final(laid(view("a", 0), view("b", 9), blob=0.05)), dict(a=(False, "view", "b"), b=(True, "best", None)))      # the later one
        self.assertEqual(final(laid(view("a", 0), view("b", 9), blob=0.05, ev=0.5)), dict(a=(True, "best", None), b=(False, "dark", "a")))
        self.assertEqual({v[0] for v in final(laid(view("a", 0), view("b", 9), shift=[0.3, 0])).values()}, {True})          # two views
        self.assertEqual(final(laid(view("a", 0), view("b", 9), blob=0.05), dict(a=True)), dict(a=(True, "user", None), b=(False, "view", "a")))
        self.assertEqual(final([view("a", 0)]), dict(a=(True, "only", None)))
        self.assertEqual({v for v in final(laid(view("a", 0), view("b", 9), blob=0.05), hdr=dict(a="b", b="b")).values()}, {(True, "set", None)})

    def test_what_people_prefer_decides_between_equal_views(self):
        view = lambda n, liked: photo(n, 0, 1.0, birds=[], subjects=[], liked=liked, meta=dict(shutter=0.001, focal=35))
        def final(*liked):
            group = laid(*(view(n, t) for n, t in zip("ab", liked)), blob=0.05)
            d = decided(group)
            return decide.choose(group, d, {}, (), None)
        self.assertEqual({n for n, f in final(9, 0)[0].items() if f[0]}, {"a"})        # clearly nicer: wins over the later one
        self.assertLess(final(0.5, 0)[1], final(-0.5, 0)[1])         # surer when the later one is also the nicer one

    def birds(self, group, said=None, hdr=()):
        decided(group)
        return decide.choose_birds(group, hdr, said or {})

    def test_one_photo_of_each_moment_of_the_birds(self):
        moment = np.eye(8, dtype=np.float32)
        group = [photo(n, i, s, seen=moment[k]) for i, (n, s, k) in enumerate((("a", 1.2, 0), ("b", 0.9, 0), ("c", 1.0, 1), ("d", 1.1, 1)))]
        f, _ = self.birds(group)
        self.assertEqual({n for n in f if f[n][0]}, {"b", "c"})
        self.assertEqual((f["a"][1:], f["d"][1:]), (("twin", "b"), ("twin", "c")))
        f, _ = self.birds(group, dict(a=True, c=False))              # what the user said stands, and the rest goes by it
        self.assertEqual({n for n in f if f[n][0]}, {"a", "d"})
        self.assertEqual(self.birds(group, hdr=("a", "b", "c", "d"))[0]["a"], (True, "set", None))

    def test_birds_never_leave_a_scene_empty_and_never_flood_it(self):
        many = [photo(f"p{i}", i, 1.0 + i / 1000, seen=np.eye(100, dtype=np.float32)[i]) for i in range(100)]
        self.assertEqual(sum(v[0] for v in self.birds(many)[0].values()), round(decide.MANY * 10))
        soft = [photo("a", 0, 3.0), photo("b", 1, 3.4, seen=-np.ones(8) / np.sqrt(8))]
        f, _ = self.birds(soft)
        self.assertEqual((f["a"], f["b"]), ((True, "best", None), (False, "blur", "a")))
        f, sure = self.birds([photo("a", 0, 3.0)])
        self.assertEqual((f["a"][0], sure), (True, 0.0))             # nothing to compare it with: kept, and the user is asked

    def test_empty_parts_and_a_blurred_bird_in_front_weaken_a_photo(self):
        p = photo("a", 0, 1.0)
        near = dict(p["subjects"][0], area=2e6, sig=3.0)
        decided([p])
        self.assertEqual(decide.in_front(p), 0)
        self.assertGreater(decide.in_front(p | dict(subjects=[p["main"], near])), 0.05)
        self.assertEqual(decide.in_front(p | dict(subjects=[p["main"], near | dict(sig=1.0)])), 0)
        self.assertEqual(decide.bare(p), 0)
        self.assertAlmostEqual(decide.bare(p | dict(type="chaos", birds=[[0, 0, 60, 60], [5900, 3900, 6000, 4000]])), 10 / 12)

    def test_the_users_answer_stands(self):
        rule = dict(a=("reject", "near-duplicate of b"), b=("keep", "sharp"), c=("look", "x"))
        what = lambda answers: "".join(n for n, (d, _) in decide.obey(rule, answers).items() if d == "reject")
        self.assertEqual(what([("a", "b", "agree")]), "a")
        self.assertEqual(what([("a", "b", "swap")]), "b")
        self.assertEqual(decide.obey(rule, [("a", "b", "swap")])["a"], ("keep", "sharp"))
        self.assertEqual(what([("a", "b", "both")]), "")
        both = decide.obey(rule, [("c", "b", "agree"), ("a", "b", "swap")])  # c lost to b, and b then lost to a
        self.assertEqual({n: d for n, (d, _) in both.items()}, dict(a="keep", b="reject", c="reject"))
        self.assertIn("near-duplicate of a", both["c"][1])
        self.assertEqual(decide.obey(rule, [("x", "y", "swap")]), rule)      # another scene
        turned = decide.obey(dict(a=("keep", "sharp"), b=("reject", "near-duplicate of a"), c=("reject", "near-duplicate of a")), [("a", "b", "agree")])
        self.assertEqual({n: d for n, (d, _) in turned.items()}, dict(a="reject", b="keep", c="look"))   # the rule changed its mind, the user did not

    def test_a_soft_view_is_a_question(self):
        soft = photo("a", 0, 1.0, subjects=[], birds=[], grid=[4.0] * 20)
        self.assertEqual(decided([soft, photo("b", 1, 1.0, subjects=[], birds=[])])["a"], ("review", "everything soft"))

    def test_birds_in_a_view_are_another_moment(self):
        a, b = (photo(n, 0, 1.0, subjects=[], birds=[[0, 0, 60, 60]] * 5, kinds=dict(chaos=0, flock=0, bird=0)) for n in "ab")
        self.assertEqual({d for d, _ in decided(laid(a, b)).values()}, {"look"})

    def test_every_thrown_photo_leaves_its_better_twin(self):
        view = lambda n: photo(n, 0, 1.0, subjects=[], birds=[])
        a, b, c = view("a"), view("b"), view("c")
        laid(a, b, ev=-0.15), laid(b, c, ev=-0.15), laid(a, c, ev=-0.3, shift=[0.03, 0.0])        # c covers b and b covers a, but c does not cover a
        d = decided([a, b, c])
        self.assertEqual({n: v[0] for n, v in d.items()}, dict(a="look", b="reject", c="look"))

    def test_the_comparison_is_the_same_from_both_sides(self):
        c = comparison(zoom=1.02, shift=[0.01, 0.0], sharp=0.2, p10=-0.1, p90=0.4, ev=0.3)
        self.assertEqual({k: round(v, 6) for k, v in decide.turned_round(c).items() if k in ("sharp", "p10", "p90", "ev")}, dict(sharp=-0.2, p10=-0.4, p90=0.1, ev=-0.3))
        self.assertIsNone(decide.turned_round(None))

    def person(self, name, t, sig, points=((2900, 1000), (3070, 1000)), frame=1.0, **extra):
        body = dict(box=[2400, 700, 3600, 3900], conf=0.9, cls="person", area=2e6, cut=[False] * 4, mask=np.ones((64, 64), bool), sig=1.0)
        face = dict(box=[2800, 800, 3160, 1280], score=0.9, eyes=points, sig=sig, open=[0.3, 0.3])
        return photo(name, t, 1.0, subjects=[body], birds=[], faces=[face], grid=[frame] * 20, af=[(2985, 1000, 200, 200)], **extra)

    def test_in_a_portrait_the_eyes_decide(self):
        d = decided([self.person("a", 0, [1.9, 1.8], frame=0.8), self.person("b", 0.2, [1.1, 1.3], frame=1.4)])
        self.assertEqual((d["b"][0], d["a"][0]), ("keep", "review"))         # sharp eyes beat a sharper background
        d = decided(laid(self.person("a", 0, [1.4, 1.4]), self.person("b", 0.2, [0.9, 0.9]), sharp=-0.5, p10=-1, p90=0))
        self.assertNotIn("reject", (d["a"][0], d["b"][0]))                   # a person is never thrown as a duplicate: the expression may differ
        self.assertEqual(decided([self.person("a", 0, [1.9, 1.8], frame=0.8)])["a"], ("review", "eyes not sharp"))
        d = decided([self.person("a", 0, [1.4, 1.4]), self.person("b", 0.2, [0.9, 0.9])])
        self.assertEqual((d["a"][0], d["b"][0]), ("look", "look"))           # sharp in both: the expression decides

    def test_only_the_near_eye_counts_in_a_turned_face(self):
        side = self.person("a", 0, [1.8, 0.4], points=((3060, 1000), (3130, 1000)))["faces"][0]
        self.assertEqual((decide.eyes(side)["turned"], decide.eyes(side)["sig"], len(decide.eyes(side)["points"])), (True, 1.8, 1))

    def test_a_passer_by_does_not_replace_the_main_person(self):
        p = self.person("a", 0, [1.0, 1.0])
        p["faces"].insert(0, dict(box=[5000, 500, 5900, 1700], score=0.9, eyes=[[5300, 900], [5650, 900]], sig=[4.0, 4.0], open=[0.3, 0.3]))
        self.assertEqual(decided([p])["a"][1], "eyes sharp, only photo of its scene")

    def test_hdr_set_is_one_question(self):
        g = [photo(n, i / 10, 1.0) for i, n in enumerate("abcd")]
        self.assertEqual({v[0] for v in decided(g, dict.fromkeys("abcd", "d")).values()}, {"review"})


class Alignment(unittest.TestCase):
    """Pictures made here, with a known difference between them."""
    @classmethod
    def setUpClass(cls):
        rng = np.random.default_rng(3)
        im = np.full((2000, 3000), 90, np.float32)
        for _ in range(900):
            x, y, w, h = rng.integers(0, 2900), rng.integers(0, 1900), rng.integers(20, 160), rng.integers(20, 160)
            im[y:y + h, x:x + w] = rng.integers(30, 200)
        cls.im = cv2.GaussianBlur(im, (0, 0), 0.8)

    def compare(self, a, b, **k):
        return align.compare(*(align.look(np.clip(i, 0, 255).astype(np.uint8)) for i in (a, b)), **k)

    def test_the_same_picture_is_the_same_frame(self):
        c = self.compare(self.im, self.im + 1)
        self.assertTrue(decide.same_frame(c))
        self.assertAlmostEqual(c["sharp"], 0, delta=0.03)

    def test_blur_light_and_slide_are_measured(self):
        c = self.compare(self.im, cv2.GaussianBlur(self.im, (0, 0), 1.5))
        self.assertGreater(c["p10"], 0.3)
        self.assertAlmostEqual(self.compare(self.im, self.im / 2)["ev"], 1, delta=0.1)
        c = self.compare(self.im, cv2.warpAffine(self.im, np.float32([[1.1, 0, -150], [0, 1.1, 0]]), (3000, 2000)))
        self.assertAlmostEqual(c["zoom"], 1.1, delta=0.005)
        self.assertAlmostEqual(c["shift"][1], 0.05, delta=0.005)

    def test_haze_is_not_light_and_noise_is_not_sharpness(self):
        im = self.im.astype(np.float32)
        im[:600] = 170                                                        # a sky
        haze = 255 * ((im / 255) ** 2.2 * 0.8 + 0.2) ** (1 / 2.2)
        c = self.compare(haze, im)
        self.assertGreater(c["veil"], 0.1)
        self.assertAlmostEqual(self.compare(im * 1.2, im)["veil"], 0, delta=0.02)        # light
        noisy = im + np.random.default_rng(1).normal(0, 6, im.shape)
        c = self.compare(noisy, im)
        self.assertGreater(c["grain"], 1)
        with mock.patch.object(align, "clean", lambda x, y, smooth: (x, y, 0.0)):
            fooled = self.compare(noisy, im)["sharp"]
        self.assertLess(c["sharp"], 0.8 * fooled)                             # a part of what noise adds to weak detail is taken off again
        self.assertAlmostEqual(self.compare(im, noisy)["grain"], -c["grain"], delta=0.05)
        soft = cv2.GaussianBlur(im, (0, 0), 1.5)
        c = self.compare(im, soft)
        with mock.patch.object(align, "clean", lambda x, y, smooth: (x, y, 0.0)):
            self.assertAlmostEqual(c["sharp"], self.compare(im, soft)["sharp"], delta=0.02)        # real blur is not taken for noise
        self.assertGreater(c["sharp"], 0.3)
        self.assertLess(abs(c["grain"]), 0.3)

    def test_how_far_one_photo_leans_against_the_other(self):
        lean = cv2.warpAffine(self.im, cv2.getRotationMatrix2D((1500, 1000), 4, 1), (3000, 2000), borderMode=cv2.BORDER_REFLECT)
        self.assertAlmostEqual(self.compare(lean, self.im)["turn"], 4, delta=0.2)        # the picture turned left: the camera leaned right

    def test_a_large_landscape_is_not_compared_pair_by_pair(self):
        rng = np.random.default_rng(2)
        def group(n, nature):
            v = rng.normal(size=(n, 32)).astype(np.float32)
            return [photo(f"p{i:03}", i, 1.0, subjects=[], birds=[], type="view", main=None, nature=nature, vec=x / np.linalg.norm(x)) for i, x in enumerate(v)]
        self.assertEqual(len(align.wanted(group(10, True))), 45)
        self.assertEqual(len(align.wanted(group(40, False))), 780)
        big = align.wanted(group(100, True))
        self.assertLess(len(big), 100 * align.KIN + 100)
        self.assertTrue({(f"p{i:03}", f"p{i + 1:03}") for i in range(99)} <= set(big))   # neighbours always are
        self.assertTrue(all(a < b for a, b in big))

    def test_sharpness_is_measured_where_the_camera_focused(self):
        soft = self.im.astype(np.float32).copy()
        soft[:, :1500] = cv2.GaussianBlur(soft, (0, 0), 1.5)[:, :1500]        # blurred on the left only
        self.assertGreater(self.compare(self.im, soft, aim_a=[(700, 1000)])["focus"], 0.3)
        self.assertAlmostEqual(self.compare(self.im, soft, aim_a=[(2300, 1000)])["focus"], 0, delta=0.05)

    def test_a_person_who_moved_is_found_although_the_frame_slid(self):
        here, there = self.im.copy(), self.im.copy()
        cv2.rectangle(here, (1000, 700), (1200, 1250), 250, -1)
        cv2.rectangle(there, (1300, 700), (1500, 1250), 250, -1)
        there = cv2.warpAffine(there, np.float32([[1, 0, 30], [0, 1, 0]]), (3000, 2000))
        c = self.compare(here, there, in_a=[("person", [1000, 700, 1200, 1250])], in_b=[("person", [1330, 700, 1530, 1250])])
        self.assertTrue(any(map(decide.moved, c["movers"])))
        self.assertGreater(c["blob"], decide.CONTENT)
        still = [("person", [1000, 700, 1200, 1250])]
        self.assertFalse(any(map(decide.moved, self.compare(here, here, in_a=still, in_b=still)["movers"])))


class Safety(unittest.TestCase):
    def test_code_cannot_delete_move_or_write_to_sources(self):
        for f in pathlib.Path(__file__).parent.glob("*.py"):
            if not f.name.startswith("test_"):
                text = f.read_text(encoding="utf-8")
                self.assertIsNone(re.search(r"unlink|rmtree|os\.remove|shutil|\.swap\(|\.rename|H:/", text), f.name)

    def test_what_is_saved_is_never_a_photo(self):
        with tempfile.TemporaryDirectory() as d:
            photo, notes = pathlib.Path(d, "IMG_1.JPG"), pathlib.Path(d, "notes.json")
            photo.write_bytes(b"photo")
            with self.assertRaises(ValueError):
                system.save(photo, "{}")
            system.save(notes, "{}")
            system.save(notes, '{"a": 1}')
            self.assertEqual({f.name: f.read_bytes() for f in pathlib.Path(d).iterdir()}, {"IMG_1.JPG": b"photo", "notes.json": b'{"a": 1}'})


if __name__ == "__main__":
    unittest.main()
