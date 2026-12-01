import asyncio

from astrbot.api import logger
from astrbot.api.event import filter
from astrbot.api.star import Context, Star, register

BAN = ("send_message_to_user",)


@register("no_send_tool", "dsh", "禁用内置的分条发送工具，避免一个回合刷出很多条", "1.0.0")
class NoSendTool(Star):
    def __init__(self, context: Context):
        super().__init__(context)
        self._done = False

    def _strip(self, why=""):
        try:
            mgr = self.context.get_llm_tool_manager()
        except Exception:
            return
        for name in BAN:
            try:
                if mgr.get_func(name) is not None:
                    mgr.remove_func(name)
                    logger.info(f"[no_send_tool] 已移除内置工具 {name} {why}")
            except Exception as e:
                logger.info(f"[no_send_tool] 移除失败 {name}: {str(e)[:40]}")

    @filter.on_astrbot_loaded()
    async def strip_on_load(self):
        self._strip("(启动)")
        self._done = True

    @filter.on_llm_request()
    async def strip_again(self, event, request=None):
        # 有些路径会重新注册，这里兜一层
        if not self._done:
            self._strip("(首次请求)")
            self._done = True
