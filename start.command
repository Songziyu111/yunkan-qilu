#!/bin/bash
# 云瞰齐鲁 · 本地一键启动（macOS / Linux）
# 双击运行；或在终端执行：bash start.command
cd "$(dirname "$0")" || exit 1

PORT="${PORT:-8000}"

echo "──────────────────────────────────────────────"
echo " 云瞰齐鲁 · 概率遮挡 / 贝叶斯后验 / 序贯布站"
echo "──────────────────────────────────────────────"

if ! command -v python3 >/dev/null 2>&1; then
  echo "✗ 没有找到 python3。请先安装 Python 3.9+（https://www.python.org/downloads/）"
  read -r -p "按回车退出…" _
  exit 1
fi

if [ ! -d .venv ]; then
  echo "首次运行：创建虚拟环境 .venv …"
  python3 -m venv .venv || { echo "✗ 创建虚拟环境失败"; read -r -p "按回车退出…" _; exit 1; }
fi

# shellcheck disable=SC1091
source .venv/bin/activate

if ! python -c "import flask, numpy" >/dev/null 2>&1; then
  echo "安装依赖（首次约 1~2 分钟，需要一次联网）…"
  python -m pip install --upgrade pip -q
  python -m pip install -r requirements.txt || {
    echo "✗ 依赖安装失败：请检查网络，或手动执行 pip install flask numpy"
    read -r -p "按回车退出…" _
    exit 1
  }
fi

IP=$(ipconfig getifaddr en0 2>/dev/null)
[ -z "$IP" ] && IP=$(ipconfig getifaddr en1 2>/dev/null)

echo ""
echo " 本机访问：http://127.0.0.1:${PORT}/"
if [ -n "$IP" ]; then
  echo " 手机访问：http://${IP}:${PORT}/   （需与电脑同一 Wi-Fi）"
fi
echo " 停止服务：Ctrl + C"
echo "──────────────────────────────────────────────"
echo ""

if [ "$1" != "--no-open" ]; then
  ( sleep 2; open "http://127.0.0.1:${PORT}/" 2>/dev/null || xdg-open "http://127.0.0.1:${PORT}/" 2>/dev/null ) &
fi

export PORT
exec python app.py
