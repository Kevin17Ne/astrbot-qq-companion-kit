#!/bin/bash
# 一键部署：装 AstrBot → 装依赖 → 装插件 → 写配置
set -u
PKG=$(cd "$(dirname "$0")" && pwd)
[ -f "$PKG/.env" ] && set -a && . "$PKG/.env" && set +a

AST="${ASTRBOT_DIR:-$HOME/AstrBot}"
OWNER_QQ="${OWNER_QQ:-}"
BOT_QQ="${BOT_QQ:-}"

echo "=== 1/5 检查 AstrBot"
if [ ! -d "$AST" ]; then
  echo "    没找到 $AST，开始克隆"
  git clone --depth 1 https://github.com/AstrBotDevs/AstrBot.git "$AST" || { echo "克隆失败"; exit 1; }
fi

echo "=== 2/5 Python 环境"
PYBIN=$(command -v python3.11 || command -v python3)
[ -d "$AST/.venv" ] || "$PYBIN" -m venv "$AST/.venv"
"$AST/.venv/bin/pip" install -q -r "$AST/requirements.txt" 2>&1 | tail -1
"$AST/.venv/bin/pip" install -q free-search-mcp python-docx openpyxl pypdf xlrd reportlab pillow aiohttp 2>&1 | tail -1
echo "    依赖完成"

echo "=== 3/5 复制插件"
mkdir -p "$AST/data/plugins"
cp -r "$PKG/plugins/"* "$AST/data/plugins/"
echo "    已复制 $(ls -d "$PKG"/plugins/*/ | wc -l) 个目录"

echo "=== 4/5 写配置"
CFG="$AST/data/plugins/_shared/settings.json"
if [ -f "$CFG" ]; then
  echo "    已存在，跳过（要重写就删掉它）"
else
  if [ -z "$OWNER_QQ" ] || [ -z "$BOT_QQ" ]; then
    echo "    ❗ 没提供 OWNER_QQ / BOT_QQ"
    echo "    先 cp .env.example .env 并填写，再运行本脚本"
    cp "$AST/data/plugins/_shared/settings.example.json" "$CFG"
    exit 0
  fi
  OWNER_ALIASES_JSON=$(python3 - <<PY
import json,os
raw=os.environ.get("OWNER_ALIASES","")
print(json.dumps([x.strip() for x in raw.split(",") if x.strip()], ensure_ascii=False))
PY
)
  cat > "$CFG" <<JSON
{
  "owner_qq": "$OWNER_QQ",
  "owner_aliases": $OWNER_ALIASES_JSON,
  "bot_qq": "$BOT_QQ",
  "group_id": "${GROUP_ID:-}",
  "school_city": "${SCHOOL_CITY:-}",
  "home_city": "${HOME_CITY:-}",
  "report_time": "${REPORT_TIME:-21:30}"
}
JSON
  echo "    写入 $CFG"
fi

echo "=== 5/5 完成"
cat <<TIP

下一步：
1) 启动 AstrBot：  cd $AST && .venv/bin/python main.py
2) 打开面板，配 DeepSeek：https://api.deepseek.com/v1
3) 新建人格，把 persona/persona.example.md 粘进去，persona_id 填 her
4) 装 NapCat，HTTP 3000 + 反向 WS 6199，扫码登录
5) 私聊机器人发「在吗」

详细说明见 docs/DEPLOY.md
TIP
