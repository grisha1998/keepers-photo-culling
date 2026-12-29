"""How close is a way of choosing to the user's own choices? One honest measure for every idea.

What the user said comes from three places: the rounds in the tool (a verdict on every photo of a scene), the check of pairs, and the chat.
From it: pairs (better, worse) of photos of one scene, and whole scenes with what was kept. Whole scenes that the user only approved
(data/scenes.jsonl) are not used: they were chosen by the algorithm, so they would flatter it. Only what they changed in them is.

    pairs()                     [(scene, better, worse, source)]
    agreement(score, pairs)     share of the pairs in which the better photo has the higher score; each scene counts once
    versus(new, old, pairs)     is one way really better than another, or is it luck: the only thing that lets a change in
    chosen(pick, scenes)        how many kept photos a choice of whole scenes would lose
    ndcg(score, worth)          is the best photo of a scene at the top
    recall(score, best, share)  how often the best photo is kept when only this share of all photos may stay
usage: bench.py    prints what there is, and the measure of the simple ways"""
import collections
import csv
import itertools
import json
import sys

import numpy as np

import decide
import place

sys.path.insert(0, str(place.ROOT / "cull/app"))
import store

LEVEL = {"5": 5, "4": 4, "3": 3, "bad": 0}
HOLD = 5                      # parts for testing on scenes that were not learned from


def verdicts():
    """{photo: "5" | "4" | "3" | "equal" | "bad" | "merge"}; the rounds have the last word over the chat."""
    v, chat = {}, place.LABELS
    for r in csv.DictReader(open(chat, encoding="utf-8")) if chat.exists() else []:
        if r["verdict"] in ("keep", "reject", "not_chosen"):
            v[r["name"]] = "3" if r["verdict"] == "keep" else "bad"
    return v | {n: x for n, x in store.Choices(decide.DATA / "choices.jsonl").replay()["verdicts"].items() if x}


def pairs(groups=None):
    """Pairs that a wrong answer in would matter: "equal" photos and photos kept with the same number of stars say nothing."""
    groups = groups or decide.prepared()[1]
    v, where = verdicts(), {p["name"]: i for i, g in enumerate(groups) for p in g}
    out = {}
    for i, g in enumerate(groups):
        for a, b in itertools.combinations([p["name"] for p in g if v.get(p["name"]) in LEVEL], 2):
            if LEVEL[v[a]] != LEVEL[v[b]]:
                better, worse = (a, b) if LEVEL[v[a]] > LEVEL[v[b]] else (b, a)
                out[better, worse] = (i, better, worse, "stars" if LEVEL[v[worse]] else "round")
    for thrown, stays, answer in decide.answered():
        if answer != "both":
            better, worse = (stays, thrown) if answer == "agree" else (thrown, stays)
            if where.get(better) == where.get(worse) and (worse, better) not in out:
                out[better, worse] = (where[better], better, worse, "check")
    changed = {}
    for s in (s for f in ("scenes.jsonl", "review.jsonl") if (decide.DATA / f).exists() for s in decide.lines(f) if s.get("kind", "scene") == "scene"):
        changed.pop(s["number"], None)
        if s["kept"] and s.get("was"):                    # what the user changed in a scene they went over is a choice of their own
            changed[s["number"]] = [(b, w) for b in s["kept"] for w in s["kept"] if s["kept"][b] and not s["was"].get(b) and s["was"].get(w) and not s["kept"][w]]
    for better, worse in (p for ps in changed.values() for p in ps):
        if where.get(better) is not None and where[better] == where.get(worse) and (worse, better) not in out:
            out[better, worse] = (where[better], better, worse, "change")
    return list(out.values())


def agreement(score, some):
    """score: {photo: number}. A tie counts half. A scene with many pairs weighs as much as one with a single pair."""
    by = collections.defaultdict(list)
    for scene, a, b, *_ in some:
        if a in score and b in score:
            by[scene].append(0.5 + 0.5 * np.sign(score[a] - score[b]))
    return (float(np.mean([np.mean(x) for x in by.values()])), len(by)) if by else (float("nan"), 0)


