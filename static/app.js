/* 前端逻辑：调参数 → 服务器重算 → 地图与图表更新 */
(function () {
  'use strict';

  const $ = (id) => document.getElementById(id);
  const FMT = {
    n: (v, d = 1) => (v == null || isNaN(v) ? '—' : Number(v).toFixed(d)),
    pct: (v, d = 0) => (v == null ? '—' : (v * 100).toFixed(d) + '%'),
  };
  const FONT = '-apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif';
  const MONO = '"SF Mono", "JetBrains Mono", Menlo, monospace';
  const COLORS = { geo: '#8b9690', oneshot: '#4a7db5', seq: '#00af5c' };
  const NAMES = { geo: '几何布站', oneshot: '一次性互信息', seq: '序贯两步' };

  const state = {
    scenes: [],
    sceneId: 'oldtown',
    scene: null,
    params: { beta: 1.0, sigmaGimbal: 0.6, drift: 12, stepBudget: 120, hUav: 120, seed: 2022 },
    trial: null,
    compare: null,
    field: null,
    case: null,
    dirty: false,
    busy: false,
  };

  const map = new MapView($('map'));
  let charts = {};

  // ---------------- 网络 ----------------
  async function api(path, body) {
    const opt = body
      ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
      : { method: 'GET' };
    const res = await fetch(path, opt);
    let data;
    try { data = await res.json(); } catch (e) { throw new Error('服务返回异常（' + res.status + '）'); }
    if (!res.ok || data.ok === false) throw new Error(data.error || ('请求失败 ' + res.status));
    return data;
  }

  function toast(msg, type) {
    const el = $('toast');
    el.textContent = msg;
    el.className = 'toast' + (type === 'err' ? ' err' : '');
    el.hidden = false;
    clearTimeout(el._t);
    el._t = setTimeout(() => { el.hidden = true; }, 2800);
  }

  function loading(on) {
    state.busy = on;
    $('loading').classList.toggle('on', on);
  }

  function log(msg, cls) {
    const el = $('log');
    const t = new Date();
    const ts = String(t.getHours()).padStart(2, '0') + ':' + String(t.getMinutes()).padStart(2, '0') + ':' + String(t.getSeconds()).padStart(2, '0');
    const div = document.createElement('div');
    div.innerHTML = `<span class="t">${ts}</span> <span class="${cls || ''}">${msg}</span>`;
    el.appendChild(div);
    el.scrollTop = el.scrollHeight;
    while (el.children.length > 60) el.removeChild(el.firstChild);
  }

  // ---------------- 初始化 ----------------
  async function boot() {
    try {
      const d = await api('/api/scenes');
      state.scenes = d.scenes;
      $('dot').classList.remove('bad');
      $('statusText').textContent = '服务端引擎在线';
    } catch (e) {
      $('dot').classList.add('bad');
      $('statusText').textContent = '服务未连接';
      toast('无法连接后端：' + e.message, 'err');
      return;
    }
    buildTabs();
    await loadScene(state.sceneId);
    initCharts();
    await compare();
  }

  function buildTabs() {
    const el = $('tabs');
    el.innerHTML = '';
    state.scenes.forEach((s) => {
      const b = document.createElement('button');
      b.className = 'tab' + (s.id === state.sceneId ? ' on' : '');
      b.textContent = s.name;
      b.onclick = () => { if (s.id === state.sceneId) return; setScene(s.id); };
      el.appendChild(b);
    });
    const meta = state.scenes.find((s) => s.id === state.sceneId);
    if (meta) $('sceneMeta').textContent = `${meta.nBuildings} 栋建筑 · ${meta.nStations} 个候选观测站`;
  }

  async function setScene(id) {
    state.sceneId = id;
    document.querySelectorAll('.tab').forEach((b, i) => b.classList.toggle('on', state.scenes[i].id === id));
    await loadScene(id);
    buildTabs();
    state.compare = null;
    state.case = null;
    $('cmpLabel').textContent = '未对比';
    await run('seq');
  }

  async function loadScene(id) {
    const d = await api('/api/scene?id=' + encodeURIComponent(id));
    state.scene = d.scene;
    map.setScene(state.scene);
    $('sceneMeta').textContent = `${state.scene.buildings.length} 栋建筑 · ${state.scene.stations.length} 个候选观测站`;
  }

  // ---------------- 计算 ----------------
  function paramsPayload() {
    return {
      beta: state.params.beta,
      sigmaGimbal: state.params.sigmaGimbal,
      drift: state.params.drift,
      stepBudget: state.params.stepBudget,
      hUav: state.params.hUav,
    };
  }

  async function run(mode) {
    if (state.busy) return;
    mode = mode || 'seq';
    loading(true);
    const t0 = performance.now();
    try {
      const body = { scene: state.sceneId, mode, params: paramsPayload(), seed: state.params.seed };
      if (state.case) body.case = state.case;
      const d = await api('/api/simulate', body);
      state.trial = d.trial;
      state.field = null;
      render();
      const ms = Math.round(performance.now() - t0);
      log(`[${NAMES[mode]}] 误差 ${FMT.n(d.trial.errMap)} m · 熵 ${FMT.n(d.trial.Hf, 2)} nats · 检测 ${d.trial.detections.filter(Boolean).length}/4 · 往返 ${ms} ms`, 'g');
      loadProfile(d.trial);
    } catch (e) {
      toast(e.message, 'err');
      log('计算失败：' + e.message, 'r');
    } finally {
      loading(false);
    }
  }

  async function compare() {
    if (state.busy) return;
    loading(true);
    try {
      const d = await api('/api/compare', { scene: state.sceneId, params: paramsPayload(), seed: state.params.seed });
      state.compare = d.trials;
      state.trial = d.trials.seq;
      state.field = null;
      render();
      const r = d.trials;
      log(`[三方案对比] 几何 ${FMT.n(r.geo.errMap)} m / 一次性 ${FMT.n(r.oneshot.errMap)} m / 序贯 ${FMT.n(r.seq.errMap)} m`, 'b');
      loadProfile(d.trials.seq);
    } catch (e) {
      toast(e.message, 'err');
    } finally {
      loading(false);
    }
  }

  async function loadProfile(trial) {
    try {
      const st = trial.pair2.a;
      const d = await api('/api/field', {
        scene: state.sceneId,
        params: { beta: state.params.beta, hUav: state.params.hUav },
        station: { x: st.x, y: st.y },
        target: trial.truth,
      });
      state.field = d;
      $('pvLabel').textContent = 'P_vis ' + FMT.n(d.pvis, 3);
      drawProfileChart();
    } catch (e) { /* 剖面失败不影响主流程 */ }
  }

  // ---------------- 渲染 ----------------
  function render() {
    const t = state.trial;
    if (!t) return;
    const pan = (v) => Math.atan2(t.map.y - v.y, t.map.x - v.x);
    const rays = [
      { x0: t.pair2.a.x, y0: t.pair2.a.y, x1: t.truth.x, y1: t.truth.y, pv: t.pvs[2], detected: t.detections[2] },
      { x0: t.pair2.b.x, y0: t.pair2.b.y, x1: t.truth.x, y1: t.truth.y, pv: t.pvs[3], detected: t.detections[3] },
    ];
    map.setOverlay({
      prior: t.prior,
      showPrior: true,
      posterior: t.posterior,
      ellipse: t.ellipse,
      map: t.map,
      truth: t.truth,
      rays,
      paths: [
        { x0: t.depots[0].x, y0: t.depots[0].y, x1: t.pair1.a.x, y1: t.pair1.a.y, color: 'rgba(27,58,92,.35)' },
        { x0: t.pair1.a.x, y0: t.pair1.a.y, x1: t.pair2.a.x, y1: t.pair2.a.y, color: 'rgba(0,143,76,.45)' },
        { x0: t.depots[1].x, y0: t.depots[1].y, x1: t.pair1.b.x, y1: t.pair1.b.y, color: 'rgba(27,58,92,.35)' },
        { x0: t.pair1.b.x, y0: t.pair1.b.y, x1: t.pair2.b.x, y1: t.pair2.b.y, color: 'rgba(0,143,76,.45)' },
      ],
      vehicles: [
        { x: t.pair2.a.x, y: t.pair2.a.y, label: 'A', color: '#1b3a5c', pan: pan(t.pair2.a), fov: 50 },
        { x: t.pair2.b.x, y: t.pair2.b.y, label: 'B', color: '#008f4c', pan: pan(t.pair2.b), fov: 50 },
      ],
    });
    map.render();

    $('pillMode').textContent = NAMES[t.mode] || '序贯两步';
    $('pillTruth').textContent = `真值 (${Math.round(t.truth.x)}, ${Math.round(t.truth.y)})`;
    $('pillErr').textContent = `误差 ${FMT.n(t.errMap)} m`;
    $('kErr').innerHTML = `${FMT.n(t.errMap)}<small>m</small>`;
    $('kErrSub').textContent = `RMSE ${FMT.n(t.rmse)} m`;
    $('kH').innerHTML = `${FMT.n(t.Hf, 2)}<small>nats</small>`;
    $('kHSub').textContent = `先验 ${FMT.n(t.H0, 2)} nats`;
    $('kGain').innerHTML = `${FMT.n(t.gain, 2)}<small>nats</small>`;
    $('kDet').innerHTML = `${t.detections.filter(Boolean).length}<small>/4</small>`;
    $('kDetSub').textContent = `P_vis ${t.pvs.map((v) => v.toFixed(2)).join(' / ')}`;
    $('runtime').textContent = `引擎 ${FMT.n(t.runtimeMs, 0)} ms`;

    drawEigChart();
    drawCompareChart();
    drawEntropyChart();
  }

  // ---------------- 图表 ----------------
  function baseGrid(l, r, t, b) { return { left: l, right: r, top: t, bottom: b }; }

  function initCharts() {
    charts = {
      eig: echarts.init($('chartEig')),
      cmp: echarts.init($('chartCompare')),
      ent: echarts.init($('chartEntropy')),
      prof: echarts.init($('chartProfile')),
    };
    window.addEventListener('resize', () => Object.values(charts).forEach((c) => c.resize()));
  }

  function tooltip() {
    return {
      backgroundColor: 'rgba(28,38,32,0.92)', borderWidth: 0,
      textStyle: { color: '#fff', fontSize: 11, fontFamily: FONT },
      padding: [6, 9], extraCssText: 'border-radius:6px;',
    };
  }

  function axis(extra) {
    return Object.assign({
      axisLine: { lineStyle: { color: '#dfe3df' } },
      axisTick: { show: false },
      axisLabel: { color: '#8a9098', fontSize: 9.5, fontFamily: MONO },
      splitLine: { lineStyle: { color: '#eef1ee' } },
    }, extra || {});
  }

  function drawEigChart() {
    const t = state.trial;
    if (!t || !charts.eig) return;
    const trace = (t.trace || []).find((x) => x.step === 2 && x.rankedA) || (t.trace || []).find((x) => x.rankedA);
    const rows = (trace && trace.rankedA) || [];
    const top = rows.slice(0, 8).map((x, i) => ({ name: `${i + 1}. (${Math.round(x.x)},${Math.round(x.y)})`, v: +x.v.toFixed(2) })).reverse();
    charts.eig.setOption({
      grid: baseGrid(84, 26, 8, 14),
      tooltip: tooltip(),
      xAxis: { type: 'value', show: false },
      yAxis: { type: 'category', data: top.map((x) => x.name), axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: '#7d838a', fontSize: 9, fontFamily: MONO } },
      series: [{
        type: 'bar', data: top.map((x) => x.v), barWidth: 10,
        itemStyle: { color: (p) => (p.dataIndex === top.length - 1 ? '#00af5c' : '#a9d9c2'), borderRadius: [0, 4, 4, 0] },
        label: { show: true, position: 'right', formatter: '{c}', color: '#7d838a', fontSize: 9, fontFamily: MONO },
      }],
    }, true);
  }

  function drawCompareChart() {
    if (!charts.cmp) return;
    const c = state.compare;
    const modes = ['geo', 'oneshot', 'seq'];
    const data = modes.map((m) => (c ? c[m].errMap : (state.trial && state.trial.mode === m ? state.trial.errMap : null)));
    const cur = state.trial ? state.trial.mode : 'seq';
    charts.cmp.setOption({
      grid: baseGrid(40, 14, 22, 24),
      tooltip: tooltip(),
      xAxis: { type: 'category', data: modes.map((m) => NAMES[m]), ...axis({ splitLine: { show: false } }) },
      yAxis: { type: 'value', name: 'm', nameTextStyle: { fontSize: 9, color: '#9aa3a9' }, ...axis() },
      series: [{
        type: 'bar', barWidth: 30,
        data: data.map((v, i) => ({
          value: v == null ? 0 : +v.toFixed(1),
          itemStyle: { color: COLORS[modes[i]], opacity: c || modes[i] === cur ? 1 : 0.25, borderRadius: [4, 4, 0, 0] },
        })),
        label: { show: true, position: 'top', formatter: (p) => (p.value ? p.value + ' m' : '—'), color: '#484d54', fontSize: 9.5, fontFamily: MONO },
      }],
    }, true);
    $('cmpLabel').textContent = c ? '同一算例' : '仅当前方案';
    const box = $('cmpTable');
    if (box) {
      if (!c) { box.innerHTML = ''; }
      else {
        const rows = modes.map((m) => `<tr><td>${NAMES[m]}</td><td class="num ${c[m].errMap === Math.min(...modes.map((x) => c[x].errMap)) ? 'best' : ''}">${FMT.n(c[m].errMap)}</td><td class="num">${FMT.n(c[m].rmse)}</td><td class="num">${FMT.n(c[m].Hf, 2)}</td><td class="num">${FMT.n(c[m].runtimeMs, 0)}</td></tr>`).join('');
        box.innerHTML = `<table><thead><tr><th>方案</th><th class="num">误差/m</th><th class="num">RMSE</th><th class="num">熵</th><th class="num">ms</th></tr></thead><tbody>${rows}</tbody></table>`;
      }
    }
  }

  function drawEntropyChart() {
    const t = state.trial;
    if (!t || !charts.ent) return;
    charts.ent.setOption({
      grid: baseGrid(38, 12, 20, 24),
      tooltip: tooltip(),
      xAxis: { type: 'category', data: ['先验', '第一步', '漂移', '第二步'], ...axis({ splitLine: { show: false } }) },
      yAxis: { type: 'value', name: 'nats', nameTextStyle: { fontSize: 9, color: '#9aa3a9' }, ...axis() },
      series: [{
        type: 'bar', barWidth: 26,
        data: [
          { value: +t.H0.toFixed(2), itemStyle: { color: '#a9bccb' } },
          { value: +t.H1.toFixed(2), itemStyle: { color: '#4a7db5' } },
          { value: +t.H1p.toFixed(2), itemStyle: { color: '#d9a13b' } },
          { value: +t.Hf.toFixed(2), itemStyle: { color: '#00af5c' } },
        ],
        label: { show: true, position: 'top', formatter: '{c}', color: '#7d838a', fontSize: 9, fontFamily: MONO },
      }],
    }, true);
  }

  function drawProfileChart() {
    if (!charts.prof || !state.field || !state.field.profile) return;
    const pr = state.field.profile;
    const xs = pr.samples.map((s) => s.d);
    charts.prof.setOption({
      grid: baseGrid(38, 38, 22, 24),
      tooltip: Object.assign(tooltip(), { trigger: 'axis' }),
      legend: { top: 0, right: 0, itemWidth: 7, itemHeight: 7, textStyle: { fontSize: 9, color: '#7d838a' } },
      xAxis: { type: 'category', data: xs, name: 'm', nameTextStyle: { fontSize: 9 }, axisLabel: { color: '#9aa3a9', fontSize: 8.5, interval: Math.ceil(xs.length / 6) }, axisTick: { show: false }, axisLine: { lineStyle: { color: '#dfe3df' } } },
      yAxis: [
        { type: 'value', name: '高度', nameTextStyle: { fontSize: 9, color: '#9aa3a9' }, splitLine: { lineStyle: { color: '#eef1ee' } }, axisLabel: { color: '#9aa3a9', fontSize: 9 } },
        { type: 'value', min: 0, max: 1, name: 'P_vis', nameTextStyle: { fontSize: 9, color: '#00a052' }, axisLabel: { color: '#00a052', fontSize: 9 }, splitLine: { show: false } },
      ],
      series: [
        { name: '建筑高度', type: 'line', step: 'end', data: pr.samples.map((s) => s.H), symbol: 'none', lineStyle: { color: '#b9c7bb', width: 1 }, areaStyle: { color: 'rgba(150,170,155,.22)' } },
        { name: '视线高度', type: 'line', data: pr.samples.map((s) => s.hLos), symbol: 'none', lineStyle: { color: '#4a7db5', width: 1.2, type: 'dashed' } },
        { name: '可见概率', type: 'line', yAxisIndex: 1, data: pr.samples.map((s) => s.pv), symbol: 'none', lineStyle: { color: '#00af5c', width: 2 }, areaStyle: { color: 'rgba(0,175,92,.08)' } },
      ],
    }, true);
  }

  // ---------------- 交互 ----------------
  function bindSlider(id, vid, key, fmt) {
    const el = $(id);
    el.value = state.params[key];
    $(vid).textContent = fmt(state.params[key]);
    el.addEventListener('input', () => {
      state.params[key] = Number(el.value);
      $(vid).textContent = fmt(state.params[key]);
      state.dirty = true;
      $('paramState').textContent = '参数已修改';
      $('paramState').style.color = '#d9a13b';
    });
  }

  function bindUI() {
    bindSlider('pBeta', 'vBeta', 'beta', (v) => v.toFixed(1));
    bindSlider('pGimbal', 'vGimbal', 'sigmaGimbal', (v) => v.toFixed(1) + '°');
    bindSlider('pDrift', 'vDrift', 'drift', (v) => v + 'm');
    bindSlider('pBudget', 'vBudget', 'stepBudget', (v) => v + 's');
    bindSlider('pH', 'vH', 'hUav', (v) => v + 'm');
    bindSlider('pSeed', 'vSeed', 'seed', (v) => String(v));

    $('btnRun').onclick = () => { state.case = null; state.dirty = false; $('paramState').textContent = '已应用'; $('paramState').style.color = '#00733d'; run('seq'); };
    $('btnSeq').onclick = () => { state.case = null; run('seq'); };
    $('btnGeo').onclick = () => run('geo');
    $('btnOne').onclick = () => run('oneshot');
    $('btnCompare').onclick = compare;

    const canvas = $('map');
    canvas.addEventListener('mousemove', (e) => {
      const r = canvas.getBoundingClientRect();
      const hit = map.hitTest(e.clientX - r.left, e.clientY - r.top);
      const tip = $('tip');
      if (hit && hit.building) {
        tip.hidden = false;
        tip.style.left = e.clientX - r.left + 'px';
        tip.style.top = e.clientY - r.top + 'px';
        tip.textContent = `楼高 ${Math.round(hit.building.h)} m · (${Math.round(hit.x)}, ${Math.round(hit.y)})`;
      } else {
        tip.hidden = true;
      }
    });
    canvas.addEventListener('mouseleave', () => { $('tip').hidden = true; });
    canvas.addEventListener('click', (e) => {
      const r = canvas.getBoundingClientRect();
      const p = map.toScene(e.clientX - r.left, e.clientY - r.top);
      const g = () => {
        let u = 0, v = 0;
        while (u === 0) u = Math.random();
        while (v === 0) v = Math.random();
        return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v);
      };
      const cue = {
        x: Math.min(Math.max(30, p.x + g() * 170), state.scene.bounds[2] - 30),
        y: Math.min(Math.max(30, p.y + g() * 170), state.scene.bounds[3] - 30),
      };
      state.case = { truth: { x: p.x, y: p.y }, cue };
      log(`手动设置无人机位置 (${Math.round(p.x)}, ${Math.round(p.y)})，重新规划`, 'b');
      run('seq');
    });
  }

  // 定时刷新脉冲（无人机呼吸圈）
  setInterval(() => { if (!state.busy) map.render(); }, 900);

  bindUI();
  boot();
})();
