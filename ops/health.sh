#!/bin/bash
# 健康检查：端口/登录挂了就重启（每天上限 6 次，每次等 150 秒）
set -u
AST=${ASTRBOT_DIR:-/root/AstrBot-master}
STATE=/root/.qqbot-health-state; DAILY=/root/.qqbot-health-daily
today=$(date +%F); MAX=6
d=$(awk '{print $1}' "$STATE" 2>/dev/null); c=$(awk '{print $2}' "$STATE" 2>/dev/null)
[ "${d:-}" != "$today" ] && c=0; c=${c:-0}
port_up(){ ss -lnt 2>/dev/null | grep -q ":3000 "; }
login_ok(){ curl -s -m 6 http://127.0.0.1:3000/get_login_info 2>/dev/null | grep -q '"status":"ok"'; }
wait_ready(){ for i in $(seq 1 15); do sleep 10; port_up && login_ok && return 0; done; return 1; }
restart_napcat(){
  [ "$c" -ge "$MAX" ] && { echo "[skip] 达上限"; return 1; }
  c=$((c+1)); echo "$today $c" > "$STATE"
  echo "[restart $c/$MAX] $1"; systemctl restart napcat; wait_ready || echo "[warn] 未就绪"
}
! ss -lnt 2>/dev/null | grep -q ":6199 " && { systemctl restart astrbot; sleep 20; }
if ! port_up; then restart_napcat "3000 未监听"; elif ! login_ok; then restart_napcat "登录失效"; fi
[ "$(date +%H)" = "05" ] && [ "$(cat "$DAILY" 2>/dev/null)" != "$today" ] && { echo "$today" > "$DAILY"; systemctl restart napcat; wait_ready || true; }
printf "napcat=%s astrbot=%s login=" "$(systemctl is-active napcat)" "$(systemctl is-active astrbot)"
login_ok && echo ok || echo FAIL
