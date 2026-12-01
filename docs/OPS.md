# 运维

## 三件事

| 脚本 | 频率 | 作用 |
|---|---|---|
| `ops/qqbot-health.sh` | 每 15 分钟 | 检查端口/登录，挂了自动重启（每天上限 6 次，每次等 150 秒） |
| `ops/qqbot-budget.sh` | 每天一次 | 统计 token，超 90% 提醒，超限停止 |
| `ops/qqbot-backup.sh` | 每天 04:30 | 备份插件目录，保留 7 份 |
| `ops/snap.sh` | 手动 | 快照（人格+插件+数据） |
| `ops/rollback.sh` | 手动 | 回到某次快照 |

## 安装（Linux）

```bash
sudo cp ops/*.sh /root/
sudo chmod +x /root/*.sh
crontab -e
```
加入：
```cron
*/15 * * * * bash /root/qqbot-health.sh >> /root/qqbot-health.log 2>&1
0 5 * * * bash /root/qqbot-budget.sh >> /root/qqbot-budget.log 2>&1
30 4 * * * bash /root/qqbot-backup.sh
```

> 脚本里的路径默认是 `/root/AstrBot-master`，按实际位置改。
> 脚本里的 QQ 号是占位符 `000000000`，改成你的。

## Windows

用「任务计划程序」建三个任务，分别调用等价的 PowerShell 脚本。
`ops/WINDOWS-EQUIVALENT.md` 里有示例。

关键点：
- AstrBot 和 NapCat 用 `nssm` 注册成服务，否则注销就停
- 笔记本把「合盖」设成不睡眠

## 排查顺序

1. 端口在不在：`ss -ltn | grep -E "3000|6199"`
2. QQ 登录态：`curl -s 127.0.0.1:3000/get_login_info`
3. 插件报错：`journalctl -u astrbot -n 100 | grep -iE "error|traceback"`
4. 模型收不收费：看预算日志

## 数据在哪

| 数据 | 位置 |
|---|---|
| 人格 | `data/data_v4.db` 的 `personas` 表 |
| 记忆 | `data/plugins/memory_notes/data/memory.jsonl` |
| 日记 | `data/plugins/idle_think/data/journal/` |
| 表情库 | `data/plugins/sticker/data/stickers/` |
| 群友画像 | `data/plugins/people/data/people.json` |

备份这几个就够。
