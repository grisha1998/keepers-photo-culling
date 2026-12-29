"""Step 1: facts about every photo (subjects, bird eyes, edge widths, exposure). Decides nothing; reads the backup only."""
import json
import os
import pathlib
import sys
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

ROOT = pathlib.Path(__file__).resolve().parents[1]
import place

os.environ.update(YOLO_CONFIG_DIR=str(place.HOME / "yolo_config"), YOLO_AUTOINSTALL="false", YOLO_OFFLINE="true")
sys.path.insert(0, str(ROOT / "scripts"))
import cv2
import numpy as np

import device
from sharp import gradients, noise_floor, patch_sigma, sigma

OUT = place.DATA / "measure.jsonl"
LIVING = {0: "person", 14: "bird", 15: "cat", 16: "dog", 17: "horse"}
TILE = 300


def load(name):
    return name, cv2.imdecode(np.fromfile(place.jpg(name), np.uint8), cv2.IMREAD_COLOR)


def iou(a, b):
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    inter = max(0, w) * max(0, h)
    return inter / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter + 1e-6)


def detect(model, im):
    """640 finds large birds whole (1920 can lose a swan's neck), 1920 finds the small ones."""
    found = []
    for size in (640, 1920):
        r = model.predict(im, imgsz=size, conf=0.25, max_det=300, classes=list(LIVING), verbose=False, **device.yolo())[0]
        if r.masks is None:
            continue
        for box, conf, cls, poly in zip(r.boxes.xyxy.cpu().numpy(), r.boxes.conf.tolist(), r.boxes.cls.tolist(), r.masks.xy):
            if len(poly) < 3:
                continue
            poly = poly.astype(np.int32)
            d = dict(box=[int(v) for v in box], conf=round(conf, 3), cls=LIVING[int(cls)], poly=poly,
                     area=float(cv2.contourArea(poly)))
            twin = next((k for k, o in enumerate(found) if o["cls"] == d["cls"] and iou(o["box"], d["box"]) > 0.5), None)
            if twin is None:
                found.append(d)
            elif max(d["box"][2] - d["box"][0], d["box"][3] - d["box"][1]) < 900 and size == 1920:
                found[twin] = d
    return sorted(found, key=lambda d: -d["area"])


def outline(poly, box):
    """64x64 silhouette, centred and scaled to its longer side, as hex: used to compare poses."""
    x0, y0, x1, y1 = box
    side = max(x1 - x0, y1 - y0, 1)
    m = np.zeros((64, 64), np.uint8)
    cv2.fillPoly(m, [((poly - ((x0 + x1) / 2, (y0 + y1) / 2)) / side * 60 + 32).astype(np.int32)], 1)
    return np.packbits(m).tobytes().hex()


def rim(gray, s, floor):
    """How wide the edges are at the very eye of a bird: the rim of an open, sharp eye is a fine line; a closed or blurred one has none. None when the eye is not seen."""
    if not s.get("eye") or s.get("eye_conf", 0) < 0.6:
        return None
    x0, y0, x1, y1 = s["box"]
    r = float(np.clip(0.02 * np.hypot(x1 - x0, y1 - y0), 8, 60))
    return patch_sigma(gray, *s["eye"], max(16, 1.6 * r), min(floor, 3.0))


