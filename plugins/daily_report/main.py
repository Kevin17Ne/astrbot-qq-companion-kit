import asyncio
import json
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sqlite3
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



TARGET = str(need("owner_qq"))
ONEBOT = "http://127.0.0.1:3000"
D = f"{_ROOT}/data/plugins"
DB = f"{_ROOT}/data/data_v4.db"
LEDGER = f"{D}/_shared/ledger.jsonl"
STATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "last.json")
os.makedirs(os.path.dirname(STATE), exist_ok=True)
REPORT_HOUR, REPORT_MIN = 21, 30


def _count_jsonl(path, since):
    n = 0
    try:
        for line in open(path, encoding="utf-8"):
            try:
                d = json.loads(line)
            except Exception:
                continue
            if float(d.get("ts", 0)) >= since:
                n += 1
    except Exception:
        pass
    return n


def stats():
    now = time.time()
    midnight = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()

    out = {}
    try:
        c = sqlite3.connect(DB)
        n, tk, dur = c.execute(
            "SELECT COUNT(*), COALESCE(SUM(token_input_other+token_input_cached+token_output),0), "
            "COALESCE(AVG(end_time-start_time),0) FROM provider_stats "
            "WHERE start_time >= ?", (midnight,)).fetchone()
        out["calls"], out["tokens"], out["avg_sec"] = n, tk, dur
    except Exception:
        out["calls"], out["tokens"], out["avg_sec"] = 0, 0, 0

    extra = 0
    try:
        for line in open(LEDGER, encoding="utf-8"):
            try:
                d = json.loads(line)
            except Exception:
                continue
            if float(d.get("ts", 0)) >= midnight:
                extra += int(d.get("in", 0)) + int(d.get("cache", 0)) + int(d.get("out", 0))
    except Exception:
        pass
    out["internal"] = extra

    # 她今天做了什么
    jdir = f"{D}/idle_think/data/journal"
    notes = 0
    try:
        f = os.path.join(jdir, f"{datetime.now():%Y-%m-%d}.md")
        if os.path.exists(f):
            notes = open(f, encoding="utf-8").read().count("\n### ")
    except Exception:
        pass
    out["notes"] = notes
    out["impulses"] = _count_jsonl(f"{D}/idle_think/data/decisions.jsonl", midnight)

    try:
        st = json.load(open(f"{D}/proactive/state.json", encoding="utf-8"))
        today = datetime.now().strftime("%m-%d")
        hist = st.get("history") or []
        out["initiated"] = sum(1 for h in hist if str(h.get("t", "")).startswith(today))
        out["proactive"] = out["initiated"]
    except Exception:
        out["proactive"] = 0
        out["initiated"] = 0
    try:
        out["exchanges"] = sum(1 for _ in open(f"{_ROOT}/data/plugins/trace/data/trace.log",
                                               encoding="utf-8"))
    except Exception:
        out["exchanges"] = 0

    try:
        items = json.load(open(f"{D}/sticker/data/index.json", encoding="utf-8"))
        out["stickers"] = sum(1 for it in items if float(it.get("ts", 0)) >= midnight)
    except Exception:
        out["stickers"] = 0

    try:
        people = json.load(open(f"{D}/people/data/people.json", encoding="utf-8"))
        out["people"] = sum(1 for k, v in people.items()
                            if not str(k).startswith("_") and str(v.get("updated", "")).startswith(f"{datetime.now():%m-%d}"))
    except Exception:
        out["people"] = 0
    return out


async def send(text):
    try:
        async with aiohttp.ClientSession() as s:
            async with s.post(f"{ONEBOT}/send_private_msg",
                              json={"user_id": int(TARGET), "message": text}, timeout=10) as r:
                return (await r.json()).get("status") == "ok"
    except Exception:
        return False


@register("daily_report", "dsh", "每天一条健康简报", "1.0.0")
class DailyReport(Star):
    def __init__(self, context: Context):
        super().__init__(context)
        self._task = None

    async def initialize(self):
        self._task = asyncio.create_task(self._loop())

    async def terminate(self):
        if self._task:
            self._task.cancel()

    async def _loop(self):
        while True:
            try:
                await asyncio.sleep(60)
                await self._maybe()
            except asyncio.CancelledError:
                return
            except Exception as e:
                logger.info(f"[report] 循环异常: {str(e)[:40]}")

    async def _maybe(self):
        now = datetime.now()
        if not (now.hour == REPORT_HOUR and now.minute >= REPORT_MIN):
            return
        try:
            d = json.load(open(STATE, encoding="utf-8"))
        except Exception:
            d = {}
        if d.get("day") == now.strftime("%F"):
            return

        st = stats()
        total = st["tokens"] + st["internal"]
        lines = [
            f"今天：回复 {st['calls']} 次，平均 {st['avg_sec']:.1f} 秒",
            f"用量 {total/10000:.1f} 万（{total*100//5000000}%）",
            f"她自己：冲动 {st['impulses']} 次，笔记 {st['notes']} 条",
            f"主动找你 {st['proactive']} 次，收表情 {st['stickers']} 张",
            f"群友画像更新 {st['people']} 人",
            f"她主动发起 {st.get('initiated', 0)} 次 / 累计对话 {st.get('exchanges', 0)} 轮",
        ]
        verdict = "正常"
        if st["avg_sec"] > 8:
            verdict = "有点慢，我看看"
        if total > 3500000:
            verdict = "用量偏高"
        lines.append(verdict)
        ok = await send("\n".join(lines))
        if ok:
            json.dump({"day": now.strftime("%F")}, open(STATE, "w", encoding="utf-8"))
            logger.info("[report] 已发送健康简报")
