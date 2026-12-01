#!/bin/bash
# 每天备份插件目录，保留 7 份
set -u
AST=${ASTRBOT_DIR:-/root/AstrBot-master}
D=/root/qqbot-backups; mkdir -p "$D"
tar czf "$D/plugins-$(date +%F_%H%M).tgz" -C "$AST/data" plugins 2>/dev/null
ls -1t "$D"/plugins-*.tgz 2>/dev/null | tail -n +8 | xargs -r rm -f
