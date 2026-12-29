"""Step 2: scenes, main subject, focus state, near-duplicates and a suggested decision with a reason.

Only writes data/decisions.json. Never touches photos. The four decisions:
  keep    the one clear winner of its scene
  look    several really different moments passed the focus gate: wing pose, gesture and composition are judged by eye
  review  a question for the user (unclear focus, hidden head, HDR set, scene without a clear keeper)
  reject  birds: technically soft (two witnesses), or a near-duplicate of a photo that is at least as good and sharper
          anything else: only when another photo has the same frame and content and is at least as sharp and bright (align.py)
A scene is never left with rejects only, and crowds of birds without a hero are never rejected automatically.
"""
import collections
import csv
import datetime as dt
import itertools
import json
import pathlib
import re

import cv2
import numpy as np

import place

DATA = place.DATA
CALM = ("view", "portrait")   # everything but the birds
SHARP, SOFT = 1.5, 2.1        # head edge width: up to SHARP passes, from SOFT up fails
SAME_POSE = 0.80              # silhouette overlap for "same pose": sitting birds give 0.94+, wing beats 0.2-0.8
SAME_VIEW = 0.955             # visual-fingerprint similarity from which two frames show the same view
SAME_FRAMING = 0.80           # correlation of the small gray images after sliding one onto the other
FINEST = 0.75                 # edges narrower than this all look equally sharp on the full image
TURNED = 0.2                  # distance between the eyes over the face height: 0.22-0.41 facing the camera, up to 0.19 in profile
ELSEWHERE = (0.4, 2)          # a duplicate that is this much sharper in this many parts of the frame is not simply worse
LIGHT = 10                    # difference in mean brightness (0-255): photos the user called equal differ by up to 7
CLEARLY = 0.25                # a smaller difference in edge width is measurement noise, not a reason to choose
# two photos of anything but birds, laid over each other by align.py
FRAME = 0.02                  # the same frame: slid or zoomed by no more than this share
CONTENT = 0.0008              # the same content: no changed spot covers more than this share of the frame (a waving flag: 0.0009, a car driving in: 0.001)
WORSE = 0.3                   # a photo that is this much sharper (in powers of two) in a tenth of the places is not simply worse
FIGURE = 0.1                  # people and animals from this share of the frame are part of the moment; smaller ones are the crowd
FLOCK = 4                     # with this many birds in the view, their wings are part of the moment
STOPS = 0.125                 # a smaller difference in light is hardly seen
CRISP = 0.05                  # a smaller difference in sharpness where the camera focused is not seen
# what is wrong with a photo is weighed by how hard it is to repair afterwards. Everything about two photos of one view is counted in the same coin, a difference
# in light: that is what a raw file gives back most easily. (Measured on a JPG: 0.45 of it is about one stop of the camera.)
EDGE, KNEE, LOST = 1.3, 0.2, 4.0      # twice as sharp; nothing brings sharpness back, so from KNEE on, where it is seen at once, the rest costs LOST more
WHOLE = 0.5                   # sharpness of the whole frame, where the camera's focus point does not tell; beside a focus point that does, a third of it
TOP, OVER = 145, 0.7          # mean brightness (0-255) up to which more light is better; beyond it, more light costs this much
SPILT = (0.3, 3.0)            # light that is burnt out also in the raw file is gone for good: a price for having it, and for each share of the frame
MIST = 1.0                    # white that lies over the picture, 0 to 1: haze or the sun in the lens. It is not light, and only partly removed
GRAIN = 0.3                  # each level (of 256) of noise more: most of it can be removed
LEAN = 0.02                   # each degree of tilt: straightened in a second, for a little of the frame's edge
# suspects: probably thrown, but only the user decides. Two photos of about the same view
VIEW = (0.06, 0.12)           # slid by up to this share of the frame, zoomed by up to this much (natural logarithm)
CUT = (0.002, 0.015)          # the largest thing that the frame's edge cuts covers this much more of the frame; the second when somebody poses
PARKED = 0.6                  # boxes of a vehicle in two photos that overlap this much are the same one, standing still
PEEK = 0.002                  # a face at the frame's edge, at least this share of the frame, disturbs more than cut bodies
CROWD, AMONG = 12, 0.01       # with so many people cut in both photos they are the scene, and only something this much larger stands out
TIMES = 1.3                   # and is this many times larger
DULL, HAZY, DIM = 0.3, 0.6, 0.3   # softer where it was focused (powers of two); the person softer (pixels of edge width); darker (stops)
WHITE = 0.02                  # this much more of the frame burnt out, also in the raw file, in the brighter of two photos: nothing brings that back
SHUT, MORE = 0.27, 0.11       # lids this far down (blinks.py, 0 to 1), and this much further down than in the other photo of the person
ASIDE = 25                    # degrees that a head is turned, from which only its near eye is looked at
# choosing: every photo gets an answer. One is kept of each view, the later ones first: the user repeats a photo until it is right
LATER, LIKED, LIMIT = 1.0 * place.LATER, 1.0, 2.0
PRICE = dict(eyes=3.0, face=2.5, person=2.0, cut=1.5, soft=1.0, burnt=0.8, dark=0.3)       # points of the rank for each kind of flaw, the hardest to repair first
BETTER, MOSTLY = 1.0, 1.6     # points for each unit of light, or what is worth as much, that a photo is better than the others of its view; up to MOSTLY units
SKEWED = 0.05                 # points for each degree of tilt, in any photo: decides only between photos that are about as good
# birds: hundreds of frames of one moment after another. The best of each moment is kept, and no more than MANY times the root of their number
SPREAD = (0.49, 0.29, 0.36)   # how much photos of one scene differ in the sharpness of the head, in how well it is seen, and in taste
RIM = (0.50, 0.75)            # the same for the sharpness of the very rim of the eye, and how much it counts beside those three
MOMENT, FAR, MANY, EACH = 0.97, 4.0, 1.2, 0.85    # alike from this similarity on; a photo this much weaker than the best of the scene is not kept; and for each burst
UNSURE = 0.5                  # a choice by a smaller margin than this may as well have gone the other way
# landscapes: the photographer stays at a place for a long time and takes a photo now and then, each a little different. All of them are one scene, and of
# each scene the best few that differ from each other are kept: of 4 photos 2, of 16 photos 5, of 100 photos 14 (FEW times their number to the power of GROWS)
LINGER, PLACE = 1200, 0.76    # seconds from one photo of a place to the next, and how alike their fingerprints are (99.7% of the photos of other places: less)
FEW, GROWS, CLOSE, OTHER = 0.9 * place.FEW, 0.6, 0.93, 0.60      # alike from CLOSE on: one of the two is enough. Below OTHER it is another picture, and does not count against the number
PULL = 2.0                    # points of the rank that a photo loses for being just as alike as is allowed to one that is kept already
BRACKET = (3, 0.02)           # photos of one exposure bracket: seconds from one to the next, and how far the camera may have moved, as a share of the frame
SALVO = (0.2, 0.6)            # three photos taken by one press: seconds from one to the next, and stops between their exposures. A camera's HDR mode does this and leaves no mark
SURELY, STEEP = 0.7, 15       # how many times larger than its possible mistake a difference in tilt must be; and degrees from which a tilt is meant
BURNT = 0.01                  # the brighter photo does not win when it has this much more of the frame burnt out, also in the raw file


def partner(reason):
    """The photo that an explanation names."""
    m = re.search(r"(?:duplicate of|frame as|pose as|view as) ([\w-]+)", reason)
    return m and m[1]


def lines(name):
    """The rows of a file. A step that is still writing it may have left half a row at its end."""
    rows = (DATA / name).read_text("utf-8").split("\n")
    try:
        last = [json.loads(rows[-1])] if rows[-1] else []
    except ValueError:
        last = []
    return [json.loads(x) for x in rows[:-1]] + last


def seconds(text):
    whole, part = text.split(".")
    return dt.datetime.fromisoformat(whole).timestamp() + float("0." + part)


def af_boxes(meta, w, h):
    """Canon's focus boxes (measured from the frame's centre, before rotation) in upright image pixels."""
    sw, sh, out = (w, h, []) if meta["orient"] == 1 else (h, w, [])
    for x, y, bw, bh in meta.get("foc") or []:
        cx, cy = sw / 2 + x, sh / 2 - y
        if meta["orient"] == 8:
            cx, cy, bw, bh = cy, sw - cx, bh, bw
        elif meta["orient"] == 6:
            cx, cy, bw, bh = sh - cy, cx, bh, bw
        out.append((cx, cy, bw, bh))
    return out


