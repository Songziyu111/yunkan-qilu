"""仿真执行：单次试验 / 三方案对比 / 蒙特卡洛"""
import math
import random

import numpy as np

from . import bayes, design, occl

CFG = dict(
    hUav=120.0, hCam=3.0, sigmaH=8.0, beta=1.0, tau=6.0, k0=0.55, rangeMax=900.0,
    sigmaGimbal=0.6, sigmaVeh=1.2, drift=12.0, speed=8.3, detour=1.35,
    stepBudget=120.0, cueSigma=170.0, priorFloor=0.04, samples=24, topK=9,
)


def merge_cfg(cfg):
    out = dict(CFG)
    if cfg:
        for k in CFG:
            if cfg.get(k) is not None:
                out[k] = float(cfg[k])
    out["samples"] = int(max(8, min(64, out["samples"])))
    out["topK"] = int(max(3, min(20, out["topK"])))
    return out


def params_of(cfg):
    return occl.norm({k: cfg[k] for k in ("hUav", "hCam", "sigmaH", "beta", "tau", "k0", "rangeMax")})


def make_case(prep, cfg, rng):
    m = 190.0
    truth = {"x": m + rng.random() * (prep.width - 2 * m),
             "y": m + rng.random() * (prep.height - 2 * m)}
    cue = {
        "x": min(max(30.0, truth["x"] + rng.gauss(0.0, 1.0) * cfg["cueSigma"]), prep.width - 30),
        "y": min(max(30.0, truth["y"] + rng.gauss(0.0, 1.0) * cfg["cueSigma"]), prep.height - 30),
    }
    return {"truth": truth, "cue": cue}


def move_cost(a, b, cfg):
    d = math.hypot(a["x"] - b["x"], a["y"] - b["y"]) * cfg["detour"]
    return d, d / cfg["speed"]


def _predict(w, prep, sigma):
    cells = sigma / prep.cellW
    if cells < 0.08:
        return w
    r = max(1, int(math.ceil(cells * 2.5)))
    k = np.exp(-(np.arange(-r, r + 1) ** 2) / (2 * cells * cells))
    k /= k.sum()
    tmp = np.apply_along_axis(lambda row: np.convolve(row, k, mode="same"), 1, w.reshape(prep.grows, prep.gcols))
    out = np.apply_along_axis(lambda col: np.convolve(col, k, mode="same"), 0, tmp).ravel()
    s = out.sum()
    return out / s if s > 0 else out


def pick_candidates(prep, cfg, frm_a, frm_b):
    candA = design.reachable(prep, frm_a, cfg["stepBudget"], cfg["speed"], cfg["detour"])
    candB = design.reachable(prep, frm_b, cfg["stepBudget"], cfg["speed"], cfg["detour"])
    if not candA:
        candA = [dict(frm_a)]
    if not candB:
        candB = [dict(frm_b)]
    return candA, candB


def decide(prep, p, w, frm_a, frm_b, cfg, rng):
    m = bayes.moments(w, prep)
    I0 = design.info_from(m["cxx"], m["cyy"], m["cxy"])
    samples = design.samples_from(w, prep, cfg["samples"], rng)
    candA, candB = pick_candidates(prep, cfg, frm_a, frm_b)
    res = design.choose_pair(prep, p, candA, candB, samples, I0, cfg, topK=cfg["topK"])
    return {"pair": res["pair"], "eig": res["eig"], "rankedA": res["rankedA"], "moments": m}


