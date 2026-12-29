"""Last step: decides, and writes down for every photo what the program shows about it: the score and what it is made of, what was found in the
photo, the camera's settings and the places to look at closely. Writes data/decisions.json (decide.py), data/catalog.json and data/order.json (amount.py).

The score is the rank inside the scene, from 0 to 100. It starts at 50 and is the sum of its parts, so the parts always add up to it.
usage: describe.py"""
import json
import pathlib
import sys
import time

import numpy as np

import amount
import decide
import place
import system

sys.path.insert(0, str(place.ROOT / "cull/app"))
import previews

START = 50
POINTS = dict(calm=10.0, birds=50 / 7.5)                  # the ranks of decide.py go from -4 to 5, and from -7.5 to 7.5
ENOUGH = 0.5                                              # a measure that moved the score by less than this is not named
FEW = 6


def share(box, p):
    return [round(float(v) / s, 4) for v, s in zip(box, (p["w"], p["h"], p["w"], p["h"]))]


def around(x, y, w, h, p):
    """A focus box as [left, top, right, bottom], in shares of the frame."""
    return share((x - w / 2, y - h / 2, x + w / 2, y + h / 2), p)


def score(p, why):
    """(score, [[part, points, [[measure, points], ...]], ...]). The parts are whole numbers, so that the sum on the screen is right."""
    note, birds = p.get("notes"), p["type"] not in decide.CALM
    if not note:
        return None, []
    size, out = POINTS["birds" if birds else "calm"], []
    for part, x in note["parts"].items():
        points, small = int(round(x * size)), []
        if part == "later" and not place.LATER:
            continue
        if part == "liked" and why is not None:
            named = sorted(((c, v * size * decide.LIKED) for c, v in zip(*why)), key=lambda t: -abs(t[1]))[:FEW]
            small = [[c, int(round(v))] for c, v in named if abs(v) >= ENOUGH]
            if rest := points - sum(v for _, v in small):
                small.append(["other", rest])
        out.append([part, points, small])
    return min(100, max(0, START + sum(x[1] for x in out))), out


def whole(birds):
    """The birds without the parts of one that the detector marked again, such as a wing. A small bird in front of a large one stays."""
    size = lambda b: max(0, b[2] - b[0]) * max(0, b[3] - b[1])
    shared = lambda a, b: size((max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])))
    out = []
    for b in birds:
        if not any(shared(a, b) >= 0.9 * size(b) >= 0.13 * size(a) for a in out):
            out.append(b)
    return out


def found(p, blinks):
    """What the detectors saw: things, faces and birds, with their places."""
    main, mine = p["main"], decide.face_of(p)
    things = [dict(what=t[0], sure=round(float(t[1]), 2), box=[round(float(v), 4) for v in t[2]], cut=bool(any(t[4]))) for t in p["things"]]
    if not things:                                        # the first look at the photo, where the second one was not needed
        things = [dict(what=s["cls"], sure=round(float(s["conf"]), 2), box=share(s["box"], p), cut=bool(any(s["cut"]))) for s in p["subjects"]]
    faces = []
    for i, f in enumerate(p["faces"]):
        if f["score"] < 0.6:
            continue
        b = blinks[i] if blinks and i < len(blinks) else None
        b = b if b and b["sure"] > 2 else None
        at_edge = f is not mine and f["score"] >= 0.65 and min(f["box"][0] / p["w"], f["box"][1] / p["h"], 1 - f["box"][2] / p["w"], 1 - f["box"][3] / p["h"]) < 0.015
        large = (f["box"][2] - f["box"][0]) * (f["box"][3] - f["box"][1]) / (p["w"] * p["h"]) >= decide.PEEK
        faces.append(dict(box=share(f["box"], p), main=f is mine, edge=bool(at_edge and large), **(dict(shut=round(sum(b["shut"]) / 2, 3), smile=round(b["smile"], 3), away=round(b["away"], 3)) if b else {})))
    return dict(main=dict(what=main["cls"], box=share(main["box"], p)) if main else None, things=things, faces=faces, birds=[share(b[:4], p) for b in whole(p["birds"])],
                eye=[round(main["eye"][0] / p["w"], 4), round(main["eye"][1] / p["h"], 4)] if main and main.get("eye") and main.get("eye_conf", 0) >= 0.6 else None)


def places(photos, i, shown):
    """Where to look closely: the eyes or the bird's head, and where the camera focused."""
    p = photos[i]
    boxes = p["meta"]["foc"] or p["meta"]["sel"] or photos[max(0, i - 3)]["meta"]["foc"]       # an HDR photo merged in the camera has no focus of its own: its first frame has
    return dict(close=previews.closeup(shown, p), aimed=previews.focus_area(decide.af_boxes(p["meta"] | dict(foc=boxes), p["w"], p["h"]), p["w"], p["h"]))


