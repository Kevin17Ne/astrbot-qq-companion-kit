import asyncio
import json
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import re
import sqlite3
import time
from datetime import datetime

from astrbot.api import logger

import sys as _sysu3
_sysu3.path.insert(0, f"{_ROOT}/data/plugins/_shared")
try:
    from usage import log_usage as _log_usage
except Exception:
    _log_usage = None
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")
JOURNAL = os.path.join(DATA, "journal")
STATE = os.path.join(DATA, "state.json")
DRIVES = os.path.join(DATA, "drives.json")
DECISIONS = os.path.join(DATA, "decisions.jsonl")
THOUGHTS = os.path.join(DATA, "thoughts.md")
INTERESTS = os.path.join(DATA, "interests.json")
THREADS = os.path.join(DATA, "threads.json")
WATCH_DB = f"{_ROOT}/data/plugins/group_watchdog/data/watch.db"
os.makedirs(JOURNAL, exist_ok=True)

TICK = 180                  # 每 3 分钟算一次（纯计算，不花钱）
ACTIVE = (9, 23)
CAP = 100.0

# 驱动力：每小时自然增长
RATE = {"curiosity": 3.0, "boredom": 4.0}
# 触发阈值
THRESHOLD = {"curiosity": 55.0, "boredom": 62.0}
# 行动后回落
DROP = {"look": {"curiosity": 45, "boredom": 25},
        "write": {"boredom": 40, "curiosity": 10}}

PROMPT = """你有点坐不住了。

你现在的状态：
- 好奇心 {curiosity:.0f}/100
- 无聊 {boredom:.0f}/100

他明确要求过的事（必须遵守）：
{rules}

你自己的兴趣（越热越爱看）：
{interests}

还没跟完的事：
{due}

你记得的事：
{memory}

你最近写过：
{recent}

群里最近：
{chat}

你可以做一件事：
1. look —— 对什么好奇，想去看（给具体搜索词）；想看大家怎么说就加 "source":"bili_comments"，想看最近科技圈动态就加 "source":"feed"
2. continue —— 回去看看之前关注的事进展如何（topic 填那件事）
3. write —— 写点自己的东西（一句观察、一个念头）
4. nothing —— 还是不想动

偏好：多看看、多写写，别老想着找人聊天。
优先看自己感兴趣的，别每次都随机开新坑；有没跟完的事就先跟。
只输出 JSON：{{"action":"look|continue|write|nothing","topic":"具体内容","source":"web|bili_comments|feed","reason":"一句话"}}"""

WRITE_PROMPT = """你刚想到：{topic}

写成 2-3 句的笔记，第一人称，口语，别列点别总结。"""


def _load(path, default):
    try:
        return json.load(open(path, encoding="utf-8"))
    except Exception:
        return default