def lids(b):
    """How far down the lids are, 0 to 1. Of a head that is turned aside only the near eye counts: the far one is half hidden behind the nose."""
    return b["shut"][b["turn"] > 0] if abs(b["turn"]) > ASIDE else sum(b["shut"]) / 2


def load():
    measured = {r["name"]: r for r in lines("measure.jsonl")}
    people = {r["name"]: r for r in lines("people.jsonl")}
    for r in lines("blinks.jsonl") if (DATA / "blinks.jsonl").exists() else []:
        for f, b in zip(people[r["name"]]["faces"], r["blinks"]):
            f["shut"] = lids(b) if b and b["sure"] > 2 else None                 # the model must be sure that it sees a face
    z = np.load(DATA / "vectors.npz")
    vector = dict(zip(z["names"].tolist(), z["vectors"]))
    with np.load(place.ours("clip/nature.npz")) as k:     # learned from public photos: is this a landscape, or nature without buildings
        nature, usual = dict(zip(z["names"].tolist(), (z["vectors"] @ k["v"] + k["b"] > 0).tolist())), k["mean"]
    taste, seen, liked, shows = {}, {}, {}, {}
    if (DATA / "taste.npz").exists():
        t = np.load(DATA / "taste.npz")
        taste = dict(zip(t["names"].tolist(), t["taste"].tolist()))
    if (DATA / "tree.npz").exists():
        t = np.load(DATA / "tree.npz")
        liked = dict(zip(t["names"].tolist(), t["tree"].tolist()))
    if (DATA / "embed_siglip.npz").exists():              # what the photo shows, compared with the average photo of the collection
        e = np.load(DATA / "embed_siglip.npz")
        v = e["whole"][:, 1].astype(np.float32)
        # the same beside the average of many public photos: in a folder that holds one place alone, its own average hides how alike the photos are
        w = v / np.linalg.norm(v, axis=1, keepdims=True) - usual
        shows = dict(zip(e["names"].tolist(), w / np.linalg.norm(w, axis=1, keepdims=True)))
        v -= v.mean(0)
        seen = dict(zip(e["names"].tolist(), v / (np.linalg.norm(v, axis=1, keepdims=True) + 1e-6)))
    lost = json.loads((DATA / "burnt.json").read_text("utf-8")) if (DATA / "burnt.json").exists() else {}
    front = {r["name"]: r["front"] for r in lines("depth.jsonl")} if (DATA / "depth.jsonl").exists() else {}
    turn = {r["name"]: (r["turn"], max(r["unsure"], 0.3)) for r in lines("horizon.jsonl")} if (DATA / "horizon.jsonl").exists() else {}
    photos = []
    for m in lines("meta.jsonl"):
        n = m["name"]
        if n not in measured or n not in people:
            continue
        p = measured[n] | people[n] | dict(t=seconds(m["time"]), cr3=m["cr3"], meta=m, vec=vector[n], taste=taste.get(n, 0.0), liked=liked.get(n, 0.0), seen=seen.get(n, vector[n]), front=front.get(n), lost=lost.get(n), turn=turn.get(n), shows=shows.get(n, vector[n]))
        p["nature"] = nature[n] and not any(s["conf"] >= 0.5 and centre(s)[1] >= 0.18 * max(p["w"], p["h"]) for s in p["subjects"])      # somebody walks in it: about them
        th = np.array(p.pop("thumb"), np.float32).reshape((43, 64) if p["w"] > p["h"] else (64, 43))
        p["thumb"] = (th - th.mean()) / (th.std() + 1e-6)
        p["af"] = af_boxes(m, p["w"], p["h"])
        for s in p["subjects"]:
            s["mask"] = np.unpackbits(np.frombuffer(bytes.fromhex(s["shape"]), np.uint8)).astype(bool)
        photos.append(p)
    return photos


def corr(a, b):
    return float((a["thumb"] * b["thumb"]).mean()) if a["thumb"].shape == b["thumb"].shape else 0.0


def framing(a, b):
    """(correlation, shift as a share of the frame) after sliding one small gray image onto the other."""
    if a["thumb"].shape != b["thumb"].shape:
        return 0.0, 1.0
    h, w = a["thumb"].shape
    best = (0.0, 1.0)
    (dx, dy), _ = cv2.phaseCorrelate(a["thumb"], b["thumb"], cv2.createHanningWindow((w, h), cv2.CV_32F))
    for dx, dy in ((0.0, 0.0), (dx, dy)):
        if abs(dx) > w / 3 or abs(dy) > h / 3:
            continue
        m = np.float32([[1, 0, -dx], [0, 1, -dy]])
        moved = cv2.warpAffine(b["thumb"], m, (w, h), flags=cv2.INTER_LINEAR)
        x, y = int(np.ceil(abs(dx))) + 1, int(np.ceil(abs(dy))) + 1
        c = np.corrcoef(a["thumb"][y:h - y, x:w - x].ravel(), moved[y:h - y, x:w - x].ravel())[0, 1]
        best = max(best, (float(c), float(max(abs(dx) / w, abs(dy) / h))))
    return best


def same_framing(a, b):
    zoom = (a["meta"].get("focal") or 1) / (b["meta"].get("focal") or 1)
    c, shift = framing(a, b)
    return 0.89 < zoom < 1.12 and c >= SAME_FRAMING and shift <= 0.12


def overlap(a, b):
    return (a["mask"] & b["mask"]).sum() / max(1, (a["mask"] | b["mask"]).sum())


def arrangement(p):
    """Where the other prominent animals and people stand relative to the main one, in frame widths."""
    c, _ = centre(p["main"])
    return [(s["cls"], (centre(s)[0] - c) / p["w"]) for s in p["subjects"]
            if s is not p["main"] and centre(s)[1] >= 0.10 * max(p["w"], p["h"])]


