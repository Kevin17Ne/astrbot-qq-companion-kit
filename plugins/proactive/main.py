import asyncio
import json
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import time
from datetime import datetime

import aiohttp

from astrbot.api import logger
import os as _os
import sys as _sys
_sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))), "_shared"))
try:
    from settings import cfg, need
except ImportError:  # 单独安装这个插件时没有 _shared，用默认值兜底
    def cfg(key, default=None):
        return default
    def need(key):
        import builtins as _b
        print(f"[warn] 未找到 _shared/settings.json，{key} 用占位值 0")
        return "0"



import sys as _sysu4
_sysu4.path.insert(0, f"{_ROOT}/data/plugins/_shared")
try:
    from usage import log_usage as _log_usage
except Exception:
    _log_usage = None
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

TARGET_USER_ID = str(need("owner_qq"))
ONEBOT = "http://127.0.0.1:3000"
BUDGET_FLAG = "/root/qqbot-budget-stop"
MEM = f"{_ROOT}/data/plugins/memory_notes/data/memory.jsonl"
JOURNAL = f"{_ROOT}/data/plugins/idle_think/data/journal"
MOOD = f"{_ROOT}/data/plugins/mood/data/mood.json"
BOND = f"{_ROOT}/data/plugins/bond/data/bond.json"
PROMISE = f"{_ROOT}/data/plugins/promise/data/promises.json"

BASE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(BASE, "state.json")

CHECK_SECONDS = 900       # 每 15 分钟想一次
MIN_GAP_MINUTES = 90      # 两次之间至少隔 90 分钟
MAX_PER_DAY = 3
QUIET_MINUTES = 20        # 他刚说完话就不打扰
ACTIVE = (9, 23)

PROMPT = """现在是 {now}。
距离上次聊天：{idle}
今天你已经主动找过他 {sent} 次。

你现在的状态：心情 {mood}，关系 {bond}。
你最近写的笔记：
{notes}

你心里对他的印象：
{impression}

你答应过但没做的事：
{promises}

你最近已经发过的：
{recent}

请判断：现在要不要主动找他？
- 想找：说清楚想说什么
- 不想找：就说不找

说话要求（很重要）：
- 像在微信上随手打一句：1-2 句，十几二十个字
- 可以有语气词、可以有点懒，别工整、别总结
- 禁止客服语气：不许"你挑好了吗""发我看看""需要我帮你…吗"
- 禁止编事：只能基于上面给你的笔记、印象、聊过的事，不许虚构"你之前说的XX"
- 上面"最近已经发过的"里提过的事，别再提第二遍；没别的事就说不找
- 不许每次都带问句，也不许用波浪号讨好

要真实，不要为了找他而找。他可能在忙，也可能刚聊过。
如果要说**具体内容**（看过什么、发生什么），必须能从上面材料里找到原话。
找不到就别提内容，改成问他一句、说你自己的状态、或者提你们聊过的事。

只输出 JSON：
{{"want":true或false,
  "type":"content|feeling|ask",
  "source":"如果是 content，抄一句材料里的原话（没有就留空）",
  "reason":"一句话",
  "message":"要说的话"}}"""


def persona_text():
    try:
        import sqlite3
        c = sqlite3.connect(f"{_ROOT}/data/data_v4.db")
        row = c.execute("SELECT system_prompt FROM personas WHERE persona_id='her'").fetchone()
        c.close()
        if row and row[0]:
            return row[0][:3000]
    except Exception:
        pass
    return ""


def rules_text():
    try:
        return open(f"{_ROOT}/data/plugins/rules/data/rules.md", encoding="utf-8").read().strip()[:1200]
    except Exception:
        return ""


def load_state():
    try:
        d = json.load(open(STATE, encoding="utf-8"))
    except Exception:
        d = {}
    d.setdefault("last_user", 0)
    d.setdefault("last_sent", 0)
    d.setdefault("day", "")
    d.setdefault("sent", 0)
    d.setdefault("history", [])
    return d


