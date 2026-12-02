"""站位设计：互信息（期望信息增益）、序贯候选打分、几何布站基线"""
import math

import numpy as np

from . import bayes, occl


def det2(a, b, c, d):
    return a * d - b * c


def info_from(cxx, cyy, cxy):
    eps = 12.0
    a = cxx + eps
    b = cxy
    d = cyy + eps
    detS = det2(a, b, b, d)
    return {"a": d / detS, "b": -b / detS, "c": a / detS, "det": 1.0 / detS}


def ratio(det_x, det0):
    r = det_x / det0
    if not math.isfinite(r) or r <= 1.0:
        return 1.0
    return r


def hb(p):
    if p <= 1e-9 or p >= 1 - 1e-9:
        return 0.0
    return -p * math.log(p) - (1 - p) * math.log(1 - p)


def gain_one(I0, beta, d, sigma, pv):
    gx = -math.sin(beta) / d
    gy = math.cos(beta) / d
    s2 = sigma * sigma
    ia = gx * gx / s2
    ib = gx * gy / s2
    ic = gy * gy / s2
    det1 = det2(I0["a"] + ia, I0["b"] + ib, I0["b"] + ib, I0["c"] + ic)
    g = 0.5 * math.log(ratio(det1, I0["det"]))
    return max(0.0, pv * g) + hb(pv)


def mat_of(I0, m):
    s2 = m["s2"]
    return (m["gx"] * m["gx"] / s2, m["gx"] * m["gy"] / s2, m["gy"] * m["gy"] / s2)


def gain_pair(I0, mA, mB):
    ax, ay, az = mat_of(I0, mA)
    bx, by, bz = mat_of(I0, mB)
    ia, ib, ic = ax + bx, ay + by, az + bz
    det_both = det2(I0["a"] + ia, I0["b"] + ib, I0["b"] + ib, I0["c"] + ic)
    det_a = det2(I0["a"] + ax, I0["b"] + ay, I0["b"] + ay, I0["c"] + az)
    det_b = det2(I0["a"] + bx, I0["b"] + by, I0["b"] + by, I0["c"] + bz)
    return {
        "both": max(0.0, 0.5 * math.log(ratio(det_both, I0["det"]))),
        "a": max(0.0, 0.5 * math.log(ratio(det_a, I0["det"]))),
        "b": max(0.0, 0.5 * math.log(ratio(det_b, I0["det"]))),
    }


def eig_pair(prep, p, sA, sB, samples, I0, cfg):
    sig = cfg["sigmaGimbal"] * math.pi / 180.0
    s2 = sig * sig
    total = 0.0
    for sm in samples:
        pvA = occl.vis_one(prep, p, sA["x"], sA["y"], sm["x"], sm["y"])
        if sB is None:
            bA = math.atan2(sm["y"] - sA["y"], sm["x"] - sA["x"])
            dA = max(1.0, math.hypot(sm["x"] - sA["x"], sm["y"] - sA["y"]))
            total += sm["w"] * gain_one(I0, bA, dA, sig, pvA)
            continue
        pvB = occl.vis_one(prep, p, sB["x"], sB["y"], sm["x"], sm["y"])
        bA = math.atan2(sm["y"] - sA["y"], sm["x"] - sA["x"])
        dA = max(1.0, math.hypot(sm["x"] - sA["x"], sm["y"] - sA["y"]))
        bB = math.atan2(sm["y"] - sB["y"], sm["x"] - sB["x"])
        dB = max(1.0, math.hypot(sm["x"] - sB["x"], sm["y"] - sB["y"]))
        mA = {"gx": -math.sin(bA) / dA, "gy": math.cos(bA) / dA, "s2": s2}
        mB = {"gx": -math.sin(bB) / dB, "gy": math.cos(bB) / dB, "s2": s2}
        G = gain_pair(I0, mA, mB)
        pBoth = pvA * pvB
        pA = pvA * (1 - pvB)
        pB = (1 - pvA) * pvB
        total += sm["w"] * (pBoth * G["both"] + pA * G["a"] + pB * G["b"] + hb(pvA) + hb(pvB))
    return total


