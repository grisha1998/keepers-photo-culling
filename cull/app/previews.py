"""Screen-size copies of the photos, so that moving to the next one is instant. Originals are only read.
Run it to prepare all photos; photos that are ready are skipped."""
import concurrent.futures as cf, json, os, pathlib, sys, time
from PIL import Image, ImageOps

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import place

CACHE = place.CACHE
SIZES = dict(view=2560, thumb=360)


def closeup(p, measured):
    """The square around the bird's eye or a person's eyes, as [x, y, side] in photo pixels; None when there is no clear one."""
    least = 360                           # never so small that it has to be blown up a lot and looks soft for no reason
    if p["eyes"]:
        x, y = (sum(e[i] for e in p["eyes"]) / len(p["eyes"]) for i in (0, 1))
        apart = max(abs(a - b) for a, b in zip(p["eyes"][0], p["eyes"][-1]))
        side, least = max(1.7 * apart, 0.4 * (p["face"][3] - p["face"][1])), 140
    elif p["type"] in ("bird", "flock", "chaos") and p["eye"] and p["focus"] != "headless":
        s = next((s for s in measured["subjects"] if s["box"] == p["box"] and s.get("eye") == p["eye"]), {})
        if s.get("eye_conf", 0) < 0.6:
            return None
        (x, y), (bx, by) = s["eye"], s["beak"]
        body = max(s["box"][2] - s["box"][0], s["box"][3] - s["box"][1])
        side = 4.2 * (max(abs(bx - x), abs(by - y)) if s["beak_conf"] >= 0.5 else 0.07 * body)
    else:
        return None
    w, h = measured["w"], measured["h"]
    side = min(max(side, least), w, h)
    return [round(min(max(c - side / 2, 0), size - side)) for c, size in ((x, w), (y, h))] + [int(side)]


def focus_area(boxes, w, h):
    """The square around the places the camera focused on, as [x, y, side]; for points spread widely, around the middle one."""
    if not boxes:
        return None
    x, y = sorted(b[0] for b in boxes), sorted(b[1] for b in boxes)
    spread = max(max(b[0] + b[2] / 2 for b in boxes) - min(b[0] - b[2] / 2 for b in boxes),
                 max(b[1] + b[3] / 2 for b in boxes) - min(b[1] - b[3] / 2 for b in boxes))
    side = min(max(1.3 * spread, 480), 1100)
    if spread > side:                     # the middle point itself, not an empty spot between points
        cx, cy = min(((b[0], b[1]) for b in boxes), key=lambda c: abs(c[0] - x[len(x) // 2]) + abs(c[1] - y[len(y) // 2]))
    else:
        cx, cy = (x[0] + x[-1]) / 2, (y[0] + y[-1]) / 2
    return [round(min(max(c - side / 2, 0), size - side)) for c, size in ((cx, w), (cy, h))] + [int(side)]


def save(im, out, icc):
    out.parent.mkdir(parents=True, exist_ok=True)
    part = out.with_suffix(f".{os.getpid()}-{time.monotonic_ns()}.part")
    im.save(part, "JPEG", quality=88, icc_profile=icc)
    put(part, out)


def put(part, out):
    """Windows refuses to replace a file while somebody reads it; that lasts a moment."""
    for wait in (0.05, 0.1, 0.2, 0.4, 0):
        try:
            return os.replace(part, out)
        except PermissionError:
            if not wait:
                raise
            time.sleep(wait)


def make(name, file=None, cache=None):
    out = {k: (cache or CACHE) / k / f"{name}.jpg" for k in SIZES}
    if all(f.exists() for f in out.values()):
        return False
    with Image.open(file or place.jpg(name)) as im:
        icc = im.info.get("icc_profile")
        im.draft("RGB", (SIZES["view"],) * 2)
        im = ImageOps.exif_transpose(im).convert("RGB")
        for kind, size in SIZES.items():
            im.thumbnail((size, size), Image.Resampling.LANCZOS)
            save(im, out[kind], icc)
    return True


def face(file, box, out):
    """A square with somebody's face, from a screen-size copy. box: shares of the frame."""
    with Image.open(file) as im:
        w, h = im.size
        x, y, side = (box[0] + box[2]) / 2 * w, (box[1] + box[3]) / 2 * h, min(1.25 * (box[3] - box[1]) * h, w, h)
        x, y = min(max(x - side / 2, 0), w - side), min(max(y - side / 2, 0), h - side)
        save(im.convert("RGB").resize((112, 112), Image.Resampling.LANCZOS, (x, y, x + side, y + side)), out, None)


def reduced(file, cache=None):
    """The screen-size copy of a joined picture; made again when the picture is newer."""
    out = (cache or CACHE) / "joined" / file.name
    if not out.exists() or out.stat().st_mtime < file.stat().st_mtime:
        with Image.open(file) as im:
            im.draft("RGB", (SIZES["view"],) * 2)
            im = im.convert("RGB")
            im.thumbnail((SIZES["view"],) * 2, Image.Resampling.LANCZOS)
            save(im, out, None)
    return out


if __name__ == "__main__":
    names = [json.loads(line)["name"] for line in open(place.DATA / "meta.jsonl", encoding="utf-8")]
    start, made = time.time(), 0
    with cf.ProcessPoolExecutor(place.hands(int(sys.argv[1]) if len(sys.argv) > 1 else 5)) as pool:
        for i, new in enumerate(pool.map(make, names, chunksize=8), 1):
            made += new
            if i % 40 == 0:
                print(i, "of", len(names), round(time.time() - start), "s", flush=True)
    print("ready", len(names), "new", made, round(time.time() - start), "s")
