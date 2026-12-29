"""Step 2: which of two photos of a scene people would choose, as one number per photo. Learned from the public FGAesthetics series, where people
did choose between photos of one scene. A photo is what vision models see in it (embed.py, finegrain.py); only differences inside a series count.

usage: taste.py             writes data/taste.npz for the photos of this collection
       taste.py --train     learns again from the public series (datasets/fgaes), tests on series it did not see, and writes models/taste.npz"""
import sys

import numpy as np
import torch

import device
import place

MODEL = place.ours("taste.npz")
BLOCKS, KINDS = ("siglip", "fine"), ("natural_", "crop_")
CROPS = 0.5                   # how much the lesson about composition counts beside the one about scenes


def read(folder, prefix=""):
    """(names, {block: features}), each vector scaled to length one."""
    unit = lambda x: x / (np.linalg.norm(x, axis=-1, keepdims=True) + 1e-6)
    z, f = np.load(folder / f"{prefix}siglip.npz"), np.load(folder / "finegrain.npz")
    at = {n: i for i, n in enumerate(f["names"].tolist())}
    rows = [i for i, n in enumerate(z["names"].tolist()) if n in at]
    names = z["names"][rows].tolist()
    return names, dict(siglip=unit(z["whole"].astype(np.float32)[rows]).reshape(len(names), -1), fine=unit(f["vector"].astype(np.float32)[[at[n] for n in names]]))


def more(folder, prefix, names, block="dino"):
    """The features of a model that is not part of taste, in the order of names. Photos that were not computed have nan; None when no photo was."""
    if not (folder / f"{prefix}{block}.npz").exists():
        return None
    z = np.load(folder / f"{prefix}{block}.npz")
    at, x = {n: i for i, n in enumerate(z["names"].tolist())}, z["whole"].astype(np.float32)
    x = np.concatenate([x / (np.linalg.norm(x, axis=-1, keepdims=True) + 1e-6), np.full_like(x[:1], np.nan)])
    return x[[at.get(n, -1) for n in names]].reshape(len(names), -1)


def index(names, pairs):
    at = {n: i for i, n in enumerate(names)}
    return np.array([(at[a], at[b]) for _, a, b, *_ in pairs])


def fit(X, pairs, sure=None, scenes=None, l2=1.0, steps=12, start=None):
    """Logistic regression on the differences (Newton's method). pairs: rows of (better, worse) in X. Every scene weighs the same.
    l2: how strongly the line is held to start (or to nothing)."""
    D = X[pairs[:, 0]] - X[pairs[:, 1]]
    y = torch.ones(len(D), device=D.device) if sure is None else torch.as_tensor(np.asarray(sure), dtype=torch.float32, device=D.device)
    weight = torch.ones(len(D), device=D.device)
    if scenes is not None:
        _, back, n = np.unique(scenes, return_inverse=True, return_counts=True)
        weight = torch.as_tensor(1 / np.sqrt(n[back]), dtype=torch.float32, device=D.device)
    base = torch.zeros(D.shape[1], device=D.device) if start is None else start
    w, eye = base.clone(), torch.eye(D.shape[1], device=D.device)
    for _ in range(steps):
        p = torch.sigmoid(D @ w)
        g = D.T @ (weight * (p - y)) + l2 * (w - base)
        H = (D * (weight * p * (1 - p)).clamp_min(1e-6)[:, None]).T @ D + l2 * eye
        step = torch.linalg.solve(H, g)
        w = w - step
        if step.abs().max() < 1e-4:
            break
    return w


def lesson(name, X, rows, sure, scenes, usual):
    """Weights for one block of features, with the mean and the spread of their answers over the usual photos."""
    ok = ~np.isnan(X[rows, 0]).any(1)
    w = fit(torch.from_numpy(np.nan_to_num(X)).to(device.name()), rows[ok], np.asarray(sure)[ok], np.asarray(scenes)[ok]).cpu().numpy()
    s = usual @ w
    return {name: w, name + "_mean": np.nanmean(s), name + "_spread": np.nanstd(s)}


def number(blocks, model):
    """Each model's answer, in units of its own spread over the public photos, added up."""
    parts = {k: sum((blocks[b] @ model[k + b] - model[k + b + "_mean"]) / model[k + b + "_spread"] for b in BLOCKS) for k in KINDS}
    return (parts["natural_"] + CROPS * parts["crop_"]) / model["spread"]


def parts(blocks, model):
    """The answers one by one, for tree.py."""
    one = lambda k, b: (blocks[b] @ model[k + b] - model[k + b + "_mean"]) / model[k + b + "_spread"]
    out = dict(scene=one("natural_", "siglip"), fine=one("natural_", "fine"), crop=one("crop_", "siglip") + one("crop_", "fine"))
    if blocks.get("dino") is not None and "natural_dino" in model:
        out["dino"] = one("natural_", "dino")
    return {k: v.astype(np.float32) for k, v in out.items()}


def train():
    """Two lessons: photos of one scene (what is seen, when, how sharp), and crops of one photo, which differ in the composition alone."""
    import fgaes
    natural, crops, model = read(fgaes.ROOT / "features"), read(fgaes.ROOT / "features/crop"), {"spread": 1.0}
    dino = more(fgaes.ROOT / "features", "", natural[0])
    if dino is not None:
        natural[1]["dino"] = dino
    for kind, (names, blocks) in zip(KINDS, (natural, crops)):
        series = fgaes.series("train", kind.strip("_"))
        rows, sure, scenes = index(names, series), [x[3] for x in series], [x[0] for x in series]
        for b in blocks:
            model |= lesson(kind + b, blocks[b], rows, sure, scenes, natural[1][b])
    model["spread"] = number(natural[1], model).std()
    for kind, (names, blocks) in zip(KINDS, (natural, crops)):
        s, i = number(blocks, model), index(names, fgaes.series("test", kind.strip("_")))
        print(f"{kind}test {np.mean(s[i[:, 0]] > s[i[:, 1]]):.3f} of {len(i)} pairs right")
    np.savez(MODEL, **model)


if __name__ == "__main__":
    if "--train" in sys.argv:
        train()
    names, blocks = read(place.DATA, "embed_") if (place.DATA / "embed_siglip.npz").exists() else ([], None)
    if names:
        model, blocks["dino"] = dict(np.load(MODEL)), more(place.DATA, "embed_", names)
        np.savez(place.DATA / "taste.npz", names=np.array(names), taste=number(blocks, model).astype(np.float32), **parts(blocks, model))
    print(len(names), "photos have a number")
