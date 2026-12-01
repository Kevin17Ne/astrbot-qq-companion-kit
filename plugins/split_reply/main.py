import asyncio
import re

REF_RE = re.compile(r"<ref>.*?</ref>", re.S)

from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.message_components import Plain
from astrbot.api.star import Context, Star, register

# 句末标点
END_PUNCT = "。！？!?…~"
# 语气收尾词：以这些结尾的句子自成一句，不吸收下一句
SOFT_END = ""
# 短于这个长度的片段，尝试并入上一句
MIN_LEN = 0


def _strip_end(t: str) -> str:
    """去掉句末句号/逗号，保留问号感叹号。"""
    t = (t or "").rstrip()
    while t and t[-1] in "。，,、；;":
        t = t[:-1].rstrip()
    return t


def split_text(text: str) -> list[str]:
    # 先按换行得到候选片段
    raw = []
    for line in text.split("\n"):
        line = line.strip()
        if not line:
            continue
        # 行内再按句末标点切成句子（保留标点）
        buf = ""
        for ch in line:
            buf += ch
            if ch in END_PUNCT:
                raw.append(buf.strip())
                buf = ""
        if buf.strip():
            raw.append(buf.strip())

    # 去掉只有标点/引号/省略号的碎片
    KEEP = re.compile(r"[0-9A-Za-z\u4e00-\u9fff]")
    raw = [p for p in raw if KEEP.search(p)]
    raw = [p.strip("\"'\u201c\u201d\u300c\u300d") for p in raw]
    raw = [p for p in raw if p and KEEP.search(p)]

    # 严格按行分条，不做长度合并
    out = raw
    # 过长的句子再按逗号断一次
    final: list[str] = []
    for p in out:
        if len(p) > 30:
            parts = re.split(r"(?<=[，,])", p)
            acc = ""
            for seg in parts:
                if acc and len(acc) + len(seg) > 30:
                    final.append(acc)
                    acc = seg
                else:
                    acc += seg
            if acc:
                final.append(acc)
        else:
            final.append(p)
    return final


MAX_SEG = 4


@register("split_reply", "dsh", "把一段连续回复按句子拆成多条消息发送", "1.1.0")
class SplitReply(Star):
    def __init__(self, context: Context):
        super().__init__(context)

    @filter.on_decorating_result()
    async def split_result(self, event: AstrMessageEvent):
        result = event.get_result()
        if not result or not result.chain:
            return
        try:
            raw = " ".join(getattr(c, "text", "") or "" for c in result.chain)
            await asyncio.sleep(min(0.5, max(0.12, len(raw) * 0.005)))
        except Exception:
            pass

        new_chain = []
        changed = False
        for comp in result.chain:
            if not isinstance(comp, Plain) or not comp.text:
                new_chain.append(comp)
                continue

            text = REF_RE.sub("", comp.text).strip()
            if not text:
                continue
            pieces = split_text(text)
            if len(pieces) <= 1:
                new_chain.append(comp)
                continue

            changed = True
            if len(pieces) > MAX_SEG:
                pieces = pieces[:MAX_SEG - 1] + ["".join(pieces[MAX_SEG - 1:])]
            for p in pieces:
                q = _strip_end(p)
                if q:
                    new_chain.append(Plain(q))

        if changed:
            result.chain = new_chain
