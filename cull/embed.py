"""Step 1d: what a general vision model (SigLIP2) sees in a photo, as numbers that taste.py learns from. Decides nothing; reads photos only.
DINOv3, which was never told what pictures mean, sees shapes and layout; its answer is one of the measures of tree.py and not part of taste.
The photo keeps its proportions (a squeezed photo looks badly composed) and is seen whole, because a disturbance is usually at the edge.
It gives [one vector for the whole, the mean and the strongest answer over the places, and the mean of each cell of a 3x3 grid].

    embed(paths, model, out)    adds to out (.npz: names, whole (float16), cells (float16)); what is already there is not done again
usage: embed.py [siglip|dino]   all the photos of data/meta.jsonl (their screen-size copies) into data/embed_<model>.npz"""
import pathlib
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image, ImageOps

import device
import place

MODELS = dict(siglip=("vit_so400m_patch16_siglip_512.v2_webli", 512), dino=("vit_large_patch16_dinov3.lvd1689m", 512))
GRID = 3


def shape(w, h, side, patch=16):
    """Height and width with the same proportions and about side*side pixels, in whole patches."""
    k = side / np.sqrt(w * h)
    return max(patch, round(h * k / patch) * patch), max(patch, round(w * k / patch) * patch)


def load(path, side):
    im = Image.open(path)
    im.draft("RGB", (side * 2, side * 2))
    im = ImageOps.exif_transpose(im).convert("RGB")
    h, w = shape(*im.size, side)
    return np.asarray(im.resize((w, h), Image.BICUBIC), np.uint8)


def network(model):
    import timm
    import torch
    name, side = MODELS[model]
    kind = device.kind(wide=model == "dino")          # DINOv3 answers "not a number" in float16
    here = place.MODELS / model / "model.safetensors"  # without it, from the folder in which the library keeps what it downloaded
    net = device.ready(timm.create_model(name, pretrained=True, num_classes=0, **(dict(pretrained_cfg_overlay=dict(file=str(here))) if here.exists() else {}), **({} if model == "dino" else dict(dynamic_img_size=True))), kind)
    c = net.pretrained_cfg
    mean, std = (torch.tensor(c[k]).view(1, 3, 1, 1).to(device.name()) for k in ("mean", "std"))

    @torch.inference_mode()
    def see(batch):
        x = ((torch.from_numpy(batch).to(device.name()).permute(0, 3, 1, 2).float() / 255 - mean) / std).to(kind)
        gh, gw = x.shape[2] // 16, x.shape[3] // 16
        t = net.forward_features(x)
        whole = net.forward_head(t, pre_logits=True).float()
        p = t[:, net.num_prefix_tokens:].float()
        cells = device.averages(p.transpose(1, 2).reshape(len(p), -1, gh, gw), GRID).flatten(2).transpose(1, 2)
        return torch.stack([whole, p.mean(1), p.amax(1)], 1).half().cpu().numpy(), cells.half().cpu().numpy()
    return see, side


def embed(paths, model, out, batch=12, threads=8):
    out = pathlib.Path(out)
    names, whole, cells = [], [], []
    if out.exists():
        with np.load(out) as z:                           # closed again: Windows does not replace a file that is open
            names, whole, cells = z["names"].tolist(), list(z["whole"]), list(z["cells"])
    done = set(names)
    todo = {n: p for n, p in paths.items() if n not in done}
    if not todo:
        return 0
    see, side = network(model)
    batch = device.batch(batch)
    start, waiting, seen, saved = time.time(), {}, 0, time.time()

    def run(items):
        a, b = see(np.stack([i for _, i in items]))
        if not (np.isfinite(a).all() and np.isfinite(b).all()):
            raise ValueError(f"{model} gave an answer that is not a number")
        names.extend(n for n, _ in items), whole.extend(a), cells.extend(b)

    def save():
        part = out.with_suffix(".part.npz")
        np.savez(part, names=np.array(names), whole=np.array(whole), cells=np.array(cells))
        part.replace(out)

    keys = list(todo)
    with ThreadPoolExecutor(threads) as pool:
        for i in range(0, len(keys), 96):
            for n, im in zip(keys[i:i + 96], pool.map(lambda n: load(todo[n], side), keys[i:i + 96])):
                waiting.setdefault(im.shape, []).append((n, im))
                if len(waiting[im.shape]) == batch:
                    run(waiting.pop(im.shape))
            seen = min(i + 96, len(keys))
            if i % 96 == 0:
                print(model, seen, "of", len(keys), f"{time.time() - start:.0f}s", flush=True)
            if time.time() - saved > 300:
                save()
                saved = time.time()
    for items in waiting.values():
        for i in range(0, len(items), batch):
            run(items[i:i + batch])
    save()
    print(model, "done", len(keys), f"{time.time() - start:.0f}s", flush=True)
    return len(keys)


if __name__ == "__main__":
    import decide
    copy = lambda n: p if (p := place.CACHE / "view" / f"{n}.jpg").exists() else place.jpg(n)
    model = sys.argv[1] if len(sys.argv) > 1 else "siglip"
    embed({r["name"]: copy(r["name"]) for r in decide.lines("meta.jsonl")}, model, place.DATA / f"embed_{model}.npz", batch=8 if model == "dino" else 12)
