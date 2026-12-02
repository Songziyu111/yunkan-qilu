"""场景预处理：高度场、后验网格、候选观测站（numpy 向量化）"""
import json
import math
import os

import numpy as np

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")


def points_in_poly(xs, ys, poly):
    inside = np.zeros(xs.shape, dtype=bool)
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        cond = ((y1 > ys) != (y2 > ys)) & (xs < (x2 - x1) * (ys - y1) / (y2 - y1 + 1e-12) + x1)
        inside ^= cond
    return inside


class Prep:
    def __init__(self, scene, cell=10, gcell=20, station_gap=115):
        self.scene = scene
        self.cell = cell
        self.gcell = gcell
        self.width = scene["bounds"][2]
        self.height = scene["bounds"][3]
        self.cols = int(round(self.width / cell))
        self.rows = int(round(self.height / cell))
        self.gcols = int(round(self.width / gcell))
        self.grows = int(round(self.height / gcell))
        self.cellW = self.width / self.gcols
        self.cellH = self.height / self.grows

        hmap = np.zeros((self.rows, self.cols), dtype=np.float32)
        for b in scene["buildings"]:
            poly = b["poly"]
            xs = [p[0] for p in poly]
            ys = [p[1] for p in poly]
            i0 = max(0, int(min(xs) / cell))
            i1 = min(self.cols - 1, int(math.ceil(max(xs) / cell)))
            j0 = max(0, int(min(ys) / cell))
            j1 = min(self.rows - 1, int(math.ceil(max(ys) / cell)))
            if i1 < i0 or j1 < j0:
                continue
            ii, jj = np.meshgrid(np.arange(i0, i1 + 1), np.arange(j0, j1 + 1))
            cx = (ii + 0.5) * cell
            cy = (jj + 0.5) * cell
            m = points_in_poly(cx, cy, poly)
            if m.any():
                sub = hmap[j0:j1 + 1, i0:i1 + 1]
                np.maximum(sub, np.where(m, b["h"], 0), out=sub)
        self.hmap = hmap

        # 后验网格中心
        gi, gj = np.meshgrid(np.arange(self.gcols), np.arange(self.grows))
        self.gx = ((gi + 0.5) * self.cellW).ravel()
        self.gy = ((gj + 0.5) * self.cellH).ravel()
        self.ncell = self.gx.size

        # 候选观测站抽稀
        gap = station_gap
        chosen = []
        for s in scene["stations"]:
            ok = True
            for c in chosen:
                if (c["x"] - s["x"]) ** 2 + (c["y"] - s["y"]) ** 2 < gap * gap:
                    ok = False
                    break
            if ok:
                chosen.append(s)
        self.stations = chosen
        self.station_by_id = {s["id"]: s for s in scene["stations"]}
        self.depots = scene.get("depots") or chosen[:2]

    def height_at(self, x, y):
        i = int(x / self.cell)
        j = int(y / self.cell)
        if i < 0 or j < 0 or i >= self.cols or j >= self.rows:
            return 0.0
        return float(self.hmap[j, i])


_cache = {}


def load_scenes():
    with open(os.path.join(DATA_DIR, "scenes.json"), encoding="utf-8") as f:
        return json.load(f)


def get_scene(scene_id):
    for sc in load_scenes():
        if sc["id"] == scene_id:
            return sc
    raise KeyError(scene_id)


def get_prep(scene_id):
    if scene_id not in _cache:
        _cache[scene_id] = Prep(get_scene(scene_id))
    return _cache[scene_id]


def scene_meta(sc):
    """给前端的场景数据（去掉冗余，保留绘制所需）"""
    return {
        "id": sc["id"],
        "name": sc["name"],
        "sub": sc["sub"],
        "desc": sc.get("desc", ""),
        "anchor": sc["anchor"],
        "bounds": sc["bounds"],
        "buildings": [{"poly": b["poly"], "h": b["h"]} for b in sc["buildings"]],
        "roads": sc["roads"],
        "water": sc.get("water", []),
        "parks": sc.get("parks", []),
        "stations": [{"id": s["id"], "x": s["x"], "y": s["y"]} for s in sc["stations"]],
        "depots": sc.get("depots", []),
    }
