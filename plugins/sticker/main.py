import asyncio
import base64
import json
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import shutil
import random
import time

import aiohttp

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

ONEBOT = "http://127.0.0.1:3000"
CFG = f"{_ROOT}/data/cmd_config.json"
BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")
LIB = os.path.join(DATA, "stickers")
INDEX = os.path.join(DATA, "index.json")
os.makedirs(LIB, exist_ok=True)
MAX_STICKERS = 100
LAST_IMAGE = os.path.join(DATA, "last_image.dat")
LAST_META = os.path.join(DATA, "last_image.json")

JUDGE = """先判断这张图能不能当**表情包**用（发出去表达情绪的那种）。
不能算的：聊天截图、聊天记录转发、文档/表格、网页截图、文字长图、风景照、真人照片。
能算的：动漫/梗图/表情脸/搞笑配字图/萌宠可爱图。

如果算表情包，用**两三句话**说清楚：
1. 图里画的是什么（人物/表情/配字）
2. 什么场合适合发出去（用第一人称理解，比如"他在敷衍我时可以发这个"）

只输出 JSON：
{"sticker":true或false,"desc":"6字内","mood":"搞笑|可爱|无语|生气|开心|委屈","meaning":"两三句话的理解"}"""


def load_index():
    try:
        return json.load(open(INDEX, encoding="utf-8"))
    except Exception:
        return []


def save_index(items):
    json.dump(items, open(INDEX, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def mime(data: bytes) -> str:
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


def _first_frame(data: bytes) -> bytes:
    """动图取第一帧转 PNG，方便视觉模型识别。"""
    try:
        from io import BytesIO
        from PIL import Image
        im = Image.open(BytesIO(data))
        im.seek(0)
        buf = BytesIO()
        im.convert("RGB").save(buf, format="PNG")
        return buf.getvalue()
    except Exception:
        return data


async def classify(data: bytes) -> dict | None:
    key, base = _key_base()
    if not key:
        return None
    body = {
        "model": "deepseek-flash",
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": JUDGE},
            {"type": "image_url", "image_url": {"url": f"data:{mime(data)};base64,{base64.b64encode(data).decode()}"}},
        ]}],
        "max_tokens": 120,
        "thinking": {"type": "disabled"},
    }
    try:
        async with aiohttp.ClientSession() as s:
            async with s.post(f"{base.rstrip('/')}/chat/completions",
                              headers={"Authorization": f"Bearer {key}"},
                              json=body, timeout=aiohttp.ClientTimeout(total=45)) as r:
                d = await r.json()
        raw = (d["choices"][0]["message"].get("content") or "").strip()
        i, j = raw.find("{"), raw.rfind("}")
        return json.loads(raw[i:j + 1]) if i >= 0 and j > i else None
    except Exception as e:
        logger.info(f"[sticker] 分类失败: {str(e)[:50]}")
        return None


async def download(ref: str, dest: str) -> bool:
    try:
        if ref.startswith("base64://"):
            open(dest, "wb").write(base64.b64decode(ref[9:]))
            return True
        if ref.startswith("file://"):
            ref = ref[7:]
        if ref.startswith("/"):
            if os.path.exists(ref):
                open(dest, "wb").write(open(ref, "rb").read())
                return True
            return False
        async with aiohttp.ClientSession() as s:
            async with s.get(ref, timeout=aiohttp.ClientTimeout(total=15)) as r:
                if r.status != 200:
                    return False
                open(dest, "wb").write(await r.read())
                return True
    except Exception:
        return False


