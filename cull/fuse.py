"""Makes one picture out of photos that were taken to be joined: the exposures of an HDR set, the views of a panorama, and the photos of a focus stack.
Uses Hugin's own programs where they are (tools/hugin: align_image_stack, enfuse, cpfind and others), and joining.py where they are not. The photos are only read;
the pictures go to merged/hdr, merged/pano and merged/focus, with the date, the camera and the lens of the first photo.
usage: fuse.py [hdr|pano|focus] [photo ...]      all sets, or only those that contain these photos; goes on from where it stopped"""
import concurrent.futures as cf
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import time

import cv2
import numpy as np

import camera
import joining
import place
import system
from joining import marks

KINDS = ("hdr", "pano", "focus")
BIN = place.TOOLS / "hugin/app/Hugin/bin"
HUGIN = (BIN / "enblend.exe").exists()
OUT = place.HOME / "merged" if place.DATA == place.MAIN else place.DATA / "merged"
STOPS = np.linspace(-13, 2, 151)
EXPOSURES = (-1.5, 0.2, 2, 3.2)    # the versions that are fused, in stops
LUMA = np.float32([0.0722, 0.7152, 0.2126])        # blue, green, red
WIDER = 1.2                   # a panorama must show this much more than one photo; otherwise it is a photo of its own like any other
STIRRED = 0.03                # photos of a focus stack in which more than this share of the view changed are two moments, not one view
MOVED = 14                    # a place that differs this much (0-255) from what the middle exposure foretells has moved


def tool(name, *args, folder, env=None):
    r = subprocess.run([str(BIN / f"{name}.exe"), *map(str, args)], cwd=folder, capture_output=True, text=True, errors="replace",
                       env=os.environ | dict(OMP_NUM_THREADS="4") | (env or {}), **system.QUIET)
    if r.returncode:
        raise RuntimeError(f"{name}: {(r.stderr or r.stdout)[-400:]}")
    return r.stdout


def read(path):
    return cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_UNCHANGED)


def write(path, im, *how):
    cv2.imencode(path.suffix, im, list(how))[1].tofile(path)


def top(x):
    """The brightest of the three colours of every pixel."""
    b, g, r = cv2.split(x)
    return cv2.max(cv2.max(b, g), r)


def low(x):
    """The darkest of the three."""
    b, g, r = cv2.split(x)
    return cv2.min(cv2.min(b, g), r)


def middle(x):
    """The mean of the three."""
    return cv2.transform(x, np.float32([[1 / 3, 1 / 3, 1 / 3]]))


def foretell(ref, other, both):
    """What ref would look like at the exposure of other: the same order of tones, colour by colour."""
    out = np.empty_like(ref)
    for c in range(3):
        a, b = (np.cumsum(np.bincount(x[..., c][both], minlength=256)) for x in (ref, other))
        out[..., c] = np.interp(a / a[-1], b / b[-1], np.arange(256)).round().astype(np.uint8)[ref[..., c]]
    return out


def still(ref, other, both):
    """other, with everything that moved since ref put back where it was in ref. Returns also the share of the frame that moved."""
    told = foretell(ref, other, both)
    far = cv2.GaussianBlur(top(cv2.absdiff(told, other)).astype(np.float32), (0, 0), 6)
    gone = (far > MOVED) & both & ~((low(ref) > 247) & (top(other) < 250))      # where ref is burnt out it foretells nothing
    gone = cv2.dilate(cv2.morphologyEx(gone.astype(np.uint8), cv2.MORPH_OPEN, np.ones((9, 9))), np.ones((41, 41)))
    soft = cv2.GaussianBlur(gone.astype(np.float32), (0, 0), 12)[..., None]
    return (told * soft + other * (1 - soft)).round().astype(np.uint8), float(gone.mean())


def lead(order):
    """From the darkest to the brightest, but the middle one first."""
    m = len(order) // 2
    return [order[m], *order[:m], *order[m + 1:]]


