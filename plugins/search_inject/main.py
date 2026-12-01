import os
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import asyncio
import json
import re

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

import sys as _sys
_sys.path.insert(0, f"{_ROOT}/data/plugins/_shared")
try:
    from judge import judge_once as _judge_once
except Exception:
    _judge_once = None

RECENCY_RE = re.compile(r"(最新|最近|今天|昨天|这周|本月|现在|更新|新赛季|动态|新闻|消息)")
GAME_RE = re.compile(r"(更新|赛季|补丁|加强|削弱|版本|patch|season|update)", re.I)
CAP_RE = re.compile(r"(能不能|会不会|你能|你会|你可以|可以吗|能上网|会上网|会搜索|能搜索|会联网|能联网|联网吗|上网吗|会查吗|能查吗)")
LEAD_RE = re.compile(r"^(我想知道|我想了解|帮我看看|帮我查|帮我搜|告诉我|麻烦|请问|你|帮我)\s*")
VERB_RE = re.compile(r"^(查一下|查查|查一查|查|搜一下|搜搜|搜下|搜索|看看|看下|了解一下|一下|下)\s*")

JUDGE = """主人说了：{text}

请判断：这句话要不要上网查一下才能答好？
要查的：问现在/最近的事、问你不确定的事实或数据、需要最新消息
不用查的：闲聊、情绪、问候、你本来就知道的常识
只输出 true 或 false。"""

SEARCH_INTENT = re.compile(
    r"(查一?下|查查|查找|搜索|搜一?下|搜搜|搜下|帮我查|帮我搜|帮我找|找一下|找找|"
    r"上网|最新|最近|今天.*(新闻|消息|发生|出了|热搜)|"
    r"(新闻|热搜|热点).*(说|讲|是啥|有啥|是什么)|"
    r"有没有.*(新闻|消息|更新)|网上.*(说|提到)|是什么版本)"
)

QUERY_PROMPT = """用户想知道：{q}

请给出 2 条搜索关键词，用来在网上找到能回答这个问题的资料。
要求：
- 具体，带上对象、版本或年份、想要的答案类型
- 一条中文，一条可以换成英文（如果是游戏/技术类）
- 不要原句照搬，不要口语
只输出 JSON 数组：["查询1", "查询2"]"""

GRADE_PROMPT = """用户的问题：{q}

我搜到的资料：
{mat}

请判断：这些资料里有没有能回答问题的内容？
- 有 → enough=true
- 没有或全是无关的 → enough=false，并给一条更好的搜索词

只输出 JSON：{{"enough":true或false,"better_query":"更好的搜索词","summary":"哪些资料有用"}}"""


def _provider(ctx):
    return ctx


def clean_query(text: str) -> str:
    parts = [p.strip() for p in re.split(r"[，,。！!？?~；;]", text) if p.strip()]
    kept = [p for p in parts if not CAP_RE.search(p)] or parts
    q = " ".join(kept).strip()
    for _ in range(2):
        q = LEAD_RE.sub("", q)
    for _ in range(2):
        q = VERB_RE.sub("", q)
    q = q.strip(" 　，,。！!？?~")
    return (q if len(q) >= 2 else text.strip())[:60]



ONEBOT = "http://127.0.0.1:3000"


SLOW_AFTER = 25.0


async def _slow_ack(event) -> None:
    """查得久了才说一句，快的就不打扰。"""
    try:
        await asyncio.sleep(SLOW_AFTER)
    except asyncio.CancelledError:
        return
    await _quick_say(event, "等我一下")


async def _quick_say(event, text: str) -> None:
    """绕过流水线，直接让 QQ 先回一句。"""
    import aiohttp

    try:
        origin = event.unified_msg_origin or ""
        tail = origin.split(":")[-1]
        if not tail.isdigit():
            return
        payload = None
        if "GroupMessage" in origin:
            gid = origin.split(":")[-1]
            payload = ("send_group_msg", {"group_id": int(gid), "message": text})
        elif "FriendMessage" in origin:
            uid = origin.split(":")[-1]
            payload = ("send_private_msg", {"user_id": int(uid), "message": text})
        if not payload:
            return
        async with aiohttp.ClientSession() as sess:
            async with sess.post(f"{ONEBOT}/{payload[0]}", json=payload[1], timeout=8) as r:
                await r.json()
        logger.info(f"[search_inject] 已先回一句：{text}")
    except Exception as e:
        logger.info(f"[search_inject] 预告失败: {str(e)[:60]}")