def plan_second_step(prep, p, w0, pair1, frm_a, frm_b, cfg, rng):
    """一次性方案：对第一步的可能结果取期望，提前定死第二步"""
    sA, sB = pair1["a"], pair1["b"]
    pvA = occl.vis_field(prep, p, sA)
    pvB = occl.vis_field(prep, p, sB)
    post = []
    for sp in design.samples_from(w0, prep, 12, rng):
        w = w0.copy()
        for st, pv in ((sA, pvA), (sB, pvB)):
            ob = bayes.observe(prep, p, st, sp, cfg, rng)
            bayes.update(w, prep, p, st, ob, pv)
        post.append(w)

    candA, candB = pick_candidates(prep, cfg, frm_a, frm_b)
    m0 = bayes.moments(w0, prep)
    I0 = design.info_from(m0["cxx"], m0["cyy"], m0["cxy"])
    s0 = design.samples_from(w0, prep, cfg["samples"], rng)
    topA = sorted(((design.eig_station(prep, p, s, s0, I0, cfg), s) for s in candA),
                  key=lambda t: t[0], reverse=True)[:8]
    topB = sorted(((design.eig_station(prep, p, s, s0, I0, cfg), s) for s in candB),
                  key=lambda t: t[0], reverse=True)[:8]
    best = None
    for _, a in topA:
        for _, b in topB:
            if math.hypot(a["x"] - b["x"], a["y"] - b["y"]) < 120:
                continue
            acc = 0.0
            for w in post:
                mm = bayes.moments(w, prep)
                II = design.info_from(mm["cxx"], mm["cyy"], mm["cxy"])
                ss = design.samples_from(w, prep, 8, rng)
                acc += design.eig_pair(prep, p, a, b, ss, II, cfg)
            acc /= len(post)
            if best is None or acc > best[0]:
                best = (acc, a, b)
    if best is None:
        return {"a": topA[0][1] if topA else candA[0], "b": topB[0][1] if topB else candB[0]}
    return {"a": best[1], "b": best[2]}


def _ellipse(m, k=1.0):
    return bayes.ellipse_of(m, k)


def run_trial(prep, mode, cfg, seed, case=None, keep=False):
    import time
    t0 = time.time()
    cfg = merge_cfg(cfg)
    p = params_of(cfg)
    rng = random.Random(seed)
    kase = case or make_case(prep, cfg, rng)
    truth = {"x": kase["truth"]["x"], "y": kase["truth"]["y"]}
    cue = kase["cue"]

    w = bayes.make_prior(prep, cue, cfg["cueSigma"], cfg["priorFloor"])
    prior_w = w.copy()
    H0 = bayes.entropy_of(w, prep)
    m0 = bayes.moments(w, prep)

    depA = prep.depots[0] if prep.depots else prep.stations[0]
    depB = prep.depots[1] if len(prep.depots) > 1 else depA
    posA = {"x": depA["x"], "y": depA["y"]}
    posB = {"x": depB["x"], "y": depB["y"]}

    trace = []
    travel_total = 0.0
    fixed2 = None

    if mode == "geo":
        candA = design.reachable(prep, posA, cfg["stepBudget"] * 2, cfg["speed"], cfg["detour"])
        candB = design.reachable(prep, posB, cfg["stepBudget"] * 2, cfg["speed"], cfg["detour"])
        pair1 = design.choose_geometric(prep, p, candA, candB, (m0["mx"], m0["my"]), cfg)
        cA2 = design.reachable(prep, pair1["a"], cfg["stepBudget"], cfg["speed"], cfg["detour"])
        cB2 = design.reachable(prep, pair1["b"], cfg["stepBudget"], cfg["speed"], cfg["detour"])
        fixed2 = design.choose_geometric(prep, p, cA2, cB2, (m0["mx"], m0["my"]), cfg)
    else:
        d = decide(prep, p, w, posA, posB, cfg, rng)
        pair1 = d["pair"]
        trace.append({"step": 1, "eig": d["eig"], "rankedA": d["rankedA"]})
        if mode == "oneshot":
            fixed2 = plan_second_step(prep, p, w, pair1, pair1["a"], pair1["b"], cfg, rng)

    # --- 第一步 ---
    dA, tA = move_cost(posA, pair1["a"], cfg)
    dB, tB = move_cost(posB, pair1["b"], cfg)
    travel_total += max(tA, tB)
    posA = {"x": pair1["a"]["x"], "y": pair1["a"]["y"]}
    posB = {"x": pair1["b"]["x"], "y": pair1["b"]["y"]}
    obs1 = [bayes.observe(prep, p, pair1["a"], truth, cfg, rng),
            bayes.observe(prep, p, pair1["b"], truth, cfg, rng)]
    for st, ob in zip((pair1["a"], pair1["b"]), obs1):
        bayes.update(w, prep, p, st, ob)
    H1 = bayes.entropy_of(w, prep)
    post1 = w.copy()
    trace.append({"step": 1, "entropy": H1, "gain": H0 - H1, "travel": max(tA, tB)})

    # --- 漂移 ---
    truth["x"] = min(max(20.0, truth["x"] + rng.gauss(0.0, 1.0) * cfg["drift"]), prep.width - 20)
    truth["y"] = min(max(20.0, truth["y"] + rng.gauss(0.0, 1.0) * cfg["drift"]), prep.height - 20)
    w = _predict(w, prep, cfg["drift"])
    H1p = bayes.entropy_of(w, prep)
    pred_w = w.copy()

    # --- 第二步 ---
    if mode == "geo":
        pair2 = fixed2
    elif mode == "oneshot":
        pair2 = fixed2 or pair1
    else:
        d2 = decide(prep, p, w, posA, posB, cfg, rng)
        pair2 = d2["pair"]
        trace.append({"step": 2, "eig": d2["eig"], "rankedA": d2["rankedA"]})
    dA2, tA2 = move_cost(posA, pair2["a"], cfg)
    dB2, tB2 = move_cost(posB, pair2["b"], cfg)
    travel_total += max(tA2, tB2)
    posA = {"x": pair2["a"]["x"], "y": pair2["a"]["y"]}
    posB = {"x": pair2["b"]["x"], "y": pair2["b"]["y"]}
    obs2 = [bayes.observe(prep, p, pair2["a"], truth, cfg, rng),
            bayes.observe(prep, p, pair2["b"], truth, cfg, rng)]
    for st, ob in zip((pair2["a"], pair2["b"]), obs2):
        bayes.update(w, prep, p, st, ob)
    H2 = bayes.entropy_of(w, prep)
    post2 = w.copy()
    trace.append({"step": 2, "entropy": H2, "gain": H1p - H2, "travel": max(tA2, tB2)})

    mf = bayes.moments(w, prep)
    dx = prep.gx - truth["x"]
    dy = prep.gy - truth["y"]
    rmse = float(math.sqrt(float((w * (dx * dx + dy * dy)).sum())))
    err_map = math.hypot(mf["map"]["x"] - truth["x"], mf["map"]["y"] - truth["y"])
    runtime_ms = (time.time() - t0) * 1000.0

    detections = [obs1[0]["detected"], obs1[1]["detected"], obs2[0]["detected"], obs2[1]["detected"]]
    pvs = [round(obs1[0]["pv"], 3), round(obs1[1]["pv"], 3), round(obs2[0]["pv"], 3), round(obs2[1]["pv"], 3)]
    result = {
        "mode": mode,
        "truth": truth,
        "cue": cue,
        "depots": [depA, depB],
        "pair1": {"a": pair1["a"], "b": pair1["b"]},
        "pair2": {"a": pair2["a"], "b": pair2["b"]},
        "detections": detections,
        "pvs": pvs,
        "H0": H0, "H1": H1, "H1p": H1p, "Hf": H2,
        "gain": H0 - H2,
        "rmse": rmse,
        "errMap": err_map,
        "map": mf["map"],
        "std": mf["std"],
        "ellipse": _ellipse(mf),
        "travel": travel_total,
        "runtimeMs": runtime_ms,
        "trace": trace,
    }
    if keep:
        result["_prior"] = prior_w
        result["_post1"] = post1
        result["_pred"] = pred_w
        result["_post2"] = post2
    return result


