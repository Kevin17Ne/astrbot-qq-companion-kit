#!/bin/bash
# 隐私扫描：防止把 QQ 号 / API Key / 聊天记录提交上去
set -u
cd "$(dirname "$0")/.." || exit 1
bad=0

echo "== 检查真实的 QQ 号（10 位以上数字，且不是占位符）"
hits=$(grep -rnE '"?[0-9]{9,12}"?' --include="*.json" --include="*.py" --include="*.md" \
  . 2>/dev/null | grep -vE '000000000|123456789|你的|示例|example|placeholder|<[^>]+>' || true)
if [ -n "$hits" ]; then echo "$hits" | head -10; bad=1; fi

echo "== 检查 API Key"
hits=$(grep -rnE 'sk-[A-Za-z0-9]{20,}' --include="*.json" --include="*.py" --include="*.md" . 2>/dev/null || true)
if [ -n "$hits" ]; then echo "$hits" | head -5; bad=1; fi

echo "== 检查个人目录/数据是否被提交"
for d in plugins/_shared/settings.json; do
  [ -f "$d" ] && { echo "不该提交: $d"; bad=1; }
done
find . -path ./.git -prune -o -type d -name data -print 2>/dev/null | while read -r d; do
  if [ -n "$(ls -A "$d" 2>/dev/null)" ]; then echo "data 目录里有文件: $d"; fi
done

echo "== 检查聊天记录/记忆文件"
hits=$(find . -path ./.git -prune -o \( -name "memory.jsonl" -o -name "trace.log" -o -name "watch.db" \) -print 2>/dev/null || true)
if [ -n "$hits" ]; then echo "$hits"; bad=1; fi

if [ "$bad" = "0" ]; then
  echo "✅ 隐私检查通过"
else
  echo "❌ 发现问题，见上面"
fi
exit "$bad"