async def firecrawl_search(query: str, limit: int = 6, freshness: str | None = None):
    """免密钥的 Firecrawl 搜索，商业索引，质量比网页爬取高。"""
    import aiohttp

    body = {"query": query, "limit": max(1, min(limit, 8))}
    if freshness in ("week", "month", "year"):
        body["tbs"] = {"week": "qdr:w", "month": "qdr:m", "year": "qdr:y"}[freshness]
    try:
        async with aiohttp.ClientSession() as s:
            async with s.post(
                "https://api.firecrawl.dev/v1/search",
                json=body,
                timeout=aiohttp.ClientTimeout(total=30),
            ) as r:
                if r.status != 200:
                    return []
                d = await r.json()
    except Exception:
        return []
    out = []
    for it in (d.get("data") or []):
        if not isinstance(it, dict):
            continue
        url = it.get("url") or ""
        if not url:
            continue
        out.append({
            "title": it.get("title") or "",
            "url": url,
            "snippet": (it.get("description") or it.get("markdown") or "")[:300],
        })
    return out


@register("search_inject", "dsh", "搜→判断够不够→不够换问法再搜，资料够了再交给模型", "2.0.0")
class SearchInject(Star):
    def __init__(self, context: Context):
        super().__init__(context)

    async def _prov(self):
        try:
            return await self.context.get_using_provider_async()
        except Exception:
            try:
                return self.context.get_using_provider()
            except Exception:
                return None

    async def _llm_json(self, prov, prompt, sys_prompt, timeout=45):
        try:
            resp = await asyncio.wait_for(
                prov.text_chat(prompt=prompt, system_prompt=sys_prompt, contexts=[]),
                timeout=timeout,
            )
        except Exception as ex:
            logger.info(f"[search_inject] 模型调用异常: {type(ex).__name__} {str(ex)[:80]}")
            return None
        raw = (getattr(resp, "completion_text", "") or "").strip()
        try:
            i_arr = raw.find("[")
            i_obj = raw.find("{")
            starts = [x for x in (i_arr, i_obj) if x >= 0]
            if not starts:
                logger.info("[search_inject] 模型没返回 JSON")
                return None
            i = min(starts)
            if raw[i] == "[":
                j = raw.rfind("]")
            else:
                j = raw.rfind("}")
            if j <= i:
                return None
            return json.loads(raw[i:j + 1])
        except Exception as ex:
            logger.info(f"[search_inject] JSON 解析失败: {str(ex)[:60]}")
            return None

    async def _search(self, queries, freshness=None):
        from search_mcp.aggregator import aggregate_search

        kw = {}
        if freshness:
            kw["freshness"] = freshness

        async def run(qlist, engines):
            got = []
            for q in qlist:
                if not q:
                    continue
                try:
                    res = await asyncio.wait_for(
                        aggregate_search(q, engines=engines, max_results=5, use_cache=False, **kw),
                        timeout=30,
                    )
                except Exception as e:
                    logger.info(f"[search_inject] {engines} 搜索失败: {str(e)[:40]}")
                    continue
                got.extend((res.get("results") if isinstance(res, dict) else res) or [])
            return got

        seen, items = set(), []

        def add(rows):
            for r in rows:
                url = str(r.get("url") if isinstance(r, dict) else getattr(r, "url", ""))
                if url and url not in seen:
                    seen.add(url)
                    items.append(r)

        for q in queries:
            add(await firecrawl_search(q, 5, freshness))
        if items:
            logger.info(f"[search_inject] Firecrawl 命中 {len(items)} 条")
        if not items:
            logger.info("[search_inject] Firecrawl 空，退回网页搜索")
            add(await run(queries, ["bing", "duckduckgo", "anysearch"]))
        if not items:
            logger.info("[search_inject] 全空，最后一试")
            add(await run(queries[:1], ["bing"]))
        return items

    async def _read(self, items, want=3):
        from search_mcp.fetcher import fetch_page

        urls = []
        for r in items[:8]:
            url = str(r.get("url") if isinstance(r, dict) else getattr(r, "url", ""))
            if not url or re.search(r"^https?://[^/]+/?$", url):
                continue
            urls.append(url)
            if len(urls) >= want + 2:
                break

        async def one(url):
            try:
                page = await asyncio.wait_for(fetch_page(url, render="http"), timeout=12)
                body = (getattr(page, "content", "") or "").strip()
                if len(body) < 300:
                    return None
                title = getattr(page, "title", "") or ""
                return f"《{title}》{url}\n{body[:1000]}"
            except Exception:
                return None

        got = await asyncio.gather(*[one(u) for u in urls], return_exceptions=True)
        return [g for g in got if isinstance(g, str)][:want]

    def _lines(self, items, n=5):
        lines = []
        for i, r in enumerate(items[:n], 1):
            title = r.get("title") if isinstance(r, dict) else getattr(r, "title", "")
            url = r.get("url") if isinstance(r, dict) else getattr(r, "url", "")
            lines.append(f"{i}. {title}\n   {url}")
        return "\n".join(lines)

    @filter.on_llm_request()
    async def inject(self, event: AstrMessageEvent, request) -> None:
        try:
            await self._inject_inner(event, request)
        except Exception as e:
            logger.warning(f"[search_inject] 查询异常，跳过注入: {str(e)[:80]}")

    async def _inject_inner(self, event: AstrMessageEvent, request) -> None:
        text = (event.message_str or "").strip()
        if not text or len(text) < 4:
            return
        if getattr(event, "_dsh_search_injected", False):
            return
        setattr(event, "_dsh_search_injected", True)

        prov0 = await self._prov()
        if prov0 is None:
            return
        res = None
        if _judge_once is not None:
            try:
                res = await _judge_once(event, prov0, text)
            except Exception:
                res = None
        if res is not None:
            if not res.get("need_search"):
                logger.info(f"[search_inject] 判断不用查：{text[:24]}")
                return
        else:
            try:
                r = await asyncio.wait_for(
                    prov0.text_chat(prompt=JUDGE.format(text=text[:200]),
                                    system_prompt="你是判断器，只输出 true 或 false。", contexts=[]),
                    timeout=20,
                )
                ans = (getattr(r, "completion_text", "") or "").strip().lower()
                if not ("true" in ans or ans.startswith("是")):
                    return
            except Exception:
                return

        base = clean_query(text)

        ack_task = None
        try:
            ack_task = asyncio.create_task(_slow_ack(event))
        except Exception:
            pass

        prov = await self._prov()
        if prov is None:
            return

        freshness = None
        if RECENCY_RE.search(base):
            freshness = "week" if re.search(r"(今天|昨天|这周)", base) else "month"

        parts = []

        # 游戏类先看 Steam 官方公告
        if GAME_RE.search(base):
            sb = await self._steam(base)
            if sb:
                parts.append("【Steam 官方公告】\n" + sb)

        queries = [base]
        plan = await self._llm_json(prov, QUERY_PROMPT.format(q=base), "你是搜索词生成器，只输出 JSON 数组。")
        if isinstance(plan, list):
            queries = [q for q in plan if isinstance(q, str) and q.strip()][:3] or queries
        logger.info(f"[search_inject] 查询组: {queries}")

        items = await self._search(queries, freshness)
        docs = await self._read(items, 3)

        # 判断够不够，不够再搜一轮
        if items or docs:
            mat = "\n\n".join(docs)[:2500] if docs else self._lines(items)
            verdict = await self._llm_json(
                prov, GRADE_PROMPT.format(q=text, mat=mat), "你是检索结果评估器，只输出 JSON。"
            )
            if isinstance(verdict, dict) and not verdict.get("enough"):
                better = (verdict.get("better_query") or "").strip()
                logger.info(f"[search_inject] 资料不足，改搜: {better!r}")
                if better:
                    extra = await self._search([better], freshness)
                    items = items + [x for x in extra if x not in items]
                    docs = docs + await self._read(extra, 2)

        if items:
            parts.append("【搜索结果】\n" + self._lines(items))
        if docs:
            parts.append("【页面正文】\n" + "\n\n".join(docs)[:3000])

        if not parts:
            return

        block = (
            "\n\n【系统：这是你刚刚联网查到的资料，直接用它回答。"
            "不要再搜、也不要说自己不能上网。资料不足就直说不足。】\n"
            + "\n\n".join(parts)
        )
        try:
            request.system_prompt = (request.system_prompt or "") + block
        except Exception:
            pass
        if ack_task and not ack_task.done():
            ack_task.cancel()
        logger.info(f"[search_inject] 注入完成：{len(parts)} 段，正文 {len(docs)} 篇")

    async def _steam(self, query):
        import aiohttp
        from datetime import datetime
        from search_mcp.aggregator import aggregate_search

        cand = re.split(r"[，,。！!？?\s]+", query)[0][:24]
        if not cand:
            return None
        try:
            r = await asyncio.wait_for(
                aggregate_search(f"site:store.steampowered.com {cand}", max_results=6,
                                 engines=["bing"], use_cache=False),
                timeout=30,
            )
            items = (r.get("results") if isinstance(r, dict) else r) or []
            appid = None
            for it in items:
                url = str(it.get("url") if isinstance(it, dict) else getattr(it, "url", ""))
                m = re.search(r"/app/(\d+)", url)
                if m:
                    appid = m.group(1)
                    break
            if not appid:
                return None
            async with aiohttp.ClientSession() as sess:
                async with sess.get(
                    "https://api.steampowered.com/ISteamNews/GetNewsForApp/v2/",
                    params={"appid": appid, "count": 3, "maxlength": 900},
                    timeout=aiohttp.ClientTimeout(total=15),
                ) as resp:
                    d = await resp.json()
        except Exception as e:
            logger.info(f"[search_inject] Steam 跳过: {str(e)[:50]}")
            return None
        news = (d.get("appnews") or {}).get("newsitems") or []
        if not news:
            return None
        out = [f"appid {appid}："]
        for it in news[:3]:
            day = datetime.fromtimestamp(it.get("date") or 0).strftime("%m-%d")
            title = (it.get("title") or "").strip()
            body = re.sub(r"\[.*?\]", "", (it.get("contents") or "").replace("\r", "")).strip()
            out.append(f"[{day}] {title}\n{body[:700]}")
        return "\n".join(out)
