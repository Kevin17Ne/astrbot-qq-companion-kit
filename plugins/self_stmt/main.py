import asyncio
import hashlib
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
FILE = os.path.join(DATA, "self.json")

PROMPT = """下面是你的人格设定：
{persona}

请抽出 5 句最要紧的"自我陈述"，每句不超过 12 字，用第一人称，像在提醒自己：
- 我是谁
- 我在意什么
- 我怎么说话
- 我不做什么
只输出 JSON 数组，5 个字符串。"""


def _load():
    try:
        return json.load(open(FILE, encoding="utf-8"))
    except Exception:
        return {}


def _save(d):
    json.dump(d, open(FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def persona():
    try:
        import sqlite3
        c = sqlite3.connect(f"{_ROOT}/data/data_v4.db")
        row = c.execute("select system_prompt from personas where persona_id='her'").fetchone()
        c.close()
        return row[0] if row else ""
    except Exception:
        return ""


@register("self_stmt", "dsh", "5 句自我陈述，防人格漂移", "1.0.0")
class SelfStmt(Star):
    def __init__(self, context: Context):
        super().__init__(context)
        self._task = None

    async def initialize(self):
        self._task = asyncio.create_task(self._loop())
        logger.info("[self] 自我陈述已启动")

    async def terminate(self):
        if self._task:
            self._task.cancel()

    def _hash(self, p):
        return hashlib.md5(p.encode("utf-8")).hexdigest()

    async def _loop(self):
        while True:
            try:
                await asyncio.sleep(600)
                await self._maybe()
            except asyncio.CancelledError:
                return
            except Exception as e:
                logger.info(f"[self] 循环异常: {str(e)[:40]}")

    async def _maybe(self):
        p = persona()
        if not p:
            return
        d = _load()
        h = self._hash(p)
        if d.get("hash") == h and d.get("lines"):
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
                prov.text_chat(prompt=PROMPT.format(persona=p[:1400]),
                               system_prompt="只输出 JSON 数组。", contexts=[]),
                timeout=40,
            )
            raw = (getattr(r, "completion_text", "") or "").strip()
            i, j = raw.find("["), raw.rfind("]")
            lines = json.loads(raw[i:j + 1]) if i >= 0 and j > i else []
            lines = [str(x)[:20] for x in lines if str(x).strip()][:5]
        except Exception as e:
            logger.info(f"[self] 生成失败: {str(e)[:40]}")
            return
        if not lines:
            return
        _save({"hash": h, "lines": lines, "ts": time.time()})
        logger.info(f"[self] 自我陈述：{' / '.join(lines)}")

    @filter.on_llm_request()
    async def inject(self, event: AstrMessageEvent, request) -> None:
        try:
            d = _load()
            lines = d.get("lines") or []
            if not lines:
                return
            request.system_prompt = (
                (request.system_prompt or "")
                + "\n\n【你自己】" + "；".join(lines) + "。"
            )
        except Exception:
            pass
