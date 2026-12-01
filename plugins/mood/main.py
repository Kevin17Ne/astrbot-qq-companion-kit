import json
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import time
from datetime import datetime

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")
os.makedirs(DATA, exist_ok=True)
STATE = os.path.join(DATA, "mood.json")
BOND = f"{_ROOT}/data/plugins/bond/data/bond.json"

HINTS = {
    "平静": "正常说话，温和。",
    "开心": "语气轻快一点，愿意多说一句，偶尔会笑。",
    "低落": "话更少，有点闷，不想主动展开。",
    "烦躁": "没耐心，句子更短，会直接说不想聊这个。",
    "粘人": "有点想他，会多问一句，会说自己无聊。",
    "困": "说话更短、更敷衍，像快睡着了。",
}


def load():
    try:
        d = json.load(open(STATE, encoding="utf-8"))
    except Exception:
        d = {}
    d.setdefault("value", 60.0)
    d.setdefault("updated", time.time())
    d.setdefault("state", "平静")
    d.setdefault("pending", "")
    d.setdefault("pending_n", 0)
    return d


def save(d):
    json.dump(d, open(STATE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def bond_value():
    try:
        return float(json.load(open(BOND, encoding="utf-8")).get("affection", 50))
    except Exception:
        return 50.0


def candidate(d, idle_hours):
    hour = datetime.now().hour
    v = d["value"]
    b = bond_value()
    if hour >= 23 or hour < 7:
        return "困"
    if v < 30:
        return "低落"
    if v < 45:
        return "烦躁" if b < 60 else "低落"
    if v > 80:
        return "粘人" if idle_hours > 4 else "开心"
    if b > 70 and idle_hours > 6:
        return "粘人"
    return "平静"


@register("mood", "dsh", "情绪状态机：平静/开心/低落/烦躁/粘人/困", "2.0.0")
class Mood(Star):
    def __init__(self, context: Context):
        super().__init__(context)

    @filter.on_llm_request()
    async def inject(self, event: AstrMessageEvent, request) -> None:
        d = load()
        now = time.time()
        idle_hours = (now - d.get("last_user", now)) / 3600
        d["last_user"] = now

        hours = (now - d.get("updated", now)) / 3600
        if hours > 0.5:
            d["value"] = max(20.0, min(100.0, d["value"] - 3 * (hours / 12)))
        d["updated"] = now

        want = candidate(d, idle_hours)
        if want == d["state"]:
            d["pending"] = ""
            d["pending_n"] = 0
        else:
            if d.get("pending") == want:
                d["pending_n"] = d.get("pending_n", 0) + 1
            else:
                d["pending"] = want
                d["pending_n"] = 1
            # 连续两次才切换，避免忽冷忽热
            if d["pending_n"] >= 2:
                d["state"] = want
                d["pending"] = ""
                d["pending_n"] = 0
                logger.info(f"[mood] 情绪转为 {want}")
        save(d)

        try:
            request.system_prompt = (
                (request.system_prompt or "")
                + f"\n\n【你现在的心情：{d['state']}】{HINTS.get(d['state'], '')}"
                  "别把心情说出来，只影响语气。"
            )
        except Exception:
            pass