def level(p):
    """How far the photo is from level, in degrees; None where that is not sure."""
    roll, turn = p["meta"].get("roll"), p.get("turn")
    return round(abs((roll + 45) % 90 - 45), 1) if roll is not None else round(abs(turn[0]), 1) if turn and turn[1] < 3 else None


def main():
    start = time.time()
    photos, result = decide.run()
    at = {p["name"]: i for i, p in enumerate(photos)}
    have = lambda f: {r["name"]: r for r in decide.lines(f)} if (decide.DATA / f).exists() else {}
    signals, blinks, stars, why = have("signals.jsonl"), have("blinks.jsonl"), decide.stars(), {}
    if (decide.DATA / "tree.npz").exists():
        t = np.load(decide.DATA / "tree.npz")
        if "why" in t.files:
            cols = t["cols"].tolist()
            why = {n: (cols, row) for n, row in zip(t["names"].tolist(), t["why"].tolist())}
    read = lambda f: json.loads((decide.DATA / f).read_text("utf-8")) if (decide.DATA / f).exists() else {}
    joined = [dict(name=pathlib.Path(j["file"]).stem, kind=j["kind"], photos=j["photos"], file=j["file"], w=j["w"], h=j["h"]) for j in (read("joined.json") or {}).values()
              if j.get("file") and j.get("w") and pathlib.Path(j["file"]).exists()]
    sets = {n: dict(kind=m["kind"], photos=m["photos"]) for m in (read("merge.json") or []) for n in m["photos"]}
    for n, of in decide.hdr_sets(photos).items():
        sets[n] = dict(kind="hdr", photos=sorted(k for k, v in decide.hdr_sets(photos).items() if v == of)) if n not in sets or sets[n]["kind"] == "hdr" else sets[n]
    again = {int(k): v for k, v in (read("again.json") or {}).items()}                    # the same view in another scene
    kinds = read("species.json") or {}                                                     # which birds are in a photo
    persons = [dict(photos=sorted(x["photos"]), cover=x["cover"]) for x in read("persons.json") or []]
    there, before = place.sizes(place.SRC), {r["name"]: r.get("bytes") for r in (read("catalog.json") or {}).get("photos", [])}
    scenes, rows = [], []
    for s in result:
        scenes.append(dict(number=s["number"], sure=s["sure"], unsure=s["unsure"], photos=[q["name"] for q in s["photos"]], again=again.get(s["number"], [])))
        for q in s["photos"]:
            i = at[q["name"]]
            p, m = photos[i], photos[i]["meta"]
            n, calm = p["name"], p["type"] in decide.CALM
            total, parts = score(p, why.get(n) if calm else None)
            f, raw = place.file(n), place.raw(n)
            f = None if f == raw else f                   # a photo that is only a raw file
            size = lambda x: there.get(str(x).lower().replace("/", "\\")) if x else None      # the last page touches only files that are still the same
            rows.append(dict(name=n, bytes=dict(jpg=size(f), raw=size(raw)) if there else before.get(n) or dict(jpg=None, raw=None), file=f.relative_to(place.SRC).as_posix() if f else None, raw=raw.relative_to(place.SRC).as_posix() if raw else None, w=p["w"], h=p["h"], time=m["time"], type=p["type"],
                             final=q["final"], auto=p["auto"], said=p["said"], twin=p["twin"].split("which is ")[1] if "which is " in p["twin"] else None, stars=stars.get(n), set=sets.get(n), kinds=kinds.get(n, []),
                             score=total, parts=parts, against=(p["notes"] or {}).get("against", []), ahead=(p["notes"] or {}).get("ahead", []),
                             focus=[p["focus"][0], p["focus"][1] and round(float(p["focus"][1]), 2)], measures={k: v for k, v in (signals.get(n, {}) | dict(level=level(p))).items() if k != "name" and v is not None},
                             found=found(p, blinks.get(n, {}).get("blinks")), af=[around(*b, p) for b in p["af"]], **places(photos, i, q),
                             shot=dict(shutter=m["shutter"], f=m["f"], iso=m["iso"], focal=m["focal"], bias=m.get("bias", 0), lens=m.get("lens", ""), camera=m.get("camera", ""))))
    plain = lambda v: v.item() if hasattr(v, "item") else str(v)
    system.save(decide.DATA / "catalog.json", json.dumps(dict(version=1, made=time.strftime("%Y-%m-%dT%H:%M:%S"), source=str(place.SRC), scenes=scenes, photos=rows, joined=joined, persons=persons), default=plain, separators=(",", ":")))
    amount.write(decide.DATA)
    kept = sum(bool(r["final"] and r["final"][0]) for r in rows)
    print(len(rows), "photos in", len(scenes), "scenes,", kept, "kept,", round(time.time() - start), "s")


if __name__ == "__main__":
    main()
