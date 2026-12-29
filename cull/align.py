"""Step 1b: lays every two photos of a scene (all but the birds) exactly over each other and compares them place by place.
Two photos measured apart cannot tell which is sharper or brighter, because the content differs; the same place in both can.
Adds to data/pairs.jsonl, one line per pair, and decides nothing. Reads the backup only. usage: align.py [workers]"""
import concurrent.futures as cf
import itertools
import json
import sys
import time

import cv2
import numpy as np

import decide
import place

OUT = decide.DATA / "pairs.jsonl"
LONG = 1200                   # photos are matched at this size; sharpness is measured at full resolution
STEP, PLACE = 40, 240         # a measured place is PLACE pixels wide, one every STEP pixels
AIMED = 500                   # places up to this many pixels from a focus point tell how sharp the photo is where it was meant to be
MANY, KIN, PART = 16, 8, 120  # in a landscape of more photos than MANY each one is compared with the KIN that are most like it; PART pairs at a time
SMOOTH = 1.2                  # a place with less coarse detail than this, in both photos, is the sky or a wall
GONE = 0.04                   # people and animals smaller than this share of the frame are not followed


def steps(shape):
    """How far apart the measured places are and how wide, in pixels; closer together in a small photo."""
    k = place.small(shape)
    return max(6, round(STEP * k)), max(36, round(PLACE * k))


def look(gray):
    """What is needed from one photo: matching points, and the fine and coarse detail and the light of every place."""
    k = LONG / max(gray.shape)
    small = cv2.resize(gray, None, fx=k, fy=k, interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC)
    points, marks = cv2.SIFT_create(2500, contrastThreshold=.015).detectAndCompute(small, None)
    f = gray.astype(np.float32)
    step, wide = steps(gray.shape)
    mean = lambda x: cv2.boxFilter(x, -1, (wide, wide))[::step, ::step].copy()
    detail = lambda a, b: mean(np.abs(cv2.GaussianBlur(f, (0, 0), a) - cv2.GaussianBlur(f, (0, 0), b)))
    return dict(small=small, points=np.float32([p.pt for p in points]), marks=marks, fine=detail(.8, 1.6), coarse=detail(3.2, 6.4), light=mean(f), shape=gray.shape, k=k)


def lay(a, b):
    """The slide, turn and zoom that take a point of a to the same point of b (at the small size), or None."""
    if a["shape"] != b["shape"] or min(len(a["points"]), len(b["points"])) < 20:
        return None
    best = [m[0] for m in cv2.BFMatcher().knnMatch(a["marks"], b["marks"], k=2) if m[0].distance < .75 * m[1].distance]
    if len(best) < 15:
        return None
    A, ok = cv2.estimateAffinePartial2D(a["points"][[m.queryIdx for m in best]], b["points"][[m.trainIdx for m in best]],
                                        method=cv2.RANSAC, ransacReprojThreshold=3)
    return None if A is None or ok.sum() < 12 else A


def change(a, b, A):
    """Where the content itself differs, not only the light or the focus. (changed, compared) as maps over a."""
    h, w = a["small"].shape
    back = cv2.INTER_LINEAR | cv2.WARP_INVERSE_MAP
    both = cv2.erode(cv2.warpAffine(np.full((h, w), 255, np.uint8), A, (w, h), flags=back), np.ones((15, 15)), borderValue=0) > 0
    x, y = (cv2.GaussianBlur(i.astype(np.float32), (0, 0), 5) for i in (a["small"], cv2.warpAffine(b["small"], A, (w, h), flags=back)))
    around = lambda i: cv2.GaussianBlur(i, (0, 0), 60)
    y = y * (around(x) + 4) / (around(y) + 4)
    busy = cv2.GaussianBlur(cv2.morphologyEx(x, cv2.MORPH_GRADIENT, np.ones((9, 9))), (0, 0), 4)
    return (np.abs(x - y) > 12 + .5 * busy) & both, both


def onto(A, box):
    """A box after the transform A."""
    p = np.array([[box[0], box[2], box[0], box[2]], [box[1], box[1], box[3], box[3]], [1, 1, 1, 1]], float)
    x, y = A @ p
    return [x.min(), y.min(), x.max(), y.max()]


def iou(a, b):
    inter = max(0, min(a[2], b[2]) - max(a[0], b[0])) * max(0, min(a[3], b[3]) - max(a[1], b[1]))
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter + 1e-6)


def movers(here, there, changed):
    """[size, overlap, changed share] of every person or animal: how much of it stayed where it was. Boxes are on the same picture."""
    h, w = changed.shape
    out = []
    for mine, others in ((here, there), (there, here)):
        for cls, box in mine:
            x0, y0, x1, y1 = (int(round(min(max(v, 0), m))) for v, m in zip(box, (w, h, w, h)))
            size = max(box[2] - box[0], box[3] - box[1]) / max(h, w)
            if size >= GONE and x1 > x0 and y1 > y0:
                same = max((iou(box, o) for c, o in others if c == cls), default=0.)
                out.append([round(size, 3), round(same, 2), round(float(changed[y0:y1, x0:x1].mean()), 3)])
    return out


