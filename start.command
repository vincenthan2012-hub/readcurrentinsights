#!/bin/bash
# 双击运行：自动进入项目目录、准备依赖并启动服务（与当前所在路径无关）
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$PROJECT_DIR"

PORT="${PORT:-8765}"
URL="http://127.0.0.1:${PORT}"

echo "========================================"
echo "  英语时文阅读工作台"
echo "  项目目录: ${PROJECT_DIR}"
echo "========================================"
echo ""

if ! command -v python3 >/dev/null 2>&1; then
  echo "错误：未找到 python3，请先安装 Python 3（https://www.python.org）。"
  read -r -p "按回车键关闭窗口…" _
  exit 1
fi

VENV_DIR="${PROJECT_DIR}/.venv"
if [[ ! -x "${VENV_DIR}/bin/python3" ]]; then
  echo "首次运行：创建虚拟环境并安装依赖（仅需一次）…"
  python3 -m venv "${VENV_DIR}"
  "${VENV_DIR}/bin/pip" install --upgrade pip -q
  "${VENV_DIR}/bin/pip" install -r "${PROJECT_DIR}/requirements.txt"
  echo ""
fi

# shellcheck disable=SC1091
source "${VENV_DIR}/bin/activate"

# 等服务起来后再打开浏览器
(sleep 1.2 && open "${URL}") &

echo "服务地址: ${URL}"
echo "关闭本终端窗口，或按 Ctrl+C，即可停止服务。"
echo ""

export PORT
exec python3 "${PROJECT_DIR}/app.py"