import json
import os
import re
import time
from datetime import datetime

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")
os.makedirs(DATA, exist_ok=True)
STATE = os.path.join(DATA, "bond.json")

POS = re.compile(r"(喜欢|想你|谢谢|辛苦|乖|可爱|抱抱|陪你|好梦|晚安)")
NEG = re.compile(r"(讨厌|烦|滚|闭嘴|不理|生气|无语|敷衍|随便吧)")


def load():
    try:
        return json.load(open(STATE, encoding="utf-8"))
    except Exception:
        return {"affection": 50.0, "updated": time.time(), "days": 0}


def save(d):
    json.dump(d, open(STATE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def band(v):
    if v < 20:
        return "有点疏远。话少、客气，不主动"
    if v < 40:
        return "一般。正常聊天，但不热络"
    if v < 65:
        return "亲近。愿意多说一句，会关心他"
    if v < 85:
        return "很亲近。会撒娇似地抱怨，也会主动问他的事"
    return "非常亲近。说话随意，会翻旧账，也会直说想他"


@register("bond", "dsh", "关系度：好感随相处变化，久不联系会淡", "1.0.0")
class Bond(Star):
    def __init__(self, context: Context):
        super().__init__(context)

    @filter.on_llm_request()
    async def inject(self, event: AstrMessageEvent, request) -> None:
        d = load()
        now = time.time()
        days = (now - d.get("updated", now)) / 86400
        if days > 0.5:
            # 久不联系会淡一点，但不至于归零
            d["affection"] = max(10.0, d["affection"] - min(8.0, days * 1.5))
            d["updated"] = now

        d["updated"] = now
        save(d)

        try:
            request.system_prompt = (
                (request.system_prompt or "")
                + f"\n\n【你和他现在的关系：{round(d['affection'])}/100。{band(d['affection'])}。"
                  "别把分数说出来，只影响你说话的温度】"
            )
        except Exception:
            pass
