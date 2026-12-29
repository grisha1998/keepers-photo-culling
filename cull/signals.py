"""Step 1h: every small tool as one number per photo, for tree.py to weigh. Decides nothing; what a number is worth is learned from what people chose.
Most come from what the steps before measured; the hair, the edges of the frame, the lines and the colours are measured here on the screen-size copy.
Writes data/signals.jsonl. usage: signals.py"""
import json
import time
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np

import decide
import place

OUT = decide.DATA / "signals.jsonl"
BLURRED = 2.6                 # edges in the eyes wider than this many pixels: the face is out of focus, and its expression does not matter
LONG = 900                    # the longer side at which the whole frame is looked at
NAMES = dict(smile="smile", shut="eyes closed", away="looking away", turn="head turned", eyes="eyes not sharp", hair="loose hair", faces="number of faces", face="size of the face",
             top="top of a building cut off", sides="busy sides", odd="foreign object at the edge", cut="person or vehicle cut by the edge", peek="stranger's face at the edge",
             subject="size of the subject", middle="subject far from the middle", part="subject itself is cut", tilt="leaning lines", soft="photo not sharp", blur="subject not sharp",
             light="brightness", burnt="burnt out", black="black", contrast="contrast", colour="colourfulness",
             scene="scene and mood (SigLIP 2)", fine="fine differences (FGAesQ)", dino="structure of the picture (DINOv3)")


def hair(im, face, k):
    """Thin loose lines over the head, on a plain background: the share of that background they cover. None when it is not plain."""
    x0, y0, x1, y1 = (v * k for v in face["box"])
    h, w = y1 - y0, x1 - x0
    a, b, c, d = int(max(0, x0 - 0.9 * w)), int(max(0, y0 - 1.25 * h)), int(min(im.shape[1], x1 + 0.9 * w)), int(max(1, y0 - 0.45 * h))
    if d - b < 0.2 * h or h < 40:
        return None
    z = 200 / h
    r = cv2.GaussianBlur(cv2.resize(im[b:d, a:c], None, fx=z, fy=z, interpolation=cv2.INTER_AREA if z < 1 else cv2.INTER_CUBIC), (0, 0), 0.8)
    plain = cv2.GaussianBlur(np.abs(cv2.Laplacian(r.astype(np.float32), cv2.CV_32F)), (0, 0), 12) < 3
    if plain.mean() < 0.1:
        return None
    lines = cv2.morphologyEx(r, cv2.MORPH_BLACKHAT, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))) >= 3
    return float((plain & lines).sum() / max(400, plain.sum()))


def rim(gray):
    """How much of the top edge, and of the two sides, something crosses: a tower without its tip, a branch, a half of a house."""
    crossed = lambda strip: float((np.abs(cv2.Sobel(strip.astype(np.float32), cv2.CV_32F, 1, 0, ksize=3)).mean(0) / 4 > 4).mean())
    return crossed(gray[:14]), (crossed(gray[:, :10].T) + crossed(gray[:, -10:].T)) / 2


def tilt(gray):
    """How far the upright lines lean, in degrees; None without enough of them. Lines that lean towards each other cancel out."""
    lines = cv2.HoughLinesP(cv2.Canny(gray, 60, 160), 1, np.pi / 720, 60, minLineLength=70, maxLineGap=4)
    if lines is None:
        return None
    x0, y0, x1, y1 = lines.reshape(-1, 4).T.astype(float)
    lean, long = np.degrees(np.arctan2(x1 - x0, y1 - y0)), np.hypot(x1 - x0, y1 - y0)
    lean = (lean + 90) % 180 - 90
    ok = np.abs(lean) < 10
    if long[ok].sum() < 600:
        return None
    order = np.argsort(lean[ok])
    share = np.cumsum(long[ok][order]) / long[ok].sum()
    return float(abs(np.interp(0.5, share, lean[ok][order])))


