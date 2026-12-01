import asyncio
import hashlib
import json
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import re
import time
from datetime import datetime

from astrbot.api import logger

import sys as _sysu
_sysu.path.insert(0, f"{_ROOT}/data/plugins/_shared")
try:
    from usage import log_usage as _log_usage
except Exception:
    _log_usage = None
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")
os.makedirs(DATA, exist_ok=True)
MEM = os.path.join(DATA, "memory.jsonl")
PREFS = f"{_ROOT}/data/plugins/prefs/data/prefs.md"
JOURNAL = f"{_ROOT}/data/plugins/idle_think/data/journal"
REASON = f"{_ROOT}/data/plugins/think_ctl/data/reasoning.log"

REMINDER = re.compile(r"<system_reminder>.*?</system_reminder>", re.S)
STOP = set("的了吗呢吧啊是我你他她它们这那就都也还和在有会不要很")

PROMPT = """已有记忆（编号 | 类型 | 内容）：
{existing}

刚才的对话：
主人：{u}
她：{a}

请判断有没有值得**长期记住**的东西，或者主人对你提的**要求**。
- 主人要求你改变行为 → op="rule"
- 主人自己的事、偏好、状态 → type="user"
- 你自己确定的事（名字/习惯/态度）→ type="self"
- 双方约定 → type="约定"
- 没有就输出 []

每条 add 要带：
topic（2-4字话题）、when（时间限定）、layer（raw=原话 / fact=提炼）、quote（原话片段，30字内）

另外可以加一个情绪元素：{{"op":"feeling","mood":-3到3,"bond":-3到3}}

只输出 JSON 数组，例如：
[{{"op":"add","type":"user","topic":"军训","when":"这几天","layer":"fact","quote":"今天有太阳","text":"主人在军训，怕晒"}}]"""

IMPRESSION = """这是你最近记下的事：
{facts}

这是你最近写的笔记：
{notes}

请用 2-3 句话说你对主人的**印象**（不是总结他做了什么，是你在心里怎么看他这个人）。
50 字以内，第一人称，像自己琢磨出来的。
只输出这几句话。"""

RERANK = """主人现在说：{q}

候选记忆（编号 | 内容）：
{cands}

挑出最相关的，最多 8 条，只输出编号数组，例如 [1,4,7]。都不相关就输出 []。"""


def load_all():
    items = []
    if not os.path.exists(MEM):
        return items
    for line in open(MEM, encoding="utf-8"):
        line = line.strip()
        if not line:
            continue
        try:
            items.append(json.loads(line))
        except Exception:
            continue
    return items


def save_all(items):
    tmp = MEM + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        for it in items:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    os.replace(tmp, MEM)


def tokens(text):
    t = re.sub(r"[^\w\u4e00-\u9fff]", " ", str(text))
    out = set()
    for chunk in t.split():
        if re.search(r"[\u4e00-\u9fff]", chunk):
            out.update(chunk)
            for i in range(len(chunk) - 1):
                out.add(chunk[i:i + 2])
        else:
            out.add(chunk.lower())
    return {w for w in out if w not in STOP}


def score_items(query, items):
    qs = tokens(query)
    now = time.time()
    scored = []
    for idx, it in enumerate(items):
        ms = tokens(str(it.get("text", "")) + " " + str(it.get("topic", "")))
        overlap = len(qs & ms)
        age = (now - it.get("ts", now)) / 86400
        # 相关度 / 时间衰减 / 重要性（参考 Generative Agents 的加权）
        relevance = overlap / max(1, len(qs))
        recency = 2.718 ** (-age / 30.0)
        importance = min(float(it.get("strength", 1.0)), 3.0) / 3.0
        s = relevance * 1.2 + recency * 0.6 + importance * 0.4
        scored.append((s, idx, it))
    scored.sort(key=lambda x: -x[0])
    return scored


