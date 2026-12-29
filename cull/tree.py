"""Step 2b: one decision tree model over everything that was measured, 24 measures of light, sharpness, edges, faces and place, and beside it the
answers of the three models that look at the whole picture (taste.py). Learned from the public series, where people chose between photos of one scene;
tried on series it never saw, and on the user's own choices, which it never saw either.

For two photos of a scene it gives the chance that people prefer the first; a photo's number is its mean chance against the rest of its scene.
usage: tree.py              writes data/tree.npz for this collection
       tree.py --train      learns again and writes models/tree.pkl"""
import itertools
import json
import pickle
import sys

import numpy as np

import decide
import place

MODEL = place.ours("tree.pkl")
MODELS = dict(scene=1.0, fine=1.0, crop=0.5, dino=0.5)      # how much each model's answer moves the odds, beside the trees
TREES = 5                     # their mean is steadier than one


def table(data):
    """(names, columns, one row per photo) of a collection."""
    rows = {r["name"]: r for r in map(json.loads, open(data / "signals.jsonl", encoding="utf-8"))}
    t = np.load(data / "taste.npz")
    parts = {n: dict(zip(t["names"].tolist(), t[n].tolist())) for n in t.files if n not in ("names", "taste")}      # taste is the sum of the others
    import signals
    cols = [c for c in signals.NAMES if c not in ("scene", "fine", "dino")] + sorted(parts)
    names = list(rows)
    get = lambda n, c: parts[c].get(n) if c in parts else rows[n].get(c)
    return names, cols, np.array([[np.nan if (v := get(n, c)) is None else v for c in cols] for n in names], np.float32)


def compare(X, a, b):
    """What the model sees of two photos: how they differ, and what both are like."""
    d = X[a] - X[b]
    one = np.isnan(X[a]) != np.isnan(X[b])                # a face in one of them only is a difference too
    d[one] = np.nan
    return np.hstack([d, (X[a] + X[b]) / 2])


def chances(model, X, a, b):
    """The chance that people prefer a to b. The trees are asked both ways round, so that the order of the two does not matter."""
    odds = np.zeros(len(a))
    for t in model["trees"]:
        p, q = (t.predict_proba(compare(X[:, model["use"]], i, j))[:, 1] for i, j in ((a, b), (b, a)))
        p = np.clip((p + 1 - q) / 2, 0.01, 0.99)
        odds += np.log(p / (1 - p)) / len(model["trees"])
    for k, share in model["models"].items():
        odds += share * np.nan_to_num(X[a, k] - X[b, k])
    return 1 / (1 + np.exp(-odds))


def numbers(model, X, scenes):
    """Each photo's mean chance against the others of its scene, as odds."""
    a, b = (np.array(v, int) for v in zip(*[(i, j) for s in scenes for i in s for j in s if i != j])) if any(len(s) > 1 for s in scenes) else (np.zeros(0, int),) * 2
    p = chances(model, X, a, b) if len(a) else np.zeros(0)
    total, n = np.bincount(a, p, len(X)), np.bincount(a, minlength=len(X))
    mean = np.clip(np.where(n, total / np.maximum(n, 1), 0.5), 0.02, 0.98)
    return np.log(mean / (1 - mean))


def reasons(model, X, scenes, size=1.0):
    """How much each measure moved each photo's number: what is left when the photos of the scene are all the same in it. One column per measure."""
    full, out = numbers(model, X, scenes), np.zeros(X.shape, np.float32)
    here = [np.array(s) for s in scenes if len(s) > 1]
    for k in range(X.shape[1]):
        same = X.copy()
        for s in here:
            v = X[s, k]
            same[s, k] = np.nan if np.isnan(v).all() else np.nanmean(v)
        out[:, k] = full - numbers(model, same, scenes)
    return out / size


