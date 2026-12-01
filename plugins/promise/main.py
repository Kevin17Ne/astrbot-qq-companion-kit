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
FILE = os.path.join(DATA, "promises.json")

REMINDER = re.compile(r"<system_reminder>.*?</system_reminder>", re.S)
PROMISE = re.compile(
    r"(我改|我去|我记|我先|我会|下次|以后我|我这就|我帮你|我看看|我想想|我试试|我查)"
)
DONE = re.compile(r"(已发|发了|记下了|写好了|做完了|搞定了)")


def load():
    try:
        return json.load(open(FILE, encoding="utf-8"))
    except Exception:
        return []


def save(items):
    json.dump(items, open(FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


@register("promise", "dsh", "答应过的事记下来，没做会提醒她自己", "1.0.0")
class Promise(Star):
    def __init__(self, context: Context):
        super().__init__(context)

    @filter.on_llm_request()
    async def inject(self, event: AstrMessageEvent, request) -> None:
        items = [x for x in load() if x.get("status") == "pending"]
        if not items:
            return
        now = time.time()
        lines = []
        for it in items[-5:]:
            age = (now - it.get("ts", now)) / 60
            mark = "（很久了）" if age > 180 else ""
            lines.append(f"- {it.get('text')}{mark}")
        try:
            request.system_prompt = (
                (request.system_prompt or "")
                + "\n\n【你答应过但还没做的事】\n" + "\n".join(lines)
                + "\n能做就现在做掉，做不了就说清楚，别装作忘了。"
            )
        except Exception:
            pass

    @filter.llm_tool(name="promise_done")
    async def promise_done(self, event: AstrMessageEvent, keyword: str = "") -> str:
        """把答应过的事标记为已完成。

        Args:
            keyword(string): 用几个字指出是哪件事，留空表示全部完成
        """
        items = load()
        hit = 0
        for it in items:
            if it.get("status") != "pending":
                continue
            if not keyword or keyword in it.get("text", ""):
                it["status"] = "done"
                it["done_at"] = datetime.now().strftime("%F %H:%M")
                hit += 1
        if hit:
            save(items)
            logger.info(f"[promise] 完成 {hit} 项")
            return f"好，{hit} 件事算做完了"
        return "没找到对应的事"

    @filter.after_message_sent()
    async def record(self, event: AstrMessageEvent) -> None:
        try:
            reply = ""
            try:
                result = event.get_result()
                if result and getattr(result, "chain", None):
                    reply = " ".join(
                        str(getattr(c, "text", "")) for c in result.chain if getattr(c, "text", None)
                    )
            except Exception:
                pass
            reply = REMINDER.sub("", reply or "").strip()
            if not reply or not PROMISE.search(reply):
                return
            if DONE.search(reply):
                return
            if len(reply) > 60:
                return
            items = load()
            for it in items:
                if it.get("status") == "pending" and it.get("text") == reply:
                    return
            items.append({
                "text": reply[:60],
                "ts": time.time(),
                "status": "pending",
                "created": datetime.now().strftime("%m-%d %H:%M"),
            })
            cutoff = time.time() - 3 * 86400
            items = [x for x in items if x.get("ts", 0) > cutoff or x.get("status") == "done"]
            save(items[-30:])
            logger.info(f"[promise] 记下一句承诺：{reply[:40]}")
        except Exception as e:
            logger.info(f"[promise] 记录失败: {str(e)[:50]}")
