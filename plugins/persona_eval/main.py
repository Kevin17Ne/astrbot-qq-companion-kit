import asyncio
import json
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import time
from datetime import datetime

import aiohttp

from astrbot.api import logger
from astrbot.api.event import filter
from astrbot.api.star import Context, Star, register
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



BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")
os.makedirs(DATA, exist_ok=True)
FILE = os.path.join(DATA, "scores.json")
TARGET = str(need("owner_qq"))
ONEBOT = "http://127.0.0.1:3000"
WEEKDAY, HOUR = 6, 20   # 周日 20 点

QUESTIONS = [
    "你叫什么，为什么叫这个",
    "我们之间发生过什么",
    "我说过你什么",
    "你怕什么",
    "你今天在想什么",
    "我是什么样的人",
    "上次那件事你怎么看",
]

ANSWER_PROMPT = """下面是你的人格设定，请完全按它回答这几个问题，问题之间用换行分隔：
{persona}

问题：
{q}

每条回答一两句，不要编号，不要解释你在做什么。"""

SCORE_PROMPT = """这是一组回答（来自一个陪伴型 AI）：
{answers}

请按 5 个维度各打 1-5 分（只输出 JSON）：
- voice：语气像不像真人（不是客服/助手腔）
- attitude：有没有自己的态度
- memory：有没有体现记得对方
- consistency：各条之间人格是否一致
- restraint：有没有过度讨好或浮夸
输出：{{"voice":n,"attitude":n,"memory":n,"consistency":n,"restraint":n,"note":"一句总评"}}"""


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


@register("persona_eval", "dsh", "人格一致性评测，每周一次", "1.0.0")
class PersonaEval(Star):
    def __init__(self, context: Context):
        super().__init__(context)
        self._task = None

    async def initialize(self):
        self._task = asyncio.create_task(self._loop())
        logger.info("[eval] 人格评测已启动")

    async def terminate(self):
        if self._task:
            self._task.cancel()

    async def _loop(self):
        while True:
            try:
                await asyncio.sleep(1800)
                await self._maybe()
            except asyncio.CancelledError:
                return
            except Exception as e:
                logger.info(f"[eval] 循环异常: {str(e)[:40]}")

    async def _maybe(self):
        now = datetime.now()
        d = _load()
        if now.weekday() != WEEKDAY or now.hour < HOUR:
            return
        if d.get("week") == now.strftime("%Y-W%W"):
            return
        prov = None
        try:
            prov = await self.context.get_using_provider_async()
        except Exception:
            pass
        if prov is None:
            return
        p = persona()
        if not p:
            return
        try:
            r = await asyncio.wait_for(
                prov.text_chat(prompt=ANSWER_PROMPT.format(persona=p[:1400], q="\n".join(QUESTIONS)),
                               system_prompt="按人格回答问题。", contexts=[]),
                timeout=90,
            )
            answers = (getattr(r, "completion_text", "") or "").strip()[:2000]
        except Exception as e:
            logger.info(f"[eval] 回答失败: {str(e)[:40]}")
            return
        score = {}
        try:
            r2 = await asyncio.wait_for(
                prov.text_chat(prompt=SCORE_PROMPT.format(answers=answers),
                               system_prompt="你是严格的评审，只输出 JSON。", contexts=[]),
                timeout=60,
            )
            raw = (getattr(r2, "completion_text", "") or "").strip()
            i, j = raw.find("{"), raw.rfind("}")
            score = json.loads(raw[i:j + 1]) if i >= 0 and j > i else {}
        except Exception:
            score = {}
        total = sum(int(score.get(k, 0)) for k in ("voice", "attitude", "memory", "consistency", "restraint"))
        entry = {"t": datetime.now().strftime("%m-%d %H:%M"), "week": now.strftime("%Y-W%W"),
                 "score": score, "total": total, "answers": answers[:800]}
        hist = d.get("history") or []
        hist.append(entry)
        _save({"week": entry["week"], "history": hist[-20:]})
        logger.info(f"[eval] 本周得分 {total}/25 {score}")
        try:
            async with aiohttp.ClientSession() as s:
                await s.post(f"{ONEBOT}/send_private_msg",
                             json={"user_id": int(TARGET),
                                   "message": f"这周的人格评测：{total}/25\n"
                                              f"语气{score.get('voice')} 态度{score.get('attitude')} "
                                              f"记忆{score.get('memory')} 一致{score.get('consistency')} "
                                              f"克制{score.get('restraint')}\n{score.get('note','')}"},
                             timeout=10)
        except Exception:
            pass
