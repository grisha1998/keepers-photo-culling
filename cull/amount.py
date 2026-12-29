"""How many photos to keep: one slider for a whole folder, from 0 (the fewest) over 50 (what decide.py recommends) to 100 (the most).

Every photo gets the place on the slider from which on it is kept, so a move only adds photos or only takes some away, and never swaps them.
From the middle down, the photos that a scene can do without go first, one from every scene before the next of any: the weaker ones, and those that
look most like another one that stays. When each scene has one photo left, whole scenes go, the least interesting first. The end keeps a tenth of what
is recommended. From the middle up, the best of the rejected photos come back. Near-duplicates, photos out of focus and hidden heads never do.

Reads catalog.json of a collection, and writes order.json beside it: {photo: [from where on it is kept (None: nowhere), the answer on the other side
of that place: [kept?, why, the photo that stays instead]]}. The user's own decisions are not looked at here: they count at every place (library.py)."""
import collections
import json
import math

import numpy as np

import place
import system

MIDDLE, END = 50, 100
LEAST = 0.1                   # so much of what is recommended is left at the lowest end
BACK = {"place", "moment", "view", "eyes", "face", "cut", "person", "soft", "burnt", "dark"}      # rejected for these reasons, a photo can come back
LEFT = {"fewer", "scene"}      # why a photo is not kept below the middle: another one of its scene stays, or none does
LIKE, SAME = 0.60, 0.93       # fingerprints: from here on two photos show something similar, and from there on the same
PULL, NEXT = 20, 20           # points of the score that a photo loses for looking the same as one that stays, and for each time that the scene's photos grow e-fold
APART, EFFORT = 2.0, 0.5      # the same between scenes, where a photo is worth about -4 to 4; and what it says that somebody took many photos of a scene


def software(r):
    """[kept?, why, the better photo]: what decide.py chose, also where the user has decided since."""
    return r["auto"] if r["final"] is None or r["final"][1] == "user" else r["final"]


def looks(data):
    """({photo: fingerprint beside the average of the folder}, {photo: fingerprint beside the average of many public photos}). In a folder that holds
    one place alone, its own average hides how alike the photos are."""
    if not (data / "embed_siglip.npz").exists():
        return {}, {}
    with np.load(place.ours("clip/nature.npz")) as k:
        usual = k["mean"]
    with np.load(data / "embed_siglip.npz") as e:
        names, v = e["names"].tolist(), e["whole"][:, 1].astype(np.float32)
    unit = lambda x: x / (np.linalg.norm(x, axis=1, keepdims=True) + 1e-6)
    return dict(zip(names, unit(v - v.mean(0)))), dict(zip(names, unit(unit(v) - usual)))


def interest(data):
    """{photo: how much people like such a picture}: what two models say that know nothing of its scene, so photos of different scenes can be compared."""
    out = collections.Counter()
    for file, column in (("finegrain.npz", "score"), ("taste.npz", "taste")):
        if (data / file).exists():
            with np.load(data / file) as z:
                x = np.nan_to_num(z[column].astype(float))
                out.update(dict(zip(z["names"].tolist(), ((x - x.mean()) / (x.std() + 1e-6)).tolist())))
    return out


def similar(a, b):
    """0 to 1 for every row of a and of b: from another picture to the same one."""
    return np.clip((a @ b.T - LIKE) / (SAME - LIKE), 0, 1)


def line(worth, near, beside=None):
    """Puts photos in order: always the one that is worth the most beside those that stand before it. near: how alike they are, 0 to 1.
    beside: how alike each is to photos that are there already. [(photo, worth beside them), ...]"""
    worth, out, left = np.array(worth, float), [], np.ones(len(worth), bool)
    most = np.zeros(len(worth)) if beside is None or not beside.size else beside.max(1)
    while left.any():
        now = np.where(left, worth - most, -np.inf)
        i = int(now.argmax())
        out.append((i, float(now[i])))
        left[i], most = False, np.maximum(most, near[i])
    return out