def reinforce(items, picked):
    now = time.time()
    ids = {id(x) for x in picked}
    changed = False
    for it in items:
        last = it.get("ts", now)
        days = (now - last) / 86400
        s = float(it.get("strength", 1.0))
        if id(it) in ids:
            it["strength"] = min(3.0, s + 0.15)
            it["ts"] = now
            changed = True
        elif days > 1:
            ns = max(0.2, s * (0.5 ** (days / 30.0)))   # 半衰期 30 天
            if abs(ns - s) > 0.01:
                it["strength"] = ns
                changed = True
    return changed


PINS = ("名字", "称呼", "身份", "喜好", "约定", "习惯", "关系")


def is_pinned(it) -> bool:
    if it.get("layer") == "sediment":
        return False
    if str(it.get("when") or "") in ("长期", "永久", "一直"):
        return True
    return str(it.get("topic") or "") in PINS


def build_overview():
    lines = ["# 记忆总览", "", f"更新时间：{datetime.now().strftime('%F %H:%M')}", ""]

    def section(title, path, fmt):
        lines.append(f"## {title}")
        try:
            content = open(path, encoding="utf-8").read().strip()
            lines.extend(fmt(content) if content else ["（空）"])
        except Exception:
            lines.append("（无）")
        lines.append("")

    D = f"{_ROOT}/data"
    section("身份", f"{D}/plugins/rules/data/identity.md", lambda c: c.splitlines())
    section("你提的要求", f"{D}/plugins/prefs/data/prefs.md",
            lambda c: [f"- {re.sub(r'　<!--.*?-->', '', l).strip('- ')}" for l in c.splitlines() if l.strip()])
    section("群成员外号", f"{D}/plugins/group_watchdog/data/contacts.json",
            lambda c: [f"- {v.get('nick')}（{v.get('name','')}）" for v in json.loads(c).values()])

    items = load_all()
    sediment = [it for it in items if it.get("layer") == "sediment"]
    section("她对你的印象", MEM, lambda c: [f"- {it.get('text','')}" for it in sediment] or ["（还没有）"])

    def mem_lines(c):
        groups = {}
        for l in c.splitlines():
            if not l.strip():
                continue
            d = json.loads(l)
            if d.get("layer") == "sediment":
                continue
            groups.setdefault(d.get("topic") or d.get("type") or "其他", []).append(d)
        out = []
        for topic, arr in groups.items():
            out.append(f"**{topic}**")
            for d in arr:
                src = d.get("source") or d.get("created", "")
                quote = f'（原话：“{d.get("quote")}”）' if d.get("quote") else ""
                out.append(f"- {d.get('text','')}　{src}{quote}")
        return out

    section("记忆明细（带来源）", MEM, mem_lines)
    try:
        open(f"{_ROOT}/data/记忆总览.md", "w", encoding="utf-8").write("\n".join(lines) + "\n")
    except Exception:
        pass


def _sync_rule_to_prefs(text: str) -> None:
    """规则类记忆必须同时进 prefs.md，否则聊天时看不到。"""
    try:
        t = str(text or "").strip()
        if not t:
            return
        PREFS = f"{_ROOT}/data/plugins/prefs/data/prefs.md"
        old = open(PREFS, encoding="utf-8").read() if os.path.exists(PREFS) else ""
        key = t[:20]
        if key in old:
            return
        with open(PREFS, "a", encoding="utf-8") as f:
            f.write(f"- {t}　<!-- {datetime.now().strftime('%m-%d %H:%M')} -->\n")
        logger.info(f"[memory_notes] 规则已写入偏好：{t[:30]}")
    except Exception as e:
        logger.info(f"[memory_notes] 写规则失败: {str(e)[:40]}")


