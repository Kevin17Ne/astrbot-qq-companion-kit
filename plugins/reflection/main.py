import asyncio
import os
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

import reflector

OUT_DIR = reflector.OUT_DIR


def _read(name, limit):
    p = os.path.join(OUT_DIR, name)
    if not os.path.exists(p):
        return ""
    txt = open(p, encoding="utf-8").read()
    txt = "\n".join(l for l in txt.splitlines() if not l.startswith("<!--"))
    return txt.strip()[:limit]


@register("reflection", "dsh", "每天凌晨自我复盘，把观察写进长期记忆并注入对话", "1.0.0")
class Reflection(Star):
    def __init__(self, context: Context):
        super().__init__(context)
        self._task = asyncio.create_task(self._nightly())

    async def _nightly(self):
        last_run = ""
        while True:
            try:
                now = datetime.now()
                today = now.strftime("%Y-%m-%d")
                if now.hour == 3 and last_run != today:
                    last_run = today
                    logger.info("[reflection] 开始每日复盘")
                    await asyncio.to_thread(reflector.run, 24)
                    logger.info("[reflection] 复盘完成")
            except Exception as e:  # noqa: BLE001
                logger.error(f"[reflection] 复盘失败: {e}")
            await asyncio.sleep(600)

    @filter.on_llm_request()
    async def inject(self, event: AstrMessageEvent, request) -> None:
        obs = _read("self.md", 600)
        style = _read("style.md", 400)
        if not obs and not style:
            return
        block = "\n\n【你长期记着的事】"
        if obs:
            block += "\n" + obs
        if style:
            block += "\n\n【对方说话的习惯】\n" + style
        block += "\n（这些是你自己总结的，自然用，不要照着念。）"
        try:
            request.system_prompt = (request.system_prompt or "") + block
        except Exception:
            pass
