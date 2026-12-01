#!/bin/bash
# 每日 token 统计与限额（超 90% 提醒，超限写停止标记）
set -u
LIMIT=${DAILY_TOKEN_LIMIT:-5000000}
AST=${ASTRBOT_DIR:-/root/AstrBot-master}
OWNER=$(python3 -c "import json;print(json.load(open('$AST/data/plugins/_shared/settings.json'))['owner_qq'])" 2>/dev/null)
cd "$AST/data" || exit 0
USED=$(python3 - <<'PY' 2>/dev/null || echo 0
import sqlite3
c=sqlite3.connect("data_v4.db")
print(c.execute("select coalesce(sum(token_input_other+token_input_cached+token_output),0) from provider_stats where date(start_time,'unixepoch','localtime')=date('now','localtime')").fetchone()[0] or 0)
PY
)
PCT=$(( USED * 100 / LIMIT ))
echo "$(date +%F) $USED/$LIMIT (${PCT}%)" >> /root/qqbot-budget.log
send(){ [ -n "${OWNER:-}" ] && curl -s -m 8 -X POST http://127.0.0.1:3000/send_private_msg -H "Content-Type: application/json" -d "{\"user_id\":$OWNER,\"message\":\"$1\"}" >/dev/null 2>&1; }
if [ "$PCT" -ge 100 ]; then touch /root/qqbot-budget-stop; send "今天的额度用完了，我先停一会儿。"
elif [ "$PCT" -ge 90 ]; then send "今天用量到 90% 了"; fi
