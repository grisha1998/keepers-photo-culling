"""Which faces are the same person: every face that is large and clear enough is described by ArcFace (InsightFace's w600k_r50), and descriptions that are alike
are put together. For the filter "People" in the Library; it changes no choice.
Writes data/persons.json: [{"photos": {photo: number of its face}, "cover": [photo, [x0, y0, x1, y1]]}, ...], the one who is seen most first."""
import collections
import concurrent.futures as cf
import json
import time

import cv2
import numpy as np

import decide
import device
import place

MODEL = place.MODELS / "faceid/w600k_r50.onnx"
OUT, FACES = place.DATA / "persons.json", place.DATA / "faces.npz"
EYES = np.float32([[38.2946, 51.6963], [73.5318, 51.5014]])        # where ArcFace wants the eyes, in a square of 112
SMALL, SURE, FRONT = 90, 0.7, 0.26   # a face lower than this many pixels, found with less certainty, or with eyes closer than this share of its height (turned away) is not described
PLAIN = 18.0                  # a shorter description means that the model saw no clear face: blurred, dark, or no face at all
LONG = 512                    # numbers in the description of a face
SAME = 0.42                   # faces that are alike by this much on average are one person
OFTEN, SCENES = 4, 2          # who is seen in fewer photos, or in one scene only, is a passer-by


def straight(im, eyes):
    """The face, turned and scaled so that its eyes are where the model expects them."""
    (ax, ay), (bx, by) = eyes
    (cx, cy), (dx, dy) = EYES
    z = complex(dx - cx, dy - cy) / complex(bx - ax, by - ay)
    return cv2.warpAffine(im, np.float32([[z.real, -z.imag, cx - z.real * ax + z.imag * ay], [z.imag, z.real, cy - z.imag * ax - z.real * ay]]), (112, 112), flags=cv2.INTER_AREA if abs(z) < 0.5 else cv2.INTER_LINEAR)


def good(f):
    (ax, ay), (bx, by) = f["eyes"]
    h = f["box"][3] - f["box"][1]
    return h >= SMALL and f["score"] >= SURE and np.hypot(bx - ax, by - ay) > FRONT * h


def crops(job):
    """The straightened faces of one photo, each also as in a mirror."""
    name, faces = job
    im = cv2.imdecode(np.fromfile(place.jpg(name), np.uint8), cv2.IMREAD_COLOR)
    out = []
    for i, f in faces:
        h = f["box"][3] - f["box"][1]
        k = max(1, int(h // 250))                         # blurred first where it is made much smaller
        c = straight(cv2.blur(im[max(0, f["box"][1] - h):f["box"][3] + h, max(0, f["box"][0] - h):f["box"][2] + h], (k, k)), [(x - max(0, f["box"][0] - h), y - max(0, f["box"][1] - h)) for x, y in f["eyes"]])
        out.append((name, i, c))
    return out


def describer():
    import torch                                          # brings the libraries of the graphics card along
    import onnxruntime as ort
    ort.set_default_logger_severity(3)                    # the model says that it takes one face at a time; it takes many
    net = ort.InferenceSession(str(MODEL), providers=device.onnx())
    key = net.get_inputs()[0].name

    def describe(faces):
        x = np.stack(faces)[..., ::-1].astype(np.float32)
        x = (np.concatenate([x, x[:, :, ::-1]]).transpose(0, 3, 1, 2) - 127.5) / 127.5
        v = net.run(None, {key: np.ascontiguousarray(x)})[0]
        return (v[:len(faces)] + v[len(faces):]) / 2
    return describe


def group(v, photo):
    """The number of the person for each face. Two faces in one photo are never the same person."""
    from scipy.cluster.hierarchy import fcluster, linkage
    from scipy.spatial.distance import squareform
    far = 1 - v @ v.T
    far[np.equal.outer(photo, photo)] = 2.0
    np.fill_diagonal(far, 0)
    return fcluster(linkage(squareform(np.clip(far, 0, 2), checks=False), "average"), 1 - SAME, "distance") if len(v) > 1 else np.ones(len(v), int)


def main():
    start = time.time()
    people = [json.loads(x) for x in open(place.DATA / "people.jsonl", encoding="utf-8")]
    jobs = [(r["name"], some) for r in people if (some := [(i, f) for i, f in enumerate(r["faces"]) if good(f)])]
    names, at, v = [], [], []
    if jobs:
        describe, wait = describer(), []

        def flush():
            v.extend(describe([c for _, _, c in wait]))
            names.extend(n for n, _, _ in wait), at.extend(i for _, i, _ in wait)
            wait.clear()
        with cf.ThreadPoolExecutor(8) as pool:
            for i, some in enumerate(pool.map(crops, jobs), 1):
                wait.extend(some)
                if len(wait) >= 64 or i == len(jobs) and wait:
                    flush()
                if i % 40 == 0:
                    print(i, "of", len(jobs), round(time.time() - start), "s", flush=True)
    v = np.array(v, np.float32).reshape(-1, LONG)           # also right for a folder without a single face
    long = np.linalg.norm(v, axis=1)
    clear_ = [i for i in range(len(names)) if long[i] >= PLAIN]
    names, at, v = [names[i] for i in clear_], [at[i] for i in clear_], v[clear_] / long[clear_, None]
    np.savez(FACES, names=np.array(names), at=np.array(at, int), v=v.astype(np.float16))
    scene = {p["name"]: i for i, g in enumerate(decide.prepared()[1]) for p in g}
    faces, out = {r["name"]: r["faces"] for r in people}, []
    who = group(v, np.array(names)) if len(names) else []
    for w in set(map(int, who)):
        mine = [i for i in range(len(names)) if who[i] == w]
        if len(mine) < OFTEN or len({scene.get(names[i], names[i]) for i in mine}) < SCENES:
            continue
        middle = v[mine].mean(0)
        clear = lambda i: float(v[i] @ middle) + 0.1 * min(3, (faces[names[i]][at[i]]["box"][3] - faces[names[i]][at[i]]["box"][1]) / 200)
        best = max(mine, key=clear)
        out.append(dict(photos={names[i]: at[i] for i in mine}, cover=[names[best], faces[names[best]][at[best]]["box"]]))
    out.sort(key=lambda p: -len(p["photos"]))
    part = OUT.with_suffix(".part")
    part.write_text(json.dumps(out), encoding="utf-8")
    part.replace(OUT)
    print(len(names), "faces,", len(out), "people seen often:", [len(p["photos"]) for p in out[:12]], round(time.time() - start), "s")


if __name__ == "__main__":
    main()
