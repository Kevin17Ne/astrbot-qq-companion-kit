import os
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import time

from astrbot.api import logger
from astrbot.api.event import filter
from astrbot.api.star import Context, Star, register

BASE = f"{_ROOT}/data/plugins/context_log/data"


@register("context_log", "dsh", "记录每次请求的上下文字数，便于看膨胀", "1.0.0")
class ContextLog(Star):
    def __init__(self, context: Context):
        super().__init__(context)
        os.makedirs(BASE, exist_ok=True)

    @filter.on_llm_request()
    async def log_size(self, event, request=None):
        try:
            sp = getattr(request, "system_prompt", "") or ""
            msg = getattr(event, "message_str", "") or ""
            with open(os.path.join(BASE, "sizes.log"), "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%m-%d %H:%M')} sys={len(sp)} msg={len(msg)}\n")
        except Exception:
            pass
