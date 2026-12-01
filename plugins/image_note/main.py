import asyncio
import base64
import json
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import time
from datetime import datetime

import aiohttp

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

MEM = f"{_ROOT}/data/plugins/memory_notes/data/memory.jsonl"
CFG = f"{_ROOT}/data/cmd_config.json"


def _mime(data: bytes) -> str:
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return "image/jpeg"


def _key_base():
    try:
        d = json.load(open(CFG, encoding="utf-8-sig"))
        for s in d.get("provider_sources", []):
            if s.get("key"):
                return s["key"][0], s["api_base"]
    except Exception:
        pass
    return None, None


def _img_paths(event):
    out = []
    try:
        for comp in event.get_messages():
            name = comp.__class__.__name__.lower()
            if "image" not in name:
                continue
            for attr in ("file", "url", "path"):
                v = getattr(comp, attr, None)
                if isinstance(v, str) and (v.startswith("/root/") or v.startswith("/tmp/")):
                    if os.path.exists(v):
                        out.append(v)
                        break
    except Exception:
        pass
    return out[:2]


async def _describe(path: str) -> str:
    key, base = _key_base()
    if not key:
        return ""
    try:
        b64 = base64.b64encode(open(path, "rb").read()).decode()
    except Exception:
        return ""
    body = {
        "model": "deepseek-flash",
        "messages": [{
            "role": "user",
            "content": [
                {"type": "text", "text": "用一句话描述这张图里有什么，15 字以内，只输出描述。"},
                {"type": "image_url", "image_url": {"url": f"data:{_mime(open(path, 'rb').read(16))};base64,{b64}"}},
            ],
        }],
        "max_tokens": 100,
        "thinking": {"type": "disabled"},
    }
    try:
        async with aiohttp.ClientSession() as s:
            async with s.post(f"{base.rstrip('/')}/chat/completions",
                              headers={"Authorization": f"Bearer {key}"},
                              json=body, timeout=aiohttp.ClientTimeout(total=60)) as r:
                d = await r.json()
        return (d["choices"][0]["message"].get("content") or "").strip()[:60]
    except Exception as e:
        logger.info(f"[image_note] 描述失败: {str(e)[:60]}")
        return ""


@register("image_note", "dsh", "看到图片后把内容记下来，以后能回忆", "1.0.0")
class ImageNote(Star):
    def __init__(self, context: Context):
        super().__init__(context)

    @filter.on_llm_request()
    async def note(self, event: AstrMessageEvent, request=None) -> None:
        try:
            import asyncio
            asyncio.create_task(self._note_inner(event))
        except Exception:
            pass

    async def _note_inner(self, event: AstrMessageEvent):
        try:
            paths = _img_paths(event)
            if not paths:
                return
            desc = await _describe(paths[0])
            if len(desc) < 2:
                return
            item = {
                "type": "user",
                "topic": "图片",
                "when": datetime.now().strftime("%m-%d %H:%M"),
                "text": f"主人发过一张图：{desc}",
                "ts": time.time(),
                "created": datetime.now().strftime("%F %H:%M"),
            }
            with open(MEM, "a", encoding="utf-8") as f:
                f.write(json.dumps(item, ensure_ascii=False) + "\n")
            logger.info(f"[image_note] 记下图片内容：{desc}")
        except Exception as e:
            logger.info(f"[image_note] 失败: {str(e)[:60]}")
