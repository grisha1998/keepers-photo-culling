"""FGAesQ (Peking University, CVPR 2026): one number for how good a photo is among photos of the same series. Written again from the published
code without its loader, so that only plain numbers are read from the downloaded file. Same photo in, same number out.
    scorer() -> function(batch of RGB images of one shape, uint8 NHWC) -> scores 1..10 and 512 features"""
import pathlib

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

import device
import place

WEIGHTS = place.MODELS / "fgaesq/FGAesQ.pt"
SIDE = 352                    # 22 x 22 patches: the most that the model reads at once is 511


class QuickGELU(nn.Module):
    def forward(self, x):
        return x * torch.sigmoid(1.702 * x)


class Block(nn.Module):
    def __init__(self, d=768, heads=12):
        super().__init__()
        self.attn, self.ln_1, self.ln_2 = nn.MultiheadAttention(d, heads, batch_first=True), nn.LayerNorm(d), nn.LayerNorm(d)
        self.mlp = nn.ModuleDict(dict(c_fc=nn.Linear(d, 4 * d), gelu=QuickGELU(), c_proj=nn.Linear(4 * d, d)))

    def forward(self, x):
        y = self.ln_1(x)
        x = x + self.attn(y, y, y, need_weights=False)[0]
        y = self.ln_2(x)
        return x + self.mlp.c_proj(self.mlp.gelu(self.mlp.c_fc(y)))


class FineGrain(nn.Module):
    def __init__(self, d=768):
        super().__init__()
        self.conv1 = nn.Conv2d(3, d, 16, 16, bias=False)
        self.class_embedding, self.positional_embedding = nn.Parameter(torch.zeros(d)), nn.Parameter(torch.zeros(197, d))
        self.ln_pre, self.ln_post, self.proj = nn.LayerNorm(d), nn.LayerNorm(d), nn.Parameter(torch.zeros(d, 512))
        self.blocks = nn.ModuleList(Block(d) for _ in range(12))
        self.scale_embedding = nn.Parameter(torch.zeros(1, 2, d))
        self.head = nn.Sequential(nn.Linear(512, 256), nn.ReLU(), nn.Dropout(.2), nn.Linear(256, 64), nn.ReLU(), nn.Dropout(.1), nn.Linear(64, 10))

    def forward(self, x):
        x = self.conv1(x)
        h, w = x.shape[-2:]
        where = self.positional_embedding[1:].reshape(1, 14, 14, -1).permute(0, 3, 1, 2)
        where = F.interpolate(where.float(), scale_factor=((h + .1) / 14, (w + .1) / 14), mode="bicubic", align_corners=False).to(x.dtype)
        x = (x + where).flatten(2).transpose(1, 2) + self.scale_embedding[:, :1]
        x = torch.cat([(self.class_embedding + self.positional_embedding[0]).expand(len(x), 1, -1), x], 1)
        x = self.ln_pre(x)
        for b in self.blocks:
            x = b(x)
        f = self.ln_post(x[:, 0]) @ self.proj
        return (self.head(f).softmax(1) * torch.arange(1, 11, device=f.device)).sum(1), f


def weights():
    s = torch.load(WEIGHTS, map_location="cpu", weights_only=True)
    out = {}
    for k, v in s.items():
        if k.startswith("clip_model.visual."):
            k = k.removeprefix("clip_model.visual.").replace("transformer.resblocks", "blocks")
        elif k.startswith("iqa_head"):
            k = k.replace("iqa_head", "head")
        elif k != "scale_embedding":
            continue
        out[k] = v.float()
    return out


def scorer():
    net = FineGrain()
    net.load_state_dict(weights())
    net = device.ready(net)
    mean, std = (torch.tensor(v).view(1, 3, 1, 1).to(device.name()) for v in ((.48145466, .4578275, .40821073), (.26862954, .26130258, .27577711)))

    @torch.inference_mode()
    def see(batch):
        x = (torch.from_numpy(np.asarray(batch)).to(device.name()).permute(0, 3, 1, 2).float() / 255 - mean) / std
        with device.mixed():
            s, f = net(x)
        return s.float().cpu().numpy(), f.float().cpu().numpy()
    return see


def run(paths, out, batch=32, threads=8):
    """Adds to out (.npz: names, score, vector)."""
    from concurrent.futures import ThreadPoolExecutor
    from embed import load
    out = pathlib.Path(out)
    names, scores, vectors = [], [], []
    if out.exists():
        with np.load(out) as z:
            names, scores, vectors = z["names"].tolist(), z["score"].tolist(), list(z["vector"])
    todo = {n: p for n, p in paths.items() if n not in set(names)}
    if not todo:
        return 0
    see, waiting, keys, batch = scorer(), {}, list(todo), device.batch(batch)

    def go(items):
        s, f = see(np.stack([i for _, i in items]))
        names.extend(n for n, _ in items), scores.extend(s.tolist()), vectors.extend(f.astype(np.float16))
    with ThreadPoolExecutor(threads) as pool:
        for i in range(0, len(keys), 192):
            for n, im in zip(keys[i:i + 192], pool.map(lambda n: load(todo[n], SIDE), keys[i:i + 192])):
                waiting.setdefault(im.shape, []).append((n, im))
                if len(waiting[im.shape]) == batch:
                    go(waiting.pop(im.shape))
    for items in waiting.values():
        go(items)
    np.savez(out, names=np.array(names), score=np.array(scores, np.float32), vector=np.array(vectors))
    return len(keys)


if __name__ == "__main__":
    import decide
    print(run({r["name"]: place.CACHE / "view" / f"{r['name']}.jpg" for r in decide.lines("meta.jsonl")}, decide.DATA / "finegrain.npz"), "photos")
