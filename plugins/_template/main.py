"""模板插件：复制这个目录改成你自己的插件。

步骤：
1. cp -r plugins/_template plugins/my_plugin
2. 改下面的 @register 名字、类名
3. 改 metadata.yaml
4. 重启 AstrBot
"""
import asyncio
import json
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")
os.makedirs(DATA, exist_ok=True)

# 想读配置？复制一份 settings.py 的用法：
# _ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
# import sys; sys.path.insert(0, os.path.join(_ROOT, "data/plugins/_shared"))
# from settings import cfg

LOOP_SECONDS = 600


@register("template", "you", "模板插件：从这里开始改", "1.0.0")
class Template(Star):
    def __init__(self, context: Context):
        super().__init__(context)
        self._task = None

    async def initialize(self):
        """插件加载后跑一次。"""
        logger.info("[template] 已启动")
        self._task = asyncio.create_task(self._loop())

    async def terminate(self):
        if self._task:
            self._task.cancel()

    async def _loop(self):
        """定时任务示例：每 10 分钟跑一次。"""
        while True:
            try:
                await asyncio.sleep(LOOP_SECONDS)
                # 在这里干活
            except asyncio.CancelledError:
                return
            except Exception as e:
                logger.info(f"[template] 循环异常: {str(e)[:50]}")

    # ---------- 给模型的工具 ----------
    @filter.llm_tool(name="template_echo")
    async def template_echo(self, event: AstrMessageEvent, text: str) -> str:
        """示例工具：把用户说的话重复一遍。用户说"复读"时用。

        Args:
            text(string): 要复读的内容
        """
        return f"复读：{text}"

    # ---------- 每轮注入背景 ----------
    @filter.on_llm_request()
    async def inject_hint(self, event: AstrMessageEvent, request):
        try:
            request.system_prompt = (request.system_prompt or "") + "\n【模板插件的提示】"
        except Exception:
            pass

    # ---------- 拦截/修改她要说的话 ----------
    @filter.on_decorating_result()
    async def edit_result(self, event: AstrMessageEvent):
        try:
            result = event.get_result()
            if not result or not result.chain:
                return
            # 例：把某句话替换掉
        except Exception:
            pass
