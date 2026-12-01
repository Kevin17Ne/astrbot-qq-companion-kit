import os
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import asyncio
import time

from astrbot.api import logger

import sys as _sysu
_sysu.path.insert(0, f"{_ROOT}/data/plugins/_shared")
try:
    from usage import log_usage as _log_usage
except Exception:
    _log_usage = None
from astrbot.api.event import filter
from astrbot.api.message_components import Plain
from astrbot.api.star import Context, Star, register

IMMEDIATE_CHARS = 40
SECOND_LOOK_MAX = 4.0        # 太长就直接放行
MIN_WAIT = 0.6              # 先等一下，别抢话
FALLBACK_WAIT = 6.0         # 判断"没说完"后最多再等这么久
MAX_WAIT = 25.0             # 兜底

PROMPT = """用户刚才发的几段话：
{text}

请一次判断三件事：
1. done：他说完了吗？
   - 只有在**很清楚是完整的一句话**时才 true
   - 有任何不确定（像半句、像还要补充、没说完的语气）→ false
   - 宁可多等一秒，也不要在人家说话中间插嘴
2. need_search：要上网查才能答好吗？（问最近的事、不确定的事实 → true；闲聊情绪 → false）
3. need_think：要动脑子想吗？（复杂问题、要推理计算 → true；寒暄 → false）

只输出 JSON：{"done":true或false,"need_search":true或false,"need_think":true或false}"""

END_PUNCT = "。！？!?…~"

import re as _re

_TAG = _re.compile(r"<system_reminder>.*?</system_reminder>", _re.S)


def _clean(t: str) -> str:
    try:
        t = _TAG.sub("", str(t or ""))
        t = _re.sub(r"<[^>]{0,40}>", "", t)
        return t.strip()
    except Exception:
        return str(t or "")


