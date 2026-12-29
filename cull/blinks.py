"""Step 1d: how closed the eyes of every measurable face are, how far down and aside they look, the smile, and the turn of the head.

The outline measured in people.py stays open over a closed lid, so it misses real blinks. These are Google's MediaPipe face
models (scripts/get_people_models.py). Runs on the processor. Reads the source only.
"""
import json
import time
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np
import onnxruntime

import place

DATA, MODELS = place.DATA, place.ours("faceid")
SIZE, ROOM, GAP = 256, 1.5, 40           # the input of the model, the room around the face, the least distance between the eyes in pixels
# the 146 of the 478 points that the second model takes, in its order (MediaPipe, face_blendshapes_graph)
POINTS = [0, 1, 4, 5, 6, 7, 8, 10, 13, 14, 17, 21, 33, 37, 39, 40, 46, 52, 53, 54, 55, 58, 61, 63, 65, 66, 67, 70, 78, 80, 81, 82, 84, 87, 88, 91, 93, 95,
          103, 105, 107, 109, 127, 132, 133, 136, 144, 145, 146, 148, 149, 150, 152, 153, 154, 155, 157, 158, 159, 160, 161, 162, 163, 168, 172, 173, 176,
          178, 181, 185, 191, 195, 197, 234, 246, 249, 251, 263, 267, 269, 270, 276, 282, 283, 284, 285, 288, 291, 293, 295, 296, 297, 300, 308, 310, 311,
          312, 314, 317, 318, 321, 323, 324, 332, 334, 336, 338, 356, 361, 362, 365, 373, 374, 375, 377, 378, 379, 380, 381, 382, 384, 385, 386, 387, 388,
          389, 390, 397, 398, 400, 402, 405, 409, 415, 454, 466, 468, 469, 470, 471, 472, 473, 474, 475, 476, 477]
assert len(POINTS) == 146
BLINK, DOWN, SMILE, AWAY = [9, 10], [11, 12], [44, 45], [13, 14, 15, 16, 17, 18]


def crop(im, face):
    """The face upright, with some room around it."""
    x0, y0, x1, y1 = face["box"]
    a, b = np.array(face["eyes"], float)
    tilt = np.degrees(np.arctan2(b[1] - a[1], b[0] - a[0]))
    m = cv2.getRotationMatrix2D(((x0 + x1) / 2, (y0 + y1) / 2), tilt, SIZE / (ROOM * max(x1 - x0, y1 - y0)))
    m[:, 2] += SIZE / 2 - np.array([(x0 + x1) / 2, (y0 + y1) / 2])
    return cv2.warpAffine(im, m, (SIZE, SIZE), flags=cv2.INTER_AREA)


def measure(row):
    im = cv2.imdecode(np.fromfile(place.jpg(row["name"]), np.uint8), cv2.IMREAD_COLOR)
    gap = max(18, GAP * place.small(im.shape))
    k = min(1.0, max(0.25, max(SIZE / (ROOM * max(1, f["box"][3] - f["box"][1])) for f in row["faces"]) * 2))   # shrink first, or the crop is full of false edges
    small = cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA) if k < 1 else im
    found = []
    for f in row["faces"]:
        if f["score"] < 0.6 or np.hypot(*np.subtract(*f["eyes"])) < gap:
            found.append(None)
            continue
        x = crop(small, dict(box=[v * k for v in f["box"]], eyes=np.array(f["eyes"]) * k))
        points, sure, _ = mesh.run(None, {"input_12": x[None, :, :, ::-1].transpose(0, 3, 1, 2).astype(np.float32) / 255})
        points = points.reshape(478, 3)
        s = shapes.run(None, {"points": points[POINTS, :2][None].astype(np.float32)})[0]
        side = points[454] - points[234]                  # from one edge of the face to the other: its depth tells how far the head is turned
        found.append(dict(shut=[round(float(s[i]), 3) for i in BLINK], down=[round(float(s[i]), 3) for i in DOWN], smile=round(float(np.mean(s[SMILE])), 3),
                          away=round(float(np.max(s[AWAY])), 3), turn=round(float(np.degrees(np.arctan2(side[2], side[0]))), 1), sure=round(float(sure.ravel()[0]), 3)))
    return dict(name=row["name"], blinks=found)


if __name__ == "__main__":
    one = onnxruntime.SessionOptions()
    one.intra_op_num_threads = 1
    mesh, shapes = (onnxruntime.InferenceSession(str(MODELS / f"{m}.onnx"), one, providers=["CPUExecutionProvider"])
                    for m in ("face_landmarks_detector_Nx3x256x256", "face_blendshapes_v2"))
    start = time.time()
    rows = [r for r in map(json.loads, open(DATA / "people.jsonl")) if any(f["score"] >= 0.6 and np.hypot(*np.subtract(*f["eyes"])) >= 18 for f in r["faces"])]
    with ThreadPoolExecutor(6) as pool:
        out = list(pool.map(measure, rows))
    (DATA / "blinks.jsonl").write_text("".join(json.dumps(r) + "\n" for r in out))
    out = [r for r in out if any(r["blinks"])]
    print(len(out), "photos", sum(b is not None for r in out for b in r["blinks"]), "faces", f"{time.time() - start:.0f}s")