def monte_carlo(prep, modes, cfg, n, seed0=2024):
    rows = []
    cfg = merge_cfg(cfg)
    for i in range(n):
        case_seed = seed0 + i * 97
        rng = random.Random(case_seed * 2654435761 + 17)
        kase = make_case(prep, cfg, rng)
        for mode in modes:
            off = {"geo": 11, "oneshot": 23, "seq": 37}[mode]
            rows.append(run_trial(prep, mode, cfg, case_seed + off, kase))
    return rows


def summarize(rows):
    out = {}
    for mode in ("geo", "oneshot", "seq"):
        a = [r for r in rows if r["mode"] == mode]
        if not a:
            continue
        rmse = sorted(r["rmse"] for r in a)
        n = len(rmse)
        out[mode] = {
            "n": n,
            "rmse": sum(rmse) / n,
            "median": rmse[n // 2],
            "p90": rmse[min(n - 1, int(round(0.9 * (n - 1))))],
            "errMap": sum(r["errMap"] for r in a) / n,
            "entropy": sum(r["Hf"] for r in a) / n,
            "gain": sum(r["gain"] for r in a) / n,
            "success50": sum(1 for r in a if r["errMap"] <= 50) / n,
            "runtime": sum(r["runtimeMs"] for r in a) / n,
            "travel": sum(r["travel"] for r in a) / n,
        }
    return out
