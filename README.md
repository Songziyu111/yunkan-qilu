# 云瞰齐鲁 · 概率遮挡下无人机贝叶斯序贯布站（Flask 版）

> 城区概率遮挡下协同移动车辆无人机交会定位的贝叶斯序贯观测设计 —— 以济南市多片区为算例

**Python 服务端实时计算** + 单页 ECharts 可视化。网页上调参数（遮挡强度、云台误差、漂移、时间预算、高度、种子），
服务器重新跑「概率遮挡 → 贝叶斯后验 → 互信息布站 → 序贯两步」，把后验热力、置信椭圆、布站点与互信息对比返回前端。

![桌面端](docs/screenshot-desktop.png)

## 架构

```
浏览器（单页 HTML + ECharts + Canvas）
   │  POST /api/simulate  {scene, mode, params, seed}
   ▼
Flask (app.py)
   ▼
engine/  ── prep.py     场景预处理：建筑高度场、80×60 后验网格、候选观测站
         ── occl.py     概率遮挡：P_vis = Π[1 − β·q·k₀·Δs/10]（numpy 向量化）
         ── bayes.py    检测条件化似然 + 网格后验 + 矩估计
         ── design.py   互信息（拉普拉斯近似）、候选站打分、几何布站基线
         ── sim.py      单次试验 / 三方案对比 / 蒙特卡洛
```

## 本地运行

**方式一（推荐）**：双击 `start.command`。首次会自动创建虚拟环境、安装依赖（约 1 分钟，需联网一次），
然后启动服务并打开浏览器；终端会同时打印局域网地址，手机连同一 Wi-Fi 可直接访问。

**方式二（手动）**：

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python app.py            # http://127.0.0.1:8000
```

或直接用 gunicorn：

```bash
gunicorn app:app --bind 0.0.0.0:8000 --workers 1 --threads 4 --timeout 120
```

## API

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/health` | 健康检查 |
| GET | `/api/scenes` | 三个片区的摘要（建筑数、站点数、平均可见概率） |
| GET | `/api/scene/<id>` | 片区几何（建筑轮廓 / 路网 / 水域 / 候选站） |
| POST | `/api/simulate` | 单次试验：`{scene, mode, params, seed, case?}` → 后验网格(base64)、椭圆、指标、候选站 MI |
| POST | `/api/compare` | 同一算例下几何 / 一次性 / 序贯三方案对比 |
| POST | `/api/field` | 某观测站的可见概率场 + 视线剖面 |
| POST | `/api/benchmark` | 小规模蒙特卡洛（n ≤ 12，带缓存）→ 三方案汇总 |

`params` 支持：`beta`（遮挡强度）、`sigmaGimbal`（云台误差°）、`drift`（漂移 m）、`stepBudget`（时间预算 s）、`hUav`（高度 m）、`samples`（后验抽样数）。

## 算法

1. **概率遮挡**：沿视线逐点比较建筑高度与视线高度，logistic 软化后按 Beer–Lambert 形式累积；视线沿程抬升，近处建筑权重更高。
2. **检测条件化似然**：检测时 `L = P_vis·N(z; h, σ²)`，漏检时 `L = 1 − P_vis`——漏检同样携带信息。
3. **互信息布站**：后验近似 `N(μ,Σ)`，单站增益退化为信息矩阵行列式比；双车按检测组合加权；用后验重采样替代大规模 MCMC。
4. **序贯两步**：第一步观测更新后，在行驶时间可达集内重选第二步站位；对照「几何布站」与「一次性互信息布站」。

## 访问控制

本版本**没有账号体系**，部署后公网可直接访问（符合"别人点开就用"的要求）。
如需限制访问，可在 Render 前面加 Cloudflare Access，或改用带登录的 `yunkan-qilu/` 静态版。

## 部署

### Vercel（推荐，已适配）

1. Vercel → **Add New Project** → 选择仓库
2. Framework Preset 选 **Other**，Build Command 与 Output Directory 留空
3. **Deploy**

`.python-version` 为 `3.12`，`vercel.json` 已把 `app.py` / `engine/` / `data/` 一起打包进函数。

### Render（备选，需绑卡）

见 [DEPLOY.md](DEPLOY.md)。

## 目录

```
yunkan-web/
├── app.py               Flask 路由与响应编码
├── engine/              计算引擎（numpy，无其它依赖）
├── data/scenes.json     三片区场景（713/551/708 栋建筑）
├── index.html           单页前端入口（根目录静态文件）
├── static/              前端资源（app.js / map.js / style.css / echarts）
├── api/                 Vercel Python 入口（health / scenes / scene / simulate / compare / field / benchmark）
├── vercel.json          Vercel 函数配置（打包 app.py / engine / data）
├── requirements.txt     flask + numpy + gunicorn
├── render.yaml          Render Blueprint
└── docs/                截图
```

**数据说明**：三个片区按济南公开特征（地块尺度、路网形态、高度分布）标定生成，非测绘数据；
算法与接口支持替换为 OSM 真实轮廓。
