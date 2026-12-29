"""Photos that belong together in one picture: panoramas (overlapping views of one place) and focus stacks
(the same view, focused at different places). Only finds and lists them.
usage: merge.py   (writes data/merge.json)"""
import concurrent.futures as cf, itertools, json, pathlib
import cv2
import numpy as np
import decide
import place

SIZE = 900                      # the longer side at which photos are matched


def points(name):
    cv2.setNumThreads(1)
    im = place.screen(name, cv2.IMREAD_GRAYSCALE)
    im = cv2.resize(im, None, fx=SIZE / max(im.shape), fy=SIZE / max(im.shape), interpolation=cv2.INTER_AREA)
    k, d = cv2.SIFT_create(1500).detectAndCompute(im, None)
    return name, (np.float32([p.pt for p in k]), d, im.shape)


def match(a, b):
    """(matches that agree, share that agrees, 3x3 map from a to b), or None."""
    (ka, da, _), (kb, db, _) = a, b
    if da is None or db is None or len(ka) < 30 or len(kb) < 30:
        return None
    good = [m for m, n in cv2.BFMatcher().knnMatch(da, db, k=2) if m.distance < 0.72 * n.distance]
    if len(good) < 30:
        return None
    H, ok = cv2.findHomography(ka[[m.queryIdx for m in good]], kb[[m.trainIdx for m in good]], cv2.RANSAC, 3)
    return None if H is None else (int(ok.sum()), float(ok.mean()), H)


def relation(a, b, m):
    """How photo b continues photo a: shift as a share of the frame, change of size, and turn in degrees."""
    h, w = a[2]
    H = m[2]
    at = lambda x, y: (v := H @ (x, y, 1))[:2] / v[2]
    c, right = at(w / 2, h / 2), at(w * 0.6, h / 2)
    step = right - c
    return dict(dx=float((c[0] - w / 2) / w), dy=float((c[1] - h / 2) / h), scale=float(np.hypot(*step) / (0.1 * w)), turn=float(np.degrees(np.arctan2(step[1], step[0]))))


def pair(job):
    cv2.setNumThreads(1)
    return match(*job)


def stack(p, q):
    """The same view with different places in focus: some tiles clearly sharper in one photo, others in the other one."""
    a, b = (np.array([np.nan if v is None else v for v in x["grid"]], float) for x in (p, q))
    if a.shape != b.shape:
        return None
    better, worse = (a < 1.5) & (b > a + 0.8), (b < 1.5) & (a > b + 0.8)
    return int(better.sum()), int(worse.sum())


def still(p):
    """A place, not an animal or a person who moves between the frames."""
    m = p["main"]
    return p["type"] == "view" and not (m and m["cls"] == "person" and decide.centre(m)[1] >= 0.12 * max(p["w"], p["h"]))


def follows(p, q):
    """The camera went along with somebody: they stay at the same place of the frame while the view behind them slides."""
    a, b = p["main"], q["main"]
    if a is None or b is None or min(a["near"], b["near"]) < 0.9:
        return False
    (x, y), (u, v) = decide.centre(a)[0], decide.centre(b)[0]
    return max(abs(x - u) / p["w"], abs(y - v) / p["h"]) < 0.08


def chains(links):
    groups = []
    for l in links:
        touching = [g for g in groups if l["a"] in g or l["b"] in g]
        groups = [g for g in groups if g not in touching] + [{l["a"], l["b"]}.union(*touching)]
    return sorted(sorted(g) for g in groups)


def candidates(p, q):
    """Whether two photos are worth comparing: places, taken one soon after the other in the same way. A photo that does not tell its focal length can still be one of a set."""
    return still(p) and still(q) and abs(q["t"] - p["t"]) < 25 and p["w"] == q["w"] and 0.97 < (p["meta"]["focal"] or 1) / (q["meta"]["focal"] or 1) < 1.03 and float(p["vec"] @ q["vec"]) > 0.5


def main():
    photos, _, hdr = decide.prepared()
    photos = [p for p in photos if p["name"] not in hdr]        # HDR frames already belong together
    jobs = [(p, q) for i, p in enumerate(photos) for q in photos[i + 1:i + 5] if candidates(p, q)]
    names = sorted({p["name"] for j in jobs for p in j})
    with cf.ProcessPoolExecutor(place.hands(3)) as pool:
        P = dict(pool.map(points, names, chunksize=8))
    with cf.ThreadPoolExecutor(6) as pool:
        found = list(pool.map(pair, [(P[p["name"]], P[q["name"]]) for p, q in jobs]))
    pano, focus = [], []
    for (p, q), m in zip(jobs, found):
        if not m or m[0] < 40 or m[1] < 0.6:
            continue
        r = relation(P[p["name"]], P[q["name"]], m)
        shift, light = max(abs(r["dx"]), abs(r["dy"])), abs(decide.light_of(p) - decide.light_of(q))
        link = dict(a=p["name"], b=q["name"])
        if 0.15 < shift < 0.85 and 0.9 < r["scale"] < 1.1 and abs(r["turn"]) < 6 and light < 1:
            if not follows(p, q):
                pano.append(link)
        elif shift < 0.08 and 0.94 < r["scale"] < 1.06 and (p["meta"].get("stack") and q["meta"].get("stack") or (s := stack(p, q)) and min(s) >= 3):
            focus.append(link)
    out = [dict(kind=k, photos=g) for k, links in (("focus", focus), ("pano", pano)) for g in chains(links)]
    (decide.DATA / "merge.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(len(jobs), "pairs compared")
    for m in out:
        print(m["kind"], *(n[4:] for n in m["photos"]))


if __name__ == "__main__":
    main()
