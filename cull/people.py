"""Step 1b: faces (how sharp each eye is, and the outline of the eyes) and a visual fingerprint of every photo with the kind of scene it shows.
The faces come from InsightFace's detector and outline (SCRFD, 106 points), the fingerprint from LAION's CLIP ViT-L/14. Reads the source only.
Writes data/people.jsonl and data/vectors.npz, and goes on from where it stopped."""
import itertools
import json
import pathlib
import time
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np
from PIL import Image

import device
import place
from sharp import patch_sigma

DATA = place.DATA
CLIP, FACE = place.MODELS / "clip", place.MODELS / "faceid"
LONG, SIDE, INSIDE = 1600, 1024, 192     # the photo is looked at in this size; the detector sees it in a square of this size; the outline model a face
SURE, TWINS = 0.5, 0.4        # the least certainty of a face, and the overlap from which two boxes are one face


def openness(points):
    """Height over width of one eye's outline, measured along its own long axis."""
    p = points - points.mean(0)
    axis = np.linalg.svd(p, full_matrices=False)[2][0]
    along, across = p @ axis, p @ np.array([-axis[1], axis[0]])
    return float(np.ptp(across) / max(np.ptp(along), 1e-6))


def session(name):
    import torch                                          # brings the libraries of the graphics card along
    import onnxruntime as ort
    ort.set_default_logger_severity(3)
    return ort.InferenceSession(str(FACE / f"{name}.onnx"), providers=device.onnx())