def lessons(names, series):
    """(first, second, how many preferred the first, weight): every pair both ways round; a scene with many pairs weighs less for each."""
    at = {n: i for i, n in enumerate(names)}
    rows = [x for x in series if x[1] in at and x[2] in at]
    n = {}
    for x in rows:
        n[x[0]] = n.get(x[0], 0) + 1
    a, b = np.array([(at[x[1]], at[x[2]]) for x in rows]).T
    return a, b, np.array([x[3] for x in rows], float), np.array([1 / np.sqrt(n[x[0]]) for x in rows]), np.array([x[0] for x in rows])


def fit(X, a, b, sure, weight, seed=0, **how):
    """One tree model; every pair is shown both ways round."""
    from sklearn.ensemble import HistGradientBoostingClassifier
    d = X.shape[1]
    both = np.vstack([compare(X, a, b), compare(X, b, a)])
    model = HistGradientBoostingClassifier(**(dict(learning_rate=0.04, max_iter=260, max_leaf_nodes=16, min_samples_leaf=40, l2_regularization=5.0, max_features=0.4) | how), random_state=seed)
    y = np.r_[np.ones(len(a)), np.zeros(len(a))]
    # the share of people who preferred the better one says how much the pair teaches
    return model.fit(both, y, np.r_[weight, weight] * np.r_[2 * sure - 1, 2 * sure - 1].clip(0.05))


def right(p, scenes):
    """Share of the pairs answered as the people did, each scene counting once."""
    ok = (p > 0.5) + 0.5 * (p == 0.5)
    return float(np.mean([ok[scenes == s].mean() for s in np.unique(scenes)]))


def learn(names, cols, X, series):
    a, b, sure, weight, _ = lessons(names, series)
    use = [i for i, c in enumerate(cols) if c not in MODELS]
    return dict(trees=[fit(X[:, use], a, b, sure, weight, seed=s) for s in range(TREES)], use=use, models={cols.index(k): v for k, v in MODELS.items() if k in cols})


def trial(cols, model):
    """How often the model agrees with the people in public scenes that it never saw."""
    import fgaes
    import public
    out = {}
    for part in ("val", "test"):
        n, c, Y = table(public.where("test"))
        a, b, _, _, s = lessons(n, fgaes.series(part))
        Y = Y[:, [c.index(k) for k in cols]]
        out[part] = right(chances(model, Y, a, b), s)
    return out


def train():
    import fgaes
    import public
    names, cols, X = table(public.where("train"))
    series = fgaes.series("train")
    model = learn(names, cols, X, series)
    spread = float(np.std(numbers(model, X, [[i for i, _ in g] for g in groups_of(names)])))
    pickle.dump(dict(model=model, cols=cols, spread=spread), open(MODEL, "wb"))
    print(len(lessons(names, series)[0]), "pairs,", len(cols), "measures; right in scenes it never saw:", {k: round(v, 3) for k, v in trial(cols, model).items()})


def groups_of(names):
    """[(row, name)] for each public scene: the name begins with its number."""
    by = {}
    for i, n in enumerate(names):
        by.setdefault(n.split("-")[0], []).append((i, n))
    return by.values()


def main():
    """The number of every photo of this collection, against the others of its scene and kind."""
    names, cols, X = table(decide.DATA)
    saved = pickle.load(open(MODEL, "rb"))                # our own file; pickle must not be used on anybody else's
    X, at = X[:, [cols.index(k) for k in saved["cols"]]], {n: i for i, n in enumerate(names)}
    groups = decide.prepared()[1]
    scenes = [[at[p["name"]] for p in g if (p["type"] in decide.CALM) == calm] for g in groups for calm in (True, False)]
    n = numbers(saved["model"], X, [s for s in scenes if s]) / saved["spread"]
    # the reasons are shown to the user; for the birds the tree is not used
    why = reasons(saved["model"], X, [s for s, calm in zip(scenes, itertools.cycle((True, False))) if s and calm], saved["spread"])
    np.savez(decide.DATA / "tree.npz", names=np.array(names), tree=n.astype(np.float32), cols=np.array(saved["cols"]), why=why)
    print(len(names), "photos have a number")


if __name__ == "__main__":
    if "--train" in sys.argv:
        train()
    elif (decide.DATA / "signals.jsonl").exists():
        main()