def save_state(d):
    json.dump(d, open(STATE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def _bigrams(t):
    t = "".join(ch for ch in str(t) if ch.strip())
    return {t[i:i+2] for i in range(len(t) - 1)} or {t}


def _similar(a, b) -> float:
    """包含度：短的那句有多少被长的那句覆盖。"""
    ga, gb = _bigrams(a), _bigrams(b)
    if not ga or not gb:
        return 0.0
    small, big = (ga, gb) if len(ga) <= len(gb) else (gb, ga)
    return len(small & big) / max(1, len(small))


def _recent_for_check(st):
    try:
        return "\n".join(str(h.get("msg", "")) for h in (st.get("history") or [])[-5:])
    except Exception:
        return ""


def _read(path, limit=300):
    try:
        return open(path, encoding="utf-8").read().strip()[:limit]
    except Exception:
        return ""


def _value(path, key, default=60):
    try:
        return round(float(json.load(open(path, encoding="utf-8")).get(key, default)))
    except Exception:
        return default


def _promises():
    try:
        items = json.load(open(PROMISE, encoding="utf-8"))
        pend = [x.get("text", "") for x in items if x.get("status") == "pending"]
        return "\n".join(f"- {p}" for p in pend[-3:]) or "（没有）"
    except Exception:
        return "（没有）"


def _notes():
    try:
        files = sorted(os.listdir(JOURNAL))[-1:]
        txt = "\n".join(open(os.path.join(JOURNAL, f), encoding="utf-8").read() for f in files)
        return txt.strip()[-400:] or "（没写）"
    except Exception:
        return "（没写）"


def _impression():
    try:
        for line in reversed(open(MEM, encoding="utf-8").read().strip().splitlines()):
            it = json.loads(line)
            if it.get("layer") == "sediment":
                return it.get("text", "")
    except Exception:
        pass
    return "（还没形成）"


@register("proactive", "dsh", "主动找人：由她自己判断想不想找你、什么时候找", "2.0.0")
class Proactive(Star):
    def __init__(self, context: Context):
        super().__init__(context)
        self._task = None

    async def initialize(self):
        self._task = asyncio.create_task(self._loop())
        logger.info("[proactive] 主动找人已按她的判断运行")

    async def terminate(self):
        if self._task:
            self._task.cancel()

    async def _loop(self):
        while True:
            try:
                await asyncio.sleep(CHECK_SECONDS)
                await self.tick()
            except asyncio.CancelledError:
                return
            except Exception as e:
                logger.info(f"[proactive] 循环异常: {str(e)[:60]}")

    async def tick(self):
        if os.path.exists(BUDGET_FLAG):
            return
        now = time.time()
        hour = datetime.now().hour
        if not (ACTIVE[0] <= hour < ACTIVE[1]):
            return

        st = load_state()
        today = datetime.now().strftime("%F")
        if st.get("day") != today:
            st["day"] = today
            st["sent"] = 0
            save_state(st)

        idle_min = (now - st.get("last_user", 0)) / 60
        if idle_min < QUIET_MINUTES:
            return
        if st.get("sent", 0) >= MAX_PER_DAY:
            return
        if now - st.get("last_sent", 0) < MIN_GAP_MINUTES * 60:
            return

        prov = None
        try:
            prov = await self.context.get_using_provider_async()
        except Exception:
            prov = None
        if prov is None:
            return

        idle_txt = f"{int(idle_min // 60)} 小时" if idle_min >= 60 else f"{int(idle_min)} 分钟"
        prompt = PROMPT.format(
            now=datetime.now().strftime("%H:%M"),
            idle=idle_txt,
            sent=st.get("sent", 0),
            mood=_value(MOOD, "value"),
            bond=_value(BOND, "affection"),
            notes=_notes(),
            impression=_impression(),
            promises=_promises(),
            recent=("\n".join(h.get("msg", "") for h in (st.get("history") or [])[-3:]) or "（还没发过）"),
        )
        try:
            r = await asyncio.wait_for(
                prov.text_chat(prompt=prompt,
                               system_prompt=(persona_text() + "\n\n【规矩】\n" + rules_text()
                                              + "\n\n现在你要决定要不要主动发消息。只输出 JSON。"),
                               contexts=[]),
                timeout=45,
            )
            if _log_usage:
                _log_usage("proactive", r)
            raw = (getattr(r, "completion_text", "") or "").strip()
            i, j = raw.find("{"), raw.rfind("}")
            plan = json.loads(raw[i:j + 1]) if i >= 0 and j > i else {}
        except Exception as e:
            logger.info(f"[proactive] 判断失败: {str(e)[:50]}")
            return

        st["last_check"] = now
        if not plan.get("want"):
            logger.info(f"[proactive] 不找（{str(plan.get('reason'))[:40]}）")
            save_state(st)
            return

        kind = str(plan.get("type") or "").strip().lower()
        src = str(plan.get("source") or "").strip()
        if kind == "content":
            material = (_notes() or "") + (_impression() or "") + (_recent_for_check(st))
            key = src[:8] if src else ""
            if not key or key not in material:
                logger.info(f"[proactive] 编造拦截：{src[:20] or '无来源'} | {str(plan.get('message'))[:30]}")
                st["last_check"] = now
                save_state(st)
                return

        msg = str(plan.get("message") or "").strip()
        try:
            recent = [str(h.get("msg", "")) for h in (st.get("history") or [])[-4:]]
            if any(_similar(msg, r) > 0.32 for r in recent if r):
                logger.info(f"[proactive] 和之前太像，不发：{msg[:26]}")
                st["last_check"] = now
                save_state(st)
                return
        except Exception:
            pass
        if not msg:
            save_state(st)
            return
        ok = await self._send(msg[:300])
        if ok:
            st["sent"] = st.get("sent", 0) + 1
            st["last_sent"] = now
            st["history"] = (st.get("history") or [])[-20:] + [
                {"t": datetime.now().strftime("%m-%d %H:%M"), "msg": msg[:80],
                 "why": str(plan.get("reason"))[:60]}
            ]
            logger.info(f"[proactive] 主动找了他：{msg[:40]}")
        save_state(st)

    async def _send(self, text: str) -> bool:
        try:
            segs = [{"type": "text", "data": {"text": text}}]
            async with aiohttp.ClientSession() as s:
                async with s.post(f"{ONEBOT}/send_private_msg",
                                  json={"user_id": int(TARGET_USER_ID), "message": segs},
                                  timeout=10) as r:
                    d = await r.json()
            return d.get("status") == "ok"
        except Exception as e:
            logger.info(f"[proactive] 发送失败: {str(e)[:50]}")
            return False

    @filter.on_llm_request()
    async def mark_active(self, event: AstrMessageEvent, request) -> None:
        try:
            st = load_state()
            st["last_user"] = time.time()
            save_state(st)
        except Exception:
            pass
