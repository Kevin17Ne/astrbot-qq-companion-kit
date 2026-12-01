import asyncio
import json
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import re
import sqlite3
import time
from datetime import datetime

from astrbot.api import logger

import sys as _sysu2
_sysu2.path.insert(0, f"{_ROOT}/data/plugins/_shared")
try:
    from usage import log_usage as _log_usage
except Exception:
    _log_usage = None
from astrbot.api.event import AstrMessageEvent, filter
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
FILE = os.path.join(DATA, "people.json")
STREAM = os.path.join(DATA, "stream.jsonl")
DB = f"{_ROOT}/data/plugins/group_watchdog/data/watch.db"
CONTACTS = f"{_ROOT}/data/plugins/group_watchdog/data/contacts.json"

OWNER = str(cfg("owner_qq", "0"))   # 主人，不算群友
POLL = 60
REFLECT_AT = 25.0        # 攒够这么多重要性就反思
STREAM_MAX = 400

EMO = re.compile(r"(操|草|傻|死|哈哈|笑死|哭|无语|烦|气|爱|喜|寄|牛逼|绝了|6)")
Q = re.compile(r"[？?吗呢吧啊]")

PROMPT = """你一直在注意群里这个人「{name}」。

他最近说的话（带重要性）：
{lines}

你之前对他的印象：
{old}

请把印象更新一下，写成 2-3 句：
- 说话风格
- 关心什么
- 和谁熟、怎么对主人

只根据上面的话，不要编。只输出印象正文。"""


def load():
    try:
        return json.load(open(FILE, encoding="utf-8"))
    except Exception:
        return {}


def save(d):
    json.dump(d, open(FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def contacts():
    try:
        raw = json.load(open(CONTACTS, encoding="utf-8"))
        return {str(k): v.get("nick") for k, v in raw.items()}
    except Exception:
        return {}


def importance(text: str) -> float:
    t = str(text or "")
    score = 0.5
    if len(t) >= 20:
        score += 0.5
    if EMO.search(t):
        score += 0.7
    if Q.search(t):
        score += 0.4
    if "@" in t:
        score += 0.6
    return round(min(score, 3.0), 2)


def read_new(last_id: int):
    try:
        conn = sqlite3.connect(DB)
        rows = conn.execute(
            "SELECT id, sender_id, sender_name, text, ts FROM messages WHERE id>? AND sender_id!='SELF' ORDER BY id LIMIT 200",
            (last_id,),
        ).fetchall()
        conn.close()
        return rows
    except Exception:
        return []


@register("people", "dsh", "每句话都在积累印象，攒够才反思一次", "2.0.0")
class People(Star):
    def __init__(self, context: Context):
        super().__init__(context)
        self._task = None
        self._busy = False

    async def initialize(self):
        self._task = asyncio.create_task(self._loop())
        logger.info("[people] 印象积累已启动（逐句积累，攒够反思）")

    async def terminate(self):
        if self._task:
            self._task.cancel()

    async def _loop(self):
        while True:
            try:
                await asyncio.sleep(POLL)
                await self._poll()
            except asyncio.CancelledError:
                return
            except Exception as e:
                logger.info(f"[people] 循环异常: {str(e)[:50]}")

    async def _poll(self):
        d = load()
        last_id = int(d.get("_last_id", 0))
        rows = read_new(last_id)
        if not rows:
            return
        nicks = contacts()
        for mid, sid, name, text, ts in rows:
            if str(sid) == OWNER:
                last_id = mid
                continue
            if not text or str(text).startswith("[图片"):
                last_id = mid
                continue
            imp = importance(text)
            try:
                with open(STREAM, "a", encoding="utf-8") as f:
                    f.write(json.dumps({"sid": str(sid), "name": name, "t": str(text)[:80],
                                        "imp": imp, "ts": ts}, ensure_ascii=False) + "\n")
            except Exception:
                pass
            p = d.setdefault(str(sid), {"name": name, "acc": 0.0})
            p["name"] = name
            p["nick"] = nicks.get(str(sid)) or p.get("nick") or ""
            p["acc"] = float(p.get("acc", 0)) + imp
            p["count"] = int(p.get("count", 0)) + 1
            last_id = mid
        d["_last_id"] = last_id
        save(d)

        # 谁攒够了就反思
        if self._busy:
            return
        ready = [(sid, v) for sid, v in d.items()
                 if not str(sid).startswith("_") and float(v.get("acc", 0)) >= REFLECT_AT]
        if not ready:
            return
        self._busy = True
        try:
            for sid, v in ready[:2]:
                await self._reflect(sid, v, d)
        finally:
            self._busy = False
            save(d)

    async def _reflect(self, sid, v, d):
        prov = None
        try:
            prov = await self.context.get_using_provider_async()
        except Exception:
            prov = None
        if prov is None:
            return
        try:
            lines = []
            for line in open(STREAM, encoding="utf-8").read().strip().splitlines()[-300:]:
                it = json.loads(line)
                if it.get("sid") == sid:
                    lines.append(it)
        except Exception:
            return
        if len(lines) < 3:
            v["acc"] = 0.0
            return
        old = v.get("profile") or "（还不了解）"
        try:
            r = await asyncio.wait_for(
                prov.text_chat(
                    prompt=PROMPT.format(
                        name=v.get("nick") or v.get("name"),
                        lines="\n".join(f"- [{it['imp']}] {it['t']}" for it in lines[-25:]),
                        old=str(old)[:200]),
                    system_prompt="你在观察群里的人，说话简短。", contexts=[]),
                timeout=45,
            )
            if _log_usage:
                _log_usage("people", r)
            prof = (getattr(r, "completion_text", "") or "").strip()[:300]
        except Exception as e:
            logger.info(f"[people] 反思失败: {str(e)[:40]}")
            return
        if len(prof) < 6:
            return
        v["profile"] = prof
        v["acc"] = 0.0
        v["updated"] = datetime.now().strftime("%m-%d %H:%M")
        logger.info(f"[people] 更新印象 {v.get('nick') or v.get('name')}：{prof[:40]}")

    @filter.llm_tool(name="who_is")
    async def who_is(self, event: AstrMessageEvent, person: str) -> str:
        """查群里某个人是什么样的人。

        Args:
            person(string): 名字或外号
        """
        d = load()
        p = str(person or "").strip()
        if not p:
            return "要查谁？"
        hits = []
        for sid, info in d.items():
            if str(sid).startswith("_"):
                continue
            names = f"{info.get('name','')} {info.get('nick','')}"
            if p in names or p in (info.get("profile") or ""):
                hits.append(info)
        if not hits:
            known = [v.get("nick") or v.get("name") for k, v in d.items() if not str(k).startswith("_") and v.get("profile")]
            return "我还不了解他。" + (f"我熟悉的有：{'、'.join(known[:8])}" if known else "")
        return "\n\n".join(f"{i.get('nick') or i.get('name')}：{i.get('profile')}" for i in hits[:3])

    @filter.on_llm_request()
    async def inject(self, event: AstrMessageEvent, request) -> None:
        try:
            text = event.message_str or ""
            d = load()
            hits = []
            for sid, info in d.items():
                if str(sid).startswith("_") or not info.get("profile"):
                    continue
                for key in (info.get("nick"), info.get("name")):
                    if key and len(key) >= 2 and key in text:
                        hits.append(info)
                        break
            if not hits:
                return
            block = ("\n\n【你印象里的群里的人】\n"
                     + "\n".join(f"- {h.get('nick') or h.get('name')}：{h.get('profile')}" for h in hits[:2]))
            request.system_prompt = (request.system_prompt or "") + block[:400]
        except Exception:
            pass