@register("sticker", "dsh", "表情包：只收真表情，发之前知道是什么", "2.0.0")
class Sticker(Star):
    def __init__(self, context: Context):
        super().__init__(context)

    @filter.on_llm_request()
    async def react_hint(self, event: AstrMessageEvent, request=None) -> None:
        """主人只发了个表情：别描述，回个反应就好。"""
        try:
            text = (event.message_str or "").strip()
            has_img = any("image" in c.__class__.__name__.lower() for c in event.get_messages())
            bare = text in ("", "[图片]", "图片")
            if has_img and bare:
                setattr(event, "_dsh_user_sticker", True)
                is_anim = False
                try:
                    import re as _r
                    for comp in event.get_messages():
                        for attr in ("url", "file", "path", "file_"):
                            v = getattr(comp, attr, None)
                            if isinstance(v, str) and v.lower().endswith(".gif"):
                                is_anim = True
                                break
                except Exception:
                    pass
                request.system_prompt = (
                    (request.system_prompt or "")
                    + "\n\n【他刚发的是一个表情包，没说话】\n"
                      "表情包是一个反应，不是问题，不需要回答。\n"
                      "你可以：\n"
                      "- 发一张表情回去（send_sticker）\n"
                      "- 回两三个字（笑死 / 无语 / ？）\n"
                      "- 什么都不说（stay_silent）—— 很多时候这是最自然的\n"
                      "**绝对不要描述图里的东西**：颜色、眼睛、是不是动图、画的是谁，这些他都知道。\n"
                      "说这些等于什么都没说。\n"
                      "要么发个表情、要么给个情绪反应、要么不回。\n"
                      "看情况自己决定，别每张都接。"
                )
        except Exception:
            pass

    @filter.on_llm_request()
    async def collect(self, event: AstrMessageEvent, request=None) -> None:
        try:
            asyncio.create_task(self._collect(event))
        except Exception:
            pass

    async def _collect(self, event: AstrMessageEvent):
        try:
            items = load_index()
            refs = []
            for comp in event.get_messages():
                if "image" not in comp.__class__.__name__.lower():
                    continue
                for attr in ("url", "file", "path"):
                    v = getattr(comp, attr, None)
                    if isinstance(v, str) and v:
                        refs.append(v)
                        break
            if not refs:
                return
            logger.info(f"[sticker] 拿到图片引用 {[str(r)[:60] for r in refs[:2]]}")
            for ref in refs[:2]:
                tmp = os.path.join(LIB, f"tmp{int(time.time()*1000)}.bin")
                if not await download(ref, tmp):
                    logger.info(f"[sticker] 下载失败：{str(ref)[:70]}")
                    continue
                data = open(tmp, "rb").read()
                if len(data) > 8 * 1024 * 1024:
                    logger.info(f"[sticker] 图太大 {len(data)}B，不入库")
                    os.remove(tmp)
                    continue
                head = data[:12]
                is_anim = (head[:6] in (b"GIF87a", b"GIF89a")
                           or (head[:4] == b"RIFF" and head[8:12] == b"WEBP"))
                if head[:6] in (b"GIF87a", b"GIF89a"):
                    ext = "gif"
                elif head[:4] == b"RIFF" and head[8:12] == b"WEBP":
                    ext = "webp"
                elif head[:8] == b"\x89PNG\r\n\x1a\n":
                    ext = "png"
                else:
                    ext = "jpg"

                # 先留一份原图，保证随时能回发
                try:
                    shutil.copyfile(tmp, LAST_IMAGE)
                    json.dump({"anim": bool(is_anim), "ts": time.time()},
                              open(LAST_META, "w", encoding="utf-8"), ensure_ascii=False)
                except Exception as e:
                    logger.info(f"[sticker] 留原图失败：{str(e)[:40]}")

                if len(items) >= MAX_STICKERS:
                    os.remove(tmp)
                    continue

                name = f"st{int(time.time()*1000)}.{ext}"
                dest = os.path.join(LIB, name)
                os.replace(tmp, dest)

                if is_anim:
                    info = {"sticker": True, "desc": "动图", "mood": "其他",
                            "meaning": "一张动图表情"}
                    logger.info("[sticker] 动图，直接收下（跳过分类）")
                else:
                    info = await classify(data)
                    if not info or not info.get("sticker"):
                        os.remove(dest)
                        logger.info(f"[sticker] 不是表情，丢掉（{str(info)[:40]}）")
                        continue

                items.append({
                    "file": name,
                    "ts": time.time(),
                    "desc": str(info.get("desc") or "")[:12],
                    "mood": str(info.get("mood") or "其他")[:6],
                    "meaning": str(info.get("meaning") or "")[:200],
                })
                save_index(items)
                logger.info(f"[sticker] 收下表情：{info.get('desc')}（{info.get('mood')}）")
        except Exception as e:
            logger.info(f"[sticker] 收集失败: {str(e)[:50]}")

    def _pick(self, hint: str):
        items = load_index()
        if not items:
            return None
        h = (hint or "").strip()
        want_anim = any(k in h for k in ("动", "gif", "GIF", "动图"))
        if want_anim:
            gifs = [x for x in items if str(x.get("file", "")).lower().endswith(".gif")]
            if gifs:
                return random.choice(gifs)
            return None
        h = (hint or "").strip()
        if h:
            hit = [x for x in items
                   if h in (x.get("desc") or "") or h in (x.get("mood") or "") or h in (x.get("meaning") or "")]
            if hit:
                return random.choice(hit)
        return random.choice(items)

    async def _send_image(self, event: AstrMessageEvent, path: str) -> bool:
        try:
            # 一律用文件路径（成熟插件默认做法：base64 容易被压成静态）
            abspath = os.path.abspath(path)
            segs = [{"type": "image", "data": {"file": f"file://{abspath}"}}]
            origin = event.unified_msg_origin or ""
            tail = origin.split(":")[-1]
            if not tail.isdigit():
                return False
            if "GroupMessage" in origin:
                payload = {"group_id": int(tail), "message": segs}
                ep = "send_group_msg"
            else:
                payload = {"user_id": int(tail), "message": segs}
                ep = "send_private_msg"
            async with aiohttp.ClientSession() as s:
                async with s.post(f"{ONEBOT}/{ep}", json=payload, timeout=15) as r:
                    d = await r.json()
            return d.get("status") == "ok"
        except Exception as e:
            logger.info(f"[sticker] 发送失败: {str(e)[:50]}")
            return False

    @filter.on_decorating_result()
    async def block_desc(self, event: AstrMessageEvent):
        """他只发了表情时，她如果只描述不发情绪 → 拦掉。"""
        try:
            if not getattr(event, "_dsh_user_sticker", False):
                return
            result = event.get_result()
            if not result or not getattr(result, "chain", None):
                return
            texts = [c for c in result.chain if isinstance(c, Plain)]
            joined = "".join(getattr(c, "text", "") or "" for c in texts).strip()
            if not joined:
                return
            desc = any(w in joined for w in DESC_WORDS)
            emo = any(w in joined for w in EMO_WORDS)
            turn = any(w in joined for w in TURN_WORDS)
            finding = ("静图" in joined or "动图" in joined or "没动" in joined
                       or "不动" in joined or "骗我" in joined)
            if desc and not emo and not turn and not finding:
                for c in list(texts):
                    try:
                        result.chain.remove(c)
                    except Exception:
                        pass
                logger.info(f"[sticker] 只描述没情绪，拦掉（{joined[:24]}）")
        except Exception:
            pass

    @filter.llm_tool(name="send_last_image")
    async def send_last_image(self, event: AstrMessageEvent) -> str:
        """把主人刚发给你的那张图原样发回去。他要你"发回来看"时用。"""
        if not os.path.exists(LAST_IMAGE):
            return "我这边没留着他刚发的图"
        try:
            meta = json.load(open(LAST_META, encoding="utf-8"))
        except Exception:
            meta = {}
        ext = "gif" if meta.get("anim") else "png"
        dst = os.path.join(LIB, f"last_{int(time.time())}.{ext}")
        try:
            shutil.copyfile(LAST_IMAGE, dst)
        except Exception as e:
            return f"发不出去：{str(e)[:30]}"
        ok = await self._send_image(event, dst)
        if not ok:
            return "没能发出去"
        logger.info(f"[sticker] 回发他发来的图（{'动图' if meta.get('anim') else '静态'}）")
        return "把他发的那张发回去了"

    @filter.llm_tool(name="send_sticker")
    async def send_sticker(self, event: AstrMessageEvent, hint: str = "") -> str:
        """发一张表情包。先想想这张图合不合适，不合适就别发。

        Args:
            hint(string): 想要的情绪或内容，比如 无语/开心/可爱/搞笑
        """
        items = load_index()
        if not items:
            return "还没有收藏到表情。"
        it = self._pick(hint)
        if not it:
            return "没有合适的表情。"
        desc = it.get("desc") or ""
        ok = await self._send_image(event, os.path.join(LIB, it["file"]))
        if not ok:
            return "没发出去"
        meaning = it.get("meaning") or ""
        try:
            setattr(event, "_dsh_sticker_sent", True)
        except Exception:
            pass
        logger.info(f"[sticker] 发了表情：{desc}")
        hint_line = (f"（这张图是{meaning[:40]}…）" if meaning else "")
        return (f"发了：{desc}{hint_line}\n"
                "要不要再补一句话，你自己判断：\n"
                "- 表情本身已经把意思说完了 → 就别说了\n"
                "- 你还有一句话想跟他说 → 那就说\n"
                "- 别解释这张图是什么（他看得见），也别为了配而配")
