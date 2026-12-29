"""Step 1g: which birds are in a photo, for the filter in the Library. BioCLIP 2 compares each bird, cut out with a little room around it, with the names of
1,002 birds (models/bioclip2/birds.npz, scripts/get_bird_names.py). Birds that were photographed one after the other are mostly the same few kinds. So between two
that look alike the one that is common in this collection is more likely, and a kind counts only when it is seen clearly often enough. Decides nothing about keeping.
Writes data/species.json: {photo: [kind, ...]}, the main bird's first. usage: species.py"""
import collections
import json
import time
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np

import decide
import device
import place

MODEL = place.MODELS / "bioclip2"
SIDE, MOST = 224, 4           # pixels of a bird as the model sees it; birds of one photo that are looked at
SMALL = 0.035                 # a bird smaller than this share of the frame's longer side is not told apart
SURE, CLEAR = 0.55, 0.85      # how sure one must be of a bird; and the model by itself at least once in the collection, for that kind to be on the list
RARE = 0.5                    # so many birds of every kind are taken for granted when the kinds of the collection are counted
OFTEN, SHARE = 3, 0.01        # a kind needs so many photos, and this share of the photos with birds: single strange names are mistakes


def network():
    import timm
    import torch
    from safetensors.torch import load_file
    from timm.models.vision_transformer import checkpoint_filter_fn
    net = timm.create_model("vit_large_patch14_clip_224", pretrained=False, num_classes=768)
    w = {k: v for k, v in load_file(MODEL / "open_clip_model.safetensors").items() if k.startswith("visual.")}
    net.load_state_dict(checkpoint_filter_fn(w, net))
    net = device.ready(net, device.kind())
    mean, std = (torch.tensor(v).view(1, 3, 1, 1).to(device.name()) for v in ((.48145466, .4578275, .40821073), (.26862954, .26130258, .27577711)))
    with np.load(place.ours("bioclip2/birds.npz")) as z:
        names, words, scale = z["names"].tolist(), torch.from_numpy(z["v"]).float().to(device.name()), float(z["scale"])

    @torch.inference_mode()
    def see(birds):
        x = ((torch.from_numpy(np.stack(birds)[..., ::-1].copy()).to(device.name()).permute(0, 3, 1, 2).float() / 255 - mean) / std).to(device.kind())
        v = torch.nn.functional.normalize(net(x).float(), dim=-1)
        return (scale * v @ words.T).softmax(-1).cpu().numpy()
    return see, names


def birds(p):
    """The birds of a photo that are large and whole enough, the main one first, cut out as squares."""
    big = [s for s in p["subjects"] if s["cls"] == "bird" and decide.centre(s)[1] > SMALL * max(p["w"], p["h"])]
    big.sort(key=lambda s: (s is not p["main"], -s["area"]))
    im = place.screen(p["name"]) if big else None
    out = []
    for s in big[:MOST]:
        k = im.shape[1] / p["w"]
        x0, y0, x1, y1 = (v * k for v in s["box"])
        half = 0.58 * max(x1 - x0, y1 - y0)
        z = SIDE / (2 * half)
        out.append(cv2.warpAffine(im, np.float32([[z, 0, SIDE / 2 - z * (x0 + x1) / 2], [0, z, SIDE / 2 - z * (y0 + y1) / 2]]), (SIDE, SIDE),
                                  flags=cv2.INTER_AREA if z < 1 else cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE))
    return p["name"], out


def settled(p):
    """How likely each bird (row) is of each kind, once it is known which kinds are common among all of them."""
    q = p * (p.sum(0) + RARE)
    return q / np.maximum(q.sum(1, keepdims=True), 1e-12)


def main():
    start = time.time()
    todo = [p for p in decide.prepared()[0] if any(s["cls"] == "bird" for s in p["subjects"])]
    found, best = {}, collections.defaultdict(float)
    if todo and (MODEL / "open_clip_model.safetensors").exists():
        see, names = network()
        with ThreadPoolExecutor(8) as pool:
            cut = list(pool.map(birds, todo))
        flat = [(n, b) for n, bs in cut for b in bs]
        many = device.batch(64)
        first = np.concatenate([see([b for _, b in flat[i:i + many]]) for i in range(0, len(flat), many)] or [np.zeros((0, len(names)))])
        for (n, _), p in zip(flat, settled(first)):
            found.setdefault(n, []).append((names[int(p.argmax())], float(p.max())))
        for k, s in zip(first.argmax(1), first.max(1)):
            best[names[k]] = max(best[names[k]], float(s))
    seen = collections.Counter(k for bs in found.values() for k in {k for k, s in bs if s >= SURE})
    real = {k for k, n in seen.items() if n >= max(OFTEN, SHARE * len(found)) and best[k] >= CLEAR}
    out = {n: list(dict.fromkeys(k for k, s in bs if s >= SURE and k in real)) for n, bs in found.items()}
    part = place.DATA / "species.part"
    part.write_text(json.dumps({n: k for n, k in out.items() if k}), encoding="utf-8")
    part.replace(place.DATA / "species.json")
    print(len(found), "photos with birds;", collections.Counter(k for ks in out.values() for k in ks).most_common(12), round(time.time() - start), "s")


if __name__ == "__main__":
    main()