def veil(x, y):
    """How much white lies over x and not over y, 0 to 1: haze, or the sun in the lens. More light makes every place brighter by the same factor, a veil adds the
    same to all of them, so the dark places tell. x, y: the light of the same places in both, 0 to 255."""
    ok = np.maximum(x, y) < 235                           # what is burnt out follows no rule
    if ok.sum() < 40:
        return 0.0
    x, y = ((v[ok] / 255) ** 2.2 for v in (x, y))
    order = np.argsort(x + y)
    dark, bright = order[:len(order) // 5], order[len(order) // 2:-max(1, len(order) // 10)]
    (x0, y0), (x1, y1) = ((np.median(x[i]), np.median(y[i])) for i in (dark, bright))
    if min(x1 - x0, y1 - y0) < 0.02:                      # a wall, or the sky alone: everything is equally bright
        return 0.0
    return float(x0 - y0 * (x1 - x0) / (y1 - y0)) if x0 * (y1 - y0) > y0 * (x1 - x0) else -float(y0 - x0 * (y1 - y0) / (x1 - x0))


def clean(x, y, smooth):
    """The detail of the same places in two photos without the noise that one of them has more of, and how much more. smooth: the places where neither has
    anything to be sharp, such as the sky: what is seen there is noise, and it lies over everything else as well."""
    n = float(np.median(x[smooth] ** 2) - np.median(y[smooth] ** 2)) if smooth.sum() >= 20 else 0.0
    n = np.sign(n) * max(0.0, abs(n) - 0.25)              # less than half a level is seen by nobody
    less = lambda v, m: np.sqrt(np.maximum(v ** 2 - max(0.0, m), 0.04 * v ** 2))
    return less(x, n), less(y, -n), float(np.sign(n) * np.sqrt(abs(n)))


def compare(a, b, in_a=(), in_b=(), aim_a=(), aim_b=()):
    """Everything about the pair, in favour of a: sharp, p10, p90 (in powers of two, over the places), focus (the same around the
    focus points of both photos) and ev (in stops). And turn: how many degrees further to the right the camera leaned in a; veil and grain: how much
    more haze and noise there is in a, see above."""
    A = lay(a, b)
    if A is None:
        return None
    h, w = a["small"].shape
    centre = A @ (w / 2, h / 2, 1)
    changed, both = change(a, b, A)
    n, _, areas, _ = cv2.connectedComponentsWithStats(changed.astype(np.uint8))
    H, W = a["fine"].shape
    gy, gx = (g.ravel() for g in np.mgrid[3:H - 3:3, 3:W - 3:3])
    step, aimed_at = steps(a["shape"])[0], AIMED * place.small(a["shape"])
    scale = step * a["k"]
    qx, qy = np.round(A @ np.vstack([gx * scale, gy * scale, np.ones(len(gx))]) / scale).astype(int)
    good = (qx >= 3) & (qx < W - 3) & (qy >= 3) & (qy < H - 3)
    p, q = (gy[good], gx[good]), (qy[good], qx[good])
    plain = np.minimum(a["coarse"][p], b["coarse"][q]) <= 2.2           # a wall or the sky has no sharpness
    smooth = (np.maximum(a["coarse"][p], b["coarse"][q]) < SMOOTH) & (np.maximum(a["light"][p], b["light"][q]) < 235)
    (fa, fb, grain), (ca, cb, _) = (clean(a[k][p], b[k][q], smooth) for k in ("fine", "coarse"))
    crisp = lambda fine, coarse: np.log2((fine + .15) / (coarse + .3))
    r = (crisp(fa, ca) - crisp(fb, cb))[~plain]
    aimed = np.zeros(int((~plain).sum()), bool)
    for at, points in ((p, aim_a), (q, aim_b)):
        for x, y in points:
            aimed |= (np.hypot(at[1] * step - x, at[0] * step - y) < aimed_at)[~plain]
    focus = float(np.median(r[aimed])) if aimed.sum() > 5 else 0.
    r = r if len(r) > 5 else np.zeros(1)
    light = np.log2((a["light"][p] + 3) / (b["light"][q] + 3)) if good.any() else np.zeros(1)
    back = cv2.invertAffineTransform(A)
    small = lambda subjects: [(c, [v * a["k"] for v in box]) for c, box in subjects]
    return dict(turn=round(float(np.degrees(np.arctan2(A[1, 0], A[0, 0]))), 2), grain=round(grain, 3), veil=round(veil(a["light"][p], b["light"][q]), 4) if good.any() else 0.0,
                zoom=round(float(np.hypot(A[0, 0], A[1, 0])), 4), shift=[round(float((c - m / 2) / m), 4) for c, m in zip(centre, (w, h))],
                cover=round(float(both.mean()), 3), blob=round(float(areas[1:, 4].max() / (h * w)) if n > 1 else 0., 5), places=int((~plain).sum()), focus=round(focus, 3),
                **{k: round(float(v), 3) for k, v in zip(("sharp", "p10", "p90", "ev"), (np.median(r), np.percentile(r, 10), np.percentile(r, 90), np.median(light)))},
                movers=movers(small(in_a), [(c, onto(back, box)) for c, box in small(in_b)], changed))


def scene(job):
    cv2.setNumThreads(1)
    pairs, subjects, aims = job
    last = {n: i for i, pair in enumerate(pairs) for n in pair}
    seen, out = {}, []
    for i, (a, b) in enumerate(pairs):
        for n in (a, b):
            if n not in seen:
                seen[n] = look(cv2.imdecode(np.fromfile(place.jpg(n), np.uint8), cv2.IMREAD_GRAYSCALE))
        out.append(dict(a=a, b=b, same=compare(seen[a], seen[b], subjects[a], subjects[b], aims[a], aims[b])))
        for n in (a, b):
            if last[n] == i:                              # a landscape may have hundreds of photos: only those that are still needed stay in memory
                del seen[n]
    return out


def wanted(group):
    """The pairs of a scene that are compared: all of them, but in a large landscape only those that may show the same view. Everything else there is told apart by
    what the photos show."""
    if len(group) <= MANY or not decide.scenic(group):
        return [(p["name"], q["name"]) for p, q in itertools.combinations(group, 2)]
    v = np.stack([p["vec"] for p in group])
    like = v @ v.T - 2 * np.eye(len(v))
    near = np.argsort(-like, 1)[:, :KIN]
    pairs = {(min(i, j), max(i, j)) for i, row in enumerate(near.tolist()) for j in row} | {(i, i + 1) for i in range(len(group) - 1)}
    return [(group[i]["name"], group[j]["name"]) for i, j in sorted(pairs)]


def burnt(name):
    """The share of the frame in which even the raw file holds nothing but white: all four of its colour cells there are full. None without a raw file.
    What only the JPG shows as white can be brought back."""
    import rawpy
    if not (raw := place.raw(name)):
        return None
    try:
        with rawpy.imread(str(raw)) as r:
            im, white = r.raw_image_visible, np.array(r.camera_white_level_per_channel or [0])
            full = im >= 0.99 * (white[r.raw_colors_visible] if len(white) == 4 and white.min() > 0 else r.white_level)
        h, w = (s // 2 for s in full.shape[:2])
        return round(float(full[:2 * h, :2 * w].reshape(h, 2, w, 2).all((1, 3)).mean()), 4) if full.ndim == 2 else None
    except (rawpy.LibRawError, ValueError):
        return None


def lost(photos, groups):
    """data/burnt.json: what the raw files say, for photos of one view of which the brighter one looks burnt out."""
    out = decide.DATA / "burnt.json"
    known = json.loads(out.read_text("utf-8")) if out.exists() else {}
    names = {n for g in groups for p, q in itertools.combinations([p for p in g if p["type"] in decide.CALM], 2)
             if decide.same_view(p, q) and abs(p["pairs"][q["name"]]["ev"]) > decide.STOPS and abs(p["clip_hi"] - q["clip_hi"]) > decide.BURNT for n in (p["name"], q["name"])} - known.keys()
    with cf.ThreadPoolExecutor(4) as pool:
        known |= dict(zip(sorted(names), pool.map(burnt, sorted(names))))
    out.write_text(json.dumps(known), "utf-8")
    return len(names)


def main(workers):
    start = time.time()
    photos, groups, hdr = decide.prepared()
    # a comparison from before haze and noise were measured is made again; the later row counts
    done = {(r["a"], r["b"]) for r in map(json.loads, open(OUT, encoding="utf-8")) if not r["same"] or "ev" not in r["same"] or "grain" in r["same"]} if OUT.exists() else set()
    jobs = []
    for g in groups:
        g = [p for p in g if p["type"] in decide.CALM and p["name"] not in hdr]
        pairs = [pair for pair in wanted(g) if pair not in done]
        part = max(1, len(pairs)) if len(g) <= MANY else PART
        for i in range(0, len(pairs), part):              # a very large scene is shared out
            some = pairs[i:i + part]
            names = {n for pair in some for n in pair}
            jobs.append((some, {p["name"]: [(s["cls"], s["box"]) for s in p["subjects"]] for p in g if p["name"] in names},
                         {p["name"]: [(x, y) for x, y, *_ in p["af"]] for p in g if p["name"] in names}))
    jobs.sort(key=lambda j: -len(j[0]))
    print(len(jobs), "parts", sum(len(j[0]) for j in jobs), "pairs", flush=True)
    with cf.ProcessPoolExecutor(place.hands(workers)) as pool, open(OUT, "a", encoding="utf-8") as f:
        for i, job in enumerate(cf.as_completed([pool.submit(scene, j) for j in jobs]), 1):
            f.write("".join(json.dumps(r) + "\n" for r in job.result()))
            f.flush()
            if i % 50 == 0:
                print(i, "parts", round(time.time() - start), "s", flush=True)
    photos, groups, _ = decide.prepared()                 # now with the pairs
    print(lost(photos, groups), "raw files checked for burnt light")
    print("done", round(time.time() - start), "s")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 8)