def features(name, im, subjects):
    gray = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    k = place.small(gray.shape)
    tile, off = max(100, round(TILE * k)), round(40 * k)     # off: the very edge of the frame is left out
    tiles = [(int(x), int(y), tile) for y in np.linspace(off, h - tile - off, 6 if w > h else 9)
             for x in np.linspace(off, w - tile - off, 9 if w > h else 6)]
    slopes = [gradients(gray[y:y + t, x:x + t]) for x, y, t in tiles]
    floor = noise_floor(slopes)
    out = []
    for d in subjects[:14]:
        x0, y0, x1, y1 = d["box"]
        rec = {k: d[k] for k in ("box", "conf", "cls", "area")}
        rec["cut"] = [x0 <= 4, y0 <= 4, x1 >= w - 5, y1 >= h - 5]
        rec["shape"] = outline(d["poly"], d["box"])
        X, Y = max(0, x0 - 12), max(0, y0 - 12)
        crop = gray[Y:y1 + 12, X:x1 + 12]
        mask = np.zeros(crop.shape, np.uint8)
        cv2.fillPoly(mask, [d["poly"] - (X, Y)], 1)
        rec["luma"] = round(float(crop[mask > 0].mean()), 1) if mask.any() else None
        rec["sig"] = sigma(crop, min(floor, 3.0), cv2.dilate(mask, np.ones((7, 7), np.uint8)))
        if "eye" in d:
            e, side = d["eye"], max(x1 - x0, y1 - y0)
            dist = float(np.hypot(e["beak"][0] - e["eye"][0], e["beak"][1] - e["eye"][1]))
            base = dist if e["beak_conf"] >= 0.5 else 0.07 * side
            rec["eye"] = [round(v) for v in e["eye"]]
            rec["beak"] = [round(v) for v in e["beak"]]
            rec["eye_conf"], rec["beak_conf"] = round(e["eye_conf"], 3), round(e["beak_conf"], 3)
            wide, tight = np.clip(1.2 * base, 24, 0.2 * side + 24), np.clip(0.6 * base, 24, 0.2 * side + 24)
            rec["head"] = patch_sigma(gray, *e["eye"], wide, min(floor, 3.0))
            rec["head_tight"] = patch_sigma(gray, *e["eye"], tight, min(floor, 3.0))
            rec["rim"] = rim(gray, rec, floor)
        out.append(rec)
    grid = [sigma(gray[y:y + t, x:x + t], max(floor, 3.0), min_edges=120 * tile // TILE, slopes=g) for (x, y, t), g in zip(tiles, slopes)]
    small = cv2.resize(gray, (64, 43) if w > h else (43, 64), interpolation=cv2.INTER_AREA)
    return dict(name=name, w=w, h=h, floor=round(floor, 2), subjects=out,
                birds=[d["box"] for d in subjects if d["cls"] == "bird"], persons=sum(d["cls"] == "person" for d in subjects),
                grid=grid, clip_hi=round(float((gray >= 253).mean()), 4), clip_lo=round(float((gray <= 3).mean()), 4),
                luma=round(float(gray.mean()), 1), thumb=small.flatten().tolist())


def measured(job):
    """In a program of its own, so that the measuring does not hold up the one that feeds the graphics card. The photo is opened again there: that is faster than handing it over."""
    cv2.setNumThreads(1)
    name, subjects = job
    return features(name, load(name)[1], subjects)


def rims():
    """Adds the rims to a collection that was measured before they were known. usage: measure.py rims"""
    rows = [json.loads(line) for line in open(OUT)]
    todo = [r for r in rows if any(s.get("eye") and "rim" not in s for s in r["subjects"])]

    def add(r):
        gray = cv2.cvtColor(load(r["name"])[1], cv2.COLOR_BGR2GRAY)
        for s in r["subjects"]:
            if s.get("eye"):
                s["rim"] = rim(gray, s, r["floor"])
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(add, todo))
    part = OUT.with_suffix(".part")
    part.write_text("".join(json.dumps(r) + "\n" for r in rows))
    part.replace(OUT)
    print(len(todo), "photos")


def main():
    names = [json.loads(line)["name"] for line in open(place.DATA / "meta.jsonl")]
    done = {json.loads(line)["name"] for line in open(OUT)} if OUT.exists() else set()
    first = set((ROOT / "trial/names.txt").read_text().split()) if place.DATA == place.MAIN else set()  # judged photos and their neighbours, to test on early
    todo = sorted((n for n in names if n not in done), key=lambda n: n not in first)
    from ultralytics import YOLO                          # here, because the programs that only measure do not need them
    from eyes import BirdCullEyes
    model, eyes, start = YOLO(place.MODELS / "yolo26x-seg.pt"), BirdCullEyes(), time.time()
    with ThreadPoolExecutor(3) as loaders, ProcessPoolExecutor(place.hands(7)) as workers, open(OUT, "a") as f:
        def looked():
            """The graphics card goes on with the next photos while the processor measures those before them."""
            for name, im in place.ahead(loaders, load, todo, 8):
                subjects = detect(model, im)
                birds = [d for d in subjects if d["cls"] == "bird"]
                near = [d for d in birds[:10] if max(d["box"][2] - d["box"][0], d["box"][3] - d["box"][1]) >= 120 * max(0.3, place.small(im.shape))]
                for d, eye in zip(near, eyes.locate_all(im[..., ::-1], [(d["box"], d["poly"], [o["poly"] for o in birds if o is not d]) for d in near])):
                    d["eye"] = eye
                yield name, subjects
        for i, row in enumerate(place.ahead(workers, measured, looked(), 16), 1):
            f.write(json.dumps(row) + "\n")
            if i % 12 == 0:
                f.flush()
                print(i, "of", len(todo), f"{time.time() - start:.0f}s", flush=True)
    print("done", len(todo), f"{time.time() - start:.0f}s", flush=True)


if __name__ == "__main__":
    rims() if sys.argv[1:] == ["rims"] else main()
