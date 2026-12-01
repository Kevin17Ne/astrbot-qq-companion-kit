#!/bin/bash
# 手动快照：人格 + 插件 + 关键数据
set -u
AST=${ASTRBOT_DIR:-/root/AstrBot-master}
TS=$(date +%F_%H%M%S); D=/root/snapshots/$TS; mkdir -p "$D"
"$AST/.venv/bin/python" - <<PY > "$D/persona.md" 2>/dev/null
import sqlite3
c=sqlite3.connect("$AST/data/data_v4.db")
r=c.execute("select system_prompt from personas where persona_id='her'").fetchone()
print(r[0] if r else "")
PY
tar czf "$D/plugins.tgz" -C "$AST/data" plugins 2>/dev/null
echo "snapshot: $D"
ls -1dt /root/snapshots/* 2>/dev/null | tail -n +16 | xargs -r rm -rf
