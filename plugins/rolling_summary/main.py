import asyncio
import json
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import re
import sqlite3
from datetime import datetime

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")
os.makedirs(DATA, exist_ok=True)
SUMMARY = os.path.join(DATA, "summary.md")
DB = f"{_ROOT}/data/data_v4.db"
EVERY = 12

REMINDER = re.compile(r"<system_reminder>.*?</system_reminder>", re.S)

PROMPT = """这是之前的对话摘要：
{old}

这是最近的对话：
{recent}

请把它更新成一段**新的摘要**，要求：
- 200 字以内，用第三人称写"主人"和"她"
- 保留：最近发生的事、主人的状态（比如军训、作息）、两人的关系进展、说好的事
- 丢掉：寒暄废话、重复内容
- 像日记一样连贯，不要列点

只输出摘要正文。"""


def read_summary(limit=500):
    try:
        return open(SUMMARY, encoding="utf-8").read().strip()[:limit]
    except Exception:
        return ""


def last_turns(n=20):
    try:
        conn = sqlite3.connect(DB)
        row = conn.execute(
            "SELECT content FROM conversations ORDER BY updated_at DESC LIMIT 1"
        ).fetchone()
        conn.close()
        if not row:
            return ""
        data = json.loads(row[0])
        msgs = [m for m in data if isinstance(m, dict) and m.get("role") in ("user", "assistant")]
        out = []
        for m in msgs[-n:]:
            t = m.get("content")
            if isinstance(t, list):
                t = " ".join(str(x.get("text", "")) for x in t if isinstance(x, dict))
            t = REMINDER.sub("", str(t)).strip()
            if t:
                out.append(("主人" if m["role"] == "user" else "她") + "：" + t[:80])
        return "\n".join(out)
    except Exception:
        return ""


@register("rolling_summary", "dsh", "滚动摘要：把最近发生的事压缩成一段长期记忆", "1.0.0")
class RollingSummary(Star):
    def __init__(self, context: Context):
        super().__init__(context)
        self._n = 0

    @filter.on_llm_request()
    async def inject(self, event: AstrMessageEvent, request) -> None:
        s = read_summary()
        if not s:
            return
        try:
            request.system_prompt = (
                (request.system_prompt or "") + "\n\n【最近发生的事】\n" + s
            )
        except Exception:
            pass

    @filter.after_message_sent()
    async def maybe_update(self, event: AstrMessageEvent) -> None:
        try:
            self._n += 1
            if self._n % EVERY != 0:
                return
            recent = last_turns(24)
            if not recent:
                return
            prov = None
            try:
                prov = await self.context.get_using_provider_async()
            except Exception:
                prov = None
            if prov is None:
                return
            resp = await asyncio.wait_for(
                prov.text_chat(
                    prompt=PROMPT.format(old=read_summary() or "（还没有）", recent=recent),
                    system_prompt="你是记日记的人，只输出摘要正文。",
                    contexts=[],
                ),
                timeout=60,
            )
            text = (getattr(resp, "completion_text", "") or "").strip()
            if len(text) < 20:
                return
            with open(SUMMARY, "w", encoding="utf-8") as f:
                f.write(text[:600] + "\n")
            logger.info(f"[rolling_summary] 已更新摘要（{len(text)}字）")
        except Exception as e:
            logger.info(f"[rolling_summary] 更新失败: {str(e)[:60]}")