def order(rows, scenes, data):
    """What order.json holds."""
    at, (seen, shows), liked = {r["name"]: r for r in rows}, looks(data), interest(data)
    none = np.zeros(1, np.float32)
    points = lambda n: sum(p[1] for p in at[n]["parts"])
    stand = lambda names, by: np.array([by.get(n, none) for n in names]) if all(n in by for n in names) else np.eye(len(names), dtype=np.float32)
    firsts, extras, soft, back, instead = [], [], [], [], {}
    for s in scenes:
        names = s["photos"]
        near = similar(*[stand(names, shows if all(at[n]["type"] in ("view", "portrait") for n in names) else seen)] * 2)
        i = {n: k for k, n in enumerate(names)}
        units, taken = [], set()                          # a set, such as the exposures of an HDR picture, goes and stays as one
        for n in names:
            if software(at[n])[0] and n not in taken:
                units.append([m for m in (at[n]["set"] or {}).get("photos", []) if m in i and software(at[m])[:2] == [True, "set"]] if software(at[n])[1] == "set" else [n])
                units[-1] = units[-1] or [n]
                taken |= set(units[-1])
        head = [max(u, key=points) for u in units]
        k = [i[n] for n in head]
        ranks, least = line([points(n) for n in head], PULL * near[np.ix_(k, k)]), math.inf
        blurred = bool(ranks) and all(at[n]["focus"][0] == "soft" for n in units[ranks[0][0]])      # kept only because the scene has nothing better: the first to go
        for c, (j, worth) in enumerate(ranks):
            least = min(least, worth - ranks[0][1] - NEXT * math.log(c + 1))      # never more than of one that stands before it: that one stays longer
            (soft if blurred else extras if c else firsts).append((least, units[j], len(names)))
            if c:
                over = max((q for q, _ in ranks[:c]), key=lambda q: near[k[j], k[q]])
                instead |= {n: head[over] for n in units[j]}
        out = [n for n in names if not software(at[n])[0] and software(at[n])[1] in BACK]
        if out and units:
            o, full = [i[n] for n in out], len(units)
            for c, (j, worth) in enumerate(line([points(n) for n in out], PULL * near[np.ix_(o, o)], PULL * near[np.ix_(o, k)])):
                back.append((worth - ranks[0][1] - NEXT * math.log(full + c + 1), out[j]))
    # whole scenes: the most interesting first, and each a little different from those before it
    heads = [max(u, key=points) for _, u, _ in firsts]
    worth = [liked[n] + EFFORT * math.log(size) for n, (_, _, size) in zip(heads, firsts)]
    ranked = [firsts[j][1] for j, _ in line(worth, APART * similar(*[stand(heads, shows)] * 2))] if firsts else []
    ranked += [u for _, u, _ in sorted(extras, key=lambda x: -x[0])] + [u for _, u, _ in sorted(soft, key=lambda x: -x[0])]
    kept, out, n = sum(map(len, ranked)), {}, 0
    least = max(1, round(LEAST * kept))
    for u in ranked:
        n += len(u)
        t = 0 if n <= least else min(MIDDLE, math.ceil(MIDDLE * (n - least) / max(1, kept - least)))
        for m in u:
            out[m] = [t, [False, "fewer" if m in instead else "scene", instead.get(m)]]
    back.sort(key=lambda x: -x[0])
    for c, (_, m) in enumerate(back, 1):
        out[m] = [MIDDLE + math.ceil((END - MIDDLE) * c / len(back)), [True, "more", None]]
    return {n: out.get(n, [None, None]) for n in at}


def write(data):
    """Writes order.json for a collection, from its catalog."""
    c = json.loads((data / "catalog.json").read_text("utf-8"))
    out = order(c["photos"], c["scenes"], data)
    system.save(data / "order.json", json.dumps(out, separators=(",", ":")))
    return out


if __name__ == "__main__":
    print(sum(v[0] is not None and v[0] <= MIDDLE for v in write(place.DATA).values()), "photos in the middle")
