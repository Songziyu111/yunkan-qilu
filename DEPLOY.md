# 部署指南

## Vercel（当前使用）

仓库已按 Vercel 的「静态文件 + Python Serverless Functions」结构组织：

```
index.html                  → https://你的域名/
static/**                   → https://你的域名/static/**
api/health.py               → https://你的域名/api/health
api/scenes.py  api/scene.py → /api/scenes  /api/scene?id=...
api/simulate.py …           → /api/simulate /api/compare /api/field /api/benchmark
.python-version = 3.12      → Vercel 的 Python 运行时
vercel.json                 → 把 app.py / engine/ / data/ 一起打包进函数
```

步骤：Vercel → **Add New Project** → 选择 `yunkan-qilu` 仓库 → Framework Preset 选 **Other**
→ Build Command 留空、Output Directory 留空 → **Deploy**。
首次构建约 1–2 分钟（安装 numpy）。

> 注意：函数冷启动约 1–3 秒；`/api/benchmark` 计算较重，已限制 n ≤ 12。
> 若报 `No interpreter found`，确认 `.python-version` 文件内容是 `3.12`（Vercel 仅支持 3.12/3.13/3.14）。

---

# 附：部署到 Render（免费层，需绑定银行卡）

目标：得到一个 `https://xxxx.onrender.com` 的公网地址，别人点开即用，不需要你的电脑开机。

## 方式一：Blueprint（推荐，2 分钟）

1. **把代码放到 GitHub**
   - 打开 https://github.com/new ，新建一个仓库（例如 `yunkan-qilu`），设为 Public。
   - 在仓库页面点 **uploading an existing file**，把本项目**文件夹里的内容**（不是外层文件夹）拖进去，Commit。
   - 需要包含：`app.py`、`engine/`、`data/`、`static/`、`requirements.txt`、`render.yaml`、`.python-version`。

2. **在 Render 创建服务**
   - 打开 https://dashboard.render.com/ → **New +** → **Blueprint**。
   - 选择 **Connect GitHub**，授权后选中刚刚的仓库 → **Apply**。
   - Render 会读取 `render.yaml`，自动完成：
     - Runtime: Python
     - Build: `pip install -r requirements.txt`
     - Start: `gunicorn app:app --bind 0.0.0.0:$PORT --workers 1 --threads 4 --timeout 120`
     - Health check: `/api/health`
     - 计划：Free

3. **等待构建**
   - 约 2–4 分钟（下载 numpy 较慢）。
   - 状态变为 **Live** 后，页面顶部就是公网地址，形如：
     `https://yunkan-qilu-xxxx.onrender.com`

4. **验证**
   - 打开 `https://你的域名/api/health`，应返回 `{"ok": true, ...}`。
   - 打开首页，左上角显示「服务端引擎在线」。

## 方式二：手动创建 Web Service

`New +` → `Web Service` → 选择仓库 →

| 配置项 | 值 |
| --- | --- |
| Runtime | Python 3 |
| Build Command | `pip install -r requirements.txt` |
| Start Command | `gunicorn app:app --bind 0.0.0.0:$PORT --workers 1 --threads 4 --timeout 120` |
| Health Check Path | `/api/health` |
| Instance Type | Free |

## 免费层注意事项

- **冷启动**：15 分钟无请求会休眠，再次访问需要 30–60 秒唤醒（页面会转圈，属正常现象）。
- **算力**：0.1 CPU / 512 MB。单次序贯计算约 0.5–1.5 秒，三方案对比约 3–5 秒。
- **不需要数据库**：场景数据在 `data/scenes.json`，随代码一起部署。

## 常见问题

| 现象 | 原因 / 解决 |
| --- | --- |
| 构建失败 `No module named 'engine'` | 确认 `engine/` 目录已上传，且根目录直接包含 `app.py` |
| 页面能开但显示「服务未连接」 | 打开 `/api/health` 看是否 500；多为 `data/scenes.json` 未上传 |
| 首次访问很慢 | 免费层冷启动，等 30–60 秒 |
| 计算超时 | `--timeout 120` 已足够；若改大网格需同步调大 |
