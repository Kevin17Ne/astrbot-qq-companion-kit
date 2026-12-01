#!/bin/bash
# 把整合包拆成一个个可单独发布的插件目录（dist/market/<插件名>/）
set -u
PKG=$(cd "$(dirname "$0")/.." && pwd)
OUT="$PKG/dist/market"
rm -rf "$OUT"; mkdir -p "$OUT"

for d in "$PKG"/plugins/*/; do
  name=$(basename "$d")
  [ "$name" = "_shared" ] && continue
  [ "$name" = "_template" ] && continue
  [ -f "$d/main.py" ] || continue

  dest="$OUT/$name"
  mkdir -p "$dest/plugins/$name" "$dest/plugins/_shared"

  cp "$d/main.py" "$dest/plugins/$name/"
  [ -f "$d/metadata.yaml" ] && cp "$d/metadata.yaml" "$dest/plugins/$name/"

  for f in settings.py judge.py usage.py settings.example.json README.md; do
    [ -f "$PKG/plugins/_shared/$f" ] && cp "$PKG/plugins/_shared/$f" "$dest/plugins/_shared/"
  done

  # 生成每个插件的 README
  disp=$(grep -m1 '^display_name:' "$dest/plugins/$name/metadata.yaml" 2>/dev/null | sed 's/display_name: *//')
  desc=$(grep -m1 '^short_desc:' "$dest/plugins/$name/metadata.yaml" 2>/dev/null | sed 's/short_desc: *//')
  [ -z "$disp" ] && disp="$name"
  [ -z "$desc" ] && desc="$name"

  cat > "$dest/README.md" <<MD
# $disp

> $desc

这是 [qq-companion](https://github.com/你的用户名/qq-companion) 拆出来的独立插件。

## 安装

1. 把 \`plugins/$name/\` 复制到 \`AstrBot/data/plugins/\`
2. 把 \`plugins/_shared/\` 也复制过去（如果还没有的话）
3. 复制 \`plugins/_shared/settings.example.json\` 为 \`settings.json\`，填你的 QQ
4. 重启 AstrBot

## 配置

| 键 | 说明 |
|---|---|
| \`owner_qq\` | 你的 QQ |
| \`bot_qq\` | 机器人 QQ |
| \`group_id\` | 群号（需要群功能的插件） |

## 许可

MIT
MD
done
echo "拆分完成：$(ls -1 "$OUT" | wc -l) 个插件 → $OUT"
