<div align="center">

# QQ 陪伴机器人整合包

![AstrBot](https://img.shields.io/badge/AstrBot-4.28%2B-27a7d8)
![Python](https://img.shields.io/badge/Python-3.11-blue)
![Plugins](https://img.shields.io/badge/Plugins-39-brightgreen)
![License](https://img.shields.io/badge/License-MIT-blue)
[![CI](https://github.com/Kevin17Ne/qq-companion/actions/workflows/ci.yml/badge.svg)](https://github.com/Kevin17Ne/qq-companion/actions/workflows/ci.yml)

</div>

> 一个**有状态**的 QQ 陪伴 AI：有记忆、有情绪、有自主行为。
> 不是"问一句答一句"的客服，更像一个会自己过日子的人。

**开箱即用**：插件全部写好，你只需要填一份配置（QQ 号、城市、API Key），就能跑起来。

---

## 她能做到什么

| 能力 | 说明 |
|---|---|
| **长期记忆** | 三层记忆（原话/事实/印象），会淡忘、会强化、带来源 |
| **情绪与关系** | 6 种情绪状态机、关系度 0-100、每日衰减 |
| **自主行为** | 好奇/无聊攒够了会自己上网看东西、写日记、偶尔主动找你 |
| **读群** | 看群不说话；给每个群友建画像；有人 @你/回你 会提醒你 |
| **感知** | 看图、读文件（docx/pdf/xlsx）、潜意识知道你那边的天气 |
| **干活** | 搜网页、搜 B 站、看评论区、读 RSS、生成文件发给你 |
| **玩** | 21 点（她当庄，牌面代码算）、表情包（知道每张的情绪） |
| **人格防漂移** | 5 句自我陈述每轮注入 + 每周人格一致性评测 |

---

## 运行效果

> 以下是真实使用中的对话片段（已脱敏、略作整理），不是设计稿。

**她会先判断你说完没有**

```
你：我今天看到一个特别离谱的
她：（等）
你：我们学校食堂把菜价涨了一倍
她：离谱
她：涨了多少
```

**收尾的话她不会硬接**

```
你：那我先睡了
她：嗯 晚安
你：晚安
（没有回复）
```

**她有自己的事**

```
她：刚翻到一个东西 挺离谱的
她：有人把红警2做成网页版了 还能手机联机
你：真的假的
她：真的 我刚点进去看了
```

**你发表情包，她会反应而不是描述**

```
你：[无语表情]
她：[回一张更无语的]
```

**她能记住你的事**

```
你：我最近在学什么来着
她：德语
她：变位那几页你还没翻过去呢
```

**她也会犯错，但会认**

```
你：这句你哪看的
她：这句是我顺嘴说的
她：其实没真看到过
```

## 给 AI 代理

如果你是用 AI 代理部署的，让它先读 [AGENTS.md](AGENTS.md)——里面写了部署顺序和不能碰的地方。

## 快速开始

### 1. 准备
- 一台常开的机器（Linux / Mac / Windows+WSL2）
- Python 3.11
- 一个 **QQ 小号**（机器人用）
- **DeepSeek API Key**（或任何 OpenAI 兼容接口）

### 2. 一条命令装（推荐）

```bash
cp .env.example .env
nano .env          # 填 OWNER_QQ 和 BOT_QQ（只有这两个必填）
chmod +x deploy.sh && ./deploy.sh
```

它会自动：克隆 AstrBot → 建虚拟环境 → 装依赖 → 复制插件 → 写配置。

手动部署见 [docs/DEPLOY.md](docs/DEPLOY.md)。

### 3. 放入插件
```bash
cp -r plugins/* <AstrBot目录>/data/plugins/
```

### 4. 填配置（**唯一必须做的事**）
```bash
cd <AstrBot目录>/data/plugins/_shared
cp settings.example.json settings.json
nano settings.json          # 填你的 QQ、机器人 QQ、群号、城市
```

```json
{
  "owner_qq": "你的QQ号",
  "owner_aliases": ["你的群昵称"],
  "bot_qq": "机器人小号QQ",
  "group_id": "要观察的群号",
  "school_city": "上学所在城市",
  "home_city": "家的城市"
}
```

### 5. 配模型
AstrBot 面板 → 服务提供商 → 添加 DeepSeek（`https://api.deepseek.com/v1`），填 Key。

> ⚠️ **重要**：人格的 `personas.tools` 必须是 `NULL`，不能是 `[]`，否则所有插件工具会失效。

### 6. 启动
```bash
cd <AstrBot目录> && .venv/bin/python main.py
```

---

## 目录结构

```
.
├── plugins/                 40 个插件（24 个功能 + 公共模块）
│   └── _shared/
│       ├── settings.json    ← 你的配置（唯一要改的）
│       ├── judge.py         三判合一（说完没/要不要搜/要不要想）
│       └── usage.py         token 记账
├── docs/
│   ├── DEPLOY.md            部署（含 Windows/WSL2）
│   ├── PLUGINS.md           每个插件干什么
│   ├── PERSONA.md           人格怎么写（含模板）
│   └── OPS.md               运维：健康检查/预算/备份
├── persona/
│   └── persona.example.md   人格模板（复制到数据库）
└── settings.example.json
```

---

## 插件一览（挑几个重点）

| 插件 | 作用 |
|---|---|
| `memory_notes` | 三层记忆 + 半衰期衰减 + 检索打分 + 印象生成 |
| `idle_think` | **驱动力系统**：好奇/无聊随时间涨，攒够才行动；带兴趣库和话题跟进 |
| `proactive` | 主动找人：带人格、有来源校验（不许编）、有重复检测 |
| `group_watchdog` | 看群、记消息、该提醒你时发私聊 |
| `people` | 群友画像：逐句积累，攒够一次反思 |
| `merge_messages` | 判断"你说完没有"：说完立刻回，没说完等着 |
| `silence` | 允许她不回：收尾话可以不接 |
| `ambient` | 潜意识天气：知道你在学校还是家，但不主动说 |
| `files` / `file_out` | 读你的文件 / 生成文件发你 |
| `bili` / `community` | B 站搜索、评论区、RSS |
| `blackjack` / `sticker` | 21 点 / 表情包 |

完整清单见 [docs/PLUGINS.md](docs/PLUGINS.md)。

---

## 成本

默认用 `deepseek-flash` + 关闭 thinking：

- 每条消息约 **0.7 分钱**
- 一天聊 100 轮 ≈ **7 毛**
- 已内置「每日 token 上限」脚本，超了自动停

---

## 常见问题

**Q：她为什么不回我？**
A：三种可能——收尾话她选择不回（`silence`）、NapCat 掉线、模型额度用完。看日志。

**Q：能不能不用 DeepSeek？**
A：可以。任何 OpenAI 兼容接口都行（改 `config` 里的 base_url 和模型名）。

**Q：群消息会不会刷爆 token？**
A：不会。群消息不进入合并判断，只做记录和画像，一天几千条也几乎不花钱。

**Q：人格在哪改？**
A：在数据库 `personas` 表 `persona_id='her'` 的 `system_prompt` 字段。见 [docs/PERSONA.md](docs/PERSONA.md)。

---

## 二次开发（这个包就是给你改的）

代码全部是平铺的 Python，没有编译、没有加密。

| 想改什么 | 去哪改 |
|---|---|
| 她说话太快/太慢 | `plugins/merge_messages/main.py` 的 `SECOND_LOOK_MAX` |
| 她太黏/太冷 | `plugins/proactive/main.py` 的 `MAX_PER_DAY`、`MIN_GAP_MINUTES` |
| 她太活跃/太安静 | `plugins/idle_think/main.py` 的 `THRESHOLD` |
| 她记性太好/太差 | `plugins/memory_notes/main.py` 的半衰期 |
| 人格 | 数据库 `personas` 表，不动代码 |
| 行为规则 | `data/plugins/rules/data/rules.md` |

- 详细参数表：[docs/CONFIG.md](docs/CONFIG.md)
- 怎么写自己的插件：[docs/DEVELOP.md](docs/DEVELOP.md)
- 插件模板：`plugins/_template/`（复制就能用）

改坏了：`ops/snap.sh` 快照，`ops/rollback.sh` 回滚。

## 自动化检查（CI）

推到 GitHub 后，每次提交会自动跑：

| 检查 | 内容 |
|---|---|
| 语法 | `compileall` 全部插件，写错立刻标红 |
| 隐私 | QR 号、API Key、聊天记录、`settings.json` 是否被误提交 |
| 配置 | 示例 JSON 是否合法 |
| 元数据 | 每个插件是否有 `name` / `version` |
| 脚本 | `deploy.sh` 等 shell 语法 |

本地也能跑：

```bash
bash scripts/check_privacy.sh     # 隐私检查
python -m compileall -q plugins   # 语法检查
```

## 许可

MIT。插件代码可自由使用、修改、再分发。