def spread(score, some, n=400):
    """The range that chance alone leaves the agreement in (90%), drawing the scenes again and again."""
    scenes = sorted({p[0] for p in some})
    by = collections.defaultdict(list)
    for p in some:
        by[p[0]].append(p)
    rng, one = np.random.default_rng(0), {s: agreement(score, by[s])[0] for s in scenes}
    x = np.array([one[s] for s in scenes if one[s] == one[s]])
    return tuple(round(float(q), 3) for q in np.percentile([rng.choice(x, len(x)).mean() for _ in range(n)], [5, 95]))


def by_scene(score, some):
    """{scene: share of its pairs answered right}"""
    by = collections.defaultdict(list)
    for scene, a, b, *_ in some:
        if a in score and b in score:
            by[scene].append(0.5 + 0.5 * np.sign(score[a] - score[b]))
    return {s: float(np.mean(x)) for s, x in by.items()}


def versus(new, old, some, n=4000):
    """Two ways on the same pairs. The scenes are drawn again and again, because the pairs of one scene are not independent of each other.
    gain: how much better the new one is; low, high: where the gain is with 95% certainty; luck: how often a gain like this comes by chance
    (scenes turned round at random); won, lost: pairs that only one of the two answers right (McNemar), and the chance of such a split."""
    a, b = by_scene(new, some), by_scene(old, some)
    d = np.array([a[s] - b[s] for s in sorted(a.keys() & b.keys())])
    rng = np.random.default_rng(0)
    drawn = rng.choice(d, (n, len(d))).mean(1)
    turned = (rng.choice((-1, 1), (n, len(d))) * d).mean(1)
    right = lambda score: np.array([score[x[1]] > score[x[2]] for x in some if all(m in new and m in old for m in x[1:3])])
    r, q = right(new), right(old)
    won, lost = int((r & ~q).sum()), int((q & ~r).sum())
    from scipy.stats import binomtest
    return dict(gain=float(d.mean()), low=float(np.percentile(drawn, 2.5)), high=float(np.percentile(drawn, 97.5)), luck=float((turned >= d.mean() - 1e-12).mean()),
                won=won, lost=lost, mcnemar=float(binomtest(won, won + lost).pvalue) if won + lost else 1.0, scenes=len(d))


def ndcg(score, worth, k=1):
    """worth: [{photo: how good people found it, 0 to 1}] for each scene. 1 when the best k photos are on top in the right order."""
    out = []
    for w in worth:
        gain = lambda names: sum((2 ** (3 * w[n]) - 1) / np.log2(i + 2) for i, n in enumerate(names[:k]))
        out.append(gain(sorted(w, key=lambda n: -score[n])) / max(1e-9, gain(sorted(w, key=lambda n: -w[n]))))
    return float(np.mean(out))


def recall(score, worth, share):
    """How often the best photo of a scene stays when only this share of all the photos may stay: the first of every scene, and then those that
    are closest behind the first of their own scene. None when even one of each scene is more than that."""
    first = [max(w, key=lambda n: score[n]) for w in worth]
    room = round(share * sum(map(len, worth))) - len(worth)
    if room < 0:
        return None
    rest = sorted(((score[f] - score[n], n) for w, f in zip(worth, first) for n in w if n != f))
    kept = set(first) | {n for _, n in rest[:room]}
    return float(np.mean([max(w, key=w.get) in kept for w in worth]))


def judged(groups=None):
    """Scenes in which the user judged every photo and kept something: [(scene, photos, {photo: verdict})]."""
    groups, v = groups or decide.prepared()[1], verdicts()
    return [(i, g, {p["name"]: v[p["name"]] for p in g}) for i, g in enumerate(groups)
            if len(g) > 1 and all(p["name"] in v for p in g) and any(v[p["name"]] in store.KEPT for p in g)]


