import asyncio
import json
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import re
import time
from datetime import datetime

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")
os.makedirs(DATA, exist_ok=True)
OUT = os.path.join(DATA, "profile.json")
MEM = f"{_ROOT}/data/plugins/memory_notes/data/memory.jsonl"
TRACE = f"{_ROOT}/data/plugins/trace/data/trace.log"
HOURS = 12

PROMPT = """你在跟主人相处，慢慢了解他。下面是关于他的材料：

他说过的话（最近）：
{said}

你记得关于他的事：
{facts}

他之前的画像：
{old}

请更新你眼里的他，写成 3-4 句：
- 作息和习惯（几点睡、怎么说话）
- 喜欢什么、在意什么
- 什么会让他烦或不高兴
- 你怎么对他才舒服

只根据材料，不要编。只输出正文。"""


def _load(p, d):
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return d


def _save(p, o):
    json.dump(o, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def facts(limit=30):
    out = []
    try:
        for line in open(MEM, encoding="utf-8").read().strip().splitlines()[-400:]:
            try:
                it = json.loads(line)
            except Exception:
                continue
            if it.get("type") in ("user", "self") and it.get("text"):
                out.append(str(it["text"])[:50])
    except Exception:
        pass
    return out[-limit:]


def said(limit=25):
    out = []
    try:
        for line in open(TRACE, encoding="utf-8").read().strip().splitlines()[-200:]:
            try:
                d = json.loads(line)
            except Exception:
                continue
            t = str(d.get("in") or "").strip()
            if t and len(t) > 1:
                out.append(t[:50])
    except Exception:
        pass
    return out[-limit:]


@register("owner_profile", "dsh", "她眼里的你：习惯/喜好/雷点", "1.0.0")
class OwnerProfile(Star):
    def __init__(self, context: Context):
        super().__init__(context)
        self._task = None

    async def initialize(self):
        self._task = asyncio.create_task(self._loop())
        logger.info("[owner] 他的画像已启动")

    async def terminate(self):
        if self._task:
            self._task.cancel()

    async def _loop(self):
        while True:
            try:
                await asyncio.sleep(900)
                await self._maybe()
            except asyncio.CancelledError:
                return
            except Exception as e:
                logger.info(f"[owner] 循环异常: {str(e)[:40]}")

    async def _maybe(self):
        d = _load(OUT, {})
        if time.time() - float(d.get("ts", 0)) < HOURS * 3600:
            return
        prov = None
        try:
            prov = await self.context.get_using_provider_async()
        except Exception:
            pass
        if prov is None:
            return
        f, s = facts(), said()
        if len(f) + len(s) < 8:
            return
        try:
            r = await asyncio.wait_for(
                prov.text_chat(
                    prompt=PROMPT.format(said="\n".join(f"- {x}" for x in s) or "（无）",
                                         facts="\n".join(f"- {x}" for x in f) or "（无）",
                                         old=str(d.get("text", ""))[:200] or "（还没有）"),
                    system_prompt="你在观察主人，写得具体，不空泛。", contexts=[]),
                timeout=45,
            )
            txt = (getattr(r, "completion_text", "") or "").strip()[:400]
        except Exception as e:
            logger.info(f"[owner] 更新失败: {str(e)[:40]}")
            return
        if len(txt) < 10:
            return
        _save(OUT, {"text": txt, "ts": time.time(),
                    "updated": datetime.now().strftime("%m-%d %H:%M")})
        logger.info(f"[owner] 画像更新：{txt[:50]}")

    @filter.llm_tool(name="his_profile")
    async def his_profile(self, event: AstrMessageEvent) -> str:
        """看看你眼里的主人是什么样。"""
        d = _load(OUT, {})
        return d.get("text") or "还在了解他"

    @filter.on_llm_request()
    async def inject(self, event: AstrMessageEvent, request) -> None:
        try:
            d = _load(OUT, {})
            t = str(d.get("text") or "").strip()
            if t:
                request.system_prompt = ((request.system_prompt or "")
                                         + "\n\n【你眼里的他】\n" + t[:300])
        except Exception:
            pass