def eig_station(prep, p, s, samples, I0, cfg):
    return eig_pair(prep, p, s, None, samples, I0, cfg)


def choose_pair(prep, p, candA, candB, samples, I0, cfg, topK=9, min_sep=120.0):
    scoredA = sorted(((eig_station(prep, p, s, samples, I0, cfg), s) for s in candA),
                     key=lambda t: t[0], reverse=True)
    scoredB = sorted(((eig_station(prep, p, s, samples, I0, cfg), s) for s in candB),
                     key=lambda t: t[0], reverse=True) if candB else []
    A = scoredA[:topK]
    B = scoredB[:topK] if scoredB else [(0.0, None)]
    best = None
    for va, a in A:
        for vb, b in B:
            if b is not None:
                if math.hypot(a["x"] - b["x"], a["y"] - b["y"]) < min_sep:
                    continue
                v = eig_pair(prep, p, a, b, samples, I0, cfg)
            else:
                v = eig_pair(prep, p, a, None, samples, I0, cfg)
            if best is None or v > best[0]:
                best = (v, a, b)
    if best is None:
        a = candA[0]
        b = candB[0] if candB else None
        best = (0.0, a, b)
    return {
        "pair": {"a": best[1], "b": best[2]},
        "eig": best[0],
        "rankedA": [{"x": s["x"], "y": s["y"], "v": v} for v, s in scoredA[:8]],
        "rankedB": [{"x": s["x"], "y": s["y"], "v": v} for v, s in scoredB[:8]],
    }


def choose_geometric(prep, p, candA, candB, target, cfg):
    I0 = info_from(40000.0, 40000.0, 0.0)
    tx, ty = target
    best = None
    s2 = (cfg["sigmaGimbal"] * math.pi / 180.0) ** 2
    for a in candA:
        dA = math.hypot(tx - a["x"], ty - a["y"])
        if dA > cfg["rangeMax"] or dA < 1:
            continue
        bA = math.atan2(ty - a["y"], tx - a["x"])
        mA = {"gx": -math.sin(bA) / dA, "gy": math.cos(bA) / dA, "s2": s2}
        for b in candB:
            dB = math.hypot(tx - b["x"], ty - b["y"])
            if dB > cfg["rangeMax"] or dB < 1:
                continue
            bB = math.atan2(ty - b["y"], tx - b["x"])
            mB = {"gx": -math.sin(bB) / dB, "gy": math.cos(bB) / dB, "s2": s2}
            G = gain_pair(I0, mA, mB)
            ang = abs(bayes.ang_diff(bA, bB)) * 180.0 / math.pi
            if ang > 90:
                ang = 180 - ang
            v = G["both"] * math.sin(ang * math.pi / 180.0)
            if best is None or v > best[0]:
                best = (v, a, b)
    if best is None:
        return {"a": candA[0], "b": candB[0] if candB else None}
    return {"a": best[1], "b": best[2]}


def reachable(prep, frm, budget, speed, detour=1.35):
    out = []
    for s in prep.stations:
        d = math.hypot(s["x"] - frm["x"], s["y"] - frm["y"]) * detour
        if d <= budget * speed:
            item = dict(s)
            item["_travel"] = d / speed
            out.append(item)
    return out


def samples_from(w, prep, m, rng):
    """系统重采样"""
    idx = []
    step = 1.0 / m
    u = rng.random() * step
    c = float(w[0])
    i = 0
    n = w.size
    for j in range(m):
        target = u + j * step
        while c < target and i < n - 1:
            i += 1
            c += float(w[i])
        idx.append(i)
    return [{"x": float(prep.gx[i]), "y": float(prep.gy[i]), "w": 1.0 / m} for i in idx]
