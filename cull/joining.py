"""Joins photos with OpenCV alone, where Hugin is missing: there is no Hugin for the Macs of today. fuse.py decides which photos belong together and uses this."""
import cv2
import numpy as np
from PIL import Image

MISS = 14                     # points that miss each other by more pixels than this are not the same point
FLAT = 100                    # degrees; a panorama that is less wide is shown flat, like one photo, and a wider one unrolled, or its sides would be stretched


def _down(x, n):
    out = [x]
    for _ in range(n):
        out.append(cv2.pyrDown(out[-1]))
    return out


def fused(ims, weights):
    """The pictures as one: fine detail changes hands sharply from one picture to the next, and broad light slowly, so no seam shows (Burt and Adelson's pyramids)."""
    h, w = ims[0].shape[:2]
    n, out, all_ = max(1, int(np.log2(min(h, w))) - 3), None, None
    for im, weight in zip(ims, weights):
        light, share = _down(im.astype(np.float32), n), _down(weight.astype(np.float32), n)
        bands = [a - cv2.pyrUp(b, dstsize=a.shape[1::-1]) for a, b in zip(light, light[1:])] + [light[-1]]
        part = [b * s[..., None] for b, s in zip(bands, share)]
        out, all_ = (part, share) if out is None else ([a + b for a, b in zip(out, part)], [a + b for a, b in zip(all_, share)])
    out = [band / np.maximum(s, 1e-6)[..., None] for band, s in zip(out, all_)]      # near the edge of a panorama, where a broad band also reaches beyond the photos, they still make a whole
    im = out[-1]
    for band in out[-2::-1]:
        im = cv2.pyrUp(im, dstsize=band.shape[1::-1]) + band
    return np.clip(im, 0, 255).round().astype(np.uint8)


def exposures(ims):
    """Pictures of one view in different light: every place mostly from the one in which it is neither dark nor burnt out (Mertens' exposure fusion)."""
    im = cv2.createMergeMertens(0, 0.15, 1).process([i.astype(np.float32) / 255 for i in ims])
    return (np.clip(im, 0, 1) * 255).round().astype(np.uint8)


def sharpest(ims):
    """Pictures of one view, each sharp somewhere else: every place from the one with the strongest detail there."""
    detail = []
    for im in ims:
        light = cv2.cvtColor(im.astype(np.float32) / 255, cv2.COLOR_BGR2LAB)[..., 0]
        mean = cv2.boxFilter(light, -1, (5, 5))
        detail.append(cv2.GaussianBlur(np.sqrt(np.maximum(cv2.boxFilter(light * light, -1, (5, 5)) - mean * mean, 0)), (0, 0), 2))      # one noisy point does not decide
    best = np.argmax(detail, 0)
    return fused(ims, [(best == i).astype(np.float32) for i in range(len(ims))])


