import json
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import random
import time

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")
os.makedirs(DATA, exist_ok=True)
STATE = os.path.join(DATA, "state.json")
MEM = f"{_ROOT}/data/plugins/memory_notes/data/memory.jsonl"

MIN_AGE_DAYS = 1.0
MIN_GAP_HOURS = 2.0
CHANCE = 0.15


def load_state():
    try:
        return json.load(open(STATE, encoding="utf-8"))
    except Exception:
        return {"used": {}, "last": 0}


def save_state(d):
    json.dump(d, open(STATE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def memories():
    out = []
    try:
        for line in open(MEM, encoding="utf-8").read().strip().splitlines()[-60:]:
            try:
                it = json.loads(line)
            except Exception:
                continue
            if it.get("layer") == "sediment":
                continue
            if it.get("text"):
                out.append(it)
    except Exception:
        pass
    return out


@register("reminisce", "dsh", "偶尔突然想起以前的事，自然提一句", "1.0.0")
class Reminisce(Star):
    def __init__(self, context: Context):
        super().__init__(context)

    @filter.on_llm_request()
    async def maybe(self, event: AstrMessageEvent, request) -> None:
        try:
            now = time.time()
            st = load_state()
            if now - st.get("last", 0) < MIN_GAP_HOURS * 3600:
                return
            if random.random() > CHANCE:
                return
            items = memories()
            if not items:
                return
            old = [
                it for it in items
                if now - it.get("ts", now) > MIN_AGE_DAYS * 86400
                and now - st.get("used", {}).get(it.get("text", "")[:24], 0) > 24 * 3600
            ]
            if not old:
                return
            pick = random.choice(old)
            text = pick.get("text", "")
            when = pick.get("when") or pick.get("created", "")
            hint = (
                f"\n\n【你突然想起一件事】{text}（{when}）"
                "如果这轮聊到相关的，可以自然提一句；不相关就别说，别硬提。"
            )
            request.system_prompt = (request.system_prompt or "") + hint
            st["used"][text[:24]] = now
            st["last"] = now
            save_state(st)
            logger.info(f"[reminisce] 突然想起：{text[:30]}")
        except Exception as e:
            logger.info(f"[reminisce] 失败: {str(e)[:50]}")