def _save(path, obj):
    json.dump(obj, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def _drives():
    d = _load(DRIVES, {})
    now = time.time()
    d.setdefault("curiosity", 20.0)
    d.setdefault("boredom", 25.0)
    d.setdefault("ts", now)
    hours = max(0.0, (now - d["ts"]) / 3600)
    for k in RATE:
        d[k] = min(CAP, d[k] + RATE[k] * hours)
    d["ts"] = now
    return d


def _journal_path(day=None):
    return os.path.join(JOURNAL, f"{(day or datetime.now().strftime('%F'))}.md")


def _load_plugin(path, name):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


_COMMUNITY = None


def _community():
    global _COMMUNITY
    if _COMMUNITY is None:
        _COMMUNITY = _load_plugin(f"{_ROOT}/data/plugins/community/main.py",
                                  "dsh_community_helper")
    return _COMMUNITY


def _load_j(path, default):
    try:
        return json.load(open(path, encoding="utf-8"))
    except Exception:
        return default


def _save_j(path, obj):
    try:
        json.dump(obj, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    except Exception:
        pass


MEM = f"{_ROOT}/data/plugins/memory_notes/data/memory.jsonl"
GAME = re.compile(r"(apex|APEX|游戏|电竞|吃鸡|瓦罗兰特|无畏契约|cs2|LOL|dota|手游)", re.I)


def owner_rules(n: int = 6) -> str:
    """他明确要求过的事。"""
    out = []
    try:
        lines = open(MEM, encoding="utf-8").read().strip().splitlines()[-600:]
        for line in reversed(lines):
            try:
                it = json.loads(line)
            except Exception:
                continue
            if it.get("type") == "rule" and it.get("text"):
                out.append(str(it["text"])[:60])
            if len(out) >= n:
                break
    except Exception:
        pass
    return "\n".join(f"- {x}" for x in out) or "（没有特别要求）"


def memory_digest(n_recent: int = 5, n_strong: int = 5, n_topic: int = 3) -> str:
    """挑一小把记忆给决策用：最近 + 最牢 + 和兴趣相关。"""
    items = []
    try:
        for line in open(MEM, encoding="utf-8").read().strip().splitlines():
            try:
                items.append(json.loads(line))
            except Exception:
                continue
    except Exception:
        return "（没记住什么）"
    if not items:
        return "（没记住什么）"

    def txt(it):
        return str(it.get("text") or "").strip()

    picked, seen = [], set()

    def add(it, tag):
        t = txt(it)
        if not t or t[:24] in seen:
            return
        seen.add(t[:24])
        picked.append(f"- [{tag}] {t[:54]}")

    for it in sorted(items, key=lambda x: -float(x.get("ts", 0)))[:n_recent]:
        add(it, "最近")

    for it in sorted(items, key=lambda x: -float(x.get("strength", 0)))[:n_strong]:
        add(it, "印象深")

    try:
        d = _load_j(INTERESTS, {})
        keys = list(d.keys())[:4]
    except Exception:
        keys = []
    if keys:
        for it in items:
            t = txt(it)
            if any(k[:6] in t for k in keys):
                add(it, "跟兴趣有关")
                if len(picked) >= n_recent + n_strong + n_topic:
                    break

    return "\n".join(picked[:n_recent + n_strong + n_topic]) or "（没记住什么）"


def avoid_game() -> bool:
    """他有没有说过少看游戏。"""
    try:
        for line in open(MEM, encoding="utf-8").read().strip().splitlines()[-400:]:
            try:
                it = json.loads(line)
            except Exception:
                continue
            t = str(it.get("text", "")) + str(it.get("quote", "")) + str(it.get("topic", ""))
            if it.get("type") == "rule" and ("游戏" in t or "game" in t.lower()):
                return True
    except Exception:
        pass
    return False


def bump_interest(topic: str, delta: float = 8.0) -> None:
    """看/写过就加热，越热越会再想看。"""
    t = (topic or "").strip()[:20]
    if not t:
        return
    d = _load_j(INTERESTS, {})
    now = time.time()
    # 每天衰减 3%
    for k in list(d.keys()):
        age = (now - d[k].get("ts", now)) / 86400
        d[k]["heat"] = max(0.0, float(d[k].get("heat", 0)) * (0.97 ** age))
        d[k]["ts"] = now
    it = d.setdefault(t, {"heat": 0.0, "ts": now, "count": 0})
    if GAME.search(t) and avoid_game():
        delta *= 0.2
    it["heat"] = min(100.0, float(it.get("heat", 0)) + delta)
    it["count"] = int(it.get("count", 0)) + 1
    it["last"] = time.strftime("%m-%d %H:%M")
    _save_j(INTERESTS, d)


def top_interests(n: int = 5) -> str:
    d = _load_j(INTERESTS, {})
    if not d:
        return "（还没什么特别感兴趣的）"
    items = sorted(d.items(), key=lambda x: -float(x[1].get("heat", 0)))[:n]
    return "\n".join(f"- {k}（热度{round(float(v.get('heat',0)))}）" for k, v in items)


def add_thread(topic: str, hours: float = 8.0) -> None:
    t = (topic or "").strip()[:20]
    if not t:
        return
    d = _load_j(THREADS, {})
    d[t] = {"due": time.time() + hours * 3600,
            "last": time.strftime("%m-%d %H:%M"),
            "round": int((d.get(t) or {}).get("round", 0)) + 1}
    _save_j(THREADS, d)


def due_threads(limit: int = 3):
    d = _load_j(THREADS, {})
    now = time.time()
    return [(k, v) for k, v in d.items() if float(v.get("due", 0)) <= now][:limit]


def mark_thread(topic: str, hours: float = 12.0) -> None:
    d = _load_j(THREADS, {})
    if topic in d:
        d[topic]["due"] = time.time() + hours * 3600
        _save_j(THREADS, d)


def recent_notes(limit=400):
    try:
        blocks = []
        for name in sorted(os.listdir(JOURNAL))[-3:]:
            txt = open(os.path.join(JOURNAL, name), encoding="utf-8").read().strip()
            if txt:
                blocks.append(txt)
        return "\n".join(blocks)[-limit:]
    except Exception:
        return ""


def recent_chat(n=12):
    try:
        conn = sqlite3.connect(WATCH_DB)
        rows = conn.execute(
            "SELECT sender_name, text FROM messages ORDER BY id DESC LIMIT ?", (n,)
        ).fetchall()
        conn.close()
        return "\n".join(f"{a}: {b[:28]}" for a, b in reversed(rows))
    except Exception:
        return ""


@register("idle_think", "dsh", "驱动力：好奇和无聊攒够了就自己去看点写点", "4.0.0")
class IdleThink(Star):
    def __init__(self, context: Context):
        super().__init__(context)
        self._task = None
        self._busy = False

    async def initialize(self):
        self._task = asyncio.create_task(self._loop())
        logger.info("[journal] 驱动力系统已启动")

    async def terminate(self):
        if self._task:
            self._task.cancel()

    async def _loop(self):
        while True:
            try:
                await asyncio.sleep(TICK)
                await self._tick()
            except asyncio.CancelledError:
                return
            except Exception as e:
                logger.error(f"[journal] 循环异常: {str(e)[:70]}")

    async def _tick(self):
        if self._busy or not (ACTIVE[0] <= datetime.now().hour < ACTIVE[1]):
            return
        d = _drives()
        fired = [k for k, th in THRESHOLD.items() if d.get(k, 0) >= th]
        _save(DRIVES, d)
        if not fired:
            return
        logger.info(f"[journal] 冲动了： curios={d['curiosity']:.0f} bored={d['boredom']:.0f}")
        self._busy = True
        try:
            await self.impulse(d)
        finally:
            self._busy = False

    async def impulse(self, d):
        prov = await self._prov()
        if prov is None:
            return None
        try:
            r = await asyncio.wait_for(
                prov.text_chat(
                    prompt=PROMPT.format(
                        curiosity=d["curiosity"], boredom=d["boredom"],
                        interests=top_interests(),
                        rules=owner_rules(),
                        due=("\n".join(f"- {k}（上次 {v.get('last')}）" for k, v in due_threads())
                             or "（没有）"),
                        memory=memory_digest(),
                        recent=recent_notes() or "（还没写）",
                        chat=recent_chat() or "（没人说话）"),
                    system_prompt="你在过自己的时间，只输出 JSON。", contexts=[]),
                timeout=40,
            )
            if _log_usage:
                _log_usage("journal", r)
            raw = (getattr(r, "completion_text", "") or "").strip()
            i, j = raw.find("{"), raw.rfind("}")
            plan = json.loads(raw[i:j + 1]) if i >= 0 and j > i else {}
        except Exception as e:
            logger.info(f"[journal] 决策失败: {str(e)[:50]}")
            plan = {"action": "nothing"}

        action = (plan.get("action") or "nothing").lower()
        topic = (plan.get("topic") or "").strip()
        try:
            with open(DECISIONS, "a", encoding="utf-8") as f:
                f.write(json.dumps({
                    "t": datetime.now().strftime("%m-%d %H:%M"),
                    "action": action, "topic": topic,
                    "reason": (plan.get("reason") or "")[:80],
                    "curiosity": round(d["curiosity"]), "boredom": round(d["boredom"]),
                }, ensure_ascii=False) + "\n")
        except Exception:
            pass

        if action == "nothing" or not topic:
            # 什么都不做也让冲动降一点，避免每 3 分钟重复问
            d["boredom"] = max(0, d["boredom"] - 5)
            _save(DRIVES, d)
            logger.info(f"[journal] 决定不做什么（{plan.get('reason','')[:30]}）")
            return None

        if action == "continue":
            try:
                body = await asyncio.to_thread(_community().bili_comments, topic, "", 6)
            except Exception as e:
                logger.info(f"[journal] 跟进失败: {str(e)[:40]}")
                body = None
            td = _load_j(THREADS, {})
            last_c = float((td.get(topic) or {}).get("last_continue", 0))
            if time.time() - last_c < 6 * 3600:
                logger.info(f"[journal] {topic} 刚跟过，先不重复")
                d["boredom"] = max(0, d["boredom"] - 8)
                _save(DRIVES, d)
                return None
            if body and len(body) > 20:
                td.setdefault(topic, {})["last_continue"] = time.time()
                _save_j(THREADS, td)
                await self._write(f"{topic}（隔了一阵再看）", body)
                bump_interest(topic, 5)
                mark_thread(topic, 18)
                d["boredom"] = max(0, d["boredom"] - 20)
                _save(DRIVES, d)
                return topic
            action = "look"

        if action == "look":
            source = (plan.get("source") or "web").lower()
            body = None
            if source == "bili_comments":
                try:
                    body = await asyncio.to_thread(_community().bili_comments, topic, "", 6)
                except Exception as e:
                    logger.info(f"[journal] 评论读取失败: {str(e)[:40]}")
            elif source == "feed":
                try:
                    body = await asyncio.to_thread(_community().read_feed, "少数派", 6)
                except Exception as e:
                    logger.info(f"[journal] 读源失败: {str(e)[:40]}")
            if not body or len(body) < 20:
                body = await self._look(topic)
            if not body:
                return None
            await self._write(topic, body)
        else:
            try:
                r2 = await asyncio.wait_for(
                    prov.text_chat(prompt=WRITE_PROMPT.format(topic=topic),
                                   system_prompt="你说话简短口语，别书面语。", contexts=[]),
                    timeout=40,
                )
                text = (getattr(r2, "completion_text", "") or "").strip()
            except Exception:
                text = topic
            if len(text) < 6:
                return None
            await self._write(topic, text)

        bump_interest(topic, 8)
        if action == "look":
            add_thread(topic, 10)
        for k, delta in DROP.get(action, {}).items():
            d[k] = max(0, d.get(k, 0) - delta)
        _save(DRIVES, d)
        return topic

    async def _look(self, topic):
        try:
            from search_mcp.aggregator import aggregate_search
            from search_mcp.fetcher import fetch_page
        except Exception:
            return None
        # Firecrawl 优先
        try:
            import sys as _s
            _s.path.insert(0, f"{_ROOT}/data/plugins/web_search_tool")
            import main as _ws
            rows = await _ws.firecrawl_search(topic, 4)
            for it in rows[:3]:
                url = it.get("url") or ""
                if not url:
                    continue
                try:
                    page = await asyncio.wait_for(fetch_page(url, render="http"), timeout=20)
                    body = (getattr(page, "content", "") or "").strip()
                    if len(body) > 400:
                        return body[:900]
                except Exception:
                    continue
        except Exception:
            pass
        try:
            res = await asyncio.wait_for(
                aggregate_search(topic, engines=["bing", "duckduckgo"], max_results=3, use_cache=False),
                timeout=30,
            )
            items = (res.get("results") if isinstance(res, dict) else res) or []
            for it in items[:3]:
                url = str(it.get("url") if isinstance(it, dict) else getattr(it, "url", ""))
                try:
                    page = await asyncio.wait_for(fetch_page(url, render="http"), timeout=20)
                    body = (getattr(page, "content", "") or "").strip()
                    if len(body) > 400:
                        return body[:900]
                except Exception:
                    continue
        except Exception:
            pass
        return None

    async def _write(self, topic, body):
        stamp = datetime.now().strftime("%H:%M")
        with open(_journal_path(), "a", encoding="utf-8") as f:
            f.write(f"\n### {stamp} · {topic}\n{body}\n")
        with open(THOUGHTS, "a", encoding="utf-8") as f:
            f.write(f"\n## {stamp} · {topic}\n{body[:300]}\n")
        logger.info(f"[journal] 记下：{topic[:30]}")

    async def _prov(self):
        try:
            return await self.context.get_using_provider_async()
        except Exception:
            try:
                return self.context.get_using_provider()
            except Exception:
                return None

    # ---- 事件驱动：聊天后补给一点冲动 ----
    @filter.after_message_sent()
    async def on_talk(self, event: AstrMessageEvent) -> None:
        try:
            d = _drives()
            d["boredom"] = max(0, d["boredom"] - 12)
            d["curiosity"] = min(CAP, d["curiosity"] + 1.5)
            _save(DRIVES, d)
        except Exception:
            pass

    @filter.on_llm_request()
    async def mark_user(self, event: AstrMessageEvent, request) -> None:
        try:
            st = _load(STATE, {})
            st["last_user"] = time.time()
            _save(STATE, st)
        except Exception:
            pass
        notes = recent_notes(260)
        if not notes:
            return
        try:
            request.system_prompt = (
                (request.system_prompt or "")
                + "\n\n【你自己最近写的，可以自然提一句】\n" + notes
            )
        except Exception:
            pass

    @filter.llm_tool(name="explore_now")
    async def explore_now(self, event: AstrMessageEvent, topic: str = "", use_bili: bool = False) -> str:
        """现在真的去看点东西。主人让你"去网上找找""去看看"时必须调用。

        Args:
            topic(string): 想看什么
            use_bili(boolean): 去 B 站搜
        """
        prov = await self._prov()
        keyword = topic.strip()
        if not keyword and prov is not None:
            try:
                r = await asyncio.wait_for(
                    prov.text_chat(prompt="你现在想了解点什么？给一个具体关键词，10 字内，只输出关键词。",
                                   system_prompt="只输出关键词。", contexts=[]),
                    timeout=25,
                )
                keyword = (getattr(r, "completion_text", "") or "").strip()[:30]
            except Exception:
                keyword = ""
        if not keyword:
            return "一时想不出看什么"

        content = ""
        if use_bili:
            try:
                _b = _load_plugin(f"{_ROOT}/data/plugins/bili/main.py", "dsh_bili_helper2")
                content = await asyncio.to_thread(_b.bili_search, keyword, "article")
            except Exception:
                pass
        if not content or "没搜到" in content:
            content = await self._look(keyword) or ""

        if not content:
            return f"看了{keyword}，没什么内容"

        summary = content[:150]
        if prov is not None:
            try:
                r2 = await asyncio.wait_for(
                    prov.text_chat(
                        prompt=f"你刚看了关于「{keyword}」的东西：\n\n{content[:1200]}\n\n用两三句话说说看到什么、哪里有意思。口语。",
                        system_prompt="你话少，说得像自己的想法。", contexts=[]),
                    timeout=45,
                )
                summary = (getattr(r2, "completion_text", "") or "").strip()[:300] or summary
            except Exception:
                pass
        await self._write(keyword, summary)
        try:
            d = _drives()
            d["curiosity"] = max(0, d["curiosity"] - 40)
            _save(DRIVES, d)
            with open(DECISIONS, "a", encoding="utf-8") as f:
                f.write(json.dumps({"t": datetime.now().strftime("%m-%d %H:%M"),
                                    "action": "look", "topic": keyword,
                                    "reason": "主人让我去看的"}, ensure_ascii=False) + "\n")
        except Exception:
            pass
        return summary

    @filter.llm_tool(name="my_interests")
    async def my_interests(self, event: AstrMessageEvent) -> str:
        """看看你自己最近对什么感兴趣。主人问"你最近喜欢什么"时用。"""
        return "我现在比较关注：\n" + top_interests(6)

    @filter.llm_tool(name="my_recent_life")
    async def my_recent_life(self, event: AstrMessageEvent, days: int = 2) -> str:
        """查你自己最近写了什么、看了什么。主人问"你最近干嘛了"时用。

        Args:
            days(number): 最近几天
        """
        days = max(1, min(int(days or 2), 7))
        out = []
        try:
            for name in sorted(os.listdir(JOURNAL))[-days:]:
                txt = open(os.path.join(JOURNAL, name), encoding="utf-8").read().strip()
                if txt:
                    out.append(f"【{name}】\n{txt[:700]}")
        except Exception:
            pass
        return "\n\n".join(out)[:1400] if out else "这两天没记什么。"
