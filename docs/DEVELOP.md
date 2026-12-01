# 二次开发

> 这个包的设计前提：**你要改它**。所以代码是平铺的 Python，没有编译、没有加密。

## 一个插件长什么样

```
plugins/example/
├── main.py         # 入口：注册类、工具、定时任务
├── metadata.yaml   # 元信息（显示名/分类/版本）
└── data/           # 运行时数据（自动创建，git 忽略）
```

最小骨架：

```python
from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

@register("example", "you", "示例插件", "1.0.0")
class Example(Star):
    def __init__(self, context: Context):
        super().__init__(context)

    async def initialize(self):
        logger.info("[example] 启动")

    @filter.llm_tool(name="my_tool")
    async def my_tool(self, event: AstrMessageEvent, text: str) -> str:
        """工具说明（模型会读这段来决定何时调用）。

        Args:
            text(string): 参数说明
        """
        return f"收到：{text}"

    @filter.on_llm_request()
    async def inject(self, event: AstrMessageEvent, request):
        request.system_prompt = (request.system_prompt or "") + "\n【你的提示】"
```

包里已经有一个可复制的模板：**`plugins/_template/`**。

## 三种扩展点

| 想做的事 | 用哪个钩子 |
|---|---|
| 给模型加一个能力 | `@filter.llm_tool(name=...)` |
| 每轮偷偷注入背景信息 | `@filter.on_llm_request()` |
| 定时自己干活 | `initialize()` 里 `asyncio.create_task(loop)` |
| 改她发出去的话 | `@filter.on_decorating_result()` |
| 收消息前处理 | 适配器层（见 `merge_messages`） |

## 加一个自己的插件

```bash
cp -r plugins/_template plugins/myplugin
# 改 main.py 里的注册名和逻辑
# 改 metadata.yaml
# 重启 AstrBot
```

## 改她的人格

人格在数据库里（`data/data_v4.db` 的 `personas` 表），不在代码里：

```bash
sqlite3 data/data_v4.db "select system_prompt from personas where persona_id='her';"
```

改完重启。**注意**：`personas.tools` 必须是 `NULL`，否则插件工具会全部失效。

## 加一个新工具后，怎么让她知道用它

工具描述（docstring）就是给模型看的说明书。写清楚：

```python
"""查快递。用户问"我的快递到哪了"时用。

Args:
    number(string): 快递单号
"""
```

再在 `data/plugins/rules/data/rules.md` 里加一句使用时机，命中率更高。

## 调试

| 想看什么 | 怎么看 |
|---|---|
| 插件加载报错 | `journalctl -u astrbot -n 200 \| grep -i error` |
| 模型收到的完整上下文 | 插件 `context_log` 记录的字数；或临时在 `on_llm_request` 打印 |
| 每轮输入输出 | `plugins/trace/data/trace.log` |
| 她自己的决策 | `plugins/idle_think/data/decisions.jsonl` |
| 记忆写入 | `plugins/memory_notes/data/memory.jsonl` |

## 常见坑

1. **工具没被调用**：`personas.tools` 不是 `NULL`，或者 docstring 没写"什么时候用"
2. **插件互相 import**：不要 `import main`（会串模块），用 `importlib` 按文件路径加载
3. **同步阻塞**：插件里别直接 `requests.get`，用 `asyncio.to_thread`
4. **改完没生效**：AstrBot 有缓存，重启；人格改数据库也要重启