def detector():
    """photo (BGR) -> [(box, certainty, the five points: eyes, nose, corners of the mouth)], the surest first."""
    net = session("det_10g")
    key, spots = net.get_inputs()[0].name, {}
    for stride in (8, 16, 32):                            # two guesses at each place of each of the three grids
        at = np.stack(np.mgrid[:SIDE // stride, :SIDE // stride][::-1], -1).astype(np.float32) * stride
        spots[stride] = np.repeat(at.reshape(-1, 2), 2, 0)

    def find(im):
        h, w = im.shape[:2]
        size = (int(SIDE * w / h), SIDE) if h > w else (SIDE, int(SIDE * h / w))
        k = size[1] / h
        full = np.zeros((SIDE, SIDE, 3), np.uint8)
        full[:size[1], :size[0]] = cv2.resize(im, size)
        out = net.run(None, {key: cv2.dnn.blobFromImage(full, 1 / 128, (SIDE, SIDE), (127.5,) * 3, swapRB=True)})
        boxes, sure, points = [], [], []
        for i, (stride, at) in enumerate(spots.items()):
            good = np.where(out[i].ravel() >= SURE)[0]
            a, b, p = at[good], out[i + 3].reshape(-1, 4)[good] * stride, out[i + 6].reshape(-1, 5, 2)[good] * stride
            boxes.append(np.hstack([a - b[:, :2], a + b[:, 2:]]))
            sure.append(out[i].ravel()[good])
            points.append(a[:, None] + p)
        boxes, sure, points = np.concatenate(boxes) / k, np.concatenate(sure), np.concatenate(points) / k
        found, order = [], np.argsort(-sure, kind="stable")
        while len(order):
            i, order = order[0], order[1:]
            found.append((boxes[i], float(sure[i]), points[i]))
            inter = np.prod(np.clip(np.minimum(boxes[i, 2:], boxes[order, 2:]) - np.maximum(boxes[i, :2], boxes[order, :2]) + 1, 0, None), 1)
            area = lambda b: np.prod(b[..., 2:] - b[..., :2] + 1, -1)
            order = order[inter / (area(boxes[i]) + area(boxes[order]) - inter) <= TWINS]
        return found
    return find


def outliner():
    """(photo, box) -> the 106 points of the face's outline."""
    net = session("2d106det")
    key = net.get_inputs()[0].name

    def outline(im, box):
        k = INSIDE / (1.5 * max(box[2] - box[0], box[3] - box[1]))
        m = np.array([[k, 0, INSIDE / 2 - k * (box[0] + box[2]) / 2], [0, k, INSIDE / 2 - k * (box[1] + box[3]) / 2]], float)
        face = cv2.warpAffine(im, m, (INSIDE, INSIDE), borderValue=0.0)
        p = net.run(None, {key: cv2.dnn.blobFromImage(face, 1, (INSIDE, INSIDE), (0, 0, 0), swapRB=True)})[0][0].reshape(-1, 2)
        return ((p + 1) * (INSIDE // 2) - m[:, 2]) / k
    return outline


def seer():
    """(fingerprints, how much each is like every kind of scene) of photos that prepared() made ready, and the names of the kinds."""
    import timm
    import torch
    from safetensors.torch import load_file
    from timm.models.vision_transformer import checkpoint_filter_fn
    net = timm.create_model("vit_large_patch14_clip_224", pretrained=False, num_classes=768)
    net.load_state_dict(checkpoint_filter_fn(load_file(CLIP / "visual.safetensors"), net))
    net = device.ready(net)
    with np.load(place.ours("clip/kinds.npz")) as z:
        names, words = z["names"].tolist(), torch.from_numpy(z["v"]).to(device.name())

    @torch.inference_mode()
    def see(batch):
        with device.mixed():
            v = net(torch.from_numpy(np.stack(batch)).to(device.name()))
        v = torch.nn.functional.normalize(v.float(), dim=-1)
        return v.cpu().numpy().astype(np.float32), (100 * v @ words.T).softmax(-1).cpu().numpy()
    return see, names


def prepared(im):
    """The middle square of a photo (RGB), as CLIP wants it."""
    im = Image.fromarray(im)
    w, h = im.size
    size = (224, int(224 * h / w)) if w <= h else (int(224 * w / h), 224)
    im = im.resize(size, Image.Resampling.BICUBIC)
    x, y = round((size[0] - 224) / 2), round((size[1] - 224) / 2)
    return (np.asarray(im.crop((x, y, x + 224, y + 224)), np.float32) / 127.5 - 1).transpose(2, 0, 1)      # this CLIP was trained on -1 to 1


def known():
    """What an earlier run that was stopped has found out."""
    if not (DATA / "people.jsonl").exists() or not (DATA / "vectors.npz").exists():
        return {}, {}
    with np.load(DATA / "vectors.npz") as z:
        vectors = dict(zip(z["names"].tolist(), z["vectors"]))
    with open(DATA / "people.jsonl", encoding="utf-8") as f:
        return {r["name"]: r for r in map(json.loads, f)}, vectors


def save(names, rows, vectors):
    names = [n for n in names if n in rows and n in vectors]
    part = DATA / "vectors.part.npz"
    np.savez(part, names=np.array(names), vectors=np.array([vectors[n] for n in names]))
    part.replace(DATA / "vectors.npz")
    part = DATA / "people.part"
    part.write_text("".join(json.dumps(rows[n]) + "\n" for n in names), encoding="utf-8")
    part.replace(DATA / "people.jsonl")


def main():
    with open(DATA / "meta.jsonl", encoding="utf-8") as f:
        names = [json.loads(line)["name"] for line in f]
    rows, vectors = known()
    todo = [n for n in names if n not in rows or n not in vectors]
    if not todo:
        return
    find, outline, (see, kinds), start = detector(), outliner(), seer(), time.time()

    def read(name):
        im = cv2.imdecode(np.fromfile(place.jpg(name), np.uint8), cv2.IMREAD_COLOR)
        k = LONG / max(im.shape[:2])
        small, gray = cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC), cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
        found = []
        for box, sure, points in find(small):
            lines, box, eyes = outline(small, box), box / k, points[:2] / k
            gap = float(np.hypot(*(eyes[0] - eyes[1])))
            found.append(dict(box=[int(b) for b in box], score=round(sure, 3), eyes=eyes.round().astype(int).tolist(),
                              sig=[patch_sigma(gray, *e, max(20, 0.3 * gap)) for e in eyes], open=[round(openness(lines[33:43]), 3), round(openness(lines[87:97]), 3)]))
        return dict(name=name, faces=sorted(found, key=lambda f: -(f["box"][3] - f["box"][1]))), prepared(small[:, :, ::-1])
    with ThreadPoolExecutor(6) as pool:
        many = device.batch(32)
        photos = place.ahead(pool, read, todo, 48)        # the next photos are read while the graphics card looks at these
        for i in range(0, len(todo), many):
            batch = list(itertools.islice(photos, many))
            for (row, _), v, kind in zip(batch, *see([x for _, x in batch])):
                rows[row["name"]], vectors[row["name"]] = row | dict(kinds={t: round(float(p), 3) for t, p in zip(kinds, kind)}), v
            print(i + len(batch), "of", len(todo), f"{time.time() - start:.0f}s", flush=True)
            if i and i // 640 > (i - many) // 640:
                save(names, rows, vectors)
    save(names, rows, vectors)
    print("done", f"{time.time() - start:.0f}s", flush=True)


if __name__ == "__main__":
    main()
