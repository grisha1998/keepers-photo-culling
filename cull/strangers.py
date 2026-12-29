"""Step 1f: something strange at the frame's edge, whatever it is: a hood, a toy, a bag, an arm. things.py finds only people and vehicles.
The photos of a scene are laid over each other; a spot at the edge that is not in the others, and has an outline of its own here, came in.
Adds to data/strangers.jsonl, one line per photo that has company: [[share of the frame, box (shares), side, votes, compared, outline here over there]].
Decides nothing. Reads the screen-size copies. usage: strangers.py [workers]"""
import concurrent.futures as cf
import json
import sys
import time

import cv2
import numpy as np

import align
import decide
import place

OUT = decide.DATA / "strangers.jsonl"
LONG = align.LONG
TOUCH = 14                    # pixels of the small picture from the edge
LEAST, MOST = 0.0008, 0.12    # shares of the frame
NEAR = (0.10, 0.18)           # how far the other photo may be slid (share) and zoomed (logarithm)
COMPANY = 8                   # at most so many photos are compared with one
PART = 24                     # photos of one scene that one process looks at; a landscape may have hundreds


def look(name):
    im = place.screen(name, cv2.IMREAD_GRAYSCALE)
    k = LONG / max(im.shape)
    small = cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC)
    points, marks = cv2.SIFT_create(2500, contrastThreshold=.015).detectAndCompute(small, None)
    return dict(small=small, points=np.float32([p.pt for p in points]), marks=marks, shape=im.shape)


def slope(im):
    im = cv2.GaussianBlur(im.astype(np.float32), (0, 0), 2)
    return np.hypot(cv2.Sobel(im, cv2.CV_32F, 1, 0), cv2.Sobel(im, cv2.CV_32F, 0, 1))


def wide(im):
    """The light of a large area around each pixel."""
    h, w = im.shape
    tiny = cv2.resize(im, (max(1, w // 8), max(1, h // 8)), interpolation=cv2.INTER_AREA).astype(np.float32)
    return cv2.resize(cv2.GaussianBlur(tiny, (0, 0), 7.5), (w, h), interpolation=cv2.INTER_LINEAR)


def came_in(a, others):
    """Spots of a at its edge that differ from the other photos and are outlined here."""
    h, w = a["small"].shape
    found, mine = [], slope(a["small"])
    layers = []
    for b, A in others:                                   # and how a lies on b
        if A is None:
            continue
        zoom, centre = np.hypot(A[0, 0], A[1, 0]), A @ (w / 2, h / 2, 1)
        if abs(np.log(zoom)) > NEAR[1] or max(abs(centre[0] / w - .5), abs(centre[1] / h - .5)) > NEAR[0]:
            continue
        changed, both = align.change(a, b, A)
        there = cv2.warpAffine(b["small"], A, (w, h), flags=cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP)
        light = (wide(a["small"]) + 4) / (wide(there) + 4)
        layers.append((changed, both, slope(there) * light))
    if not layers:
        return None, 0
    n = sum(b.astype(int) for _, b, _ in layers)
    votes = sum((c & b).astype(int) for c, b, _ in layers)
    odd = ((votes >= np.maximum(1, np.ceil(.67 * n))) & (n > 0)).astype(np.uint8)
    odd = cv2.morphologyEx(odd, cv2.MORPH_CLOSE, np.ones((9, 9)))
    count, label, stats, _ = cv2.connectedComponentsWithStats(odd)
    for i in range(1, count):
        x, y, bw, bh, area = stats[i]
        side = [s for s, d in zip("ltrb", (x, y, w - x - bw, h - y - bh)) if d <= TOUCH]
        if not side or not LEAST <= area / (w * h) <= MOST:
            continue
        spot = (label == i).astype(np.uint8)
        line = (cv2.dilate(spot, np.ones((7, 7))) - cv2.erode(spot, np.ones((7, 7)), borderValue=1)) > 0
        line[:TOUCH], line[-TOUCH:], line[:, :TOUCH], line[:, -TOUCH:] = False, False, False, False
        if line.sum() < 30:
            continue
        here = float(mine[line].mean())
        theirs = float(np.mean([s[line & b].mean() for _, b, s in layers if (line & b).sum() > 20] or [here]))
        found.append([round(area / (w * h), 5), [round(v, 4) for v in (x / w, y / h, (x + bw) / w, (y + bh) / h)], side[0], int(np.median(votes[spot > 0])), int(np.median(n[spot > 0])),
                      round(here / (theirs + 2), 2)])
    return sorted(found, reverse=True), len(layers)


def company(names, n):
    """The photos of the scene that were taken nearest to this one."""
    i = names.index(n)
    return sorted((m for m in names if m != n), key=lambda m: abs(names.index(m) - i))[:COMPANY]


def scene(names, some=None):
    """some: only these of the scene's photos, one part of a large scene."""
    cv2.setNumThreads(1)
    some = some or names
    seen, laid = {n: look(n) for n in names if n in some or any(n in company(names, m) for m in some)}, {}
    out = []

    def lies(n, m):
        if (n, m) not in laid:
            A = laid[n, m] = align.lay(seen[n], seen[m])
            laid[m, n] = None if A is None else cv2.invertAffineTransform(np.asarray(A, np.float64))
        return laid[n, m]

    for n in some:
        found, beside = came_in(seen[n], [(seen[m], lies(n, m)) for m in company(names, n)])
        out.append(dict(name=n, company=beside, found=found or []))
    return out


def main(workers):
    start = time.time()
    _, groups, hdr = decide.prepared()
    done = {r["name"] for r in decide.lines(OUT.name)} if OUT.exists() else set()
    jobs = [[p["name"] for p in g if p["type"] in decide.CALM and p["name"] not in hdr] for g in groups]
    jobs = [(j, part) for j in jobs if len(j) > 1 for i in range(0, len(j), PART) if not done.issuperset(part := j[i:i + PART])]
    jobs.sort(key=lambda j: -len(j[1]))
    with cf.ProcessPoolExecutor(place.hands(workers)) as pool, open(OUT, "a", encoding="utf-8") as f:
        for job in cf.as_completed([pool.submit(scene, *j) for j in jobs]):
            f.write("".join(json.dumps(r) + "\n" for r in job.result()))
            f.flush()
    print(len(jobs), "parts", sum(len(part) for _, part in jobs), "photos", round(time.time() - start), "s")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 6)
