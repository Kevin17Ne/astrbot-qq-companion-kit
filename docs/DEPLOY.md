# 部署指南

两条路：**Linux**（最简单）或 **Windows + WSL2**（推荐 Windows 用户）。

---

## 一、Linux / WSL2

### 1. 基础环境
```bash
sudo apt update
sudo apt install -y python3.11 python3.11-venv git curl
```

### 2. AstrBot
```bash
cd ~
git clone https://github.com/AstrBotDevs/AstrBot.git
cd AstrBot
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/pip install free-search-mcp python-docx openpyxl pypdf xlrd reportlab pillow aiohttp
```

### 3. 放入插件
```bash
cp -r <本仓库>/plugins/* ~/AstrBot/data/plugins/
cd ~/AstrBot/data/plugins/_shared
cp settings.example.json settings.json
nano settings.json
```

### 4. 人格
两种方式：
- **A** 打开 AstrBot 面板 → 人格 → 新建，把 `persona/persona.example.md` 的内容粘进去，**persona_id 设成 `her`**
- **B** 直接改数据库：
```bash
sqlite3 ~/AstrBot/data/data_v4.db \
  "update personas set system_prompt=readfile('persona.md') where persona_id='her';"
```

> 面板里记得把人格的 **工具** 留成空（NULL），不要选"无工具"。

### 5. NapCat
Linux：
```bash
# 按官方文档安装 NapCat
# 配置：HTTP 127.0.0.1:3000；反向 WS ws://127.0.0.1:6199/ws
xvfb-run -a <napcat>/QQ/qq -q <机器人QQ> --no-sandbox --disable-gpu
```

### 6. 启动与连接
1. 启动 AstrBot：`.venv/bin/python main.py`
2. 面板 → 消息平台 → 新建 aiocqhttp
3. 用机器人 QQ 扫码登录 NapCat
4. 私聊机器人发一句「在吗」，10 秒内应该有回复

---

## 二、Windows

**推荐 WSL2**：Linux 脚本可以原样跑，省事。

```powershell
wsl --install -d Ubuntu-22.04
```
然后按上面的 Linux 步骤做。

NapCat 装在 **Windows 侧**（有图形界面，扫码方便），WSL 里的 AstrBot 要能访问它：
- 方案 A：NapCat 反向 WS 填 WSL 的 IP（`wsl hostname -I`）
- 方案 B：把 AstrBot 也装在 Windows 侧

纯 Windows（不装 WSL）：
1. 装 Python 3.11（勾 Add to PATH）
2. `git clone` AstrBot 到 `D:\AstrBot`
3. `python -m venv .venv` → `.venv\Scripts\pip install ...`
4. 放插件、改路径（把 `/root/AstrBot-master` 换成 `D:/AstrBot`）
5. NapCat Windows 版，HTTP 3000 + 反向 WS 6199
6. 启动 `.venv\Scripts\python main.py`

> 纯 Windows 下 `ops/` 里的 Linux 脚本要改写成 PowerShell，见 [OPS.md](OPS.md)。

---

## 三、必填配置清单

| 位置 | 填什么 |
|---|---|
| `plugins/_shared/settings.json` | 你的 QQ、机器人 QQ、群号、城市 |
| AstrBot 面板 → 服务提供商 | DeepSeek API Key + `https://api.deepseek.com/v1` |
| `personas.tools` | **必须是 NULL** |
| `plugins/ambient/main.py` | 不用改，城市从 settings 读 |

---

## 四、验收

| # | 操作 | 期望 |
|---|---|---|
| 1 | 私聊「在吗」 | 10 秒内回 |
| 2 | 「晚安」两次 | 第二次不回（静默） |
| 3 | 发一个 docx，说「整理成表格发我」 | 收到文件 |
| 4 | 群里有人 @你 | 私聊收到提醒 |
| 5 | 隔天问「我最近在学什么」 | 能说出记忆 |

---

## 五、常见坑

| 现象 | 原因 |
|---|---|
| 插件加载了但工具全失败 | `personas.tools` 是 `[]`，改 `NULL` |
| 不回复 | NapCat 没登录 / 端口没起 |
| 回复里带 `stay_silent` | 静默插件没生效，检查是否加载 |
| 一天上千次模型调用 | 群消息进了合并判断（本包已修，别改回去） |
| 天气不对 | settings 里城市没填，或中国天气网改版 |
| 迁移后路径报错 | `/root/AstrBot-master` 没替换成新路径 |
