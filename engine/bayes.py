"""贝叶斯推断：检测条件化似然、网格后验、矩估计"""
import math

import numpy as np

from . import occl

TWO_PI = 2.0 * math.pi


def bearing(x0, y0, x1, y1):
    return math.atan2(y1 - y0, x1 - x0)


def ang_diff(a, b):
    d = a - b
    while d > math.pi:
        d -= TWO_PI
    while d < -math.pi:
        d += TWO_PI
    return d


def make_prior(prep, cue, sigma, floor=0.04):
    dx = prep.gx - cue["x"]
    dy = prep.gy - cue["y"]
    v = np.exp(-(dx * dx + dy * dy) / (2.0 * sigma * sigma))
    s = v.sum()
    n = v.size
    if s <= 0:
        w = np.full(n, 1.0 / n)
    else:
        w = (1.0 - floor) * (v / s) + floor / n
    w /= w.sum()
    return w


def likelihood(prep, p, station, obs, pv=None):
    if pv is None:
        pv = occl.vis_field(prep, p, station)
    if not obs["detected"]:
        return np.maximum(1e-6, 1.0 - pv)
    sigma = max(1e-4, obs["sigma"])
    k = 1.0 / (sigma * math.sqrt(TWO_PI))
    inv2s2 = 1.0 / (2.0 * sigma * sigma)
    bx = prep.gx - station["x"]
    by = prep.gy - station["y"]
    b = np.arctan2(by, bx)
    db = b - obs["z"]
    db = (db + math.pi) % TWO_PI - math.pi
    return pv * k * np.exp(-db * db * inv2s2) + 1e-9


def update(w, prep, p, station, obs, pv=None):
    L = likelihood(prep, p, station, obs, pv)
    w *= L
    s = w.sum()
    if not np.isfinite(s) or s <= 0:
        w[:] = 1.0 / w.size
    else:
        w /= s
    return w


def entropy_of(w, prep):
    ww = w[w > 0]
    h = float(-(ww * np.log(ww)).sum())
    return h + math.log(prep.cellW * prep.cellH)


def moments(w, prep):
    mx = float((w * prep.gx).sum())
    my = float((w * prep.gy).sum())
    dx = prep.gx - mx
    dy = prep.gy - my
    cxx = float((w * dx * dx).sum())
    cyy = float((w * dy * dy).sum())
    cxy = float((w * dx * dy).sum())
    bi = int(np.argmax(w))
    cell_var = (prep.cellW ** 2 + prep.cellH ** 2) / 12.0
    std = math.sqrt(max(0.0, (cxx + cyy) / 2.0) + cell_var / 2.0)
    ww = w[w > 0]
    h = float(-(ww * np.log(ww)).sum()) + math.log(prep.cellW * prep.cellH)
    return {
        "mx": mx, "my": my, "cxx": cxx, "cyy": cyy, "cxy": cxy,
        "std": std, "entropy": h,
        "map": {"x": float(prep.gx[bi]), "y": float(prep.gy[bi]), "w": float(w[bi])},
    }


def ellipse_of(m, k=1.0):
    a, b, d = m["cxx"], m["cxy"], m["cyy"]
    tr = a + d
    det = a * d - b * b
    s = math.sqrt(max(0.0, tr * tr / 4.0 - det))
    l1 = max(0.0, tr / 2.0 + s)
    l2 = max(0.0, tr / 2.0 - s)
    rot = 0.5 * math.atan2(2.0 * b, a - d)
    return {"rx": math.sqrt(l1) * k, "ry": math.sqrt(l2) * k, "rot": rot}


def observe(prep, p, station, truth, cfg, rng):
    dx = truth["x"] - station["x"]
    dy = truth["y"] - station["y"]
    dist = math.hypot(dx, dy)
    pv = occl.vis_one(prep, p, station["x"], station["y"], truth["x"], truth["y"])
    gimbal = cfg["sigmaGimbal"] * math.pi / 180.0
    veh = cfg["sigmaVeh"] / max(60.0, dist)
    sigma = math.hypot(gimbal, veh)
    detected = rng.random() < pv
    true_b = math.atan2(dy, dx)
    if detected:
        z = true_b + rng.gauss(0.0, 1.0) * sigma
    else:
        z = (rng.random() * 2.0 - 1.0) * math.pi
    return {"detected": detected, "z": z, "pv": pv, "sigma": sigma,
            "dist": dist, "trueB": true_b}
