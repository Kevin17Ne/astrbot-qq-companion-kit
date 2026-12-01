import os

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")
RULES = os.path.join(DATA, "rules.md")
IDENTITY = os.path.join(DATA, "identity.md")


def _read(path, limit=900):
    if not os.path.exists(path):
        return ""
    txt = "\n".join(
        l for l in open(path, encoding="utf-8").read().splitlines() if not l.startswith("<!--")
    )
    return txt.strip()[:limit]


@register("rules", "dsh", "行为规则与自我认知独立注入", "1.2.0")
class Rules(Star):
    def __init__(self, context: Context):
        super().__init__(context)
        os.makedirs(DATA, exist_ok=True)

    @filter.on_llm_request()
    async def inject(self, event: AstrMessageEvent, request) -> None:
        ident = _read(IDENTITY, 400)
        rules = _read(RULES, 900)
        block = ""
        if ident:
            block += "\n\n【关于你自己】\n" + ident
        if rules:
            block += "\n\n【行为规则（优先于性格描述）】\n" + rules
        if not block:
            return
        try:
            request.system_prompt = (request.system_prompt or "") + block
        except Exception:
            pass
