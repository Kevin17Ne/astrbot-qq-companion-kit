import asyncio
import json
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import time
from datetime import datetime, timedelta

from astrbot.api import logger
from astrbot.api.star import Context, Star, register

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")
os.makedirs(DATA, exist_ok=True)
MEM = f"{_ROOT}/data/plugins/memory_notes/data/memory.jsonl"
STAMP = os.path.join(DATA, "last.json")

PROMPT = """这些是今天发生的、对他印象最深的事：
{facts}

请合并成 1-2 句"你现在对他的看法"，第一人称，像自己心里的结论（不是总结报告）：
只输出正文。"""


def _load(p, d):
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return d


@register("consolidate", "dsh", "夜里把今天的记忆合并成印象", "1.0.0")
class Consolidate(Star):
    def __init__(self, context: Context):
        super().__init__(context)
        self._task = None

    async def initialize(self):
        self._task = asyncio.create_task(self._loop())
        logger.info("[consolidate] 夜间巩固已启动")

    async def terminate(self):
        if self._task:
            self._task.cancel()

    async def _loop(self):
        while True:
            try:
                await asyncio.sleep(600)
                await self._maybe()
            except asyncio.CancelledError:
                return
            except Exception as e:
                logger.info(f"[consolidate] 循环异常: {str(e)[:40]}")

    async def _maybe(self):
        now = datetime.now()
        if not (3 <= now.hour < 4):
            return
        d = _load(STAMP, {})
        if d.get("day") == now.strftime("%F"):
            return
        d["day"] = now.strftime("%F")
        json.dump(d, open(STAMP, "w", encoding="utf-8"), ensure_ascii=False)

        since = (now - timedelta(hours=24)).timestamp()
        items = []
        try:
            for line in open(MEM, encoding="utf-8").read().strip().splitlines():
                try:
                    it = json.loads(line)
                except Exception:
                    continue
                if float(it.get("ts", 0)) >= since and float(it.get("strength", 0)) >= 1.1:
                    items.append(str(it.get("text", ""))[:60])
        except Exception:
            return
        if len(items) < 3:
            return
        prov = None
        try:
            prov = await self.context.get_using_provider_async()
        except Exception:
            pass
        if prov is None:
            return
        try:
            r = await asyncio.wait_for(
                prov.text_chat(prompt=PROMPT.format(facts="\n".join(f"- {x}" for x in items[:20])),
                               system_prompt="你话少，写得像自己的判断。", contexts=[]),
                timeout=60,
            )
            text = (getattr(r, "completion_text", "") or "").strip()[:300]
        except Exception as e:
            logger.info(f"[consolidate] 失败: {str(e)[:40]}")
            return
        if len(text) < 8:
            return
        try:
            with open(MEM, "a", encoding="utf-8") as f:
                f.write(json.dumps({
                    "type": "self", "topic": "印象", "when": "最近",
                    "layer": "sediment", "text": text,
                    "source": datetime.now().strftime("%m-%d %H:%M"),
                    "quote": "", "ts": time.time(), "created": datetime.now().strftime("%m-%d %H:%M"),
                    "strength": 1.2,
                }, ensure_ascii=False) + "\n")
            logger.info(f"[consolidate] 今日印象：{text[:50]}")
        except Exception:
            pass
