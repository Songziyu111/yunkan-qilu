"""概率遮挡：沿视线的布尔/泊松遮挡累积（标量 + numpy 向量化）"""
import math

import numpy as np

DEFAULTS = dict(
    hUav=120.0, hCam=3.0, tau=6.0, beta=1.0, k0=0.55,
    sigmaH=8.0, rangeMax=900.0, rangeMin=25.0, step=10.0,
)


def norm(p):
    out = dict(DEFAULTS)
    if p:
        for k in DEFAULTS:
            if p.get(k) is not None:
                out[k] = float(p[k])
    out["beta"] = max(0.0, min(3.0, out["beta"]))
    out["tau"] = max(1.0, min(30.0, out["tau"]))
    out["hUav"] = max(20.0, min(400.0, out["hUav"]))
    return out


def vis_one(prep, p, x0, y0, x1, y1):
    dx = x1 - x0
    dy = y1 - y0
    dist = math.hypot(dx, dy)
    if dist < p["rangeMin"]:
        return 1.0
    if dist > p["rangeMax"]:
        return 0.0
    n = max(4, int(dist / p["step"]))
    ds = dist / n
    f = min(0.98, p["beta"] * p["k0"] * (ds / 10.0))
    hmap = prep.hmap
    cols, rows, cell = prep.cols, prep.rows, prep.cell
    h_los0 = p["hCam"]
    dh = p["hUav"] - p["hCam"]
    tau = p["tau"]
    surv = 1.0
    for i in range(1, n):
        t = i / n
        x = x0 + dx * t
        y = y0 + dy * t
        ci = int(x / cell)
        cj = int(y / cell)
        if ci < 0 or cj < 0 or ci >= cols or cj >= rows:
            continue
        H = hmap[cj, ci]
        if H <= 0:
            continue
        h_los = h_los0 + dh * t
        q = 1.0 / (1.0 + math.exp(-(H - h_los) / tau))
        surv *= 1.0 - f * q
        if surv < 0.01:
            return 0.01
    return 0.01 if surv < 0.01 else (1.0 if surv > 1.0 else surv)


def vis_field(prep, p, station, chunk=700):
    """返回后验网格上的可见概率场（长度 prep.ncell）"""
    gx, gy = prep.gx, prep.gy
    sx, sy = float(station["x"]), float(station["y"])
    dx = gx - sx
    dy = gy - sy
    dist = np.hypot(dx, dy)
    out = np.ones(dist.shape, dtype=np.float64)
    far = dist > p["rangeMax"]
    near = dist < p["rangeMin"]
    n = np.maximum(4, (dist / p["step"]).astype(np.int32))
    ds = dist / n
    f = np.minimum(0.98, p["beta"] * p["k0"] * (ds / 10.0))
    nmax = int(n.max()) if n.size else 0
    hmap = prep.hmap
    cols, rows, cell = prep.cols, prep.rows, prep.cell
    tau = p["tau"]
    dh = p["hUav"] - p["hCam"]

    idx = np.arange(1, nmax + 1, dtype=np.float64)[None, :]
    for start in range(0, dx.size, chunk):
        sl = slice(start, min(start + chunk, dx.size))
        ddx = dx[sl][:, None]
        ddy = dy[sl][:, None]
        nn = n[sl][:, None]
        mask = idx <= nn
        t = np.where(mask, idx / nn, 0.0)
        X = sx + ddx * t
        Y = sy + ddy * t
        ci = np.clip((X / cell).astype(np.int32), 0, cols - 1)
        cj = np.clip((Y / cell).astype(np.int32), 0, rows - 1)
        H = hmap[cj, ci]
        h_los = p["hCam"] + dh * t
        q = 1.0 / (1.0 + np.exp(-(H - h_los) / tau))
        factor = np.where(mask, 1.0 - f[sl][:, None] * q, 1.0)
        surv = factor.prod(axis=1)
        np.clip(surv, 0.01, 1.0, out=surv)
        surv[far[sl]] = 0.0
        surv[near[sl]] = 1.0
        out[sl] = surv
    return out


def profile(prep, p, x0, y0, x1, y1):
    dx = x1 - x0
    dy = y1 - y0
    dist = math.hypot(dx, dy)
    n = max(8, min(110, int(math.ceil(dist / 8.0))))
    ds = dist / n
    f = min(0.98, p["beta"] * p["k0"] * (ds / 10.0))
    tau = p["tau"]
    dh = p["hUav"] - p["hCam"]
    surv = 1.0
    samples = []
    for i in range(n + 1):
        t = i / n
        x = x0 + dx * t
        y = y0 + dy * t
        H = prep.height_at(x, y)
        h_los = p["hCam"] + dh * t
        q = 0.0
        if H > 0 and 0 < i < n:
            q = 1.0 / (1.0 + math.exp(-(H - h_los) / tau))
            surv *= 1.0 - f * q
        samples.append({"d": round(t * dist, 1), "H": round(H, 1),
                        "hLos": round(h_los, 1), "pv": round(surv, 4)})
    pv = 0.0 if dist > p["rangeMax"] else surv
    return {"dist": round(dist, 1), "pvis": round(pv, 4), "samples": samples}


def mean_visibility(prep, p, n=300, seed=7):
    import random
    rnd = random.Random(seed)
    s = 0.0
    m = 0
    for _ in range(n):
        st = prep.stations[rnd.randrange(len(prep.stations))]
        x = 80 + rnd.random() * (prep.width - 160)
        y = 80 + rnd.random() * (prep.height - 160)
        d = math.hypot(x - st["x"], y - st["y"])
        if d < 60 or d > p["rangeMax"]:
            continue
        s += vis_one(prep, p, st["x"], st["y"], x, y)
        m += 1
    return s / m if m else 0.0
