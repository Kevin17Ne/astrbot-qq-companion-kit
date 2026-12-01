import json
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import re
import time
from datetime import datetime

import requests

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")
os.makedirs(DATA, exist_ok=True)
PREFS = os.path.join(DATA, "prefs.md")
CONFIG = f"{_ROOT}/data/cmd_config.json"

# 触发词：用户明确提要求
TRIGGER = re.compile(r"(以后|下次|别再|不要|不许|记住|记忆|记一下|改一下|改成|你总是|说了几遍|别老|少用|多用|不要再用|注意|留意|看清|搞错|搞混)")

PROMPT = """用户对聊天机器人提了一条要求。把它提炼成一条**简短、可执行**的规则。

用户原话：{text}

要求：
1. 只输出规则本身，不要解释
2. 20 字以内
3. 用第二人称"你"来写，例如："不要用问句结尾""少用语气词"
4. 如果原话其实不是提要求，输出 NONE"""


def read_prefs(limit=600):
    if not os.path.exists(PREFS):
        return ""
    lines = [l for l in open(PREFS, encoding="utf-8").read().splitlines() if l.strip() and not l.startswith("<!--")]
    return "\n".join(lines[-12:])[:limit]


def deepseek_key():
    d = json.load(open(CONFIG, encoding="utf-8-sig"))
    for s in d.get("provider_sources", []):
        if s.get("key"):
            return s["key"][0], s["api_base"]
    raise RuntimeError("no key")


def extract(text):
    key, base = deepseek_key()
    r = requests.post(
        f"{base.rstrip('/')}/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        json={
            "model": "deepseek-flash",
            "messages": [{"role": "user", "content": PROMPT.format(text=text)}],
            "temperature": 0.1,
            "max_tokens": 500,
        },
        timeout=60,
    )
    out = (r.json()["choices"][0]["message"].get("content") or "").strip()
    out = out.strip("\"“”' ")
    return out if out and out.upper() != "NONE" and len(out) <= 60 else None


@register("prefs", "dsh", "记住用户提出的修改要求，立即生效", "1.0.0")
class Prefs(Star):
    def __init__(self, context: Context):
        super().__init__(context)

    @filter.on_llm_request()
    async def inject(self, event: AstrMessageEvent, request) -> None:
        p = read_prefs()
        if not p:
            return
        block = "\n\n【对方明确要求你改的地方，必须遵守】\n" + p
        try:
            request.system_prompt = (request.system_prompt or "") + block
        except Exception:
            pass
