"""Learns what is a photo of nature, from the fingerprint that people.py takes of every photo anyway, and what all photos have in common as SigLIP 2 sees them.
The public series of FGAesthetics are the examples. What they show is told by SigLIP 2, by comparing them with the words below; nobody marked them by hand.
Needs the features of fgaes.py and the collections of public.py. Writes models/clip/nature.npz. usage: get_nature.py"""
import collections
import pathlib
import sys

import numpy as np
from sklearn.linear_model import LogisticRegression

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "cull"), str(ROOT / "cull/app")]
import search

KINDS = dict(
    nature=["a landscape photo of mountains", "a landscape photo of the sea or a beach", "a photo of a forest", "a photo of a lake or a river in nature", "a photo of a waterfall",
            "a photo of a sunset or a sunrise sky", "a photo of fields and hills", "a photo of rocks, a canyon or a desert", "a photo of a snowy landscape", "a photo of a garden or a park with trees"],
    plant=["a close photo of a flower", "a close photo of leaves or a plant", "a close photo of a mushroom"],
    animal=["a photo of a bird", "a photo of an animal", "a photo of a dog or a cat", "a photo of an insect", "a photo of fish"],
    city=["a photo of a building", "a photo of a city street", "a photo of a city skyline", "a photo of a bridge", "a photo of a statue or a monument", "a photo of a castle or a church", "a photo of a car or a boat"],
    person=["a portrait of a person", "a photo of a group of people", "a photo of a child", "a photo of people at a party", "a photo of a sport or a show"],
    thing=["a photo of food", "a photo of the inside of a room", "a photo of an object on a table", "a photo of a sign or text", "a photo of a museum exhibit"])
PARTS = "train", "test"


def shown():
    """{number of a series: what it shows}"""
    words = [(kind, text) for kind, texts in KINDS.items() for text in texts]
    z = np.load(ROOT / "datasets/fgaes/features/siglip.npz")
    v = z["whole"][:, 0].astype(np.float32)
    fits = v / np.linalg.norm(v, axis=1, keepdims=True) @ search.reader()([text for _, text in words]).T
    series = collections.defaultdict(list)
    for i, name in enumerate(z["names"].tolist()):
        series[int(name.split("-")[0])].append(i)
    return {s: words[fits[rows].mean(0).argmax()][0] for s, rows in series.items()}


def common():
    v = np.vstack([np.load(ROOT / f"collections/public_{part}/embed_siglip.npz")["whole"][:, 1] for part in PARTS]).astype(np.float32)
    return (v / np.linalg.norm(v, axis=1, keepdims=True)).mean(0)


def main():
    kind, X, y = shown(), {}, {}
    for part in PARTS:
        z = np.load(ROOT / f"collections/public_{part}/vectors.npz")
        k = np.array([kind.get(int(n.split("-")[0]), "") for n in z["names"].tolist()])
        X[part], y[part] = z["vectors"][k != ""], k[k != ""]
    learn = lambda x, k: LogisticRegression(C=1, max_iter=3000, class_weight="balanced").fit(x, k == "nature")
    says = learn(X["train"], y["train"]).predict(X["test"])
    print("landscapes that were found:", says[y["test"] == "nature"].mean().round(3), "| taken for one:", {k: says[y["test"] == k].mean().round(3) for k in KINDS if k != "nature"})
    m = learn(np.vstack([*X.values()]), np.concatenate([*y.values()]))
    np.savez(ROOT / "models/clip/nature.npz", v=m.coef_[0].astype(np.float32), b=np.float32(m.intercept_[0]), mean=common())


if __name__ == "__main__":
    main()
