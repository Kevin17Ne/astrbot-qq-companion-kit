import asyncio
import json
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import time

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

import sys as _sys2
_sys2.path.insert(0, f"{_ROOT}/data/plugins/_shared")
try:
    from judge import judge_once as _judge_once2
except Exception:
    _judge_once2 = None

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")
os.makedirs(DATA, exist_ok=True)
REASON_LOG = os.path.join(DATA, "reasoning.log")

JUDGE = """主人说了：{text}

请判断：这句话要不要让聊天助手认真想一想？
需要想的：复杂问题、需要推理、要算、要权衡、要说清楚道理
不需要的：寒暄、情绪表达、日常闲聊、简单问答
只输出 true 或 false。"""


@register("think_ctl", "dsh", "由模型判断要不要开思考，并记录思考过程", "2.0.0")
class ThinkCtl(Star):
    def __init__(self, context: Context):
        super().__init__(context)
        self._wrapped = False

    async def _prov(self):
        try:
            return await self.context.get_using_provider_async()
        except Exception:
            try:
                return self.context.get_using_provider()
            except Exception:
                return None

    async def _wrap(self, prov):
        if self._wrapped or prov is None:
            return
        orig = prov.text_chat

        async def wrapper(*args, **kwargs):
            resp = await orig(*args, **kwargs)
            try:
                rc = getattr(resp, "reasoning_content", None)
                if rc:
                    with open(REASON_LOG, "a", encoding="utf-8") as f:
                        f.write(json.dumps({"t": time.strftime("%m-%d %H:%M:%S"),
                                            "think": str(rc).strip()[:900]}, ensure_ascii=False) + "\n")
                    lines = open(REASON_LOG, encoding="utf-8").read().strip().splitlines()
                    if len(lines) > 200:
                        open(REASON_LOG, "w", encoding="utf-8").write("\n".join(lines[-200:]) + "\n")
            except Exception:
                pass
            return resp

        try:
            prov.text_chat = wrapper
            self._wrapped = True
        except Exception:
            pass

    @filter.on_astrbot_loaded()
    async def install(self):
        await self._wrap(await self._prov())

    @filter.on_llm_request()
    async def decide(self, event: AstrMessageEvent, request) -> None:
        prov = await self._prov()
        if prov is None:
            return
        await self._wrap(prov)

        text = (event.message_str or "").strip()
        need = False
        res = None
        if _judge_once2 is not None:
            try:
                res = await _judge_once2(event, prov, text)
            except Exception:
                res = None
        if res is not None:
            need = bool(res.get("need_think"))
        elif len(text) > 8:
            try:
                r = await asyncio.wait_for(
                    prov.text_chat(prompt=JUDGE.format(text=text[:200]),
                                   system_prompt="你是判断器，只输出 true 或 false。", contexts=[]),
                    timeout=20,
                )
                ans = (getattr(r, "completion_text", "") or "").strip().lower()
                need = "true" in ans or ans.startswith("是")
            except Exception as e:
                logger.info(f"[think_ctl] 判断失败: {str(e)[:50]}")

        cfg = getattr(prov, "provider_config", None)
        if isinstance(cfg, dict):
            cfg["custom_extra_body"] = {} if need else {"thinking": {"type": "disabled"}}
        logger.info(f"[think_ctl] 思考={'开' if need else '关'}｜{text[:24]}")