def upward(views, plain):
    """Which way is up, from the upright lines of houses and trees: seen from the camera, all of them point to the same place overhead. views: [(photo, K, R)].
    plain: the answer when there are too few of them."""
    found, long = [], []
    for im, K, R in views:
        k = 1500 / max(im.shape[:2])
        gray = cv2.cvtColor(cv2.resize(im, None, fx=k, fy=k, interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
        lines = cv2.createLineSegmentDetector().detect(gray)[0]
        if lines is None:
            continue
        a, b = (np.c_[lines.reshape(-1, 4)[:, i:i + 2] / k, np.ones(len(lines))] @ np.linalg.inv(K).T @ R.T for i in (0, 2))
        n, size = np.cross(a, b), np.linalg.norm(lines.reshape(-1, 4)[:, :2] - lines.reshape(-1, 4)[:, 2:], axis=1)      # the plane through the camera and the line; up lies in it
        good = size > 35
        found.append(n[good] / np.linalg.norm(n[good], axis=1, keepdims=True))
        long.append(size[good])
    if not found:
        return plain
    n, size, up = np.concatenate(found), np.concatenate(long), plain
    for wide in (12, 6, 3, 1.5, 1):                       # degrees; the first rounds take in lines that lean, the last only the upright ones
        near = np.abs(n @ up) < np.sin(np.radians(wide))
        if near.sum() < 25:
            return plain
        up = np.linalg.eigh((n[near] * size[near, None]).T @ n[near])[1][:, 0]
        up *= np.sign(up @ plain)
    return up if up @ plain > np.cos(np.radians(10)) else plain


def marks(gray):
    """Points to lay photos over each other by, found at a quarter of the size."""
    k = 1500 / max(gray.shape)
    g = cv2.createCLAHE(3, (8, 8)).apply(cv2.resize(gray, None, fx=k, fy=k, interpolation=cv2.INTER_AREA))
    points, look = cv2.SIFT_create(5000, contrastThreshold=0.01).detectAndCompute(g, None)
    return np.float32([p.pt for p in points]) / k, look


def pairs(a, b):
    """The numbers of the points of a and of b that look the same."""
    good = [x for x, y in cv2.BFMatcher().knnMatch(a[1], b[1], k=2) if x.distance < 0.7 * y.distance]
    return np.array([m.queryIdx for m in good], int), np.array([m.trainIdx for m in good], int)


def turn(a, b):
    """The rotations that bring the directions a (..., n, 3) closest to b (Kabsch)."""
    u, _, v = np.linalg.svd(np.swapaxes(a, -1, -2) @ b)
    v = np.swapaxes(v, -1, -2)
    v[..., 2] *= np.sign(np.linalg.det(v @ np.swapaxes(u, -1, -2)))[..., None]
    return v @ np.swapaxes(u, -1, -2)


def held(points, met, f, size):
    """How the camera was turned for each photo, when a photo is f pixels away from its lens. met: {(i, j): (numbers in i, numbers in j)}.
    Returns the rotations and how far, in pixels, the points still miss each other; or None when a photo has nothing in common with the others."""
    rays, rng, near = [], np.random.default_rng(1), {}
    for p in points:
        d = np.c_[(p - np.float32(size) / 2) / f, np.ones(len(p))]
        rays.append(d / np.linalg.norm(d, axis=1, keepdims=True))
    for (i, j), (a, b) in met.items():
        a, b = rays[i][a], rays[j][b]
        if len(a) < 20:
            continue
        few = rng.integers(0, len(a), (600, 3))
        off = np.linalg.norm(np.einsum("tij,nj->tni", turn(a[few], b[few]), a) - b, axis=2)
        ok = off[(off < MISS / f).sum(1).argmax()] < MISS / f
        if ok.sum() >= max(20, 0.12 * len(a)):
            near[i, j] = a[ok], b[ok]
    known, left = {0: np.eye(3)}, set(range(1, len(points)))
    while left:                                           # one after the other, always the one that has most in common with those that are known
        links = [(len(a), i, j) for (i, j), (a, _) in near.items() if (i in known) != (j in known)]
        if not links:
            return None
        _, i, j = max(links)
        a, b = near[i, j]
        known |= {j: known[i] @ turn(b, a)} if i in known else {i: known[j] @ turn(a, b)}
        left -= {i, j}
    for _ in range(60):                                   # then all together
        for k in range(1, len(points)):
            mine = [(a, b @ known[j].T) for (i, j), (a, b) in near.items() if i == k] + [(b, a @ known[i].T) for (i, j), (a, b) in near.items() if j == k]
            known[k] = turn(*(np.concatenate(x) for x in zip(*mine)))
    miss = np.concatenate([np.linalg.norm(a @ known[i].T - b @ known[j].T, axis=1) for (i, j), (a, b) in near.items()])
    return [known[k] for k in range(len(points))], float(np.mean(miss) * f)


def lens(path, size):
    """How many pixels the photo is away from the lens, from what the camera wrote about its lens and sensor; None when it wrote nothing."""
    said = Image.open(path).getexif().get_ifd(0x8769)
    focal, dots, unit, same = (said.get(k) for k in (0x920A, 0xA20E, 0xA210, 0xA405))
    if focal and dots and unit in (2, 3, 4):
        return float(focal) * float(dots) / {2: 25.4, 3: 10, 4: 1}[unit] * max(size) / max(said.get(0xA002) or max(size), said.get(0xA003) or 0)
    return float(same) / 36 * max(size) if same else None


def panorama(ims, f=None):
    """Photos taken side by side as one wide picture, with a fourth channel that says where there is a picture, and how many pixels their points miss each other by.
    f: see lens. Raises RuntimeError when they do not fit."""
    h, w = ims[0].shape[:2]
    seen = [marks(cv2.cvtColor(i, cv2.COLOR_BGR2GRAY)) for i in ims]
    met = {(i, j): pairs(seen[i], seen[j]) for i in range(len(ims)) for j in range(i + 1, len(ims))}
    tries = [(x, held([p for p, _ in seen], met, x, (w, h))) for x in ([f] if f else max(h, w) * np.geomspace(0.5, 8, 25))]
    f, found = min((t for t in tries if t[1]), key=lambda t: t[1][1], default=(0, None))
    if not found:
        raise RuntimeError("the photos of the panorama cannot be laid beside each other")
    turns, miss = found
    views = [(im, np.array([[f, 0, w / 2], [0, f, h / 2], [0, 0, 1]]), R) for im, R in zip(ims, turns)]
    ahead, side = (np.mean([R[:, i] for _, _, R in views], 0) for i in (2, 0))
    up = upward(views, np.cross(ahead, side) / -np.linalg.norm(np.cross(ahead, side)))
    corners = np.concatenate([np.array([[x, y, 1] for x in (0, w / 2, w) for y in (0, h / 2, h)]) @ np.linalg.inv(K).T @ R.T for _, K, R in views])
    x = np.cross(ahead, up)
    x /= np.linalg.norm(x)
    flat = np.array([x, -up, np.cross(x, -up)])           # the world with the horizon level, looking to the middle of the picture
    turned = corners @ flat.T
    wide = np.degrees(np.ptp(np.arctan2(turned[:, 0], turned[:, 2])))
    if wide < FLAT:                                       # straight lines stay straight, as in one photo of a wider lens; only the camera's roll is taken out
        z = ahead / np.linalg.norm(ahead)
        flat = np.array([x, np.cross(z, x), z])
    warper = cv2.PyRotationWarper("plane" if wide < FLAT else "cylindrical", float(np.median([K[0, 0] for _, K, _ in views])))
    parts, masks, at = [], [], []
    for im, K, R in views:
        K, R = K.astype(np.float32), (flat @ R).astype(np.float32)
        corner, part = warper.warp(im, K, R, cv2.INTER_CUBIC, cv2.BORDER_REFLECT)
        masks.append(warper.warp(np.full((h, w), 255, np.uint8), K, R, cv2.INTER_NEAREST, cv2.BORDER_CONSTANT)[1])
        parts.append(part)
        at.append(corner)
    k = min(1.0, np.sqrt(1e5 / (h * w)))                  # where one photo hands over to the next, and how much light evens them out, are found on small copies
    small = lambda i, how: cv2.resize(i, None, fx=k, fy=k, interpolation=how)
    near, few, there = [small(i, cv2.INTER_AREA) for i in parts], [small(m, cv2.INTER_NEAREST) for m in masks], [(round(x * k), round(y * k)) for x, y in at]
    light = cv2.detail.ExposureCompensator_createDefault(cv2.detail.ExposureCompensator_GAIN)
    light.feed(there, near, few)
    seams = cv2.detail_GraphCutSeamFinder("COST_COLOR_GRAD").find([i.astype(np.float32) for i in near], there, [m.copy() for m in few])
    x0, y0 = (min(a[i] for a in at) for i in (0, 1))
    W, H = max(a[0] + m.shape[1] for a, m in zip(at, masks)) - x0, max(a[1] + m.shape[0] for a, m in zip(at, masks)) - y0
    if W * H > 12 * h * w:
        raise RuntimeError("the photos of the panorama do not fit")
    whole, weights, some = [], [], np.zeros((H, W), np.uint8)
    for i, (part, mask, (x, y)) in enumerate(zip(parts, masks, at)):
        light.apply(i, at[i], part, mask)
        seam = seams[i].get() if hasattr(seams[i], "get") else seams[i]
        mine = cv2.resize(cv2.dilate(seam, None), mask.shape[1::-1], interpolation=cv2.INTER_LINEAR) & mask
        put = lambda i, how, value=0: cv2.copyMakeBorder(i, y - y0, H - (y - y0) - i.shape[0], x - x0, W - (x - x0) - i.shape[1], how, value=value)
        whole.append(put(part, cv2.BORDER_REPLICATE))     # beyond its edge the photo goes on in its last colour, so the broad bands do not darken there
        weights.append(put(mine, cv2.BORDER_CONSTANT).astype(np.float32))
        some |= put(mask, cv2.BORDER_CONSTANT)
    return np.dstack([fused(whole, weights), some]), miss