def chosen(pick, scenes):
    """pick: function from the photos of a scene to the names it keeps. A photo that the user called equal stands for the kept one it looks most like."""
    r = collections.Counter()
    for _, g, v in scenes:
        photo = {p["name"]: p for p in g}
        kept = [n for n in v if v[n] in store.KEPT]
        stands = {n: max(kept, key=lambda k: float(photo[n]["vec"] @ photo[k]["vec"])) for n in v if v[n] == "equal"}
        mine = set(pick(g)) & set(v)
        got = {stands.get(n, n) for n in mine if v[n] != "bad"}
        r += collections.Counter(photos=len(g), picked=len(mine), bad=sum(v[n] == "bad" for n in mine), kept=len(kept), lost=len(set(kept) - got), nothing_right=not got, scenes=1)
    return dict(r)


def alike(p, q):
    """0 to 1: how likely the user would call these two photos of a scene equal, so that it does not matter which one stays. Learned from the
    154 photos they called equal, against those they threw or kept beside another one: how much the two show the same, how much sharper one
    is where the camera focused, and, for birds, the time between them."""
    show = -np.log(1.002 - min(1.0, float(p["seen"] @ q["seen"])))
    if is_calm(p):
        c = q.get("pairs", {}).get(p["name"])
        x = -4.444 + 1.192 * show - 2.393 * (abs(c.get("focus", 0.0)) if c and "ev" in c else 0.3)
    else:
        x = -3.323 + 1.075 * show - 2.271 * np.log(1 + abs(p["t"] - q["t"]))
    return float(1 / (1 + np.exp(-x)))


def soft(pick, scenes):
    """The same mistakes as in chosen(), but weighed: a photo that was lost or kept for nothing counts only as far as no photo like it is on the other side.
    [(which way, photo, the photo most like it, how alike)]: "lost" the user kept it and the choice threw it, "extra" the other way round.
    A photo that the user called equal is as good as the kept one it looks most like: there the answer is known, 1."""
    out = []
    for _, g, v in scenes:
        photo = {p["name"]: p for p in g}
        mine, theirs = set(pick(g)) & set(v), {n for n in v if v[n] in store.KEPT}
        equal = {(n, max(theirs, key=lambda k: float(photo[n]["vec"] @ photo[k]["vec"]))) for n in v if v[n] == "equal"}
        like = lambda n, m: 1.0 if (n, m) in equal or (m, n) in equal else alike(photo[n], photo[m])
        for way, wrong, right in (("lost", theirs - mine, mine), ("extra", {n for n in mine if v[n] == "bad"}, theirs | {n for n in v if v[n] == "equal"})):
            for n in sorted(wrong):
                best = max(right, key=lambda m: like(n, m), default=None)
                out.append((way, n, best, like(n, best) if best else 0.0))
    return out


def is_calm(photo):
    return photo["type"] in decide.CALM


if __name__ == "__main__":
    photos, groups, hdr = decide.prepared()
    P, every = {p["name"]: p for p in photos}, pairs(groups)
    print("verdicts", collections.Counter(verdicts().values()))
    rng = np.random.default_rng(1)
    ways = dict(random={n: rng.random() for n in P}, later={p["name"]: p["t"] for p in photos}, first={p["name"]: -p["t"] for p in photos},
                rules={p["name"]: p["score"] for p in photos}, bright={p["name"]: p["luma"] for p in photos})
    for title, want in (("not birds", True), ("birds", False)):
        some = [x for x in every if is_calm(P[x[1]]) == want]
        print(title, collections.Counter(x[3] for x in some), "scenes", len({x[0] for x in some}), "whole", sum(is_calm(g[0]) == want for _, g, _ in judged(groups)))
        for name, s in ways.items():
            print("   ", name.ljust(8), "%.3f" % agreement(s, some)[0], spread(s, some), " rounds only %.3f" % agreement(s, [x for x in some if x[3] != "check"])[0])
