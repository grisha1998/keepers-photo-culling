"""The whole pipeline on public photos in which many people chose between photos of one scene (FGAesthetics), as a collection like any other.
"test" holds the scenes that nothing here learned from; "train" is what tree.py learns from.
usage: public.py check           how the whole process does on the scenes of public_test
       public.py test|train      makes collections/public_<part> and runs every step on it; goes on from where it stopped"""
import json
import os
import subprocess
import sys
import time

import numpy as np

import fgaes
import place

STEPS = [("measure.py", "venv"), ("people.py", "venv"), ("blinks.py", "venv"), ("align.py", "venv"), ("things.py", "venv"), ("strangers.py", "venv"), ("horizon.py", "venv"), ("taste.py", "venv"), ("signals.py", "venv")]


def where(part):
    return place.ROOT / f"collections/public_{part}"


def make(part):
    data, folder = where(part), fgaes.IMAGES["natural"][0]
    data.mkdir(parents=True, exist_ok=True)
    (data / "project.json").write_text(json.dumps(dict(source=str(folder))), "utf-8")
    names = sorted({n for p in (("val", "test") if part == "test" else ("train",)) for n in fgaes.paths(p)})
    if part == "train":
        names = [n for n in names if int(n.split("-")[0]) % 2 and int(n.split("-")[0]) < 3600]        # some 1,300 scenes are enough to learn from
    rows, start = [], 1.6e9
    for n in names:
        scene, i = n.split("-")
        rows.append(dict(name=n, file=f"{n}.JPG", scene=int(scene), time=time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(start + 100 * int(scene) + int(i))) + ".0",
                         orient=1, shutter=0.01, f=0, iso=0, focal=0, bias=0, lens="", foc=[], sel=[], cr3=True))
    (data / "meta.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), "utf-8")
    want = set(names)
    for old, new in (("siglip.npz", "embed_siglip.npz"), ("finegrain.npz", "finegrain.npz")):     # computed once for all of them
        if not (data / new).exists():
            z = np.load(fgaes.ROOT / "features" / old)
            at = [i for i, n in enumerate(z["names"].tolist()) if n in want]
            np.savez(data / new, **{k: z[k][at] for k in z.files if z[k].ndim and len(z[k]) == len(z["names"])})
    return data, len(names)


def worth(part, have=None):
    """[{photo: how people liked it beside the others of its scene, 0 to 1}]"""
    scenes = {}
    for s, a, b, sure in fgaes.series(part):
        if have is None or a in have and b in have:
            for n, v in ((a, sure), (b, 1 - sure)):
                scenes.setdefault(s, {}).setdefault(n, []).append(v)
    rng = np.random.default_rng(0)                        # in no order at all: with the better one first, every tie would be answered right
    return [{n: float(np.mean(w[n])) for n in rng.permutation(sorted(w)).tolist()} for w in scenes.values()]


def ranking(score, parts=("val", "test")):
    """How well a number per photo puts the photo that people like best on top, in scenes that nothing learned from."""
    import bench
    some = [(s, a, b) for part in parts for s, a, b, _ in fgaes.series(part) if a in score and b in score]
    w = [x for part in parts for x in worth(part, score)]
    out = dict(pairs=bench.agreement(score, some)[0], first=float(np.mean([max(x, key=lambda n: score[n]) == max(x, key=x.get) for x in w])), ndcg1=bench.ndcg(score, w), ndcg3=bench.ndcg(score, w, 3))
    return {k: round(v, 3) for k, v in out.items()} | {f"keep{round(100 * k)}": (r := bench.recall(score, w, k)) and round(r, 3) for k in (.2, .35, .5, .65)} | dict(scenes=len(w), photos=sum(map(len, w)))


def check():
    """How the whole process does on the public scenes that nothing learned from: what it keeps, against what people preferred. Needs CULL_DATA."""
    import bench
    import decide
    photos, result = decide.run()
    P = {p["name"]: p for p in photos}
    final = {p["name"]: p["final"][0] for s in result for p in s["photos"]}
    rng = np.random.default_rng(0)
    for part in ("val", "test"):
        scenes = {}
        for s, a, b, sure in fgaes.series(part):
            scenes.setdefault(s, []).append((a, b, sure))
        n = dict(scenes=len(scenes), photos=0, kept=0, best=0, best_by_chance=0.0, one_of_two=[], lost=0, matters_not=0, close=0, real=0)
        for pairs in scenes.values():
            names = sorted({x for a, b, _ in pairs for x in (a, b)})
            share = {x: np.mean([sure if a == x else 1 - sure for a, b, sure in pairs if x in (a, b)]) for x in names}
            best, kept = max(names, key=share.get), [x for x in names if final[x]]
            n["photos"] += len(names)
            n["kept"] += len(kept)
            n["best"] += best in kept
            n["best_by_chance"] += len(kept) / len(names)
            n["one_of_two"] += [final[a] for a, b, _ in pairs if final[a] != final[b]]
            if best not in kept:
                like = max((bench.alike(P[best], P[k]) for k in kept), default=0.0)
                n["lost"] += 1
                n["matters_not" if like >= 0.5 else "close" if like >= 0.25 else "real"] += 1
        two = n.pop("one_of_two")
        print(part, {k: round(float(v), 1) for k, v in n.items()}, f"best kept {n['best'] / len(scenes):.3f} (chance {n['best_by_chance'] / len(scenes):.3f});",
              f"where it kept one of two, people agreed {np.mean(two):.3f} of {len(two)}")
    rank = {n: sum((x["notes"] or {}).get("parts", {"": 0}).values()) for n, x in P.items()}
    for name, score in dict(chance={n: rng.random() for n in P}, sharpness={n: -(decide.frame_sigma(x) or 9) for n, x in P.items()}, taste={n: x["taste"] for n, x in P.items()},
                            tree={n: x["liked"] for n, x in P.items()}, rank=rank).items():
        print("   ", name.ljust(10), ranking(score))


if __name__ == "__main__":
    if sys.argv[1] == "check":
        place.DATA == where("test") or sys.exit("set CULL_DATA to collections/public_test first")
        check()
        sys.exit()
    data, n = make(sys.argv[1])
    env = os.environ | dict(CULL_DATA=str(data), PYTHONUTF8="1", HF_HOME=str(place.ROOT / "models/hf"))
    for script, home in STEPS:
        whole = data / script.replace(".py", ".jsonl")
        if script in ("measure.py", "people.py", "blinks.py") and whole.exists() and sum(1 for _ in open(whole, encoding="utf-8")) >= (n if script != "blinks.py" else 1):
            continue
        start = time.time()
        subprocess.run([str(place.ROOT / home / "Scripts/python.exe"), "-W", "ignore", script] + (["6"] if script in ("align.py", "strangers.py") else []), env=env, check=True, stdout=open(data / "steps.log", "a"), stderr=subprocess.STDOUT)
        print(script, n, "photos", round(time.time() - start), "s", flush=True)
