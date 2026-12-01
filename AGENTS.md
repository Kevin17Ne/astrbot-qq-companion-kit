# 给 AI 代理的说明

> 你正在看一个 QQ 陪伴机器人的整合包。这份文件告诉你它是什么、怎么部署、改哪里。

## 这是什么

AstrBot + NapCat 上的陪伴型 AI。40 个插件已经写好，**不要重写**，只需要配置。

## 部署（按顺序）

1. 读 `docs/DEPLOY.md`
2. 复制 `.env.example` 为 `.env`，让用户填 `OWNER_QQ` 和 `BOT_QQ`
3. 运行 `./deploy.sh`
4. 装 NapCat，HTTP 3000 + 反向 WS 6199
5. 让用户扫码登录 QQ
6. 在 AstrBot 面板配 DeepSeek（`https://api.deepseek.com/v1`）
7. 新建人格，粘 `persona/persona.example.md`，**persona_id 必须叫 `her`**
8. **确认 `personas.tools` 是 NULL（不是 `[]`）**

## 不要做的事

- 不要改 `plugins/_shared/settings.py` 的接口（所有插件依赖它）
- 不要把群消息塞进 `merge_messages` 的判断（会一天烧掉上千次模型调用）
- 不要给 `personas.tools` 设成空数组 `[]`（会让所有工具失效）
- 不要把 `settings.json` 或任何 `data/` 提交到 git

## 目录速查

| 想改 | 去哪 |
|---|---|
| 人格 | 数据库 `personas` 表，`persona_id='her'` |
| 行为规则 | `data/plugins/rules/data/rules.md` |
| 参数（快慢/黏人程度） | `docs/CONFIG.md` |
| 新增插件 | 复制 `plugins/_template/` |
| 部署细节 | `docs/DEPLOY.md` |

## 验收

私聊发「在吗」→ 10 秒内回复；发两次「晚安」→ 第二次不回；发 docx 让它整理 → 收到文件。

## 已知坑

- 路径写死在代码里会导致插件静默失败（本包已改为相对路径）
- NapCat 掉登录后端口 3000 不监听，`ops/health.sh` 会自愈
- 迁移机器后必须重新扫码登录 QQ
