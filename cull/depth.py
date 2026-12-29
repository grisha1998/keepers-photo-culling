"""How far away everything in a photo is (Depth Anything V2), only where it matters: photos of several birds, and people with somebody else in the
frame. A blurred bird in front of the sharp one spoils a photo; a blurred one behind it does not. Boxes cannot tell the two apart, distance can.
Adds to data/depth.jsonl: {"name", "near": [how near each subject is, 0 (the farthest thing in the photo) to 1], "front": the share of the frame
that blurred birds, people and animals in front of the main subject cover, "beside": the same, weighed by how close to it they are}.
usage: depth.py"""
import json
import time
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np

import decide
import device
import place

OUT = decide.DATA / "depth.jsonl"
MODEL = place.MODELS / "depth/v2small"
SIDE = 518
NEARER = 1.12                 # this much nearer than the main subject (inverse distance) is in front of it
BLURRED = 2.1                 # pixels of edge width


def frame_mask(s, w, h, k):
    """The outline of a subject as a mask of the frame that is k times as large, from the 64 x 64 one that measure.py keeps."""
    x0, y0, x1, y1 = (v * k for v in s["box"])
    side = max(x1 - x0, y1 - y0, 1) / 60
    return cv2.warpAffine(s["mask"].reshape(64, 64).astype(np.float32), np.float32([[side, 0, (x0 + x1) / 2 - 32 * side], [0, side, (y0 + y1) / 2 - 32 * side]]), (w, h)) > 0.5


def wanted(p):
    return p["main"] is not None and sum(max(decide.centre(s)[1] / max(p["w"], p["h"]), 0) >= 0.04 for s in p["subjects"]) > 1


def scene(p, near):
    """What stands in front of the main subject. near: the map of nearness, any size."""
    h, w = near.shape
    k = w / p["w"]
    least, most = np.percentile(near, 2), np.percentile(near, 98)
    masks = [frame_mask(s, w, h, k) for s in p["subjects"]]
    level = [float(np.median(near[m])) if m.sum() > 3 else None for m in masks]
    me = next(i for i, s in enumerate(p["subjects"]) if s is p["main"])
    front = beside = 0.0
    if level[me] is not None:
        (cx, cy), side = decide.centre(p["main"])
        for i, s in enumerate(p["subjects"]):
            if i == me or level[i] is None or s["sig"] is None or s["sig"] < BLURRED:
                continue
            if level[i] - least > NEARER * (level[me] - least):
                share = s["area"] / (p["w"] * p["h"])
                (x, y), other = decide.centre(s)
                apart = max(0.0, np.hypot(x - cx, y - cy) - (side + other) / 2) / max(p["w"], p["h"])
                front += share
                beside += share * float(np.exp(-apart / 0.08))
    return dict(name=p["name"], near=[None if v is None else round(float((v - least) / max(1e-6, most - least)), 3) for v in level], front=round(float(front), 5), beside=round(float(beside), 5))


def main():
    import torch
    from transformers import AutoModelForDepthEstimation
    done = {r["name"] for r in decide.lines(OUT.name)} if OUT.exists() else set()
    todo = [p for p in decide.prepared()[0] if wanted(p) and p["name"] not in done]
    if not todo:
        return OUT.touch()
    net, start = device.ready(AutoModelForDepthEstimation.from_pretrained(MODEL, dtype=device.kind())), time.time()
    mean, std = (torch.tensor(v).view(1, 3, 1, 1).to(device.name()) for v in ((.485, .456, .406), (.229, .224, .225)))

    def load(p):
        im = place.screen(p["name"])
        k = SIDE / min(im.shape[:2])
        size = [round(v * k / 14) * 14 for v in im.shape[1::-1]]
        return cv2.cvtColor(cv2.resize(im, size, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)
    with ThreadPoolExecutor(6) as pool, torch.inference_mode(), open(OUT, "a", encoding="utf-8") as f:
        for i in range(0, len(todo), many := device.batch(16)):
            by = {}
            for p, im in zip(todo[i:i + many], pool.map(load, todo[i:i + many])):
                by.setdefault(im.shape, []).append((p, im))
            for rows in by.values():
                x = ((torch.from_numpy(np.stack([im for _, im in rows])).to(device.name()).permute(0, 3, 1, 2).float() / 255 - mean) / std).to(device.kind())
                for (p, _), d in zip(rows, net(x).predicted_depth.float().cpu().numpy()):
                    f.write(json.dumps(scene(p, d)) + "\n")
            f.flush()
            if i // many % 10 == 0:
                print(i + many, "of", len(todo), round(time.time() - start), "s", flush=True)
    print(len(todo), "photos", round(time.time() - start), "s")


if __name__ == "__main__":
    main()