@register("merge_messages", "dsh", "由模型判断他说完没有，说完立刻回，没说完等着", "3.0.0")
class MergeV3(Star):
    def __init__(self, context: Context):
        super().__init__(context)
        self._installed = False
        self._loop = None
        self._buckets = {}

    @filter.on_astrbot_loaded()
    async def install(self):
        if self._installed:
            return
        self._loop = asyncio.get_running_loop()
        n = 0
        try:
            insts = self.context.platform_manager.get_insts()
        except Exception as e:
            logger.warning(f"[merge] 拿不到适配器: {e}")
            return
        for inst in insts:
            try:
                if inst.meta().name != "aiocqhttp":
                    continue
            except Exception:
                continue
            self._wrap(inst)
            n += 1
        self._installed = True
        logger.info(f"[merge] 已接管 {n} 个适配器，改为模型判断是否说完")

    def _wrap(self, inst):
        orig = inst.commit_event

        def wrapper(event):
            try:
                self._on_event(event, orig)
            except Exception as e:
                logger.warning(f"[merge] 异常直通: {e}")
                try:
                    orig(event)
                except Exception:
                    pass

        inst.commit_event = wrapper

    def _images_of(self, event):
        out = []
        try:
            for comp in event.get_messages():
                if "image" in comp.__class__.__name__.lower():
                    out.append(comp)
        except Exception:
            pass
        return out

    def _on_event(self, event, orig):
        umo0 = str(getattr(event, "unified_msg_origin", "") or "")
        # 群消息不参与合并：她不在群里接话，合并只会白烧判断
        if "GroupMessage" in umo0 or "Group" in umo0:
            orig(event)
            return
        text = _clean(event.message_str)
        if not text and not self._images_of(event):
            orig(event)
            return
        if text.startswith("/"):
            self._flush(event.unified_msg_origin)
            orig(event)
            return

        umo = event.unified_msg_origin
        now = time.time()
        b = self._buckets.get(umo)
        if b is None:
            b = {"items": [], "images": [], "first": now, "emo": event, "orig": orig, "task": None, "fallback": None}
            self._buckets[umo] = b
        b["emo"] = event
        b["orig"] = orig
        if text:
            b["items"].append((now, text))
        imgs = self._images_of(event)
        if imgs:
            b["images"].extend(imgs)

        if b.get("fallback"):
            b["fallback"].cancel()
            b["fallback"] = None
        if b.get("task") and not b["task"].done():
            b["task"].cancel()
        b["task"] = self._loop.create_task(self._decide(umo))

    def _second_look(self, text: str) -> bool:
        """看起来说完了，但像还能接的地方，再等一秒。"""
        t = (text or "").strip()
        if not t:
            return False
        if t[-1] in END_PUNCT:
            return False
        if t[-1] in "吧呢吗啊了哦呀哈嘛":
            return False
        return len(t) >= 8

    def _joined(self, b):
        return "\n".join(_clean(t) for _, t in b["items"])

    async def _prov(self):
        try:
            return await self.context.get_using_provider_async()
        except Exception:
            try:
                return self.context.get_using_provider()
            except Exception:
                return None

    async def _decide(self, umo):
        try:
            await asyncio.sleep(MIN_WAIT)
        except asyncio.CancelledError:
            return
        b = self._buckets.get(umo)
        if not b:
            return
        text = self._joined(b)

        # 太短的（"我"、"？"、表情）直接当完整，别再等
        if len(text) <= 4:
            self._flush(umo)
            return
        # 明显完整：够长且以句末标点收尾
        if len(text) >= IMMEDIATE_CHARS or (text and text[-1] in END_PUNCT and len(text) >= 8):
            self._flush(umo)
            return

        prov = await self._prov()
        if prov is None:
            self._flush(umo)
            return

        done = True
        try:
            r = await asyncio.wait_for(
                prov.text_chat(prompt=PROMPT.format(text=text[:200]),
                               system_prompt="只输出 true 或 false。", contexts=[]),
                timeout=8,
            )
            if _log_usage:
                _log_usage("merge", r)
            raw = (getattr(r, "completion_text", "") or "").strip()
            done = True
            info = {}
            i, j = raw.find("{"), raw.rfind("}")
            if i >= 0 and j > i:
                try:
                    import json as _json
                    info = _json.loads(raw[i:j + 1])
                    done = bool(info.get("done", True))
                except Exception:
                    done = True
            else:
                low = raw.lower()
                # 模型偶尔只吐一个词
                if '"true"' in low or "true" in low or '"done"' in low or "done" in low:
                    done = True
                elif "false" in low or "not" in low:
                    done = False
                else:
                    done = True   # 判不出来就当他没说完→立即回，别卡着
                if done and "false" in low and "done" not in low:
                    done = False
            try:
                setattr(event, "_dsh_judge", {
                    "done": done,
                    "need_search": bool(info.get("need_search")),
                    "need_think": bool(info.get("need_think")),
                    "ok": bool(info),
                })
            except Exception:
                pass
        except Exception as e:
            logger.info(f"[merge] 判断失败，直接回: {str(e)[:40]}")
            done = True

        if done and self._second_look(text):
            n_before = len((self._buckets.get(umo) or {}).get("items") or [])
            waited = 0.0
            while waited < SECOND_LOOK_MAX:
                try:
                    await asyncio.sleep(0.8)
                except asyncio.CancelledError:
                    return
                waited += 0.8
                cur = self._buckets.get(umo)
                if cur and len(cur.get("items") or []) > n_before:
                    logger.info("[merge] 他又补了一句，继续等")
                    return
            logger.info(f"[merge] 等了 {waited:.1f} 秒没补充，回")
        if done:
            logger.info(f"[merge] 判断说完，回复（{text[:20]}）")
            self._flush(umo)
        else:
            logger.info(f"[merge] 判断没说完，继续等（{text[:20]}）")
            b2 = self._buckets.get(umo)
            if b2 and not b2.get("fallback"):
                b2["fallback"] = self._loop.create_task(self._fallback(umo))

    async def _fallback(self, umo):
        try:
            await asyncio.sleep(FALLBACK_WAIT)
        except asyncio.CancelledError:
            return
        b = self._buckets.get(umo)
        if b:
            logger.info("[merge] 等太久了，先回")
            self._flush(umo)

    def _flush(self, umo):
        b = self._buckets.pop(umo, None)
        if not b:
            return
        ev = b.get("emo")
        emit = b.get("orig")
        if ev is None or emit is None:
            return
        for t in (b.get("task"), b.get("fallback")):
            if t and not t.done():
                t.cancel()

        items = b["items"]
        if len(items) > 1:
            merged = "\n".join(
                f"[{time.strftime('%H:%M:%S', time.localtime(ts))}] {_clean(txt)}"
                for ts, txt in items if _clean(txt)
            )
            try:
                ev.message_obj.message = [Plain(merged)] + list(b.get("images") or [])
                ev.message_str = merged
            except Exception:
                pass
            logger.info(f"[merge] 合并 {len(items)} 条后回复")
        emit(ev)
