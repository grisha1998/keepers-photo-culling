"""Edge width (sigma, full-resolution pixels): how many pixels an edge is smeared over. Lower is sharper.

An ideal edge blurred by s has gradient A/sqrt(2pi(s^2+a^2)) after an extra gaussian a, so the ratio R of the
gradients at two smoothing scales gives s without knowing the contrast A: s^2 = (b^2 - R^2 a^2) / (R^2 - 1).
"""
import cv2
import numpy as np

A, B = 1.0, 2.0


def gradients(gray):
    g, out = gray.astype(np.float32), []
    for s in (A, B):
        k = cv2.GaussianBlur(g, (0, 0), s)
        x, y = cv2.Scharr(k, cv2.CV_32F, 1, 0) / 32, cv2.Scharr(k, cv2.CV_32F, 0, 1) / 32
        out.append((x, y, cv2.magnitude(x, y)))
    return out


def edge_widths(gray, floor, mask=None, slopes=None):
    """Widths and weights on the ridges of the coarse gradient that rise above the noise floor. slopes: gradients(gray), when they are known already."""
    (_, _, fine), (x, y, coarse) = slopes or gradients(gray)
    strong = coarse > floor
    strong[:3], strong[-3:], strong[:, :3], strong[:, -3:] = False, False, False, False
    if mask is not None:
        strong &= mask > 0
    at, to = np.nonzero(strong)                           # most of a photo has no edges at all: only the places that have one are looked at
    here = coarse[at, to]
    direction = ((np.degrees(np.arctan2(y[at, to], x[at, to])) % 180 + 22.5) // 45).astype(np.int8) % 4
    down, right = np.array([(0, 1), (1, 1), (1, 0), (1, -1)])[direction].T
    ridge = (here >= coarse[at - down, to - right]) & (here > coarse[at + down, to + right])
    here = here[ridge]
    r = fine[at[ridge], to[ridge]] / np.maximum(here, 1e-6)
    s2 = (B * B - r * r * A * A) / np.maximum(r * r - 1, 1e-3)
    return np.sqrt(np.clip(s2, 0, 64)), here


def sigma(gray, floor=2.0, mask=None, min_edges=40, slopes=None):
    """Weighted lower quartile of the edge widths, or None when there is too little to measure."""
    if min(gray.shape[:2]) < 12:
        return None
    s, w = edge_widths(gray, floor, mask, slopes)
    if len(s) < min_edges:
        return None
    order = np.argsort(s)
    return round(float(np.interp(0.25, np.cumsum(w[order]) / w.sum(), s[order])), 3)


def patch_sigma(gray, x, y, radius, floor=2.0):
    x, y, r = int(x), int(y), int(radius)
    return sigma(gray[max(0, y - r):y + r, max(0, x - r):x + r], floor)


def noise_floor(slopes):
    """Four times the gradient of the flattest tiles, kept in a range that suits both daylight and night. slopes: gradients() of every tile."""
    flat = [float(np.median(g[1][2][::3, ::3])) for g in slopes]
    return float(np.clip(4 * np.percentile(flat, 10), 2.0, 5.0))
