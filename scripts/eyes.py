"""Bird eye/beak locators behind one interface.

BirdCull model: architecture and crop rule follow birdcull/eyenet.py (AGPL-3.0, weights non-commercial),
https://github.com/GabrielWon230446/BirdCull
SuperPicky model: PartLocalizer from core/keypoint_detector.py, https://github.com/jamesphotography/SuperPicky
Weights are loaded with weights_only=True, so loading them cannot run code.
"""
import pathlib
import sys

import cv2
import numpy as np
import torch
import torch.nn as nn
import torchvision

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "cull"))
import device
import place

MODELS = place.MODELS
MEAN = np.array([0.485, 0.456, 0.406], np.float32)
STD = np.array([0.229, 0.224, 0.225], np.float32)
DEVICE = torch.device(device.name())


def _tensor(crop_rgb, size):
    img = cv2.resize(np.ascontiguousarray(crop_rgb), (size, size), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
    return torch.from_numpy(((img - MEAN) / STD).transpose(2, 0, 1))[None].to(DEVICE)


class _EyeNet(nn.Module):
    def __init__(self):
        super().__init__()
        r = torchvision.models.resnet50(weights=None)
        self.backbone = nn.Sequential(r.conv1, r.bn1, r.relu, r.maxpool, r.layer1, r.layer2, r.layer3, r.layer4)
        layers, c = [], 2048
        for _ in range(3):
            layers += [nn.ConvTranspose2d(c, 256, 4, stride=2, padding=1, bias=False),
                       nn.BatchNorm2d(256), nn.ReLU(inplace=True)]
            c = 256
        self.up = nn.Sequential(*layers)
        self.head = nn.Conv2d(256, 2, 1)

    def forward(self, x):
        return self.head(self.up(self.backbone(x)))


class _PartLocalizer(nn.Module):
    def __init__(self):
        super().__init__()
        self.backbone = torchvision.models.resnet50(weights=None)
        self.backbone.fc = nn.Identity()
        self.head = nn.Sequential(nn.Linear(2048, 512), nn.BatchNorm1d(512), nn.ReLU(), nn.Dropout(0.2),
                                  nn.Linear(512, 256), nn.BatchNorm1d(256), nn.ReLU(), nn.Dropout(0.2))
        self.coord_head = nn.Linear(256, 6)
        self.vis_head = nn.Linear(256, 3)

    def forward(self, x):
        f = self.head(self.backbone(x))
        return torch.sigmoid(self.coord_head(f)).view(-1, 3, 2), torch.sigmoid(self.vis_head(f))


def _load(net, path):
    state = torch.load(path, map_location="cpu", weights_only=True)
    net.load_state_dict(state.get("model_state_dict", state))
    return net.to(DEVICE).eval()


def _crop(image_rgb, box, pad):
    h, w = image_rgb.shape[:2]
    x1, y1, x2, y2 = box
    p = max(x2 - x1, y2 - y1) * pad
    x1, y1, x2, y2 = int(max(0, x1 - p)), int(max(0, y1 - p)), int(min(w, x2 + p)), int(min(h, y2 + p))
    return image_rgb[y1:y2, x1:x2], x1, y1


class BirdCullEyes:
    """Heatmap model. Returns eye and beak in image pixels with a visibility confidence (found >= 0.6)."""

    def __init__(self):
        self.net = _load(_EyeNet(), MODELS / "birdcull" / "eye_locator.pth")

    @staticmethod
    def _peak(hm):
        y, x = divmod(int(np.argmax(hm)), hm.shape[1])
        v = float(hm[y, x])
        d = [0.0, 0.0]
        for axis, (i, n) in enumerate(((x, hm.shape[1]), (y, hm.shape[0]))):
            if 0 < i < n - 1:
                a, b, c = (hm[y, x - 1], hm[y, x], hm[y, x + 1]) if axis == 0 else (hm[y - 1, x], hm[y, x], hm[y + 1, x])
                q = a - 2 * b + c
                d[axis] = float(np.clip(0.5 * (a - c) / q, -0.5, 0.5)) if q < 0 else 0.0
        return x + d[0], y + d[1], v

    def locate(self, image_rgb, box, polygon=None, others=()):
        return self.locate_all(image_rgb, [(box, polygon, others)])[0]

    @torch.inference_mode()
    def locate_all(self, image_rgb, birds):
        """The eye and the beak of every (box, polygon, others), looked at together."""
        if not birds:
            return []
        crops = [_crop(image_rgb, box, 0.15) for box, _, _ in birds]
        maps = self.net(torch.cat([_tensor(c, 384) for c, _, _ in crops])).float().cpu().numpy()
        return [self._read(hm, *c, polygon, others) for hm, c, (_, polygon, others) in zip(maps, crops, birds)]

    def _read(self, hm, crop, ox, oy, polygon, others):
        """Peaks inside another bird's outline (others) and outside this one (polygon) are ignored.
        Outlines often miss a thin neck or head, so "outside my own outline" alone is not a reason to ignore."""
        if others:
            scale = np.array([hm.shape[2] / crop.shape[1], hm.shape[1] / crop.shape[0]])
            to_hm = lambda poly: ((np.asarray(poly) - (ox, oy)) * scale).round().astype(np.int32)
            mine, theirs = np.zeros(hm.shape[1:], np.uint8), np.zeros(hm.shape[1:], np.uint8)
            if polygon is not None:
                cv2.fillPoly(mine, [to_hm(polygon)], 1)
                mine = cv2.dilate(mine, np.ones((5, 5), np.uint8))
            for other in others:
                cv2.fillPoly(theirs, [to_hm(other)], 1)
            hm = np.where((theirs > 0) & (mine == 0), 0.0, hm)
        out = {}
        for k, name in enumerate(("eye", "beak")):
            x, y, v = self._peak(hm[k])
            out[name] = (ox + (x + 0.5) * crop.shape[1] / hm.shape[2], oy + (y + 0.5) * crop.shape[0] / hm.shape[1])
            out[name + "_conf"] = v
        return out


class SuperPickyEyes:
    """Coordinate-regression model: left eye, right eye, beak, each with a visibility probability."""

    def __init__(self):
        self.net = _load(_PartLocalizer(), MODELS / "superpicky" / "cub200_keypoint_resnet50_slim.pth")

    @torch.inference_mode()
    def locate(self, image_rgb, box):
        crop, ox, oy = _crop(image_rgb, box, 0.0)
        xy, vis = self.net(_tensor(crop, 416))
        xy, vis = xy[0].float().cpu().numpy(), vis[0].float().cpu().numpy()
        pts = [(ox + float(a) * crop.shape[1], oy + float(b) * crop.shape[0]) for a, b in xy]
        k = int(vis[1] > vis[0])
        return {"eye": pts[k], "eye_conf": float(vis[k]), "beak": pts[2], "beak_conf": float(vis[2])}
