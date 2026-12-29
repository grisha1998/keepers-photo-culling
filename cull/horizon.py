"""Step 1i: how far a photo is turned from level, in degrees; positive: the camera leaned to the right. For everything but the birds.
Many cameras write down what their own level said. For the others GeoCalib (ETH Zurich, ECCV 2024) tells at every point of the picture where up is and how
high above the horizon it lies. The network is written again from the published code, so that only plain numbers are read from the downloaded file, and
the angle is fitted here on a thinned-out grid, twenty times as fast as there and just as good.
Adds to data/horizon.jsonl: {"name", "turn": degrees, "unsure": how far off that may be, in degrees, "camera": did the camera say it}.
usage: horizon.py"""
import json
import time
from concurrent.futures import ThreadPoolExecutor

import cv2
import numpy as np

import decide
import device
import place

OUT = decide.DATA / "horizon.jsonl"
WEIGHTS = place.MODELS / "geocalib/geocalib-pinhole.tar"
SIDE, MOST = 320, 640         # the shorter side that the network was made for; a very long photo is only looked at in its middle
EVERY = 8                     # one point in so many pixels, both ways, is enough for the fit
ROUNDS = 25
DOUBT = 0.7                   # how far off the camera's own level is taken to be, in degrees
WIDE = 0.13                   # turns the spread of the fit into the error that the level of a camera showed on 606 photos