@register("memory_notes", "dsh", "三层记忆：原话/事实/印象，带来源", "3.0.0")
class MemoryNotes(Star):
    def __init__(self, context: Context):
        super().__init__(context)
        self._task = None

    async def initialize(self):
        self._task = asyncio.create_task(self._loop())
        build_overview()

    async def terminate(self):
        if self._task:
            self._task.cancel()

    async def _loop(self):
        while True:
            try:
                await asyncio.sleep(1800)
                build_overview()
                await self._maybe_impression()
            except asyncio.CancelledError:
                return
            except Exception as e:
                logger.info(f"[memory_notes] 循环异常: {str(e)[:60]}")

    async def _prov(self):
        try:
            return await self.context.get_using_provider_async()
        except Exception:
            try:
                return await self.context.get_using_provider()
            except Exception:
                return None

    # ---------- 印象 ----------
    async def _maybe_impression(self):
        items = load_all()
        last = next((it for it in reversed(items) if it.get("layer") == "sediment"), None)
        if last and time.time() - last.get("ts", 0) < 12 * 3600:
            return
        facts = [it.get("text", "") for it in items if it.get("layer") != "sediment"][-25:]
        if len(facts) < 3:
            return
        prov = await self._prov()
        if prov is None:
            return
        notes = ""
        try:
            files = sorted(os.listdir(JOURNAL))[-2:]
            notes = "\n".join(open(os.path.join(JOURNAL, f), encoding="utf-8").read() for f in files)[-800:]
        except Exception:
            pass
        try:
            r = await asyncio.wait_for(
                prov.text_chat(
                    prompt=IMPRESSION.format(facts="\n".join(f"- {f}" for f in facts), notes=notes or "（没写）"),
                    system_prompt="你话很少，说得像自己的想法。", contexts=[]),
                timeout=60,
            )
            text = (getattr(r, "completion_text", "") or "").strip()[:200]
        except Exception as e:
            logger.info(f"[memory_notes] 印象生成失败: {str(e)[:50]}")
            return
        if len(text) < 8:
            return
        items = [it for it in items if it.get("layer") != "sediment"]
        items.append({
            "layer": "sediment",
            "type": "self",
            "topic": "印象",
            "text": text,
            "ts": time.time(),
            "created": datetime.now().strftime("%F %H:%M"),
        })
        save_all(items)
        build_overview()
        logger.info(f"[memory_notes] 更新印象：{text[:40]}")

    # ---------- 注入 ----------
    @filter.on_llm_request()
    async def inject(self, event: AstrMessageEvent, request) -> None:
        text = REMINDER.sub("", event.message_str or "").strip()
        items = load_all()
        if not items:
            return
        sediment = [it for it in items if it.get("layer") == "sediment"]
        facts = [it for it in items if it.get("layer") != "sediment"]

        scored = score_items(text, facts) if text else [(0, i, it) for i, it in enumerate(facts)]
        picked = [it for _, _, it in scored[:10]]

        # 记忆多时让模型挑相关
        if len(facts) > 12 and text:
            prov = await self._prov()
            if prov is not None:
                cand = [f"{i} | {it.get('text')}" for i, it in enumerate(picked)]
                try:
                    r = await asyncio.wait_for(
                        prov.text_chat(prompt=RERANK.format(q=text, cands="\n".join(cand)),
                                       system_prompt="只输出编号数组。", contexts=[]),
                        timeout=20,
                    )
                    raw = (getattr(r, "completion_text", "") or "").strip()
                    a, b = raw.find("["), raw.rfind("]")
                    idx = json.loads(raw[a:b + 1]) if a >= 0 and b > a else []
                    sel = [picked[i] for i in idx if isinstance(i, int) and 0 <= i < len(picked)]
                    if sel:
                        picked = sel
                except Exception:
                    pass

        if reinforce(items, picked):
            save_all(items)

        block = ""
        pinned = [it for it in facts if is_pinned(it)]
        pinned.sort(key=lambda x: -float(x.get("strength", 1.0)))
        if pinned:
            block += "\n【长期记得的事】\n" + "\n".join(
                f"- {it.get('text')}" for it in pinned[:4])
        if sediment:
            block += "\n\n【你心里对他的印象】\n" + sediment[-1].get("text", "")
        if picked:
            lines = []
            for it in picked[:8]:
                src = it.get("source") or it.get("created", "")
                q = f"（“{it.get('quote')}”）" if it.get("quote") else ""
                lines.append(f"- {it.get('text')}{q}　[{src}]")
            block += "\n\n【长期记忆】\n" + "\n".join(lines)
        if not block:
            return
        block = block[:900]
        try:
            request.system_prompt = (request.system_prompt or "") + block
        except Exception:
            pass

    # ---------- 工具 ----------
    @filter.llm_tool(name="remember_rule")
    async def remember_rule(self, event: AstrMessageEvent, text: str) -> str:
        """主人要求你改变行为时，用它把规则真的记下来。不要只说"我改了"。

        Args:
            text(string): 规则本身，20 字以内，用第二人称写
        """
        try:
            t = str(text).strip()[:60]
            if len(t) < 2:
                return "没内容"
            old = open(PREFS, encoding="utf-8").read() if os.path.exists(PREFS) else ""
            if t in old:
                return "这条已经有了"
            with open(PREFS, "a", encoding="utf-8") as f:
                f.write(f"- {t}　<!-- {datetime.now().strftime('%m-%d %H:%M')} -->\n")
            logger.info(f"[memory_notes] 写入规则：{t}")
            return f"记下了：{t}"
        except Exception as e:
            return f"失败：{str(e)[:40]}"

    @filter.llm_tool(name="recall_memory")
    async def recall_memory(self, event: AstrMessageEvent, keyword: str) -> str:
        """按关键词查自己的记忆，包括来源和时间。主人问"你记得吗""这事从哪知道的"时用。

        Args:
            keyword(string): 关键词
        """
        items = load_all()
        qs = tokens(keyword)
        hits = []
        for it in items:
            ms = tokens(str(it.get("text", "")) + " " + str(it.get("quote", "")))
            if qs & ms:
                hits.append(it)
        if not hits:
            return "没找到相关的记忆。"
        lines = []
        for it in hits[:6]:
            src = it.get("source") or it.get("created", "")
            q = f"　原话：“{it.get('quote')}”" if it.get("quote") else ""
            lines.append(f"- {it.get('text')}　[{src}]{q}")
        return "我记着的：\n" + "\n".join(lines)

    @filter.llm_tool(name="why_i_think")
    async def why_i_think(self, event: AstrMessageEvent, keyword: str = "") -> str:
        """查自己当时是怎么想的（思考记录），主人问"你为什么这么想"时用。

        Args:
            keyword(string): 关键词，留空就看最近几条
        """
        try:
            lines = open(REASON, encoding="utf-8").read().strip().splitlines()[-20:]
            rows = [json.loads(l) for l in lines if l.strip()]
        except Exception:
            return "没有思考记录。"
        if keyword:
            rows = [r for r in rows if keyword in r.get("think", "")]
        if not rows:
            return "没找到相关的思考。"
        return "我当时想过：\n" + "\n".join(
            f"- {r.get('t')}：{r.get('think','')[:120]}" for r in rows[-5:])

    # ---------- 提取 ----------
    @filter.after_message_sent()
    async def extract(self, event: AstrMessageEvent) -> None:
        try:
            user = REMINDER.sub("", event.message_str or "").strip()
            if len(user) < 4:
                return
            reply = ""
            try:
                result = event.get_result()
                if result and getattr(result, "chain", None):
                    reply = " ".join(str(getattr(c, "text", "")) for c in result.chain if getattr(c, "text", None))
            except Exception:
                pass

            prov = await self._prov()
            if prov is None:
                return

            items = load_all()
            existing = "\n".join(
                f"{i} | {it.get('type','?')} | {it.get('text','')}" for i, it in enumerate(items[-25:])
            ) or "（空）"
            offset = max(0, len(items) - 25)

            resp = await asyncio.wait_for(
                prov.text_chat(
                    prompt=PROMPT.format(existing=existing, u=user[:200], a=(reply or "")[:200]),
                    system_prompt="你是记忆管理器，只输出 JSON 数组。", contexts=[]),
                timeout=40,
            )
            if _log_usage:
                _log_usage("memory", resp)
            raw = (getattr(resp, "completion_text", "") or "").strip()
            i = raw.find("[")
            if i < 0:
                return
            try:
                ops, _ = json.JSONDecoder().raw_decode(raw[i:])
            except Exception:
                j = raw.rfind("]")
                if j <= i:
                    return
                ops = json.loads(raw[i:j + 1])
            if not isinstance(ops, list) or not ops:
                return

            added = changed = removed = 0
            for op in ops[:3]:
                if not isinstance(op, dict):
                    continue
                kind = str(op.get("op") or "add").lower()
                text = str(op.get("text") or "").strip()
                if kind == "add" and text:
                    if any(text == x.get("text") for x in items):
                        continue
                    items.append({
                        "strength": 1.0,
                        "layer": str(op.get("layer") or "fact"),
                        "quote": str(op.get("quote") or "")[:60],
                        "source": datetime.now().strftime("%F %H:%M"),
                        "type": str(op.get("type") or "其他"),
                        "topic": str(op.get("topic") or "")[:6],
                        "when": str(op.get("when") or "")[:20],
                        "text": text,
                        "ts": time.time(),
                        "created": datetime.now().strftime("%F %H:%M"),
                    })
                    added += 1
                    if str(op.get("type") or "") == "rule":
                        _sync_rule_to_prefs(text)
                elif kind == "feeling":
                    try:
                        dm = float(op.get("mood") or 0)
                        db = float(op.get("bond") or 0)
                        mp = f"{_ROOT}/data/plugins/mood/data/mood.json"
                        bp = f"{_ROOT}/data/plugins/bond/data/bond.json"
                        if dm:
                            m = json.load(open(mp, encoding="utf-8")) if os.path.exists(mp) else {"value": 60}
                            m["value"] = max(0, min(100, float(m.get("value", 60)) + dm * 4))
                            m["updated"] = time.time()
                            json.dump(m, open(mp, "w", encoding="utf-8"), ensure_ascii=False)
                        if db:
                            b = json.load(open(bp, encoding="utf-8")) if os.path.exists(bp) else {"affection": 50}
                            b["affection"] = max(0, min(100, float(b.get("affection", 50)) + db))
                            b["updated"] = time.time()
                            json.dump(b, open(bp, "w", encoding="utf-8"), ensure_ascii=False)
                    except Exception:
                        pass
                elif kind == "rule" and text:
                    try:
                        old_rules = open(PREFS, encoding="utf-8").read() if os.path.exists(PREFS) else ""
                        if text not in old_rules:
                            with open(PREFS, "a", encoding="utf-8") as f:
                                f.write(f"- {text}　<!-- {datetime.now().strftime('%m-%d %H:%M')} -->\n")
                            added += 1
                    except Exception:
                        pass
                elif kind == "update" and text:
                    real = op.get("id")
                    if isinstance(real, int):
                        real += offset
                        if 0 <= real < len(items):
                            items[real]["text"] = text
                            items[real]["ts"] = time.time()
                            changed += 1
                elif kind == "delete":
                    real = op.get("id")
                    if isinstance(real, int):
                        real += offset
                        if 0 <= real < len(items):
                            items.pop(real)
                            removed += 1

            if added or changed or removed:
                if len(items) > 200:
                    items = items[-200:]
                save_all(items)
                build_overview()
                logger.info(f"[memory_notes] +{added} ~{changed} -{removed}")
        except Exception as e:
            logger.info(f"[memory_notes] 提取失败: {str(e)[:60]}")
