/* 地图渲染：建筑 / 路网 / 水域 / 布站点 / 后验热力 / 置信椭圆 / 视线 */
(function (global) {
  'use strict';

  const RAMP = [
    [0.00, [203, 234, 219]],
    [0.35, [110, 205, 158]],
    [0.60, [0, 175, 92]],
    [0.80, [0, 143, 76]],
    [0.94, [217, 161, 59]],
    [1.00, [214, 122, 40]],
  ];

  function ramp(t, alpha) {
    t = Math.max(0, Math.min(1, t));
    let i = 0;
    while (i < RAMP.length - 2 && t > RAMP[i + 1][0]) i++;
    const a = RAMP[i], b = RAMP[i + 1];
    const f = (t - a[0]) / Math.max(1e-6, b[0] - a[0]);
    const r = a[1][0] + (b[1][0] - a[1][0]) * f;
    const g = a[1][1] + (b[1][1] - a[1][1]) * f;
    const bl = a[1][2] + (b[1][2] - a[1][2]) * f;
    return `rgba(${r | 0},${g | 0},${bl | 0},${alpha})`;
  }

  function heightColor(h) {
    const t = Math.min(1, Math.pow(h / 130, 0.75));
    return `rgb(${(216 - 120 * t) | 0},${(226 - 96 * t) | 0},${(216 - 96 * t) | 0})`;
  }

  function b64ToBytes(b64) {
    const bin = atob(b64);
    const out = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
    return out;
  }

  class MapView {
    constructor(canvas) {
      this.canvas = canvas;
      this.ctx = canvas.getContext('2d');
      this.scene = null;
      this.overlay = {};
      this.pad = 14;
      this.base = document.createElement('canvas');
      this.baseKey = '';
      this.hover = null;
      window.addEventListener('resize', () => { this.resize(); this.render(); });
    }

    setScene(scene) {
      this.scene = scene;
      this.baseKey = '';
      this.resize();
    }

    setOverlay(o) { this.overlay = o || {}; }

    resize() {
      if (!this.scene) return;
      const rect = this.canvas.getBoundingClientRect();
      const dpr = Math.min(2, global.devicePixelRatio || 1);
      const w = Math.max(10, Math.round(rect.width));
      const h = Math.max(10, Math.round(rect.height));
      this.canvas.width = w * dpr;
      this.canvas.height = h * dpr;
      this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      this.w = w;
      this.h = h;
      const W = this.scene.bounds[2], H = this.scene.bounds[3];
      const s = Math.min((w - this.pad * 2) / W, (h - this.pad * 2) / H);
      this.scale = s;
      this.ox = (w - W * s) / 2;
      this.oy = (h - H * s) / 2;
      this.baseKey = '';
    }

    sx(x) { return this.ox + x * this.scale; }
    sy(y) { return this.oy + (this.scene.bounds[3] - y) * this.scale; }
    toScene(px, py) {
      return { x: (px - this.ox) / this.scale, y: this.scene.bounds[3] - (py - this.oy) / this.scale };
    }

    pathPoly(g, poly) {
      g.moveTo(this.sx(poly[0][0]), this.sy(poly[0][1]));
      for (let i = 1; i < poly.length; i++) g.lineTo(this.sx(poly[i][0]), this.sy(poly[i][1]));
      g.closePath();
    }

    buildBase() {
      const key = `${this.w}x${this.h}:${this.scene.id}`;
      if (this.baseKey === key) return;
      const c = this.base;
      c.width = this.canvas.width;
      c.height = this.canvas.height;
      const g = c.getContext('2d');
      const dpr = this.canvas.width / this.w;
      g.setTransform(dpr, 0, 0, dpr, 0, 0);
      g.clearRect(0, 0, this.w, this.h);
      g.fillStyle = '#eef2ee';
      g.fillRect(0, 0, this.w, this.h);

      for (const p of this.scene.parks || []) {
        g.beginPath(); this.pathPoly(g, p.poly); g.fillStyle = '#e2eede'; g.fill();
      }
      for (const p of this.scene.water || []) {
        g.beginPath(); this.pathPoly(g, p.poly); g.fillStyle = '#d3e6f0'; g.fill();
        g.strokeStyle = '#bcd6e5'; g.lineWidth = 1; g.stroke();
      }
      for (const r of this.scene.roads) {
        const w = Math.max(1.2, r[4] * this.scale);
        g.strokeStyle = '#e4e9e4'; g.lineWidth = w; g.lineCap = 'round';
        g.beginPath(); g.moveTo(this.sx(r[0]), this.sy(r[1])); g.lineTo(this.sx(r[2]), this.sy(r[3])); g.stroke();
      }
      for (const r of this.scene.roads) {
        const w = Math.max(0.8, r[4] * this.scale * 0.72);
        g.strokeStyle = '#f3f6f3'; g.lineWidth = w; g.lineCap = 'round';
        g.beginPath(); g.moveTo(this.sx(r[0]), this.sy(r[1])); g.lineTo(this.sx(r[2]), this.sy(r[3])); g.stroke();
      }
      const bs = this.scene.buildings.slice().sort((a, b) => a.h - b.h);
      for (const b of bs) {
        const pts = b.poly;
        const lift = Math.min(5, b.h / 26) * Math.max(0.4, this.scale * 1.1);
        g.beginPath();
        g.moveTo(this.sx(pts[0][0]) + lift * 0.55, this.sy(pts[0][1]) - lift);
        for (let i = 1; i < pts.length; i++) g.lineTo(this.sx(pts[i][0]) + lift * 0.55, this.sy(pts[i][1]) - lift);
        g.closePath();
        g.fillStyle = 'rgba(120,140,125,0.14)';
        g.fill();
        g.beginPath(); this.pathPoly(g, pts);
        g.fillStyle = heightColor(b.h); g.fill();
        g.strokeStyle = 'rgba(255,255,255,0.55)'; g.lineWidth = 0.6; g.stroke();
      }
      // 观测站
      g.fillStyle = 'rgba(120,140,128,0.55)';
      for (const s of this.scene.stations) {
        g.beginPath(); g.arc(this.sx(s.x), this.sy(s.y), 1.7, 0, 7); g.fill();
      }
      g.font = '600 11px -apple-system, "PingFang SC", sans-serif';
      g.fillStyle = 'rgba(30,60,45,0.42)';
      g.fillText(this.scene.name, this.sx(22), this.sy(this.scene.bounds[3] - 20));
      g.font = '10px -apple-system, "PingFang SC", sans-serif';
      g.fillStyle = 'rgba(30,60,45,0.32)';
      g.fillText(this.scene.sub + ' · 局部坐标 / m', this.sx(22), this.sy(this.scene.bounds[3] - 36));
      this.baseKey = key;
    }

    drawGrid(g, grid, colorize, flip, smooth) {
      if (!grid || !grid.data) return;
      const off = this.off || (this.off = document.createElement('canvas'));
      off.width = grid.cols;
      off.height = grid.rows;
      const octx = off.getContext('2d');
      const img = octx.createImageData(grid.cols, grid.rows);
      let bytes = b64ToBytes(grid.data);
      if (smooth) bytes = blurBytes(bytes, grid.cols, grid.rows, 2);
      const mx = grid.max || 1;
      for (let j = 0; j < grid.rows; j++) {
        for (let i = 0; i < grid.cols; i++) {
          const src = j * grid.cols + i;
          const v = bytes[src] / 255;
          const c = colorize(v, v * mx / mx);
          const dst = ((flip ? grid.rows - 1 - j : j) * grid.cols + i) * 4;
          img.data[dst] = c[0]; img.data[dst + 1] = c[1]; img.data[dst + 2] = c[2]; img.data[dst + 3] = c[3];
        }
      }
      octx.putImageData(img, 0, 0);
      g.save();
      g.imageSmoothingEnabled = true;
      g.imageSmoothingQuality = 'high';
      g.drawImage(off, this.ox, this.oy, this.scene.bounds[2] * this.scale, this.scene.bounds[3] * this.scale);
      g.restore();
    }

    render() {
      if (!this.scene) return;
      this.buildBase();
      const g = this.ctx;
      const o = this.overlay;
      g.clearRect(0, 0, this.w, this.h);
      g.drawImage(this.base, 0, 0, this.w, this.h);

      if (o.prior && o.showPrior) {
        this.drawGrid(g, o.prior, (v) => [74, 125, 181, v < 0.08 ? 0 : Math.round(16 * v)], true, true);
      }
      if (o.posterior) {
        this.drawGrid(g, o.posterior, (v) => [0, 175, 92, v < 0.02 ? 0 : Math.round(36 + 219 * v)], true, true);
      }

      if (o.ellipse && o.map) {
        g.save();
        g.translate(this.sx(o.map.x), this.sy(o.map.y));
        g.rotate(-o.ellipse.rot);
        for (const [k, alpha, wdt] of [[1, 0.85, 1.5], [2, 0.32, 1]]) {
          g.beginPath();
          g.ellipse(0, 0, Math.max(2, o.ellipse.rx * k * this.scale), Math.max(2, o.ellipse.ry * k * this.scale), 0, 0, 7);
          g.setLineDash([4, 4]);
          g.strokeStyle = `rgba(0,143,76,${alpha})`;
          g.lineWidth = wdt;
          g.stroke();
        }
        g.restore();
      }

      if (o.paths) {
        for (const p of o.paths) {
          g.beginPath();
          g.moveTo(this.sx(p.x0), this.sy(p.y0));
          g.lineTo(this.sx(p.x1), this.sy(p.y1));
          g.setLineDash([4, 5]);
          g.lineWidth = 1.3;
          g.strokeStyle = p.color || 'rgba(27,58,92,.5)';
          g.stroke();
          g.setLineDash([]);
        }
      }

      if (o.rays) {
        for (const r of o.rays) {
          const col = r.pv > 0.66 ? '0,175,92' : r.pv > 0.33 ? '217,161,59' : '217,79,79';
          g.beginPath();
          g.moveTo(this.sx(r.x0), this.sy(r.y0));
          g.lineTo(this.sx(r.x1), this.sy(r.y1));
          g.setLineDash([5, 4]);
          g.lineWidth = 1.4;
          g.strokeStyle = `rgba(${col},0.9)`;
          g.stroke();
          g.setLineDash([]);
          if (r.detected === false) {
            const mx = (this.sx(r.x0) + this.sx(r.x1)) / 2;
            const my = (this.sy(r.y0) + this.sy(r.y1)) / 2;
            g.beginPath(); g.arc(mx, my, 5, 0, 7);
            g.fillStyle = 'rgba(255,255,255,.92)'; g.fill();
            g.strokeStyle = 'rgba(217,79,79,.9)'; g.lineWidth = 1.2; g.stroke();
            g.beginPath(); g.moveTo(mx - 2.5, my - 2.5); g.lineTo(mx + 2.5, my + 2.5);
            g.moveTo(mx + 2.5, my - 2.5); g.lineTo(mx - 2.5, my + 2.5); g.stroke();
          }
        }
      }

      if (o.vehicles) {
        for (const v of o.vehicles) this.drawVehicle(g, v);
      }

      if (o.truth) {
        const x = this.sx(o.truth.x), y = this.sy(o.truth.y);
        const t = (Date.now() % 2000) / 2000;
        g.beginPath(); g.arc(x, y, 13 + t * 12, 0, 7);
        g.strokeStyle = `rgba(217,79,79,${0.35 * (1 - t)})`; g.lineWidth = 1.4; g.stroke();
        g.fillStyle = '#d94f4f';
        g.beginPath(); g.arc(x, y, 3.4, 0, 7); g.fill();
        g.strokeStyle = '#d94f4f'; g.lineWidth = 1.4;
        for (let i = 0; i < 4; i++) {
          const a = Math.PI / 4 + i * Math.PI / 2;
          const px = x + Math.cos(a) * 7.5, py = y + Math.sin(a) * 7.5;
          g.beginPath(); g.moveTo(x, y); g.lineTo(px, py); g.stroke();
          g.beginPath(); g.arc(px, py, 2.6, 0, 7); g.stroke();
        }
        g.font = '600 9.5px -apple-system, sans-serif';
        g.fillStyle = '#b93a3a';
        g.textAlign = 'left'; g.textBaseline = 'bottom';
        g.fillText('UAV', x + 11, y - 10);
      }

      if (o.map) {
        const x = this.sx(o.map.x), y = this.sy(o.map.y);
        g.strokeStyle = '#008f4c'; g.lineWidth = 1.6;
        g.beginPath(); g.moveTo(x - 6, y); g.lineTo(x + 6, y); g.moveTo(x, y - 6); g.lineTo(x, y + 6); g.stroke();
        g.font = '9.5px -apple-system, sans-serif'; g.fillStyle = '#00733d';
        g.textAlign = 'left'; g.textBaseline = 'top';
        g.fillText('后验峰值', x + 8, y + 4);
      }

      // 指北针
      const cx = this.w - 26, cy = 24;
      g.strokeStyle = 'rgba(70,90,78,0.45)'; g.lineWidth = 1;
      g.beginPath(); g.arc(cx, cy, 10, 0, 7); g.stroke();
      g.beginPath(); g.moveTo(cx, cy + 7); g.lineTo(cx, cy - 7);
      g.moveTo(cx - 3, cy - 3); g.lineTo(cx, cy - 7); g.lineTo(cx + 3, cy - 3); g.stroke();
      g.font = '8px sans-serif'; g.fillStyle = 'rgba(70,90,78,0.6)'; g.textAlign = 'center';
      g.fillText('N', cx, cy - 11);
    }

    drawVehicle(g, v) {
      const x = this.sx(v.x), y = this.sy(v.y);
      if (v.pan != null) {
        const half = (v.fov || 50) * Math.PI / 360;
        g.beginPath();
        g.moveTo(x, y);
        g.arc(x, y, 30, -v.pan - half, -v.pan + half);
        g.closePath();
        g.fillStyle = 'rgba(0,175,92,0.13)';
        g.fill();
        g.strokeStyle = 'rgba(0,175,92,0.35)';
        g.lineWidth = 0.8;
        g.stroke();
      }
      g.save();
      g.translate(x, y);
      g.fillStyle = '#fff';
      g.strokeStyle = v.color || '#1b3a5c';
      g.lineWidth = 1.6;
      g.beginPath();
      if (g.roundRect) g.roundRect(-8, -8, 16, 16, 4); else g.rect(-8, -8, 16, 16);
      g.fill(); g.stroke();
      g.fillStyle = v.color || '#1b3a5c';
      g.font = '600 8px -apple-system, sans-serif';
      g.textAlign = 'center'; g.textBaseline = 'middle';
      g.fillText(v.label || '', 0, 0.5);
      g.restore();
    }

    hitTest(px, py) {
      if (!this.scene) return null;
      const p = this.toScene(px, py);
      for (let i = this.scene.buildings.length - 1; i >= 0; i--) {
        const b = this.scene.buildings[i];
        if (pointInPoly(p.x, p.y, b.poly)) return { building: b, x: p.x, y: p.y };
      }
      return { building: null, x: p.x, y: p.y };
    }
  }

  function blurBytes(src, cols, rows, passes) {
    let a = new Float32Array(src.length);
    for (let i = 0; i < src.length; i++) a[i] = src[i];
    const W = 4;
    for (let p = 0; p < passes; p++) {
      const t = new Float32Array(a.length);
      for (let y = 0; y < rows; y++) {
        for (let x = 0; x < cols; x++) {
          const i = y * cols + x;
          const l = x > 0 ? a[i - 1] : a[i];
          const r = x < cols - 1 ? a[i + 1] : a[i];
          t[i] = (l + 2 * a[i] + r) / W;
        }
      }
      const o = new Float32Array(a.length);
      for (let y = 0; y < rows; y++) {
        for (let x = 0; x < cols; x++) {
          const i = y * cols + x;
          const u = y > 0 ? t[i - cols] : t[i];
          const d = y < rows - 1 ? t[i + cols] : t[i];
          o[i] = (u + 2 * t[i] + d) / W;
        }
      }
      a = o;
    }
    const out = new Uint8Array(a.length);
    for (let i = 0; i < a.length; i++) out[i] = Math.min(255, Math.round(a[i]));
    return out;
  }

  function pointInPoly(x, y, poly) {
    let inside = false;
    for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
      const xi = poly[i][0], yi = poly[i][1], xj = poly[j][0], yj = poly[j][1];
      if ((yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi + 1e-12) + xi) inside = !inside;
    }
    return inside;
  }

  global.MapView = MapView;
  global.rampColor = ramp;
})(window);
