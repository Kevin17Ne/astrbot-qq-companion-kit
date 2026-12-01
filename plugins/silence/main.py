from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
import re

from astrbot.api.message_components import Plain

TOOL_WORDS = {"stay_silent", "staysilent", "silent"}
QUIET_WORDS = ("安静", "不回", "沉默", "待着", "没回", "不出声", "先不说")

CLOSING = re.compile(r"^(晚安|睡了|我睡了|先这样|拜拜|嗯+|好+|收到|知道了|行|ok)\W{0,6}$", re.I)
from astrbot.api.star import Context, Star, register

HINT = """
【回不回，你自己判断】
不是每句话都要接。沉默也是一种回答。

你可以不回的情况（不回反而更像人）：
- 他在收尾：晚安 / 睡了 / 嗯 / 好 / 收到 / 拜拜 —— 已经应过一次就够了
- 他在自言自语、没抛问题、也没情绪要接
- 你上一句已经把话说完了，再补一句就是废话

你应该回的情况：
- 他在问你、在等你接话
- 他情绪不对（难过、生气、撒娇）
- 你自己确实有话想说（看到的事、想法、想问的）

如果你们已经在互相道晚安、或者他连发两句都是收尾，
那么**从第二句起必须 stay_silent**——再说一次"晚安"就是多余。

决定不回时，调用 stay_silent（这是工具，不是要说的话）。
**绝对不要把 "stay_silent" 这个词打到消息里**。
别为了礼貌硬回，也别为了显得酷硬不回。
"""


@register("silence", "dsh", "允许她不回某些消息", "1.0.0")
class Silence(Star):
    def __init__(self, context: Context):
        super().__init__(context)

    @filter.on_llm_request()
    async def hint(self, event: AstrMessageEvent, request=None):
        try:
            request.system_prompt = (request.system_prompt or "") + HINT
        except Exception:
            pass

    @filter.llm_tool(name="stay_silent")
    async def stay_silent(self, event: AstrMessageEvent, reason: str = "") -> str:
        """决定这条不回。觉得没什么可说的、对方只是收尾时用。

        Args:
            reason(string): 为什么不用回（一句话）
        """
        try:
            setattr(event, "_dsh_silent", True)
        except Exception:
            pass
        logger.info(f"[silence] 决定不回（{str(reason)[:40]}）")
        return "好，这条不回。"

    @filter.on_decorating_result()
    async def guard_tool_text(self, event: AstrMessageEvent):
        """她误把工具名当文字发出来时，拦掉。"""
        try:
            result = event.get_result()
            if not result or not getattr(result, "chain", None):
                return
            texts = [c for c in result.chain if isinstance(c, Plain)]
            joined = " ".join(getattr(c, "text", "") for c in texts).strip()
            # 去掉括号里的动作描写
            stripped = re.sub(r"（[^）]*）|\([^)]*\)", "", joined).strip()
            user_said = (event.message_str or "").strip()
            pure_action = bool(joined) and not stripped
            closing_echo = (stripped in ("晚安", "嗯", "好", "行", "收到", "知道了")
                            and CLOSING.match(user_said or ""))
            if (joined.lower() in TOOL_WORDS or joined.replace(" ", "") in TOOL_WORDS
                    or pure_action or closing_echo):
                for c in list(texts):
                    try:
                        result.chain.remove(c)
                    except Exception:
                        pass
                logger.info(f"[silence] 拦掉了工具名文字（{joined[:20]}）")
        except Exception:
            pass

    @filter.on_decorating_result()
    async def drop(self, event: AstrMessageEvent):
        try:
            if not getattr(event, "_dsh_silent", False):
                return
            result = event.get_result()
            if not result or not getattr(result, "chain", None):
                return
            for comp in list(result.chain):
                if isinstance(comp, Plain):
                    try:
                        result.chain.remove(comp)
                    except Exception:
                        pass
            logger.info("[silence] 已清空本轮输出")
        except Exception:
            pass
