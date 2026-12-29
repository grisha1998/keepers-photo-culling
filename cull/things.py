"""Step 1c: people and things that may disturb a view (all but the birds): what they are, how large, and whether the frame's edge cuts them.
Adds to data/things.jsonl, one line per photo, and decides nothing. Reads the backup only. usage: things.py [photo ...]
Then, in the dark photos, a second look at a brightened copy finds the faint ones, such as the legs of a passer-by at night: data/faint.jsonl."""
import itertools
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import place

os.environ.update(YOLO_CONFIG_DIR=str(place.HOME / "yolo_config"), YOLO_AUTOINSTALL="false", YOLO_OFFLINE="true")
import cv2
import numpy as np

import decide
import device

OUT = decide.DATA / "things.jsonl"
THINGS = {0: "person", 1: "bicycle", 2: "car", 3: "motorcycle", 5: "bus", 6: "train", 7: "truck", 24: "backpack", 25: "umbrella", 26: "handbag", 28: "suitcase"}
LONG = 1920
DARK, LIGHT = 70, 110         # a mean brightness below the first is raised to the second
EDGE = 0.006                  # closer to the edge than this share of the long side counts as cut


def load(name):
    file = np.fromfile(place.jpg(name), np.uint8)
    im = cv2.imdecode(file, cv2.IMREAD_REDUCED_COLOR_2)
    if max(im.shape[:2]) < LONG:
        im = cv2.imdecode(file, cv2.IMREAD_COLOR)
    k = LONG / max(im.shape[:2])
    return name, cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC)


def lifted(im):
    """A dark photo brightened; None for one that is bright enough."""
    y = float(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY).mean())
    if y >= DARK:
        return None
    power = np.clip(np.log(LIGHT / 255) / np.log(max(y, 3) / 255), 0.35, 1)
    return cv2.LUT(im, (255 * (np.arange(256) / 255) ** power).astype(np.uint8))


def things(result):
    """[class, confidence, box, area, cut sides (left, top, right, bottom)]; the box and the area as shares of the frame."""
    if result.masks is None:
        return []
    h, w = result.orig_shape
    near, out = EDGE * max(h, w), []
    for box, conf, cls, poly in zip(result.boxes.xyxy.tolist(), result.boxes.conf.tolist(), result.boxes.cls.tolist(), result.masks.xy):
        if len(poly) >= 3:
            x0, y0, x1, y1 = box
            out.append([THINGS[int(cls)], round(conf, 2), [round(v / s, 4) for v, s in zip(box, (w, h, w, h))],
                        round(float(cv2.contourArea(poly.astype(np.float32))) / (w * h), 5), [x0 < near, y0 < near, x1 > w - near, y1 > h - near]])
    return out


def main(names, faint=False):
    out = OUT.with_name("faint.jsonl") if faint else OUT
    from ultralytics import YOLO
    done = {json.loads(l)["name"] for l in open(out, encoding="utf-8")} if out.exists() else set()
    names = [n for n in names if n not in done]
    model, how, start = YOLO(place.MODELS / "yolo26x-seg.pt"), device.yolo(), time.time()
    with ThreadPoolExecutor(6) as pool, open(out, "a", encoding="utf-8") as f:
        photos = place.ahead(pool, load, names, 24)
        for i in range(0, len(names), 24):
            for name, im in itertools.islice(photos, 24):
                im = lifted(im) if faint else im
                found = [] if im is None else things(model.predict(im, imgsz=LONG, conf=0.1 if faint else 0.2, max_det=300, classes=list(THINGS), verbose=False, **how)[0])
                f.write(json.dumps(dict(name=name, things=found)) + "\n")
            f.flush()
            print(min(i + 24, len(names)), "of", len(names), round(time.time() - start), "s", flush=True)


if __name__ == "__main__":
    all_ = sys.argv[1:] or list(dict.fromkeys(n for p in decide.lines("pairs.jsonl") for n in (p["a"], p["b"])))
    main(all_)
    main(all_, faint=True)
