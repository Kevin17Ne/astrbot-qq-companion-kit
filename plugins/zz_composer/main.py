import json
import os
import time

from astrbot.api import logger
from astrbot.api.event import filter
from astrbot.api.star import Context, Star, register

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")
os.makedirs(DATA, exist_ok=True)
LOG = os.path.join(DATA, "sizes.log")

LIMIT = 6000          # system prompt 总字数上限（约 3000 token）

# 被裁顺序：先砍这些（越靠前越先砍）
CUT_ORDER = [
    "【你印象里的群里的人】",
    "【长期记忆】",
    "【你自己最近写的，可以自然提一句】",
    "【之前没聊完的事】",
    "【你眼里的他】",
]


def _section_span(prompt: str, header: str):
    i = prompt.find(header)
    if i < 0:
        return None
    # 段落结束：下一个【 开头 或 文案末尾
    j = prompt.find("\n\n【", i + 1)
    if j < 0:
        j = len(prompt)
    return i, j


@register("zz_composer", "dsh", "上下文预算：超了按优先级砍", "1.0.0")
class Composer(Star):
    def __init__(self, context: Context):
        super().__init__(context)

    @filter.on_llm_request()
    async def enforce(self, event, request=None):
        try:
            sp = getattr(request, "system_prompt", "") or ""
            before = len(sp)
            cut = []
            if before > LIMIT:
                for h in CUT_ORDER:
                    if len(sp) <= LIMIT:
                        break
                    span = _section_span(sp, h)
                    if not span:
                        continue
                    sp = sp[:span[0]] + sp[span[1]:]
                    cut.append(h)
            if sp != getattr(request, "system_prompt", ""):
                request.system_prompt = sp
            try:
                with open(LOG, "a", encoding="utf-8") as f:
                    f.write(f"{time.strftime('%m-%d %H:%M')} before={before} after={len(sp)} "
                            f"cut={','.join(cut) if cut else '-'}\n")
            except Exception:
                pass
        except Exception as e:
            logger.info(f"[composer] 失败: {str(e)[:40]}")