def strange(p, found):
    """What came in at the edge, as a share of the frame, without the people that the photo is about: they are there to move."""
    mine = [m["box"] for m in [p["main"]] if m]
    for f in p["faces"]:
        x0, y0, x1, y1 = f["box"]
        w, h = x1 - x0, y1 - y0
        if h > 0.06 * max(p["w"], p["h"]):                # their body: three heads wide, down to the bottom
            mine.append((x0 - w, y0 - 0.5 * h, x1 + w, p["h"]))
    total = 0.0
    for area, (x0, y0, x1, y1), _, _, _, outline in found:
        x0, y0, x1, y1 = x0 * p["w"], y0 * p["h"], x1 * p["w"], y1 * p["h"]
        shared = max((max(0, min(x1, c) - max(x0, a)) * max(0, min(y1, d) - max(y0, b)) for a, b, c, d in mine), default=0) / max(1, (x1 - x0) * (y1 - y0))
        total += area * (outline >= 1.5 and shared < 0.3)
    return total


def of(p, blinks, odd):
    im = place.screen(p["name"])
    k = LONG / max(im.shape[:2])
    small = cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC)
    gray = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), (0, 0), 1.2)
    frame, out = p["w"] * p["h"], {}
    seen = [(f, b) for f, b in zip(p["faces"], blinks or [None] * len(p["faces"])) if b and b["sure"] > 5 and min([s for s in f["sig"] if s] or [9]) < BLURRED]
    if seen:                                              # everybody whose face is large and sharp enough to tell; the larger, the more it counts
        size = np.array([(f["box"][3] - f["box"][1]) for f, _ in seen], float)
        main = size >= 0.5 * size.max()
        mean = lambda v: float(np.average(np.array(v)[main], weights=size[main]))
        out |= dict(smile=mean([b["smile"] for _, b in seen]), shut=float(max(np.mean(b["shut"]) for (_, b), m in zip(seen, main) if m)), away=mean([b["away"] for _, b in seen]),
                    turn=mean([min(1, abs(b["turn"]) / 45) for _, b in seen]))
        sharp = [min(s for s in f["sig"] if s) for f, _ in seen if any(f["sig"])]
        out["eyes"] = float(np.median(sharp)) if sharp else None
        out["hair"] = hair(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY), seen[int(size.argmax())][0], max(im.shape[:2]) / max(p["w"], p["h"]))
    sure = [f for f in p["faces"] if f["score"] >= 0.6]
    out["faces"], out["face"] = min(len(sure), 8), max(((f["box"][3] - f["box"][1]) / p["h"] for f in sure), default=0.0)
    out["top"], out["sides"] = rim(gray)
    out["tilt"] = tilt(gray)
    out["odd"] = strange(p, odd) if odd is not None else None
    out["cut"], out["peek"] = decide.disturbs(p), decide.peeks(p)
    if m := p["main"]:
        (cx, cy), _ = decide.centre(m)
        out |= dict(subject=m["area"] / frame, middle=float(np.hypot(cx / p["w"] - 0.5, cy / p["h"] - 0.5)), part=float(sum(m["cut"])), blur=m["sig"])
    lab = cv2.cvtColor(small, cv2.COLOR_BGR2LAB).astype(np.float32)
    out |= dict(soft=decide.frame_sigma(p), light=p["luma"], burnt=p["clip_hi"], black=p["clip_lo"], contrast=float(lab[..., 0].std()), colour=float(np.hypot(lab[..., 1] - 128, lab[..., 2] - 128).mean()))
    return dict(name=p["name"]) | {n: v if v is None else round(float(v), 5) for n, v in out.items()}


def main():
    cv2.setNumThreads(1)
    start, photos = time.time(), decide.prepared()[0]
    have = lambda f, key: {r["name"]: r[key] for r in decide.lines(f)} if (decide.DATA / f).exists() else {}
    blinks, odd = have("blinks.jsonl", "blinks"), {r["name"]: r["found"] if r["company"] else None for r in decide.lines("strangers.jsonl")} if (decide.DATA / "strangers.jsonl").exists() else {}
    with ThreadPoolExecutor(8) as pool:
        rows = list(pool.map(lambda p: of(p, blinks.get(p["name"]), odd.get(p["name"])), photos))
    OUT.write_text("".join(json.dumps(r) + "\n" for r in rows), "utf-8")
    print(len(rows), "photos", round(time.time() - start), "s")


if __name__ == "__main__":
    main()