def hdr_jpg(names, t):
    """From the JPGs alone, when there are no raw files."""
    light = {n: float(cv2.imdecode(np.fromfile(place.jpg(n), np.uint8), cv2.IMREAD_REDUCED_GRAYSCALE_8).mean()) for n in names}
    order = lead(sorted(names, key=light.get))
    if HUGIN:
        tool("align_image_stack", "-a", "a_", "--align-to-first", "-c", 12, *(place.jpg(n) for n in order), folder=t)
        ims = [read(t / f"a_{i:04d}.tif") for i in range(len(order))]
    else:
        ims = laid(order)
    both = np.all([im[..., 3] > 0 if im.shape[2] == 4 else np.ones(im.shape[:2], bool) for im in ims], 0)
    ref, moved = ims[0][..., :3], [0.0]
    write(t / "0.tif", ref)
    for i in range(1, len(order)):
        im, share = still(ref, ims[i][..., :3], both)
        im[~both] = foretell(ref, ims[i][..., :3], both)[~both]
        write(t / f"{i}.tif", im)
        moved.append(share)
        ims[i] = im
    if not HUGIN:
        return joining.exposures([ref, *ims[1:]]), order[0], max(moved)
    tool("enfuse", "-o", "out.tif", "--exposure-weight=1", "--saturation-weight=0.15", "--contrast-weight=0", *(f"{i}.tif" for i in range(len(order))), folder=t)
    return read(t / "out.tif")[..., :3], order[0], max(moved)


def laid(order):
    """The photos over the first of them, with a fourth channel that says where there is a picture."""
    ims = [cv2.imdecode(np.fromfile(place.jpg(n), np.uint8), cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION) for n in order]
    first = marks(cv2.cvtColor(ims[0], cv2.COLOR_BGR2GRAY))
    whole = np.full(ims[0].shape[:2], 255, np.uint8)
    out = [np.dstack([ims[0], whole])]
    for im in ims[1:]:
        H = onto(marks(cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)), first)
        out.append(np.dstack([cv2.warpPerspective(im, H, whole.shape[::-1], flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE), cv2.warpPerspective(whole, H, whole.shape[::-1], flags=cv2.INTER_NEAREST)]))
    return out


def linear(name):
    """The light that the sensor caught, 0 to 1, in the colours of the photo's own white balance."""
    import rawpy
    with rawpy.imread(str(place.raw(name))) as r:
        return r.postprocess(use_camera_wb=True, no_auto_bright=True, gamma=(1, 1), output_bps=16, user_flip=0, highlight_mode=rawpy.HighlightMode.Clip)[:, :, ::-1].astype(np.float32) / 65535


def onto(a, b):
    """The 3x3 map that lays a over b."""
    good = [x for x, y in cv2.BFMatcher().knnMatch(a[1], b[1], k=2) if x.distance < 0.7 * y.distance]
    H, ok = (None, None) if len(good) < 30 else cv2.findHomography(a[0][[m.queryIdx for m in good]], b[0][[m.trainIdx for m in good]], cv2.RANSAC, 6)
    if H is None or ok.sum() < 30:
        raise RuntimeError("the exposures cannot be laid over each other")
    return H


def look_of(light, gray):
    """How the camera turned light into its picture: the table of tones, learned from one photo and its own raw file. Only the brightness: the colours come
    from the camera's photos."""
    from sklearn.isotonic import isotonic_regression
    x, y = (cv2.GaussianBlur(cv2.resize(i, None, fx=1 / 6, fy=1 / 6, interpolation=cv2.INTER_AREA).astype(np.float32), (0, 0), 1)[::2, ::2].ravel() for i in (light, gray))
    at = np.round((np.log2(np.clip(x, 2.0 ** STOPS[0], 2.0 ** STOPS[-1])) - STOPS[0]) / (STOPS[1] - STOPS[0])).astype(int)
    n = np.bincount(at, minlength=len(STOPS))
    known = np.where(n > 30)[0]
    tones = isotonic_regression(np.array([np.median(y[at == i]) for i in known], float), sample_weight=n[known], y_min=0, y_max=255)
    lo, hi, tones = known[0], known[-1], np.interp(STOPS, STOPS[known], tones)
    tones[:lo] = tones[lo] * 2.0 ** (STOPS[:lo] - STOPS[lo])
    tones[hi:] = 255 - (255 - tones[hi]) * np.exp(-2 * (STOPS[hi:] - STOPS[hi]))
    return np.maximum.accumulate(cv2.GaussianBlur(tones[None], (0, 0), 1.5, borderType=cv2.BORDER_REPLICATE)[0])


