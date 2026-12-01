#!/bin/bash
# 一键安装：把插件装进 AstrBot，检查配置，装依赖
set -u
AST=$(echo "${1:-$HOME/AstrBot}")
PKG=$(cd "$(dirname "$0")" && pwd)

echo "== AstrBot 路径: $AST"
[ -d "$AST/data/plugins" ] || { echo "找不到 $AST/data/plugins，先装 AstrBot，或把路径作为第一个参数传入"; exit 1; }

echo "== 复制插件"
cp -r "$PKG/plugins/"* "$AST/data/plugins/"
echo "   完成"

echo "== 安装 Python 依赖"
PY="$AST/.venv/bin/pip"
[ -x "$PY" ] || PY="pip3"
$PY install -q free-search-mcp python-docx openpyxl pypdf xlrd reportlab pillow aiohttp 2>&1 | tail -2

echo "== 检查配置"
CFG="$AST/data/plugins/_shared/settings.json"
if [ ! -f "$CFG" ]; then
  cp "$AST/data/plugins/_shared/settings.example.json" "$CFG"
  echo "   已生成 $CFG"
  echo "   ❗ 现在去填它：owner_qq / bot_qq / group_id / school_city / home_city"
  echo "   填完再启动。"
  exit 0
fi
echo "   配置已存在: $CFG"

if grep -q '"你的QQ号"' "$CFG" 2>/dev/null; then
  echo "   ❗ 配置还是模板内容，请先填写"
  exit 0
fi

echo "== 完成，可以启动：cd $AST && .venv/bin/python main.py"
