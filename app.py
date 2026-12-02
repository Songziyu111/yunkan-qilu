# -*- coding: utf-8 -*-
"""云瞰齐鲁 · Flask 后端：把概率遮挡 / 贝叶斯后验 / 互信息序贯布站暴露为 HTTP 接口"""
import base64
import hashlib
import json
import os
import time

import numpy as np
from flask import Flask, jsonify, request, send_from_directory

from engine import bayes, occl, prep as P, sim

ROOT = os.path.dirname(os.path.abspath(__file__))
PUBLIC = os.path.join(ROOT, "public")
STATIC = os.path.join(PUBLIC, "static")

app = Flask(__name__, static_folder=STATIC, static_url_path="/static")
app.json.ensure_ascii = False
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 3600

_bench_cache = {}


def enc_grid(w, prep, scale=255):
    mx = float(np.max(w))
    if mx <= 0:
        mx = 1.0
    q = np.clip(np.round(w / mx * scale), 0, scale).astype(np.uint8)
    return {
        "cols": prep.gcols,
        "rows": prep.grows,
        "max": mx,
        "data": base64.b64encode(q.tobytes()).decode("ascii"),
    }


def pack_trial(r, prep, with_grids=True):
    out = {
        "mode": r["mode"],
        "truth": r["truth"],
        "cue": r["cue"],
        "depots": r["depots"],
        "pair1": r["pair1"],
        "pair2": r["pair2"],
        "detections": r["detections"],
        "pvs": r["pvs"],
        "H0": round(r["H0"], 3),
        "H1": round(r["H1"], 3),
        "H1p": round(r["H1p"], 3),
        "Hf": round(r["Hf"], 3),
        "gain": round(r["gain"], 3),
        "rmse": round(r["rmse"], 2),
        "errMap": round(r["errMap"], 2),
        "map": {k: round(v, 2) for k, v in r["map"].items()},
        "std": round(r["std"], 2),
        "ellipse": {k: round(v, 4) for k, v in r["ellipse"].items()},
        "travel": round(r["travel"], 1),
        "runtimeMs": round(r["runtimeMs"], 1),
        "trace": r["trace"],
    }
    if with_grids:
        out["prior"] = enc_grid(r["_prior"], prep)
        out["post1"] = enc_grid(r["_post1"], prep)
        out["pred"] = enc_grid(r["_pred"], prep)
        out["posterior"] = enc_grid(r["_post2"], prep)
    return out


@app.get("/")
def index():
    return send_from_directory(PUBLIC, "index.html")


@app.get("/api/health")
def health():
    return jsonify({"ok": True, "service": "yunkan-qilu-api", "time": int(time.time())})


@app.get("/api/scenes")
def scenes():
    out = []
    for sc in P.load_scenes():
        p = P.get_prep(sc["id"])
        out.append({
            "id": sc["id"], "name": sc["name"], "sub": sc["sub"], "desc": sc.get("desc", ""),
            "anchor": sc["anchor"], "bounds": sc["bounds"],
            "nBuildings": len(sc["buildings"]), "nStations": len(p.stations),
            "meanPv": round(occl.mean_visibility(p, occl.norm({}), 240), 3),
        })
    return jsonify({"ok": True, "scenes": out})


@app.get("/api/scene")
def scene():
    sid = request.args.get("id", "oldtown")
    try:
        sc = P.get_scene(sid)
    except KeyError:
        return jsonify({"ok": False, "error": "unknown scene"}), 404
    return jsonify({"ok": True, "scene": P.scene_meta(sc)})


@app.post("/api/simulate")
def simulate():
    body = request.get_json(force=True, silent=True) or {}
    sid = body.get("scene", "oldtown")
    mode = body.get("mode", "seq")
    if mode not in ("geo", "oneshot", "seq"):
        mode = "seq"
    try:
        p = P.get_prep(sid)
    except KeyError:
        return jsonify({"ok": False, "error": "unknown scene"}), 404
    cfg = sim.merge_cfg(body.get("params") or {})
    seed = int(body.get("seed", 2024))
    case = body.get("case")
    r = sim.run_trial(p, mode, cfg, seed, case, keep=True)
    return jsonify({"ok": True, "trial": pack_trial(r, p), "config": cfg})


@app.post("/api/compare")
def compare():
    """同一算例下三方案对比"""
    body = request.get_json(force=True, silent=True) or {}
    sid = body.get("scene", "oldtown")
    p = P.get_prep(sid)
    cfg = sim.merge_cfg(body.get("params") or {})
    seed = int(body.get("seed", 2024))
    rng = __import__("random").Random(seed * 2654435761 + 17)
    kase = sim.make_case(p, cfg, rng)
    out = {}
    for mode, off in (("geo", 11), ("oneshot", 23), ("seq", 37)):
        r = sim.run_trial(p, mode, cfg, seed + off, kase, keep=True)
        out[mode] = pack_trial(r, p, with_grids=(mode == "seq"))
    return jsonify({"ok": True, "trials": out, "case": kase})


@app.post("/api/field")
def field():
    """某观测站在全图上的可见概率场 + 一条视线的剖面"""
    body = request.get_json(force=True, silent=True) or {}
    sid = body.get("scene", "oldtown")
    station = body.get("station")
    target = body.get("target")
    p = P.get_prep(sid)
    params = occl.norm(body.get("params") or {})
    if not station:
        station = p.stations[0]
    f = occl.vis_field(p, params, station)
    resp = {"ok": True, "field": enc_grid(f, p)}
    if target:
        resp["profile"] = occl.profile(p, params, station["x"], station["y"], target["x"], target["y"])
        resp["pvis"] = resp["profile"]["pvis"]
    return jsonify(resp)


@app.post("/api/benchmark")
def benchmark():
    """小规模蒙特卡洛（n ≤ 12），带缓存"""
    body = request.get_json(force=True, silent=True) or {}
    sid = body.get("scene", "oldtown")
    n = max(2, min(12, int(body.get("n", 6))))
    cfg = sim.merge_cfg(body.get("params") or {})
    seed = int(body.get("seed", 2024))
    key = hashlib.md5(json.dumps([sid, n, seed, sorted(cfg.items())], ensure_ascii=False).encode()).hexdigest()
    if key in _bench_cache:
        return jsonify(_bench_cache[key])
    p = P.get_prep(sid)
    rows = sim.monte_carlo(p, ["geo", "oneshot", "seq"], cfg, n, seed)
    summary = sim.summarize(rows)
    trials = {}
    for mode in ("geo", "oneshot", "seq"):
        a = [r for r in rows if r["mode"] == mode]
        trials[mode] = {
            "rmse": [round(r["rmse"], 1) for r in a],
            "errMap": [round(r["errMap"], 1) for r in a],
            "entropy": [round(r["Hf"], 2) for r in a],
            "runtime": [round(r["runtimeMs"], 1) for r in a],
        }
    resp = {"ok": True, "summary": summary, "trials": trials, "n": n, "scene": sid}
    _bench_cache[key] = resp
    return jsonify(resp)


@app.errorhandler(404)
def not_found(e):
    return jsonify({"ok": False, "error": "not found"}), 404


@app.errorhandler(500)
def server_error(e):
    return jsonify({"ok": False, "error": "internal error"}), 500


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8000))
    app.run(host="0.0.0.0", port=port, debug=False)