def colours(im, names, photo, own=None):
    """im with the camera's own colours, taken from its three JPGs: for each place from those in which it is neither burnt nor black there.
    The raw files give the light; the way from their colours to the camera's is not simple for a glowing red or a blue sky."""
    f, gray = np.float32, lambda x: cv2.cvtColor(x, cv2.COLOR_BGR2GRAY)
    lab = lambda x: cv2.cvtColor(x.astype(f) / 255, cv2.COLOR_BGR2LAB)
    out, first = lab(im), marks(gray(photo))
    total, taken = np.zeros(im.shape[:2], f), np.zeros((*im.shape[:2], 2), f)
    for i, n in enumerate(names):
        x = photo
        if i:
            x = cv2.imdecode(np.fromfile(place.jpg(n), np.uint8), cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION)
            x = cv2.warpPerspective(x, onto(marks(gray(x)), first), im.shape[1::-1], flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            x, _ = still(photo, x, np.ones(im.shape[:2], bool))
        most = cv2.GaussianBlur(top(x).astype(f), (0, 0), 1.5)
        weight = np.clip((248 - most) / 20, 0, 1) * np.clip((most - 12) / 60, 0, 1)
        x = lab(x)
        taken += x[..., 1:] * (np.clip((out[..., 0] + 8) / (x[..., 0] + 8), 0.6, 1.5) * weight)[..., None]
        total += weight
    share = np.clip(total / 0.15, 0, 1)[..., None]
    rest = out[..., 1:]
    if own:                                               # burnt or black in all three: the camera's own picture has the colour of that too
        x = cv2.imdecode(np.fromfile(place.jpg(own), np.uint8), cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION)
        x = lab(cv2.warpPerspective(x, onto(marks(gray(x)), first), im.shape[1::-1], flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE))
        rest = cv2.GaussianBlur(x[..., 1:] * np.clip((out[..., :1] + 8) / (x[..., :1] + 8), 0.6, 1.5), (0, 0), 2)
    out[..., 1:] = taken / np.maximum(total, 1e-4)[..., None] * share + rest * (1 - share)
    return (np.clip(cv2.cvtColor(out, cv2.COLOR_LAB2BGR), 0, 1) * 255).round().astype(np.uint8)


def gather(names):
    """(the light of the three raw files joined, the middle one alone, its JPG, the names from the middle one on, how much moved)"""
    meta = {m["name"]: m for m in map(json.loads, open(place.DATA / "meta.jsonl", encoding="utf-8"))}
    given = {n: meta[n]["shutter"] * (meta[n]["iso"] or 100) for n in names}
    order = lead(sorted(names, key=given.get))
    photo = cv2.imdecode(np.fromfile(place.jpg(order[0]), np.uint8), cv2.IMREAD_COLOR | cv2.IMREAD_IGNORE_ORIENTATION)
    h, w = photo.shape[:2]
    shade = lambda x: (np.clip(middle(x) * 0.6 / max(1e-4, np.percentile(x[::9, ::9].mean(2), 90)), 0, 1) ** (1 / 2.2) * 255).astype(np.uint8)
    pool = cf.ThreadPoolExecutor(3)
    raws = {n: pool.submit(linear, n) for n in order}         # developing a raw file is most of the work
    pool.shutdown(wait=False)
    base = raws.pop(order[0]).result()
    first = marks(shade(base))
    frame = onto(first, marks(cv2.cvtColor(photo, cv2.COLOR_BGR2GRAY)))        # the camera trims the raw picture a little
    base = np.maximum(cv2.warpPerspective(base, frame, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE), 0)
    dim = cv2.GaussianBlur(middle(base), (0, 0), 6)
    full = cv2.GaussianBlur((top(base) > 0.92).astype(np.float32), (0, 0), 6) > 0.05                       # burnt out: it cannot tell what moved there
    weight = np.maximum(np.clip((0.95 - top(base)) / 0.15, 0, 1), 1e-4)
    total, light, moved = weight.copy(), base * weight[..., None], [0.0]
    for n in order[1:]:
        x = raws.pop(n).result()
        x = cv2.warpPerspective(x, frame @ onto(marks(shade(x)), first), (w, h), flags=cv2.INTER_CUBIC, borderValue=(-1, -1, -1))
        a, b = base[::9, ::9].mean(2), x[::9, ::9].mean(2)
        fair = (a > 0.01) & (a < 0.6) & (b > 0.01) & (b < 0.6)
        ratio = float(np.median(b[fair] / a[fair])) if fair.sum() > 500 else given[n] / given[order[0]]
        gone = ((np.abs(np.log2((cv2.GaussianBlur(middle(x) / ratio, (0, 0), 6) + 0.002) / (dim + 0.002))) > 0.35) & ~full).astype(np.uint8)
        gone = cv2.dilate(cv2.morphologyEx(gone, cv2.MORPH_OPEN, np.ones((9, 9))), np.ones((41, 41)))
        weight = np.clip((0.95 - top(x)) / 0.15, 0, 1) * (low(x) > -0.5) * max(ratio, 0.25) * (1 - cv2.GaussianBlur(gone.astype(np.float32), (0, 0), 12))
        if n == order[1]:                                 # where even the darkest one is burnt it still knows more than the others
            weight = np.maximum(weight, 0.02 * (low(x) > -0.5))
        light += np.maximum(x, 0) / ratio * weight[..., None]
        total += weight
        moved.append(float(gone.mean()))
    return light / total[..., None], base, photo, order, max(moved)


def develop(light, base, photo):
    """The light as a picture without colour: dark, middle and bright versions of it are fused (Mertens' exposure fusion), in the tones that the camera gave this photo."""
    tones = look_of(base @ LUMA, cv2.cvtColor(photo, cv2.COLOR_BGR2GRAY))
    stops = np.log2(np.maximum(light @ LUMA, 2.0 ** STOPS[0])).astype(np.float32)
    im = cv2.createMergeMertens(0, 0, 1).process([np.interp(stops + e, STOPS, tones).astype(np.float32) for e in EXPOSURES])
    lo, hi = np.percentile(im[::9, ::9], (3, 99.5))
    lo = min(lo, 0.05)                                    # black stays black, and a picture without black stays without
    im = np.clip((im - lo) / max(0.3, hi - lo) * min(0.97, hi + 0.06), 0, 1)
    return cv2.cvtColor((im * 255).round().astype(np.uint8), cv2.COLOR_GRAY2BGR)


def hdr_raw(names, own=None):
    """From the raw files, which hold far more in the dark and in the bright than the JPGs. The three are joined as light, what moved is taken from
    the middle one alone, and the picture is developed from that. The colours are the camera's."""
    light, base, photo, order, moved = gather(names)
    return colours(develop(light, base, photo), order, photo, own), order[0], moved


def hdr(names, to, own=None):
    """names: photos of one view, usually three; the one in the middle of their light leads. own: the picture that the camera made of them."""
    with tempfile.TemporaryDirectory(dir=OUT) as t:
        t = pathlib.Path(t)
        im, first, moved = hdr_raw(names, own) if all(place.raw(n) for n in names) else hdr_jpg(names, t)
        write(t / "out.jpg", upright(im, first), cv2.IMWRITE_JPEG_QUALITY, 95)
        finish(t / "out.jpg", first, to)
    return dict(moved=round(moved, 4))


def blend(parts, folder):
    """The parts into one picture without seams. enblend refuses a part that the ones before it cover almost wholly; in another order it is content.
    Hugin's own blender takes everything, but its seams show in a plain sky, so it is the last resort."""
    for order in (parts, parts[::-1], parts[::2] + parts[1::2], parts[1::2] + parts[::2]):
        try:
            return tool("enblend", "--output=out.tif", *order, folder=folder)
        except RuntimeError as e:
            if "overlap" not in str(e):
                raise
    return tool("verdandi", "--seam=blend", "--output=out.tif", *parts, folder=folder)


def trim(im):
    """Without the rows and columns at the edges in which a part of the picture is missing."""
    if im.shape[2] < 4:
        return im
    full, (y0, x0, y1, x1) = im[..., 3] == im[..., 3].max(), (0, 0, *im.shape[:2])
    while y1 - y0 > 9 and x1 - x0 > 9:
        gaps = [1 - full[y0, x0:x1].mean(), 1 - full[y1 - 1, x0:x1].mean(), 1 - full[y0:y1, x0].mean(), 1 - full[y0:y1, x1 - 1].mean()]
        worst = int(np.argmax(gaps))
        if not gaps[worst]:
            break
        y0, y1, x0, x1 = y0 + (worst == 0), y1 - (worst == 1), x0 + (worst == 2), x1 - (worst == 3)
    return im[y0:y1, x0:x1]


def side_by_side(names, t):
    """(the panorama, how many pixels its photos miss each other by)"""
    if HUGIN:
        tool("pto_gen", "-o", "p.pto", *(place.jpg(n) for n in names), folder=t)
        tool("cpfind", "--multirow", "-o", "p.pto", "p.pto", folder=t)
        tool("cpclean", "-o", "p.pto", "p.pto", folder=t)
        tool("linefind", "-o", "p.pto", "p.pto", folder=t)
        tool("autooptimiser", "-a", "-m", "-l", "-s", "-o", "p.pto", "p.pto", folder=t)
        said = tool("pano_modify", "--canvas=AUTO", "--crop=AUTO", "-o", "p.pto", "p.pto", folder=t)
        info = tool("checkpto", "p.pto", folder=t)
        tool("nona", "-m", "TIFF_m", "-o", "r", "p.pto", folder=t)
        blend([f.name for f in sorted(t.glob("r0*.tif"))], t)
        error = re.search(r"Mean error\s*:\s*([\d.]+)", info)
        return read(t / "out.tif"), float(error[1]) if error else None
    ims = [cv2.imdecode(np.fromfile(place.jpg(n), np.uint8), cv2.IMREAD_COLOR) for n in names]      # the way the camera was held
    im, error = joining.panorama(ims, joining.lens(place.jpg(names[0]), ims[0].shape[:2]))
    return im, round(error, 2)


def pano(names, to):
    with tempfile.TemporaryDirectory(dir=OUT) as t:
        t = pathlib.Path(t)
        im, error = side_by_side(names, t)
        im, one = trim(im), read(place.jpg(names[0]))
        wider = im.shape[0] * im.shape[1] / (one.shape[0] * one.shape[1])
        if wider >= WIDER:
            write(t / "out.jpg", im[..., :3], cv2.IMWRITE_JPEG_QUALITY, 95)
            finish(t / "out.jpg", names[0], to)
    return dict(size=f"{im.shape[1]}x{im.shape[0]}", wider=round(wider, 2), error=error)


def stirred(ref, im, ok):
    """The share of the view that changed between two photos focused at different places. Both are blurred first, so that being out of focus is no change."""
    small = lambda x, how=cv2.INTER_AREA: cv2.resize(x, None, fx=1 / 4, fy=1 / 4, interpolation=how)
    a, b = (cv2.GaussianBlur(small(x), (0, 0), 8) for x in (ref, im))
    ok = cv2.erode(small(ok.astype(np.uint8), cv2.INTER_NEAREST), np.ones((25, 25)), borderValue=0) > 0
    return float((np.abs(foretell(a, b, ok).astype(np.float32) - b).max(2) > 2 * MOVED)[ok].mean()) if ok.any() else 1.0


def stack(names, to):
    """Photos of one view, each sharp somewhere else, as one that is sharp in all those places: every spot comes from the photo that is sharpest there."""
    order = lead(names)
    ims = laid(order)
    ok = [im[..., 3] > 0 for im in ims]
    ims, both = [im[..., :3] for im in ims], np.all(ok, 0)
    moved = [stirred(ims[0], im, k) for im, k in zip(ims[1:], ok[1:])]
    if max(moved) > STIRRED:
        return dict(moved=round(max(moved), 4))           # people walked or something turned: joining would only smear it
    with tempfile.TemporaryDirectory(dir=OUT) as t:
        t = pathlib.Path(t)
        ims = [trim(np.dstack([im, both.astype(np.uint8)]))[..., :3].copy() for im in ims]
        for i, im in enumerate(ims if HUGIN else ()):
            write(t / f"{i}.tif", im)
        if HUGIN:
            tool("enfuse", "-o", "out.tif", "--exposure-weight=0", "--saturation-weight=0", "--contrast-weight=1", "--hard-mask", "--gray-projector=l-star", "--contrast-window-size=5",
                 *(f"{i}.tif" for i in range(len(ims))), folder=t)
        write(t / "out.jpg", upright(read(t / "out.tif")[..., :3] if HUGIN else joining.sharpest(ims), order[0]), cv2.IMWRITE_JPEG_QUALITY, 95)
        finish(t / "out.jpg", order[0], to)
    return dict(moved=round(max(moved), 4))


def upright(im, name):
    """The joining is done on the picture as the sensor saw it; turn it the way the camera was held."""
    how = {3: cv2.ROTATE_180, 6: cv2.ROTATE_90_CLOCKWISE, 8: cv2.ROTATE_90_COUNTERCLOCKWISE}
    turn = next(m["orient"] for m in map(json.loads, open(place.DATA / "meta.jsonl", encoding="utf-8")) if m["name"] == name)
    return cv2.rotate(im, how[turn]) if turn in how else im


def finish(made, first, to):
    subprocess.run([*camera.EXIFTOOL, "-q", "-overwrite_original", "-TagsFromFile", str(place.jpg(first)), "-time:all", "-Make", "-Model", "-LensModel", "-FocalLength",
                    "-FNumber", "-ISO", "-GPS:all", "-Orientation#=1", f"-Software={'Hugin' if HUGIN else 'Keepers'}", str(made)], check=False, **system.QUIET)
    to.parent.mkdir(parents=True, exist_ok=True)
    os.replace(made, to)


def sets(kind):
    """[(names, where the picture goes, the picture that the camera made itself)]"""
    if kind == "hdr":
        import decide
        photos = decide.load()
        made, by = {p["name"] for i, p in enumerate(photos) if decide.merged_in_camera(photos, i)}, {}
        for n, m in decide.hdr_sets(photos).items():
            by.setdefault(m, []).append(n)
        found = [(sorted(n for n in v if n not in made), m if m in made else None) for m, v in by.items()]
    else:
        found = [(m["photos"], None) for m in json.loads((place.DATA / "merge.json").read_text("utf-8")) if m["kind"] == kind]
    return [(v, OUT / kind / f"{v[0]}-{v[-1].split('_')[-1]}_{kind}.jpg", m) for v, m in found]


def one(job):
    kind, names, to, own = job
    start = time.time()
    try:
        r = hdr(names, to, own) if kind == "hdr" else (pano if kind == "pano" else stack)(names, to)
    except RuntimeError as e:
        return to.name, dict(failed=str(e))
    return to.name, r | dict(seconds=round(time.time() - start))


def main(kinds, only=()):
    """data/joined.json remembers what came out of every set, also of one that was not worth a picture."""
    OUT.mkdir(parents=True, exist_ok=True)
    memory = place.DATA / "joined.json"
    known = json.loads(memory.read_text("utf-8")) if memory.exists() else {}
    jobs = [(kind, v, to, m) for kind in kinds for v, to, m in sets(kind) if (set(only) & set(v) if only else known.get(to.name, {}).get("photos") != v)]
    with cf.ThreadPoolExecutor(2) as pool:
        for (kind, v, to, _), (name, r) in zip(jobs, pool.map(one, jobs)):
            print(name, r, flush=True)
            good = to.exists() and "failed" not in r and r.get("wider", WIDER) >= WIDER
            h, w = read(to).shape[:2] if good else (0, 0)
            known[name] = r | dict(kind=kind, photos=v, file=str(to) if good else None, w=w, h=h)
            memory.write_text(json.dumps(known, indent=1), "utf-8")


if __name__ == "__main__":
    kinds = [a for a in sys.argv[1:] if a in KINDS]
    main(kinds or KINDS, [a for a in sys.argv[1:] if a not in kinds])