def network():
    import torch
    import torch.nn.functional as F
    from torch import nn
    bigger = lambda x, size: F.interpolate(x, size=size, mode="bilinear", align_corners=False)
    beside = lambda d, h, w: nn.Conv2d(d, d, (h, w), padding=(h // 2, w // 2), groups=d)

    class Conv(nn.Module):
        def __init__(self, a, b, k, bias=True):
            super().__init__()
            self.conv = nn.Conv2d(a, b, k, padding=k // 2, bias=bias)

        def forward(self, x):
            return F.relu(self.conv(x))

    class Look(nn.Module):
        """Attention made of long thin convolutions."""
        def __init__(self, d):
            super().__init__()
            self.conv0, self.conv3 = beside(d, 5, 5), nn.Conv2d(d, d, 1)
            for i, k in enumerate((7, 11, 21)):
                setattr(self, f"conv{i}_1", beside(d, 1, k))
                setattr(self, f"conv{i}_2", beside(d, k, 1))

        def forward(self, x):
            y = self.conv0(x)
            return x * self.conv3(y + sum(getattr(self, f"conv{i}_2")(getattr(self, f"conv{i}_1")(y)) for i in range(3)))

    class Attention(nn.Module):
        def __init__(self, d):
            super().__init__()
            self.proj_1, self.spatial_gating_unit, self.proj_2 = nn.Conv2d(d, d, 1), Look(d), nn.Conv2d(d, d, 1)

        def forward(self, x):
            return x + self.proj_2(self.spatial_gating_unit(F.gelu(self.proj_1(x))))

    class Mlp(nn.Module):
        def __init__(self, d, wide):
            super().__init__()
            self.fc1, self.dwconv, self.fc2 = nn.Conv2d(d, wide, 1), nn.ModuleDict(dict(dwconv=beside(wide, 3, 3))), nn.Conv2d(wide, d, 1)

        def forward(self, x):
            return self.fc2(F.gelu(self.dwconv["dwconv"](self.fc1(x))))

    class Block(nn.Module):
        def __init__(self, d, wide):
            super().__init__()
            self.norm1, self.attn, self.norm2, self.mlp = nn.BatchNorm2d(d), Attention(d), nn.BatchNorm2d(d), Mlp(d, wide)
            self.layer_scale_1, self.layer_scale_2 = nn.Parameter(torch.zeros(d)), nn.Parameter(torch.zeros(d))

        def forward(self, x):
            x = x + self.layer_scale_1[:, None, None] * self.attn(self.norm1(x))
            return x + self.layer_scale_2[:, None, None] * self.mlp(self.norm2(x))

    class Backbone(nn.Module):
        def __init__(self):
            super().__init__()
            last = 32
            for i, (d, wide, deep) in enumerate(((64, 8, 3), (128, 8, 3), (320, 4, 12), (512, 4, 3)), 1):
                first = nn.Sequential(nn.Conv2d(3, 32, 3, 2, 1), nn.BatchNorm2d(32), nn.GELU(), nn.Conv2d(32, 64, 3, 2, 1), nn.BatchNorm2d(64)) if i == 1 else nn.Conv2d(last, d, 3, 2, 1)
                setattr(self, f"patch_embed{i}", nn.ModuleDict(dict(proj=first) | ({} if i == 1 else dict(norm=nn.BatchNorm2d(d)))))
                setattr(self, f"block{i}", nn.ModuleList(Block(d, d * wide) for _ in range(deep)))
                setattr(self, f"norm{i}", nn.LayerNorm(d))
                last = d

        def forward(self, x):
            out = []
            for i in range(1, 5):
                start = getattr(self, f"patch_embed{i}")
                x = start["proj"](x)
                x = start["norm"](x) if "norm" in start else x
                for b in getattr(self, f"block{i}"):
                    x = b(x)
                x = getattr(self, f"norm{i}")(x.permute(0, 2, 3, 1)).permute(0, 3, 1, 2).contiguous()
                out.append(x)
            return out

    class Unit(nn.Module):
        def __init__(self, d):
            super().__init__()
            self.conv1, self.conv2 = nn.Conv2d(d, d, 3, padding=1), nn.Conv2d(d, d, 3, padding=1)

        def forward(self, x):
            x = F.relu(x)                                 # the published one changes its input in place, so what is added is changed as well
            return x + self.conv2(F.relu(self.conv1(x)))

    class Head(nn.Module):
        def __init__(self):
            super().__init__()
            self.squeeze, self.align = Conv(1024, 512, 1), Conv(512, 64, 1)
            self.hamburger = nn.ModuleDict(dict(ham_in=Conv(512, 512, 1), ham_out=Conv(512, 512, 1)))
            self.linear_pred_uncertainty = nn.Sequential(Conv(64, 64, 3, False), nn.Conv2d(64, 1, 1))
            self.out_conv = Conv(64, 64, 3, False)
            self.ll_fusion = nn.ModuleDict(dict(resConfUnit1=Unit(64), resConfUnit2=Unit(64)))

        def parts(self, x):
            """The picture rebuilt from 64 patterns that are found anew in each photo. They start at random, but always the same."""
            n, d, h, w = x.shape
            x = x.view(n, d, h * w).float()
            base = F.normalize(torch.rand((1, d, 64), generator=torch.Generator().manual_seed(0)).to(x.device).expand(n, -1, -1), dim=1)
            share = (x.transpose(1, 2) @ base).softmax(-1)
            for i in range(8):
                share = share * (x.transpose(1, 2) @ base) / (share @ (base.transpose(1, 2) @ base) + 1e-6)
                if i < 7:
                    base = base * (x @ share) / (base @ (share.transpose(1, 2) @ share) + 1e-6)
            return (base @ share.transpose(1, 2)).view(n, d, h, w)

        def forward(self, deep, fine):
            x = self.squeeze(torch.cat([bigger(v, deep[0].shape[2:]) for v in deep], 1))
            x = F.relu(x + self.hamburger["ham_out"](self.parts(self.hamburger["ham_in"](x)).to(x.dtype)))
            x = self.align(x)
            x = self.out_conv(bigger(x, [2 * v for v in x.shape[2:]]))
            x = bigger(x, fine.shape[2:])
            x = self.ll_fusion["resConfUnit2"](x + self.ll_fusion["resConfUnit1"](fine))
            return x, self.linear_pred_uncertainty(x)[:, 0].sigmoid()

    class Net(nn.Module):
        def __init__(self):
            super().__init__()
            self.backbone, self.ll_enc = Backbone(), nn.ModuleDict(dict(conv1=Conv(3, 64, 3), conv2=Conv(64, 64, 3)))
            self.perspective_decoder = nn.ModuleDict(dict(up_head=nn.ModuleDict(dict(decoder=Head(), linear_pred_up=nn.Conv2d(64, 2, 1))),
                                                          latitude_head=nn.ModuleDict(dict(decoder=Head(), linear_pred_latitude=nn.Conv2d(64, 1, 1)))))

        def forward(self, x):
            """x: RGB, 0 to 1. -> where up is, the sine of the height above the horizon, and how sure both are."""
            up, high = (self.perspective_decoder[k] for k in ("up_head", "latitude_head"))
            deep, fine = self.backbone(x[:, [2, 1, 0]] * 255), self.ll_enc["conv2"](self.ll_enc["conv1"](x))
            a, sure_a = up["decoder"](deep, fine)
            b, sure_b = high["decoder"](deep, fine)
            return F.normalize(up["linear_pred_up"](a).float(), dim=1), high["linear_pred_latitude"](b).float().tanh()[:, 0], sure_a.float(), sure_b.float()

    net = Net()
    net.load_state_dict(torch.load(WEIGHTS, map_location="cpu", weights_only=True)["model"])
    return net


def expected(turn, tip, far, x, y):
    """What a camera sees that is turned, tipped up and zoomed like this: where up is and the sine of the height, at the points x, y from the middle."""
    a, b, c = -np.sin(turn) * np.cos(tip), -np.cos(turn) * np.cos(tip), np.sin(tip)
    u, v = x / far, y / far
    p, q = a - c * u, b - c * v
    n = np.hypot(p, q) + 1e-9
    return np.stack([p / n, q / n, (a * u + b * v + c) / np.sqrt(u * u + v * v + 1)])


def fit(up, high, sure_up, sure_high):
    """(degrees, how far off they may be) from what the network says about every point; all of them maps of one shape."""
    h, w = high.shape
    y, x = (g.ravel() + 0.5 - s / 2 for g, s in zip(np.mgrid[EVERY // 2:h:EVERY, EVERY // 2:w:EVERY], (h, w)))
    thin = (slice(EVERY // 2, None, EVERY),) * 2
    seen = np.stack([up[0][thin].ravel(), up[1][thin].ravel(), high[thin].ravel()])
    trust = np.stack([sure_up[thin].ravel()] * 2 + [sure_high[thin].ravel()])
    mid = np.hypot(x, y) < 0.3 * min(h, w)
    mean = lambda v, s: float((v[mid] * s[mid]).sum() / (s[mid].sum() + 1e-9))
    at = np.array([np.arctan2(-mean(seen[0], trust[0]), -mean(seen[1], trust[0])), np.arcsin(np.clip(mean(seen[2], trust[2]), -0.95, 0.95)), np.log(0.7 * max(h, w))])

    def cost(at):
        r = expected(at[0], at[1], np.exp(at[2]), x, y) - seen
        size = np.stack([np.hypot(r[0], r[1])] * 2 + [np.abs(r[2])]) / 0.01       # far off counts less than it would: the network errs in places
        pull = trust / np.maximum(size, 1)
        return r, pull, float((trust * np.where(size <= 1, size ** 2, 2 * size - 1))[1:].sum())
    r, pull, now = cost(at)
    damp, H = 0.1, np.eye(3)
    for _ in range(ROUNDS):
        J = np.stack([(expected(*(at + d)[:2], np.exp((at + d)[2]), x, y) - expected(*(at - d)[:2], np.exp((at - d)[2]), x, y)) / 2e-4 for d in 1e-4 * np.eye(3)])
        H = np.einsum("ikn,kn,jkn->ij", J, pull, J)
        step = np.linalg.solve(H + damp * np.diag(np.diag(H)) + 1e-9 * np.eye(3), np.einsum("ikn,kn,kn->i", J, pull, r))
        new = at - np.clip(step, -0.5, 0.5)
        new[1], new[2] = np.clip(new[1], -1.5, 1.5), np.clip(new[2], np.log(0.2 * max(h, w)), np.log(20 * max(h, w)))
        r2, pull2, then = cost(new)
        if then <= now:
            done = now - then < 1e-5 * now
            at, r, pull, now, damp = new, r2, pull2, then, max(damp / 10, 1e-6)
            if done:
                break
        else:
            damp *= 10
            if damp > 1e6:
                break
    return float((np.degrees(at[0]) + 180) % 360 - 180), float(WIDE * np.degrees(np.sqrt(np.linalg.inv(H + 1e-9 * np.eye(3))[0, 0])))


def shrink(name):
    """The photo at the size that the network reads, its sides whole multiples of 32."""
    im = place.screen(name)
    k = SIDE / min(im.shape[:2])
    im = cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA if k < 1 else cv2.INTER_CUBIC)
    h, w = (min(MOST, round(s) // 32 * 32) for s in im.shape[:2])
    y, x = (im.shape[0] - h) // 2, (im.shape[1] - w) // 2
    return im[y:y + h, x:x + w, ::-1].copy()


def level(meta):
    """What the camera's own level said, or None. All makers count to the right, and a camera held upright begins at 90 degrees."""
    return None if meta.get("roll") is None else (meta["roll"] + 45) % 90 - 45


def main():
    import torch
    start = time.time()
    done = {r["name"] for r in decide.lines(OUT.name)} if OUT.exists() else set()
    todo = [p for p in decide.prepared()[0] if p["name"] not in done and p["type"] in decide.CALM]
    with open(OUT, "a", encoding="utf-8") as f:
        for p in todo:
            if (v := level(p["meta"])) is not None:
                f.write(json.dumps(dict(name=p["name"], turn=round(v, 2), unsure=DOUBT, camera=True)) + "\n")
        todo = [p["name"] for p in todo if level(p["meta"]) is None]
        if not todo:
            return
        net = device.ready(network())
        with ThreadPoolExecutor(8) as pool, torch.inference_mode():
            for i in range(0, len(todo), many := device.batch(16)):
                by = {}
                for n, im in zip(todo[i:i + many], pool.map(shrink, todo[i:i + many])):
                    by.setdefault(im.shape, []).append((n, im))
                for rows in by.values():
                    with device.mixed():
                        seen = net(torch.from_numpy(np.stack([im for _, im in rows])).to(device.name()).permute(0, 3, 1, 2).float() / 255)
                    for (n, _), (turn, unsure) in zip(rows, pool.map(fit, *(v.cpu().numpy() for v in seen))):
                        f.write(json.dumps(dict(name=n, turn=round(turn, 2), unsure=round(unsure, 2), camera=False)) + "\n")
                f.flush()
    print(len(todo), "photos", round(time.time() - start), "s")


if __name__ == "__main__":
    main()
