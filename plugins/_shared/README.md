# _shared · 公共模块与配置

| 文件 | 作用 |
|---|---|
| `settings.py` | 统一读取配置，所有插件都用它 |
| `settings.json` | **你要填的配置**（从 settings.example.json 复制改名） |
| `judge.py` | 三判合一：说完了吗 / 要不要联网 / 要不要思考 |
| `usage.py` | 内部调用的 token 记账 |

## 配置项

| 键 | 必填 | 说明 |
|---|---|---|
| `owner_qq` | ✅ | 你的 QQ 号，所有提醒/简报都发这里 |
| `bot_qq` | ✅ | 机器人的小号 QQ |
| `owner_aliases` | | 你在群里的昵称，用于识别群里哪句在说你 |
| `group_id` | | 要观察的群（不给就只看私聊） |
| `school_city` / `home_city` | | 天气用；不给就用默认逻辑（Geocoding 自动找城市） |
| `report_time` | | 每日简报时间，默认 21:30 |
| `eval_weekday` / `eval_hour` | | 人格评测时间，默认周日 20:00 |
