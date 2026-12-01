#!/bin/bash
# 回到某个快照（默认列出最近 10 个）
set -u
AST=${ASTRBOT_DIR:-/root/AstrBot-master}
T="${1:-}"
if [ -z "$T" ]; then ls -1dt /root/snapshots/* 2>/dev/null | head -10 | sed 's|.*/||'; exit 0; fi
D=/root/snapshots/$T; [ -d "$D" ] || { echo "没这个快照"; exit 1; }
[ -s "$D/persona.md" ] && "$AST/.venv/bin/python" - "$D/persona.md" <<'PY'
import sqlite3,sys
p=open(sys.argv[1],encoding="utf-8").read()
c=sqlite3.connect("/root/AstrBot-master/data/data_v4.db")
c.execute("update personas set system_prompt=? where persona_id='her'",(p,)); c.commit()
print("人格已恢复")
PY
[ -f "$D/plugins.tgz" ] && tar xzf "$D/plugins.tgz" -C "$AST/data" && echo "插件已恢复"
systemctl restart astrbot 2>/dev/null; echo done
