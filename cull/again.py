"""Finds places that were photographed again later: two scenes, not one after the other, that show the same view. What the photos show (SigLIP 2) says which scenes
to compare; only points that lie on each other (SIFT, the same check as for panoramas) prove it. Nothing is put together or rejected for it; Review only
shows a link to the other scene.
Writes data/again.json: {scene: [[other scene, photo here, photo there], ...]}, the surest first."""
import concurrent.futures as cf
import itertools
import json
import time

import cv2
import numpy as np

import decide
import merge
import place

ALIKE = 0.90                  # scenes whose most alike photos are less alike than this are not compared
POINTS, SHARE = 45, 0.5       # so many points must lie on each other, and so large a share of those that seemed to match
MOST = 3                      # photos of a scene that are compared


def proof(m):
    """Whether a match shows the same view. A map that squashes or turns the photo over fits points that agree by chance."""
    if m is None or m[0] < POINTS or m[1] < SHARE:
        return False
    a = m[2][:2, :2] / m[2][2, 2]
    size = np.sqrt(abs(np.linalg.det(a)))
    w = np.linalg.svd(a, compute_uv=False)
    return bool(np.linalg.det(a) > 0 and 0.3 < size < 3.3 and w[0] / max(1e-6, w[1]) < 1.8)


def main():
    start = time.time()
    _, groups, _ = decide.prepared()
    with np.load(place.DATA / "embed_siglip.npz") as e:
        v = e["whole"][:, 0].astype(np.float32)
        see = dict(zip(e["names"].tolist(), v / (np.linalg.norm(v, axis=1, keepdims=True) + 1e-6)))
    scenes = {}
    for number, g in zip(decide.numbers(groups), groups):
        if some := sorted((p for p in g if p["type"] == "view" and p["name"] in see), key=lambda p: -p["liked"]):
            scenes[number] = [p["name"] for p in some[:MOST]]
    order, middle = list(scenes), {s: np.mean([see[n] for n in names], 0) for s, names in scenes.items()}
    jobs = []
    for i, a in enumerate(order):
        for b in order[i + 2:]:                           # the next scene is often the same place still; that needs no link
            if float(middle[a] @ middle[b]) > ALIKE - 0.08:
                pairs = sorted(((float(see[x] @ see[y]), x, y) for x in scenes[a] for y in scenes[b]), reverse=True)
                if pairs[0][0] >= ALIKE:
                    jobs.append((a, b, pairs[0][1], pairs[0][2], pairs[0][0]))
    names = sorted({n for j in jobs for n in j[2:4]})
    print(len(jobs), "pairs of scenes to compare,", len(names), "photos", flush=True)
    with cf.ProcessPoolExecutor(place.hands(6)) as pool:
        points = dict(pool.map(merge.points, names, chunksize=8))
    with cf.ThreadPoolExecutor(6) as pool:
        found = list(pool.map(merge.pair, [(points[x], points[y]) for _, _, x, y, _ in jobs]))
    out = {}
    for (a, b, x, y, like), m in zip(jobs, found):
        if proof(m):
            out.setdefault(a, []).append((m[0], b, x, y))
            out.setdefault(b, []).append((m[0], a, y, x))
    (place.DATA / "again.json").write_text(json.dumps({a: [r[1:] for r in sorted(rows, reverse=True)[:4]] for a, rows in sorted(out.items())}), encoding="utf-8")
    print(len(out), "scenes show a view that another scene shows too,", round(time.time() - start), "s")


if __name__ == "__main__":
    main()