def same_arrangement(a, b):
    """Every prominent companion in one photo has a counterpart in the other, unless it is cut by the frame's edge."""
    aa, bb = arrangement(a), arrangement(b)
    missing = sum(not any(k == k2 and np.hypot(*(o - o2)) < 0.07 for k2, o2 in bb) for k, o in aa) \
        + sum(not any(k == k2 and np.hypot(*(o - o2)) < 0.07 for k2, o2 in aa) for k, o in bb)
    return missing <= max(1, (len(aa) + len(bb)) // 4) if len(aa) + len(bb) > 3 else missing == 0


def merged_in_camera(photos, i):
    """An HDR picture that the camera made itself: a JPG without a raw file, made of the three photos before it, whose first one gave it its time."""
    p, before = photos[i], photos[max(0, i - 3):i]
    return not p["cr3"] and len(before) == 3 and abs(before[0]["t"] - p["t"]) < 0.001 and (p["meta"].get("merged") or all(q["cr3"] for q in before))


def light_of(p):
    """The exposure in stops: how much light the photo was given. What a photo does not tell, as with an old lens or after an edit, counts as the same for all."""
    m = p["meta"]
    return float(np.log2(m["shutter"] * (m["iso"] or 100) / (m["f"] or 1) ** 2))


def bracketed(photos, i):
    """The photos from the i-th on that the camera took of one view with different exposures, for the user to join; [] when they are not that."""
    out = []
    for p in photos[i:i + 9]:
        m, first = p["meta"], photos[i]
        if m.get("bracket") is None or out and (abs(p["t"] - out[-1]["t"]) > BRACKET[0] or m["focal"] != first["meta"]["focal"] or p["w"] != first["w"]
                                                or any(abs(light_of(p) - light_of(q)) < 0.25 for q in out) or framing(first, p)[1] > BRACKET[1]):
            break
        out.append(p)
    lights = [light_of(p) for p in out]
    return out if len(out) >= 3 and max(lights) - min(lights) >= 1 and any(p["meta"]["bracket"] for p in out) else []


def salvo(photos, i):
    """The three exposures that a camera's HDR mode took from the i-th on, when the picture that it made of them is not there; [] otherwise. An ordinary burst
    follows the light, but never by so much within a blink."""
    out = photos[i:i + 3]
    if len(out) < 3 or any(abs(b["t"] - a["t"]) > SALVO[0] for a, b in zip(out, out[1:])) or any(p["meta"]["focal"] != out[0]["meta"]["focal"] or p["w"] != out[0]["w"] for p in out):
        return []
    lights = sorted(light_of(p) for p in out)
    return out if min(lights[1] - lights[0], lights[2] - lights[1]) >= SALVO[1] and all(framing(out[0], p)[1] <= BRACKET[1] for p in out[1:]) else []


def hdr_sets(photos):
    """{photo: the one that its set is named after}. That is the picture that the camera made of the others, and without one the photo with the middle exposure."""
    sets, i = {}, 0
    for i, p in enumerate(photos):
        if merged_in_camera(photos, i):
            sets |= {q["name"]: p["name"] for q in photos[i - 3:i + 1]}
    for i, p in enumerate(photos):
        if p["name"] not in sets and (found := bracketed(photos, i) if p["meta"].get("bracket") is not None else salvo(photos, i)):
            middle = sorted(found, key=light_of)[len(found) // 2]
            sets |= {q["name"]: middle["name"] for q in found}
    return sets


def improved(joined, hdr):
    """The camera's own HDR pictures of which fuse.py made one from the same exposures. A set without such a picture is named after one of its exposures, and that one stays."""
    made = [j for j in joined if j["kind"] == "hdr" and j["file"]]
    return {hdr[n] for j in made for n in j["photos"] if n in hdr} - {n for j in made for n in j["photos"]}


def scenes(photos, hdr):
    if "scene" in photos[0]["meta"]:                      # a public collection that says itself which photos belong together
        return [list(g) for _, g in itertools.groupby(photos, key=lambda p: p["meta"]["scene"])]
    groups = [[photos[0]]]
    for a, b in zip(photos, photos[1:]):
        gap, sim = abs(b["t"] - a["t"]), float(a["vec"] @ b["vec"])
        same = (hdr.get(a["name"]) is not None and hdr.get(a["name"]) == hdr.get(b["name"])) or gap <= 1 \
            or (gap <= 6 and (corr(a, b) >= 0.6 or sim >= 0.90)) or (gap <= 60 and sim >= 0.93)
        groups[-1].append(b) if same else groups.append([b])
    return places(groups)


def places(groups):
    """Joins scenes of one landscape, one after the other, that are only minutes apart."""
    out = [groups[0]]
    for g in groups[1:]:
        here, now = ([p["vec"] for p in x if p["nature"]] for x in (out[-1][-12:], g))
        same = here and now and g[0]["t"] - out[-1][-1]["t"] <= LINGER and float(np.max(np.stack(here) @ np.stack(now).T)) >= PLACE
        out[-1].extend(g) if same else out.append(g)
    return out


def centre(s):
    x0, y0, x1, y1 = s["box"]
    return np.array([(x0 + x1) / 2, (y0 + y1) / 2]), max(x1 - x0, y1 - y0)


def aim(p, s):
    """How likely this is what the photographer aimed at. Sharpness is deliberately left out."""
    c, side = centre(s)
    diag = np.hypot(p["w"], p["h"])
    x0, y0, x1, y1 = s["box"]
    near = 0.0
    for ax, ay, *_ in p["af"]:
        off = np.hypot(max(x0 - ax, 0, ax - x1), max(y0 - ay, 0, ay - y1))
        near = max(near, np.exp(-off / (0.05 * diag)))
    s["near"] = round(float(near), 3)
    size = min(1.0, np.sqrt(s["area"] / (p["w"] * p["h"])) / 0.35)
    middle = 1 - np.hypot(*(c - (p["w"] / 2, p["h"] / 2))) / (diag / 2)
    return 2 * near + size + 0.5 * middle


def pick_subjects(group):
    """Follow each subject through the scene so the main one does not jump between frames, then mark it."""
    tracks, last = collections.defaultdict(float), []
    fresh = 0
    for i, p in enumerate(group):
        live = [s for s in p["subjects"] if centre(s)[1] >= 0.05 * max(p["w"], p["h"])]
        pairs = []
        for a, s in enumerate(live):
            c, side = centre(s)
            for b, (c2, side2, cls, _) in enumerate(last):
                if cls == s["cls"] and 0.55 < side / side2 < 1.8:
                    pairs.append((np.hypot(*(c - c2)) / side, a, b))
        used_a, used_b = set(), set()
        for d, a, b in sorted(pairs):
            if d < 0.8 and a not in used_a and b not in used_b and p["t"] - group[i - 1]["t"] < 3:
                live[a]["track"] = last[b][3]
                used_a.add(a), used_b.add(b)
        for s in live:
            if "track" not in s:
                s["track"], fresh = fresh, fresh + 1
            s["aim"] = aim(p, s)
            tracks[s["track"]] += s["aim"]
        last = [(*centre(s), s["cls"], s["track"]) for s in live]
    for p in group:
        live = [s for s in p["subjects"] if "track" in s]
        # duration counts for something (0.7), the frame's own evidence for more
        p["main"] = max(live, key=lambda s: s["aim"] + 0.7 * tracks[s["track"]] / (len(group) * 3.5), default=None)


def hero(p):
    """An animal that carries the photo: large, or clearly the one the focus box was put on."""
    m = p["main"]
    if m is None or m["cls"] == "person":
        return False
    side = centre(m)[1] / max(p["w"], p["h"])
    return side >= 0.18 or (side >= 0.07 and m["near"] >= 0.6)


def face_of(p):
    """The face of the person the photo is about, not of somebody else in the frame."""
    m = p["main"]
    if m is None or m["cls"] != "person":
        return None
    x0, y0, x1, y1 = m["box"]
    mine = [f for f in p["faces"] if f["score"] >= 0.6 and x0 <= (f["box"][0] + f["box"][2]) / 2 <= x1 and y0 - 50 <= (f["box"][1] + f["box"][3]) / 2 <= y1
            and (f["score"] >= 0.7 or not eyes(f)["turned"])]       # a weak find in profile is mostly the back of a head
    return max(mine, key=lambda f: f["box"][3] - f["box"][1], default=None)


def eyes(face):
    """The eyes that can be trusted, and the edge width at the sharper one. In a turned face the far eye's point falls on the
    outline of the nose or on the background, so only the near eye counts."""
    x0, y0, x1, y1 = face["box"]
    at = [(x - x0) / max(1, x1 - x0) for x, _ in face["eyes"]]
    gap = float(np.hypot(*np.subtract(*face["eyes"])))
    turned = gap < TURNED * (y1 - y0)
    good = [0, 1] if not turned and 0.13 <= min(at) and max(at) <= 0.87 else [int(np.argmin(np.abs(np.array(at) - 0.5)))]
    sig = [face["sig"][i] for i in good if face["sig"][i] is not None]
    return dict(points=[face["eyes"][i] for i in good], sig=min(sig) if sig else None, turned=turned, gap=gap)


def posed(p):
    """A person photographed inside a wider view: the focus box was put on them and the eyes are large enough to measure."""
    f = face_of(p)
    return p["type"] == "view" and f is not None and p["main"].get("near", 0) >= 0.5 and not eyes(f)["turned"] and eyes(f)["gap"] >= 40


def kind(p):
    m, k, h = p["main"], p["kinds"], p["h"]
    face = face_of(p)
    if face and face["box"][3] - face["box"][1] >= 0.06 * h and m["box"][3] - m["box"][1] >= 0.3 * h:
        return "portrait"
    birds = len(p["birds"])
    if hero(p):
        return "bird"
    if birds >= 4 and k["chaos"] + k["flock"] + k["bird"] >= 0.5:  # not a building with birds behind it
        return "chaos" if birds >= 12 and k["chaos"] >= k["flock"] else "flock"
    return "view"


def frame_sigma(p):
    """Sharpness of the sharper half of the textured parts of the frame: the plane that is in focus."""
    g = sorted(v for v in p["grid"] if v is not None)
    return float(np.median(g[:max(1, len(g) // 2)])) if g else None


def focus(p):
    """(state, edge width used for ranking, why). States: sharp, borderline, soft, unknown."""
    m, k = p["main"], p["type"]
    if k == "portrait" or posed(p):       # with a person, the eyes decide; the rest of the frame is only the second witness
        e, body = eyes(face_of(p)), frame_sigma(p)
        s = e["sig"]
        if s is None:
            return "unknown", None, "too little detail to measure"
        if s <= SHARP:
            return "sharp", s, "eyes sharp"
        if k == "portrait" and not e["turned"] and s >= SOFT and (body is None or body >= 1.8):
            return "soft", s, "everything soft"
        return "borderline", s, "eyes not sharp"
    elif k == "bird":
        if m.get("eye_conf", 0) < 0.6:
            return "headless" if m["sig"] is not None and m["sig"] < SOFT else "soft", m["sig"], "head not visible"
        s, body = m.get("head"), m["sig"]
        rank = m.get("head_tight") or s
        if s is None:
            return "unknown", body, "head too plain to measure"
        if s <= SHARP:
            return "sharp", rank, "head sharp"
        if s >= SOFT and (body is None or body >= 1.6):  # two witnesses for a technical failure
            return "soft", rank, "head and body soft"
        return "borderline", rank, "head sharpness unclear"
    else:
        s = body = frame_sigma(p)
    if s is None:
        return "unknown", None, "too little detail to measure"
    if s <= SHARP + (0.3 if k == "view" and p["meta"]["shutter"] > 1 / 30 else 0):
        return "sharp", s, "frame sharp"
    if s >= SOFT and (body is None or body >= 1.8):
        return "soft", s, "everything soft"
    return "borderline", s, "sharpness unclear"


def score(p):
    """0-1. Automatic part only: wing pose, gesture and expression are judged by eye among the finalists."""
    state, s, _ = p["focus"]
    f = {"sharp": 1.0, "unknown": 0.6, "borderline": 0.55, "headless": 0.35, "soft": 0.0}[state]
    if state == "sharp" and s is not None:
        f -= 0.15 * np.clip((s - 0.9) / 0.6, 0, 1)
    comp, m = 1.0, p["main"]
    if m is not None and p["type"] in ("bird", "portrait"):
        comp -= 0.35 * (m["cut"][1]) + 0.2 * (m["cut"][0] or m["cut"][2]) * (p["type"] == "bird")
        (cx, _), side = centre(m)
        comp -= 0.2 * max(0.0, abs(cx / p["w"] - 0.5) - 0.3) / 0.2
        if m.get("beak") and m.get("eye_conf", 0) >= 0.6:  # room in the direction of the gaze
            ahead = p["w"] - m["beak"][0] if m["beak"][0] > m["eye"][0] else m["beak"][0]
            comp -= 0.2 * max(0.0, 0.15 - ahead / p["w"]) / 0.15
    if p["type"] == "chaos":  # empty parts of the frame weaken a chaos shot
        cells = {(int(3.999 * (b[0] + b[2]) / 2 / p["w"]), int(2.999 * (b[1] + b[3]) / 2 / p["h"])) for b in p["birds"]}
        comp -= 0.5 * (1 - len(cells) / 12)
    comp -= min(0.3, 4 * max(0, p["clip_hi"] - 0.01))
    moment = 0.7
    if p["type"] == "portrait":
        face = face_of(p)
        moment = 0.3 if not eyes(face)["turned"] and min(face["open"]) < p["blink"] else 0.8
    elif m is not None and p["type"] == "bird":
        moment = 0.8 if m.get("eye_conf", 0) >= 0.6 else 0.4
    return float(0.35 * f + 0.35 * moment + 0.30 * np.clip(comp, 0, 1))


def twins(a, b):
    """Same angle, same framing and no real change in the subject."""
    if a["type"] != b["type"] or a["w"] != b["w"]:
        return False
    sim = float(a["vec"] @ b["vec"])
    if a["type"] == "portrait":
        fa, fb = np.array(face_of(a)["box"]), np.array(face_of(b)["box"])
        ha, hb = fa[3] - fa[1], fb[3] - fb[1]
        return bool(sim >= 0.94 and 0.85 < ha / hb < 1.18 and np.abs(fa[:2] - fb[:2]).max() < 1.5 * ha
                    and overlap(a["main"], b["main"]) >= 0.85)
    ma, mb = a["main"], b["main"]
    if a["type"] == "bird":
        if len(a["birds"]) >= 12 and centre(ma)[1] < 0.18 * max(a["w"], a["h"]):
            return False  # a small hero in a crowd: the rest of the birds are part of the moment too
        ca, sa = centre(ma)
        cb, sb = centre(mb)
        return bool(ma["track"] == mb["track"] and same_arrangement(a, b) and overlap(ma, mb) >= SAME_POSE and 0.8 < sa / sb < 1.25 and np.hypot(*(ca - cb)) < 0.25 * a["w"])
    if a["type"] in ("chaos", "flock"):
        return False
    return sim >= SAME_VIEW and same_framing(a, b)


def close_call(p, twin):
    """Between near-identical portraits only a clear difference in sharpness or closed eyes decides automatically."""
    s, t = p["focus"][1], twin["focus"][1]
    if all(q["focus"][0] == "sharp" and (q["type"] == "portrait" or posed(q)) for q in (p, twin)):
        return p["score"] > twin["score"] - 0.1           # the eyes are sharp in both: now only the expression counts
    return p["focus"][0] == twin["focus"][0] and s is not None and t is not None and max(s, FINEST) - max(t, FINEST) < CLEARLY and p["score"] > twin["score"] - 0.1


def advantage(p, twin):
    """What a near-duplicate has that the better one lacks: sharpness in another place, or another exposure. None: nothing."""
    a, b = (np.array([np.nan if v is None else max(v, FINEST) for v in x["grid"]], float) for x in (p, twin))
    margin, places = ELSEWHERE
    # with a person the eyes have already decided: a sharper background is no advantage
    if p["type"] != "portrait" and not posed(p) and a.shape == b.shape and ((a < 1.6) & (b > a + margin)).sum() >= places:
        return "sharper in other places"
    if abs(p["luma"] - twin["luma"]) > LIGHT:
        return "exposed differently"
    return None


def turned_round(c):
    """The same comparison, in favour of the other photo."""
    return c and c | dict(zoom=1 / c["zoom"], shift=[-s / c["zoom"] for s in c["shift"]], sharp=-c["sharp"], p10=-c["p90"], p90=-c["p10"], ev=-c["ev"], focus=-c.get("focus", 0.0),
                    turn=-c.get("turn", 0.0), veil=-c.get("veil", 0.0), grain=-c.get("grain", 0.0))


def levels(group):
    """Sharpens p["turn"], (degrees from level, how unsure), with the other photos of the same view. How far two of them are turned against each other is known
    exactly, so each one also tells about the rest; the mistakes of the model are alike in all, so many of them are not much surer than the best one."""
    known = {p["name"]: p["turn"] for p in group if p.get("turn")}
    for p in group:
        said = [known[p["name"]]] if p["name"] in known else []
        for n, c in p.get("pairs", {}).items():
            if n in known and c is not None and "turn" in c and max(map(abs, c["shift"])) <= VIEW[0] and abs(np.log(c["zoom"])) <= VIEW[1]:
                said.append((known[n][0] + c["turn"], known[n][1]))
        if len(said) > 1:
            t, u = np.array(said).T
            p["turn"] = (float(np.average(t, weights=u ** -2)), float(u.min()))


def straighter(p, q):
    """How many degrees nearer to level p is than q, a photo of the same view; 0 when it is not sure which one is. A photo that is turned on purpose is turned
    by more than STEEP."""
    if not p.get("turn") or not q.get("turn"):
        return 0.0
    a, b, unsure = p["turn"][0], q["turn"][0], max(p["turn"][1], q["turn"][1])
    # both off by the same mistake: the answer only changes when that is larger than the middle between the two
    return float(abs(b) - abs(a)) if abs(a + b) / 2 > unsure * SURELY and max(abs(a), abs(b)) < STEEP else 0.0


def same_frame(c):
    """The same frame with the same content in it. c: a comparison by align.py, or None when the two could not be laid over each other."""
    return c is not None and "ev" in c and max(map(abs, c["shift"])) <= FRAME and abs(np.log(c["zoom"])) <= FRAME and c["blob"] <= CONTENT \
        and not any(moved(m) for m in c["movers"])


def moved(m):
    """A person or an animal that is not where it was, or not as it was: another moment. m: [size, overlap, changed share].
    Two photos of one place are often outlined differently, so a small overlap alone proves nothing."""
    size, same, changed = m
    return size >= FIGURE and (changed > 0.2 or same < 0.5 and changed > 0.04)


def lit(p, q, c):
    """How much better the light of p is than that of q: more light, but not what a veil of haze adds, and not beyond TOP."""
    white, over = c.get("veil", 0.0), p if c.get("veil", 0.0) > 0 else q
    level = (over["luma"] / 255) ** 2.2
    ev = c["ev"] - np.sign(white) * np.log2(level / max(level - abs(white), 0.2 * level)) / 2.2
    middle, top = (np.log2(p["luma"] + 3) + np.log2(q["luma"] + 3)) / 2, np.log2(TOP + 3)
    worth = lambda x: min(x, top) - OVER * max(0.0, x - top)
    return float(worth(middle + ev / 2) - worth(middle - ev / 2))


def burnt(p, q):
    """How much more of the frame is burnt out in p than in q. The raw files know that; a JPG shows white also where the raw file still has a picture."""
    a, b = p.get("lost"), q.get("lost")
    return p["clip_hi"] - q["clip_hi"] if a is None or b is None else a - b


def spilt(p, q):
    """What the light costs that is gone for good in p and not in q."""
    more = burnt(p, q)
    return float(np.sign(more) * (SPILT[0] + SPILT[1] * min(0.3, abs(more)))) if abs(more) > BURNT else 0.0


def dear(x):
    """The price of a difference in sharpness."""
    return float(EDGE * x + np.sign(x) * LOST * max(0.0, abs(x) - KNEE))


def versus(p, q):
    """(how much better p is than q in the same frame, in what). Everything is weighed together, each thing by how hard it is to repair afterwards: a little
    light is worth a little sharpness, but no light makes up for a photo that is out of focus."""
    c = p["pairs"][q["name"]]
    known, whole = abs(c.get("focus", 0.0)) > CRISP, c["sharp"] + c["p10"] + c["p90"]
    parts = {"sharper in focus": dear(c["focus"]) if known else 0.0, "sharper": WHOLE * whole / 3 if known else dear(whole / 3) * WHOLE * 3 / EDGE,
             "better exposed" if abs(c["ev"]) > STOPS else "a little brighter": lit(p, q, c) - spilt(p, q), "clearer": -MIST * c.get("veil", 0.0), "less noisy": -GRAIN * c.get("grain", 0.0), "straighter": LEAN * straighter(p, q)}
    total = sum(parts.values())
    return total, "just as good" if abs(total) <= 0.05 else max(parts, key=lambda k: parts[k] * np.sign(total))


def covers(q, p):
    """q can stand in for p: the same frame, and nothing in p is clearly better."""
    c = q.get("pairs", {}).get(p["name"])
    return same_frame(c) and c["p10"] >= -WORSE and (versus(q, p)[0] > -0.05)


def decide_calm(group, hdr):
    """Scenes without birds. Only what is surely not needed is rejected: a photo that another one of the scene covers."""
    out, leaders = {}, []
    alike = {p["name"]: [q for q in group if q is not p and same_frame(p.get("pairs", {}).get(q["name"]))] for p in group}
    wins = {p["name"]: sum(np.sign(round(versus(p, q)[0], 2)) for q in alike[p["name"]]) for p in group}
    for p in sorted(group, key=lambda p: (-wins[p["name"]], -round(p.get("rank", p["score"]), 2), p["name"])):
        n, (state, _, why) = p["name"], p["focus"]
        twin = next((q for q in leaders if covers(q, p)), None)
        person = p["type"] == "portrait" or posed(p) or p["main"] is not None and p["main"]["cls"] == "person" and centre(p["main"])[1] >= 0.18 * max(p["w"], p["h"])
        if n in hdr:
            out[n] = ("review", f"HDR set of {hdr[n]}: one decision for all four")
        elif twin and person:
            out[n] = ("look", f"same frame as {twin['name']}: expression decides")
        elif twin and max(len(p["birds"]), len(twin["birds"])) >= FLOCK:
            out[n] = ("look", f"same frame as {twin['name']}: the birds differ")
        elif twin and p.get("merge"):
            out[n] = ("look", "may be merged with other photos of the scene")
        elif twin:
            out[n] = ("reject", f"near-duplicate of {twin['name']}, which is {versus(twin, p)[1]}")
        else:                                             # a wholly soft view is a question too: lights may be blurred on purpose
            leaders.append(p)
            out[n] = ("look", why) if state == "sharp" else ("review", why)
    return out


def decide(group, hdr):
    """{name: (decision, reason)} for one scene."""
    calm = [p for p in group if p["type"] in CALM]
    birds = [p for p in group if p["type"] not in CALM]
    out = (decide_calm(calm, hdr) if calm else {}) | (decide_birds(birds, hdr) if birds else {})
    looks = [n for n, (d, _) in out.items() if d == "look"]
    if len(looks) == 1 and next(p for p in group if p["name"] == looks[0])["focus"][0] == "sharp":
        out[looks[0]] = ("keep", out[looks[0]][1] + (", only photo of its scene" if len(group) == 1 else ", best of the scene"))
    if all(d == "reject" for d, _ in out.values()):
        best = min(group, key=lambda p: (p["focus"][0] == "soft", p["focus"][1] if p["focus"][1] is not None else 9))
        out[best["name"]] = ("review", "best of a scene with no sharp photo")
    return out


def decide_birds(group, hdr):
    out, leaders = {}, []
    # "rank" is the taste learned from the user's choices (learn.py); without it the fixed score decides
    order = sorted(group, key=lambda p: ("rank" in p and p["focus"][0] == "soft", -round(p.get("rank", p["score"]), 2),
                                         p["focus"][1] if p["focus"][1] is not None else 9))
    for p in order:
        n, (state, _, why) = p["name"], p["focus"]
        crowd = p["type"] in ("chaos", "flock")
        if n in hdr:
            out[n] = ("review", f"HDR set of {hdr[n]}: one decision for all four")
            continue
        alike = [q for q in leaders if twins(p, q)]
        twin = next((q for q in alike if not advantage(p, q)), alike[0] if alike else None)
        if state == "borderline" and posed(p) and not (twin and posed(twin) and twin["focus"][0] == "sharp"):
            twin = None                                   # soft eyes lose only to sharp eyes; perhaps it was never about this person
        extra = advantage(p, twin) if twin and state != "soft" else None
        person = p["main"] is not None and p["main"]["cls"] == "person" and centre(p["main"])[1] >= 0.18 * max(p["w"], p["h"])
        if twin and (p["type"] == "portrait" or person) and close_call(p, twin):
            out[n] = ("look", f"same pose as {twin['name']} and as sharp: expression decides")
        elif p.get("merge") and (twin or state == "soft"):
            out[n] = ("look", "may be merged with other photos of the scene")  # focused elsewhere is not a failure there
        elif extra:
            leaders.append(p)
            out[n] = ("look", f"same view as {twin['name']} but {extra}")
        elif twin:
            out[n] = ("reject", f"near-duplicate of {twin['name']}, which is sharper or better framed")
        elif state == "soft" and not crowd:
            out[n] = ("reject", why)
        else:
            leaders.append(p)
            # a hidden head may still be a great wing beat, so it is judged by eye and never thrown out by rule
            out[n] = ("look", why) if state in ("sharp", "headless") or crowd else ("review", why)
    return out


def prepared():
    """All photos with their scene, subject, type, focus and score; everything short of the decisions."""
    photos = load()
    hdr = hdr_sets(photos)
    opens = [min(p["faces"][0]["open"]) for p in photos if p["faces"] and p["faces"][0]["box"][3] - p["faces"][0]["box"][1] > 250]
    blink = 0.55 * float(np.median(opens)) if opens else 0.0
    groups = scenes(photos, hdr)
    merges = json.loads((DATA / "merge.json").read_text("utf-8")) if (DATA / "merge.json").exists() else []
    joined = json.loads((DATA / "joined.json").read_text("utf-8")).values() if (DATA / "joined.json").exists() else []
    # joined, and hardly wider than one photo; or not one view at all, because something moved: photos like any others
    narrow = [j["photos"] for j in joined if j["kind"] in ("pano", "focus") and "failed" not in j and not j["file"]]
    merged = {n for m in merges if m["photos"] not in narrow for n in m["photos"]}
    better = improved(joined, hdr)
    pairs = collections.defaultdict(dict)
    for r in lines("pairs.jsonl") if (DATA / "pairs.jsonl").exists() else []:
        if r["same"] and not 0.2 < r["same"]["zoom"] < 5:                        # points that agree by chance, not the same view
            r["same"] = None
        pairs[r["a"]][r["b"]], pairs[r["b"]][r["a"]] = r["same"], turned_round(r["same"])
    things = {r["name"]: r["things"] for r in lines("things.jsonl")} if (DATA / "things.jsonl").exists() else {}
    faint = {r["name"]: r["things"] for r in lines("faint.jsonl")} if (DATA / "faint.jsonl").exists() else {}
    for p in photos:
        p["things"], p["faint"] = things.get(p["name"], []), faint.get(p["name"], [])
        p["merge"], p["pairs"] = p["name"] in merged, pairs[p["name"]]
        p["own"] = p["name"] in better                    # the camera's own HDR picture, where fuse.py made one from the same three
    for group in groups:
        pick_subjects(group)
        levels(group)
        for p in group:
            p["type"], p["blink"] = kind(p), blink
        for p in group:
            p["focus"] = focus(p)
            p["score"] = score(p)
    return photos, groups, hdr


def peeks(p):
    """The largest face of a stranger at the frame's edge, as a share of the frame."""
    mine = face_of(p) if p["type"] == "portrait" or posed(p) else None
    size = 0.0
    for f in p["faces"]:
        x0, y0, x1, y1 = (v / s for v, s in zip(f["box"], (p["w"], p["h"], p["w"], p["h"])))
        if f is not mine and f["score"] >= 0.65 and min(x0, y0, 1 - x1, 1 - y1) < 0.015:
            size = max(size, (x1 - x0) * (y1 - y0))
    return size if size >= PEEK else 0.0


def crowd(p):
    return sum(t[0] == "person" and any(t[4]) for t in p.get("things", [])) >= CROWD


def stands_in_both(t, q, c):
    """A thing of one photo that the edge cuts in the other photo as well, at the same place of the view: parked, so no difference between them."""
    dx, dy = c["shift"]
    x0, x1 = ((x - 0.5 - dx) / c["zoom"] + 0.5 for x in (t[2][0], t[2][2]))
    y0, y1 = ((y - 0.5 - dy) / c["zoom"] + 0.5 for y in (t[2][1], t[2][3]))
    for u in q.get("things", []):
        a, b, e, f = u[2]
        both = max(0, min(x1, e) - max(x0, a)) * max(0, min(y1, f) - max(y0, b))
        if u[0] == t[0] != "person" and any(u[4]) and both > PARKED * ((x1 - x0) * (y1 - y0) + (e - a) * (f - b) - both):
            return True
    return False


def disturbs(p, faint=False, but=None):
    """The largest person or vehicle that the frame's edge cuts, as a share of the frame. The one the photo is about does not count.
    faint: also what was only found in a brightened copy, which is enough to doubt a photo but not to blame it.
    but: (another photo, how p lies on it); what stands in both is left out."""
    m, size = p["main"], 0.0
    body = [v / s for v, s in zip(m["box"], (p["w"], p["h"], p["w"], p["h"]))] if m and m["cls"] == "person" and centre(m)[1] >= 0.18 * max(p["w"], p["h"]) else None
    for t in p.get("things", []) + (p.get("faint", []) if faint else []):
        _, sure, (x0, y0, x1, y1), area, cut = t
        if but and any(cut) and stands_in_both(t, *but):
            continue
        across = body and max(0, min(x1, body[2]) - max(x0, body[0])) / max(1e-9, x1 - x0)
        inside = body and across * max(0, min(y1, body[3]) - max(y0, body[1])) / max(1e-9, y1 - y0)
        if body and t[0] == "person" and across > 0.7 and y0 > body[1] + 0.3 * (body[3] - body[1]):
            continue                                      # a coat can split the person who poses in two: this is their lower half
        if any(cut) and not (inside and inside > (0.7 if sure >= 0.2 and not faint else 0.3)):
            size = max(size, area)
    return size


def shut(p):
    """How far down the lids of the person who poses are, 0 to 1; None when nobody does or it cannot be told."""
    f = face_of(p) if p["type"] == "portrait" or posed(p) else None
    return f.get("shut") if f else None


def closed(p, q):
    """(how sure, why) the person in p closes their eyes, and in q, of the same scene and about as large, they are open and as sharp; or None."""
    a, b = shut(p), shut(q)
    if a is None or b is None or a < SHUT or a - b < MORE or b >= SHUT:
        return None
    f, g = face_of(p), face_of(q)
    size = (g["box"][3] - g["box"][1]) / (f["box"][3] - f["box"][1])
    s, t = eyes(f)["sig"], eyes(g)["sig"]
    if min(g["open"]) < q["blink"] or not 1 / 1.6 < size < 1.6 or (s and t and t - s > CLEARLY):
        return None                                       # looking down in both, another kind of photo, or paid for with softer eyes
    c = q.get("pairs", {}).get(p["name"])
    alike = c is not None and "ev" in c and max(map(abs, c["shift"])) <= VIEW[0] and abs(np.log(c["zoom"])) <= VIEW[1]
    return 5 + a - b + alike, "eyes"


def worse(p, q):
    """(how sure, why) p is probably thrown for q, a photo of about the same view; or None."""
    if blinks := closed(p, q):
        return blinks
    c = q.get("pairs", {}).get(p["name"])
    if c is None or "ev" not in c or max(map(abs, c["shift"])) > VIEW[0] or abs(np.log(c["zoom"])) > VIEW[1]:
        return None
    poses = any(x["type"] == "portrait" or posed(x) for x in (p, q))
    # sharpness of a person counts only when the camera was focused on them: beside a fire that is in focus they should be soft
    person = all(x["main"] is not None and x["main"]["cls"] == "person" and x["main"]["near"] >= 0.99 and centre(x["main"])[1] >= 0.18 * max(x["w"], x["h"]) for x in (p, q))
    a, b = peeks(p), peeks(q)
    if a or b:                                            # a face in both: not for us to say which is worse
        return (4 + a, "face") if not b else None
    on_q, on_p = (q, c), (p, turned_round(c))
    a, b = disturbs(p, but=on_q), disturbs(q, but=on_p)
    if a - b > (AMONG if crowd(p) and crowd(q) else CUT[poses]) and a > TIMES * b and a - disturbs(q, True, on_p) > CUT[0]:
        return 3 + a - b, "cut"
    if b - a > CUT[0] or disturbs(q, True, on_p) - disturbs(p, True, on_q) > CUT[0]:
        return None                                       # the other one has something in the way
    if person:
        s, t = p["main"].get("sig"), q["main"].get("sig")
        return (2 + s - t, "person") if s and t and s - t > HAZY else None
    if poses:
        return None
    if c.get("focus", 0.0) > DULL and c["p10"] > -0.1:    # softer in one place and sharper in another is focus on something else
        return 1 + c["focus"], "soft"
    if c["ev"] < -STOPS and burnt(p, q) > WHITE:          # q is darker and still has a picture there
        return 1 + burnt(p, q), "burnt"
    return (c["ev"], "dark") if c["ev"] > DIM and c.get("focus", 0.0) > -CRISP and lit(q, p, c) - spilt(q, p) > DIM else None        # more light that is of use


def suspects(group, decisions, hdr=()):
    """{photo: (the better one, why)}. The better one is never a suspect itself."""
    left = [p for p in group if p["type"] in CALM and p["name"] not in hdr and not p.get("merge") and decisions[p["name"]][0] != "reject"]
    found = {p["name"]: {q["name"]: w for q in left if q is not p and (w := worse(p, q))} for p in left}
    out = {}
    for n, over in found.items():
        standing = {q: w for q, w in over.items() if not found[q]}
        if standing:
            q = max(standing, key=lambda q: standing[q][0])
            out[n] = (q, standing[q][1])
    return out


def same_view(p, q):
    c = q.get("pairs", {}).get(p["name"])
    return c is not None and "ev" in c and max(map(abs, c["shift"])) <= VIEW[0] and abs(np.log(c["zoom"])) <= VIEW[1]


def choose(group, decisions, doubt, hdr=(), said=None, notes=None):
    """({photo: (kept?, by what, the kept photo that is better)}, how sure 0 to 1) for all the photos of a scene.
    said: {photo: True or False}, what the user decided already. A list for the user to go over; nothing is moved or deleted by it.
    notes: a dict that is filled with what each photo's rank is made of: {photo: {"parts": {...}, "against": [(why, photo)], "ahead": [...]}}."""
    calm, a = choose_calm(group, decisions, doubt, hdr, said or {}, notes)
    birds, b = choose_birds(group, hdr, said or {}, notes)
    return calm | birds, float(1 / (1 + np.exp(-min(a, b))))


def in_front(p):
    """How much of the frame blurred things cover that stand in front of the bird the photo is about. depth.py knows how far away everything is;
    without it, only a blurred bird that is clearly larger is taken to be in front."""
    if p.get("front") is not None:
        return p["front"]
    frame, m = p["w"] * p["h"], p["main"]
    least = max(1.5 * m["area"] / frame if m else 0, 0.004)
    return max((s["area"] / frame for s in p["subjects"] if s["cls"] == "bird" and s is not m and s["sig"] and s["sig"] >= 2.1 and s["area"] / frame > least), default=0.0)


def bare(p):
    """The share of the frame without any bird, in a photo of many birds: empty parts weaken it."""
    if p["type"] == "bird":
        return 0.0
    return 1 - len({(int(3.999 * (b[0] + b[2]) / 2 / p["w"]), int(2.999 * (b[1] + b[3]) / 2 / p["h"])) for b in p["birds"]}) / 12


def bursts(group):
    """{photo: which burst it belongs to}: photos taken one right after the other."""
    out, k, last = {}, 0, None
    for p in sorted(group, key=lambda p: p["t"]):
        k, last = k + (last is not None and p["t"] - last > 0.5), p["t"]
        out[p["name"]] = k
    return out


def choose_birds(group, hdr, said, notes=None):
    """The best photo of each moment. Better: a sharper head, a head that is seen, and what people prefer (taste.py)."""
    group = [p for p in group if p["type"] not in CALM]
    out = {p["name"]: (said[p["name"]], "user", None) for p in group if p["name"] in said}
    out |= {p["name"]: (True, "set", None) for p in group if p["name"] not in out and (p["name"] in hdr or p.get("merge"))}
    rest = [p for p in group if p["name"] not in out]
    if not rest:
        return out, np.inf
    marks = lambda p: (-min(3.0, p["focus"][1] or 1.0), (p["main"] or {}).get("eye_conf", 0.0), p["taste"] - bare(p) - 0.2 * min(1.0, 20 * in_front(p)))
    m = np.array([marks(p) for p in group])
    parts = np.clip((m - np.median(m, 0)) / SPREAD, -2.5, 2.5)
    rims = np.array([min(3.0, r) if (r := (p["main"] or {}).get("rim")) is not None else np.nan for p in group], float)
    if not np.isnan(rims).all():                          # an eye that is not seen is neither better nor worse here: "seen" counts that
        parts[:, 0] += RIM[1] * np.nan_to_num(np.clip((np.nanmedian(rims) - rims) / RIM[0], -2.5, 2.5))
    rank = dict(zip([p["name"] for p in group], parts.sum(1).tolist()))
    if notes is not None:
        notes |= {p["name"]: dict(parts=dict(zip(("head", "seen", "taste"), x)), against=[], ahead=[]) for p, x in zip(group, parts.tolist())}
    alike = lambda p: max(((float(p["seen"] @ q["seen"]), q["name"]) for q in kept), default=(-1.0, None))
    kept, burst = [p for p in group if p["name"] in out and out[p["name"]][0]], bursts(group)
    share = lambda n, part: max(1, round(part * np.sqrt(n)))
    room = {b: share(n, EACH) for b, n in collections.Counter(burst.values()).items()}
    for p in kept:
        room[burst[p["name"]]] -= 1
    most, best = share(len(group), MANY), max(rank.values())
    left = [p for p in rest if p["focus"][0] != "soft"] or (rest if not kept else [])
    while left:
        if kept:
            left = [p for p in left if len(kept) < most and room[burst[p["name"]]] > 0 and rank[p["name"]] >= best - FAR and alike(p)[0] <= MOMENT]
            if not left:
                break
        # another moment is worth more than a slightly better photo of a moment that is kept already
        p = max(left, key=lambda p: rank[p["name"]] - 2 * np.clip((alike(p)[0] - 0.8) / (MOMENT - 0.8), 0, 1))
        out[p["name"]] = (True, "only" if len(group) == 1 else "again" if kept else "best", None)
        kept.append(p)
        room[burst[p["name"]]] -= 1
        left = [q for q in left if q is not p and (q["focus"][0] != "soft" or p["focus"][0] != "soft")]
        if p["focus"][0] == "soft":
            break                                         # everything is soft: one is enough
    sharp, margin = any(p["focus"][0] not in ("soft", "headless") for p in group), np.inf
    if len(group) == 1 and group[0]["focus"][0] in ("soft", "borderline"):
        margin = 0.0                                      # nothing to compare it with, and perhaps not good enough
    for p in (p for p in rest if p["name"] not in out):
        state, (like, over) = p["focus"][0], alike(p)
        out[p["name"]] = (False, "blur" if state == "soft" else "hidden" if state == "headless" and sharp else "twin" if like > MOMENT else "moment", over)
        if out[over][1] != "user":
            margin = min(margin, abs(rank[over] - rank[p["name"]]) / 2)
    return out, margin


def weigh(p, others, later):
    """What the rank of a photo is made of: its flaws against the other photos of the scene, the hardest to repair first; how late it came (0 to 1);
    light and sharpness beside the same view; its tilt; and what people prefer."""
    against, ahead = ([(w[1], q["name"]) for q in others if (w := worse(*pair(q)))] for pair in (lambda q: (p, q), lambda q: (q, p)))
    beside = [np.clip(versus(p, q)[0], -MOSTLY, MOSTLY) for q in others if same_view(p, q)]
    lean = max(0.0, abs(p["turn"][0]) - p["turn"][1]) if p.get("turn") else 0.0                  # what is surely there
    return dict(parts=dict(faults=float(-sum(PRICE[why] for why in {why for why, _ in against})), later=float(LATER * later), beside=float(BETTER * (np.mean(beside) if beside else 0.0)),
                           level=float(-SKEWED * lean) if lean < STEEP else 0.0,
                           liked=float(LIKED * np.clip(p["liked"], -LIMIT, LIMIT))), against=against, ahead=ahead)


def scenic(group):
    """Whether these photos are a landscape: nature in most of them, and nobody who poses."""
    return sum(p["nature"] and p["type"] == "view" and not posed(p) for p in group) > 0.6 * len(group)


def choose_calm(group, decisions, doubt, hdr, said, notes=None):
    """One photo of each view, the later ones first, unless something is wrong with it. Of a landscape, only the best few views."""
    group = sorted((p for p in group if p["type"] in CALM), key=lambda p: p["t"])
    out = {p["name"]: (said[p["name"]], "user", None) for p in group if p["name"] in said}
    for p in group:
        n = p["name"]
        if n not in out and p.get("own"):
            out[n] = (False, "own", None)
        elif n not in out and (n in hdr or p.get("merge")):
            out[n] = (True, "set", None)
        elif n not in out and decisions[n][0] == "reject":
            out[n] = (False, "user" if "the user" in decisions[n][1] else "twin", partner(decisions[n][1]))
    rest = [p for p in group if p["name"] not in out]
    made = {p["name"]: weigh(p, [q for q in rest if q is not p], i / max(1, len(rest) - 1)) for i, p in enumerate(rest)}
    rank = {n: sum(w["parts"].values()) for n, w in made.items()}
    if notes is not None:                                 # the photos that were settled before the ranking are weighed too, only to be shown
        notes |= made | {p["name"]: weigh(p, rest or [q for q in group if q is not p], sum(q["t"] < p["t"] for q in rest) / max(1, len(rest))) for p in group if p["name"] not in made}
    kept, margin = [p for p in group if p["name"] in out and out[p["name"]][0]], np.inf
    wide, left = scenic(group), sorted(rest, key=lambda p: -rank[p["name"]])
    most = max(1, round(FEW * len(group) ** GROWS))
    alike = lambda p: max(((float(p["shows"] @ q["shows"]), q["name"]) for q in kept), default=(-1.0, None))
    single = lambda p: p["name"] not in hdr and not p.get("merge")
    filled = len({hdr[p["name"]] for p in kept if p["name"] in hdr}) + any(p.get("merge") for p in kept) + sum(map(single, kept))      # a set is one picture
    while left:
        # another picture of a landscape is worth more than a slightly better one of what is kept already
        p = max(left, key=lambda p: rank[p["name"]] - PULL * np.clip((alike(p)[0] - OTHER) / (CLOSE - OTHER), 0, 1)) if wide and kept else left[0]
        left = [q for q in left if q is not p]
        n, (like, near) = p["name"], alike(p) if wide else (-1.0, None)
        if over := next((q["name"] for q in kept if same_view(p, q)), None):
            out[n] = (False, doubt[n][1], doubt[n][0]) if n in doubt else (False, "view", over)
            margin = min(margin, rank[over] - rank[n]) if over in rank else margin
        elif like >= CLOSE or like >= OTHER and filled >= most:
            out[n] = (False, "place", near)               # which of two such photos stays is a matter of taste, and no reason to ask
        else:
            kept.append(p)
            filled += 1
            out[n] = (True, "only" if len(group) == 1 else "best", None)
            if len(group) == 1 and p["focus"][0] in ("soft", "borderline"):
                margin = 0.0
    return out, margin


def verdicts():
    """{photo: kept?} from the rounds in the tool, and what they kept in the chat before. A photo that the user called equal to a kept one is not needed."""
    said, chat = {}, place.LABELS
    if chat.exists():
        said = {r["name"]: True for r in csv.DictReader(open(chat, encoding="utf-8")) if r["verdict"] == "keep"}
    if (DATA / "rounds.json").exists() and (DATA / "choices.jsonl").exists():
        import sys
        sys.path.insert(0, str(place.ROOT / "cull/app"))
        import store
        now = store.Choices(DATA / "choices.jsonl").replay()["verdicts"]
        for s in (s for r in json.loads((DATA / "rounds.json").read_text("utf-8")) for s in r["scenes"]):
            any_ = any(now.get(n) in store.KEPT for n in s["photos"])
            said |= {n: now[n] in store.KEPT for n in s["photos"] if n in now and (any_ or now[n] == "bad")}
    for kept in approved().values():                          # whole scenes they went over: the last word
        said |= kept
    for n, keep in reviewed().picks.items():                  # single photos they decided about; None: the software's choice is fine again
        said.pop(n, None)
        if keep is not None:
            said[n] = keep
    return said


def reviewed():
    """What the user decided in the program: photo by photo, and the scenes they went over."""
    import sys
    sys.path.insert(0, str(place.ROOT / "cull/app"))
    import store
    return store.Review(DATA / "review.jsonl", DATA / "scenes.jsonl")


def approved():
    """{scene number: {photo: kept?}} for the scenes the user went over as a whole. The last word counts; a scene may be taken back."""
    return reviewed().scenes


def stars():
    """{photo: 3 to 5}, only where the user gave stars themself."""
    import sys
    sys.path.insert(0, str(place.ROOT / "cull/app"))
    import store
    return {n: int(v) for n, v in store.Choices(DATA / "choices.jsonl").replay()["verdicts"].items() if v in ("3", "4", "5")}


def history():
    """{photo: what exactly the user said about it before}: kept, equal or thrown in a round; or the name of the photo they preferred to it.
    A photo from the check of pairs was compared with one other photo only, not with the scene."""
    import sys
    sys.path.insert(0, str(place.ROOT / "cull/app"))
    import store
    now = store.Choices(DATA / "choices.jsonl").replay()["verdicts"] if (DATA / "choices.jsonl").exists() else {}
    out = {n: "kept" if v in store.KEPT else "equal" if v == "equal" else "thrown" for n, v in now.items()}
    for a, b, answer in answered():
        if answer != "both":
            loser, winner = (a, b) if answer == "agree" else (b, a)
            out.setdefault(loser, winner)
    return out


def numbers(groups):
    """The number of every scene. A scene keeps its number for good."""
    known = json.loads((DATA / "numbers.json").read_text("utf-8")) if (DATA / "numbers.json").exists() else {}
    calm = lambda g: sorted(p["name"] for p in g if p["type"] in CALM)
    first = [next((n for n in (*calm(g)[:1], g[0]["name"]) if n in known), g[0]["name"]) for g in groups]
    for g, n in zip(groups, first):
        if n not in known:
            known[n] = max(known.values(), default=0) + 1
    (DATA / "numbers.json").write_text(json.dumps(known), "utf-8")
    return [known.get(n) for n in first]


def answered():
    """[(thrown, stays, answer)]: the user's last word on every reject they went over in the tool."""
    if not (DATA / "checks.json").exists() or not (DATA / "checks.jsonl").exists():
        return []
    last = {(e["batch"], e["out"]): e["answer"] for e in lines("checks.jsonl")}
    return [(out, stays, last[b["batch"], out]) for b in json.loads((DATA / "checks.json").read_text("utf-8")) for out, stays in b["pairs"] if last.get((b["batch"], out))]


def obey(decisions, answers):
    """What the user said about a pair stands, whatever the rule says now. A photo they chose is never thrown by the rule."""
    new, beaten, won = dict(decisions), {}, {}
    for out, stays, a in answers:
        if out in new and stays in new and a != "both":
            loser, winner = (out, stays) if a == "agree" else (stays, out)
            beaten[loser] = (winner, "the user agreed" if a == "agree" else "the user's choice")
    for loser, (winner, why) in beaten.items():
        seen = {loser}
        while winner in beaten and winner not in seen:
            seen.add(winner)
            winner = beaten[winner][0]
        if winner in seen:                                # the answers go round in a circle
            new[loser] = ("look", "the user's answers do not agree")
            continue
        new[loser] = ("reject", f"near-duplicate of {winner}, {why}")
        won.setdefault(winner, []).append(decisions[loser])
    for winner, over in won.items():
        if new[winner][0] == "reject":                    # it takes the place of the best one it beat
            new[winner] = min((d for d in over if d[0] != "reject"), key=lambda d: ("keep", "look", "review").index(d[0]), default=("look", "the user's choice"))
    for out, stays, a in answers:
        for n in (out, stays):
            if a == "both" and n in new and n not in beaten and new[n][0] == "reject":
                new[n] = ("look", "the user keeps both")
    for n, (d, why) in new.items():                       # thrown only for a photo that is thrown itself: ask
        if d == "reject" and n not in beaten and any(l in why for l in beaten if new[l][0] == "reject"):
            new[n] = ("look", "same frame as a photo the user threw")
    return new if any(d != "reject" for d, _ in new.values()) else decisions


def run(rank=None):
    photos, groups, hdr = prepared()
    if rank:
        for p in photos:
            p["rank"] = rank(p)
    result, answers, said, number = [], answered(), verdicts(), numbers(groups)
    for gid, group in enumerate(groups):
        decisions = obey(decide(group, hdr), answers)
        doubt = suspects(group, decisions, hdr)
        final, sure = choose(group, decisions, doubt, hdr, said, notes := {})
        auto, _ = choose(group, own := decide(group, hdr), suspects(group, own, hdr), hdr, {}, plain := {})      # as if the user had said nothing
        for p in group:
            n = p["name"]
            mine = said.get(n, final[n][0] if final[n][1] == "user" else None)      # or what they answered about a pair
            p["auto"], p["said"], p["notes"] = auto.get(n), mine, (plain if mine is not None else notes | {k: v for k, v in plain.items() if k not in notes}).get(n)
            p["twin"] = (own if mine is not None else decisions)[n][1]
        result.append(dict(scene=gid, number=number[gid], sure=round(sure, 3), unsure=bool(sure < 1 / (1 + np.exp(-UNSURE))), photos=[dict(
            name=p["name"], type=p["type"], focus=p["focus"][0], sigma=p["focus"][1], score=round(p["score"], 3),
            decision=decisions[p["name"]][0], reason=decisions[p["name"]][1], suspect=doubt.get(p["name"]), final=final.get(p["name"]),
            box=p["main"]["box"] if p["main"] else None, eye=(p["main"] or {}).get("eye"),
            face=face_of(p)["box"] if face_of(p) else None, eyes=[e for e in eyes(face_of(p))["points"] if 0 <= e[0] < p["w"] and 0 <= e[1] < p["h"]] if p["type"] == "portrait" or posed(p) else None) for p in group]))
    (DATA / "decisions.json").write_text(json.dumps(result), encoding="utf-8")
    return photos, result


if __name__ == "__main__":
    photos, result = run()
    flat = [p for s in result for p in s["photos"]]
    print(len(flat), "photos", len(result), "scenes", dict(collections.Counter(p["decision"] for p in flat)))
    for t, n in collections.Counter(p["type"] for p in flat).most_common():
        print(f"  {t:9}{n:5}", dict(collections.Counter(p["decision"] for p in flat if p["type"] == t)),
              dict(collections.Counter(p["focus"] for p in flat if p["type"] == t)))
