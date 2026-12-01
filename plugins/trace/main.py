import json
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import re
import time
from datetime import datetime

from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")
os.makedirs(DATA, exist_ok=True)
LOG = os.path.join(DATA, "trace.log")
MOOD = f"{_ROOT}/data/plugins/mood/data/mood.json"
THOUGHTS = f"{_ROOT}/data/plugins/idle_think/data/thoughts.md"

REMINDER = re.compile(r"<system_reminder>.*?</system_reminder>", re.S)


def _mood():
    try:
        return round(json.load(open(MOOD, encoding="utf-8")).get("value", 0))
    except Exception:
        return None


def _thought_count():
    try:
        return len([b for b in open(THOUGHTS, encoding="utf-8").read().split("\n## ") if b.strip()])
    except Exception:
        return 0


@register("trace", "dsh", "记录每轮的输入要点和输出，方便回看它怎么想的", "1.0.0")
class Trace(Star):
    def __init__(self, context: Context):
        super().__init__(context)

    @filter.on_llm_request()
    async def note_request(self, event: AstrMessageEvent, request) -> None:
        try:
            setattr(event, "_trace_ctx", {
                "mood": _mood(),
                "thoughts": _thought_count(),
                "prompt_len": len(request.system_prompt or ""),
            })
        except Exception:
            pass

    @filter.after_message_sent()
    async def note_reply(self, event: AstrMessageEvent) -> None:
        try:
            ctx = getattr(event, "_trace_ctx", {}) or {}
            user = REMINDER.sub("", event.message_str or "").strip()
            reply = ""
            try:
                result = event.get_result()
                if result and getattr(result, "chain", None):
                    reply = " ".join(
                        str(getattr(c, "text", "")) for c in result.chain if getattr(c, "text", None)
                    )
            except Exception:
                pass
            entry = {
                "t": datetime.now().strftime("%m-%d %H:%M:%S"),
                "in": user[:80],
                "out": reply[:120],
                "mood": ctx.get("mood"),
                "thoughts": ctx.get("thoughts"),
                "prompt": ctx.get("prompt_len"),
            }
            with open(LOG, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            lines = open(LOG, encoding="utf-8").read().strip().splitlines()
            if len(lines) > 400:
                open(LOG, "w", encoding="utf-8").write("\n".join(lines[-400:]) + "\n")
        except Exception:
            pass
