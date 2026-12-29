"""Checks of what the Library finds: photos by words, the same person, kinds of birds, the same view again; and of the near eye. No photos and no models are needed."""
import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

import cv2
import numpy as np

import again
import decide
import describe
import measure
import persons
import place
import species
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent / "app"))
import search


class Folder(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.data = pathlib.Path(d.name)
        self.enterContext(mock.patch.object(place, "DATA", self.data))


class Words(Folder):
    def test_what_fits_comes_first_and_the_rest_is_left_out(self):
        v = np.eye(8, dtype=np.float32)[[0, 0, 1, 2, 3, 4, 5, 6]]
        v[1, 1] = 0.6                                                     # shows a little of something else too
        np.savez(self.data / "embed_siglip.npz", names=np.array(list("abcdefgh")), whole=v[:, None])
        from safetensors.numpy import save_file
        save_file(dict(logit_scale=np.float32([np.log(100)]), logit_bias=np.float32([-90])), self.data / "text.safetensors")
        with mock.patch.object(search, "MODEL", self.data):
            read = lambda texts: np.repeat(np.eye(8, dtype=np.float32)[:1], len(texts), 0)
            self.assertEqual(search.answer(read, self.data, "tram"), ["a", "b"])


class People(Folder):
    def test_a_folder_without_a_single_face(self):
        (self.data / "people.jsonl").write_text('{"name": "A", "faces": []}\n')
        with mock.patch.object(persons, "OUT", self.data / "persons.json"), mock.patch.object(persons, "FACES", self.data / "faces.npz"), mock.patch.object(decide, "prepared", lambda: ([], [], [])), mock.patch("builtins.print"):
            persons.main()
        self.assertEqual(json.loads((self.data / "persons.json").read_text()), [])
        self.assertEqual(np.load(self.data / "faces.npz")["v"].shape, (0, 512))

    def test_the_same_face_is_one_person(self):
        a, b = np.eye(16)[0], np.eye(16)[1]
        v = np.array([a, a + 0.3 * b, b, a * 0.9 + 0.2 * b])
        who = persons.group(v / np.linalg.norm(v, axis=1, keepdims=True), np.array(["1", "2", "3", "4"]))
        self.assertEqual((who[0] == who[1] == who[3], who[0] == who[2]), (True, False))

    def test_two_faces_in_one_photo_are_two_people(self):
        who = persons.group(np.array([np.eye(16)[0]] * 2), np.array(["1", "1"]))
        self.assertNotEqual(who[0], who[1])

    def test_only_a_clear_face_is_described(self):
        face = dict(box=[0, 0, 100, 120], score=0.9, eyes=[[30, 50], [75, 50]])
        self.assertTrue(persons.good(face))
        for change in (dict(box=[0, 0, 60, 70]), dict(score=0.5), dict(eyes=[[50, 50], [60, 50]])):
            self.assertFalse(persons.good(face | change), change)

    def test_of_a_turned_head_the_near_eye_counts(self):
        self.assertAlmostEqual(decide.lids(dict(shut=[0.1, 0.9], turn=5)), 0.5)
        self.assertEqual({decide.lids(dict(shut=[0.1, 0.9], turn=t)) for t in (40, -40)}, {0.1, 0.9})


class Birds(Folder):
    def test_a_wing_is_not_a_bird_of_its_own(self):
        eagle, wing, gull = [0, 0, 100, 100], [10, 0, 60, 60], [40, 40, 60, 60]
        self.assertEqual(describe.whole([eagle, wing, gull, [90, 0, 200, 100]]), [eagle, gull, [90, 0, 200, 100]])

    def names(self, answers):
        """What is written for photos whose birds the model takes for these: [[(kind, how sure), ...], ...]"""
        kinds = sorted({k for a in answers for k, _ in a})
        rows = [[s if k == n else 0 for k in kinds] for a in answers for n, s in a]
        ps = [dict(name=f"P{i}", subjects=[dict(cls="bird")]) for i in range(len(answers))]
        see = lambda birds: np.array([rows.pop(0) for _ in birds])
        (self.data / "open_clip_model.safetensors").write_bytes(b"")
        with mock.patch.object(species, "MODEL", self.data), mock.patch.object(species, "network", lambda: (see, kinds)), mock.patch.object(decide, "prepared", lambda: (ps, [], [])), \
                mock.patch.object(species, "birds", lambda p: (p["name"], [0] * len(answers[int(p["name"][1:])]))), mock.patch("builtins.print"):
            species.main()
        return json.loads((self.data / "species.json").read_text())

    def test_the_main_bird_is_named_first_and_each_kind_once(self):
        self.assertEqual(self.names([[("Swan", 0.95), ("Gull", 0.9), ("Swan", 0.9)]] * 3)["P1"], ["Swan", "Gull"])

    def test_a_kind_seen_once_is_a_mistake(self):
        self.assertEqual(self.names([[("Swan", 0.95)]] * 5 + [[("Albatross", 0.99)]]), {f"P{i}": ["Swan"] for i in range(5)})

    def test_a_doubtful_bird_has_no_name(self):
        see = np.array([[0.98, 0.02], [0.02, 0.98], [0.5, 0.5]])
        self.assertLess(species.settled(see)[2].max(), species.SURE)

    def test_of_two_that_look_alike_the_one_that_is_common_here_is_meant(self):
        see = np.array([[0.95, 0.05]] * 20 + [[0.4, 0.6]])
        self.assertEqual(species.settled(see)[-1].argmax(), 0)
        self.assertAlmostEqual(species.settled(see)[-1].sum(), 1)

    def test_without_the_model_nothing_is_written(self):
        with mock.patch.object(species, "MODEL", self.data / "none"), mock.patch.object(decide, "prepared", lambda: ([dict(name="A", subjects=[dict(cls="bird")])], [], [])), mock.patch("builtins.print"):
            species.main()
        self.assertEqual(json.loads((self.data / "species.json").read_text()), {})


class Eyes(unittest.TestCase):
    def bird(self, name, rim, head=0.8):
        main = dict(cls="bird", eye=[50, 50], eye_conf=0.9, rim=rim, sig=1.0, area=100, box=[0, 0, 90, 90], cut=[False] * 4, near=1.0)
        return dict(name=name, type="bird", main=main, subjects=[main], birds=[main["box"]], focus=("sharp", head), taste=0.0, seen=np.eye(4)[int(name[1])], front=0.0, w=100, h=100, t=float(name[1]) * 100, meta={}, merge=False)

    def test_the_bird_with_the_clear_eye_leads(self):
        notes = {}
        decide.choose_birds([self.bird("B0", 1.6), self.bird("B1", 0.4), self.bird("B2", None)], {}, {}, notes)
        self.assertGreater(notes["B1"]["parts"]["head"], notes["B2"]["parts"]["head"])
        self.assertGreater(notes["B2"]["parts"]["head"], notes["B0"]["parts"]["head"])

    def test_the_rim_of_an_open_eye_is_a_fine_line(self):
        y, x = np.mgrid[:200, :200]
        eye = np.where(np.hypot(x - 100, y - 100) < 14, 30, 200).astype(np.uint8)
        s = dict(box=[0, 0, 199, 199], eye=[100, 100], eye_conf=0.9)
        sharp, soft = measure.rim(eye, s, 1.0), measure.rim(cv2.GaussianBlur(eye, (0, 0), 3), s, 1.0)
        self.assertLess(sharp, soft)
        self.assertIsNone(measure.rim(eye, s | dict(eye_conf=0.3), 1.0))

    def test_a_bird_with_an_eye_is_measured_to_the_end(self):
        """The whole measurement of a photo, not only its parts: a new part once broke it for every photo of a bird."""
        im = np.full((1200, 1800, 3), 170, np.uint8)
        cv2.circle(im, (800, 500), 12, (20, 20, 20), -1, cv2.LINE_AA)
        poly = np.array([[600, 300], [1200, 300], [1200, 900], [600, 900]], np.int32)
        bird = dict(box=[600, 300, 1200, 900], conf=0.9, cls="bird", poly=poly, area=360000.0, eye=dict(eye=(800.0, 500.0), beak=(700.0, 520.0), eye_conf=0.95, beak_conf=0.9))
        row = json.loads(json.dumps(measure.features("A", im, [bird, dict(bird, cls="person", eye=dict(bird["eye"], eye_conf=0.1))])))
        self.assertGreater(row["subjects"][0]["rim"], 0)
        self.assertIsNone(row["subjects"][1]["rim"])
        self.assertEqual(len(row["grid"]), 54)


class SameView(unittest.TestCase):
    def test_enough_points_and_a_map_that_makes_sense(self):
        same = np.float64([[1.1, 0.05, 20], [-0.05, 1.1, 5], [0, 0, 1]])
        self.assertTrue(again.proof((80, 0.7, same)))
        self.assertFalse(again.proof(None))
        self.assertFalse(again.proof((20, 0.7, same)))
        self.assertFalse(again.proof((80, 0.3, same)))
        self.assertFalse(again.proof((80, 0.7, np.diag([1.0, 0.2, 1.0]))))         # squashed
        self.assertFalse(again.proof((80, 0.7, np.diag([-1.0, 1.0, 1.0]))))        # turned over
        self.assertFalse(again.proof((80, 0.7, np.diag([9.0, 9.0, 1.0]))))         # far too large


if __name__ == "__main__":
    unittest.main()
