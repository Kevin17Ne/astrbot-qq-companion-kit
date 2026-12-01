import asyncio
import re

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

RECENCY_RE = re.compile(r"(最新|最近|今天|昨天|这周|本月|现在|更新|新赛季|动态|新闻|消息)")


BILI_RE = re.compile(r"(bilibili|B站|b站|哔哩哔哩|哔哩)")


def rewrite_query(q: str) -> str:
    """提到 B 站时改写为站内搜索，能拿到专栏文章。"""
    if BILI_RE.search(q):
        core = BILI_RE.sub("", q).strip()
        core = re.sub(r"^(上|里|里面|的)+", "", core).strip()
        if core:
            return f"site:bilibili.com {core}"
    return q


GAME_INTENT = re.compile(r"(更新|赛季|补丁|加强|削弱|版本|patch|season|update)", re.I)


async def resolve_appid(name: str):
    """靠搜索引擎找 Steam appid（商店接口在机房不通）。"""
    import re as _re
    from search_mcp.aggregator import aggregate_search

    try:
        r = await asyncio.wait_for(
            aggregate_search(
                f"site:store.steampowered.com {name}",
                max_results=6,
                engines=["bing"],
                use_cache=False,
            ),
            timeout=30,
        )
    except Exception:
        return None
    items = r.get("results") if isinstance(r, dict) else r
    for it in items or []:
        url = str(it.get("url") if isinstance(it, dict) else getattr(it, "url", ""))
        m = _re.search(r"/app/(\d+)", url)
        if m:
            return m.group(1)
    return None


async def steam_lookup(query: str):
    """认游戏名 → 查 appid → 拉 Steam 官方公告。"""
    import aiohttp
    from datetime import datetime

    cand = re.split(r"[，,。！!？?\s]+", query)[0][:24]
    appid = cand if cand.isdigit() else await resolve_appid(cand)
    if not appid:
        return None, None

    try:
        async with aiohttp.ClientSession() as sess:
            async with sess.get(
                "https://api.steampowered.com/ISteamNews/GetNewsForApp/v2/",
                params={"appid": appid, "count": 3, "maxlength": 900},
                timeout=aiohttp.ClientTimeout(total=15),
            ) as r:
                n = await r.json()
    except Exception:
        return None, None

    news = (n.get("appnews") or {}).get("newsitems") or []
    if not news:
        return None, None
    out = [f"《{cand}》Steam 官方公告（appid {appid}）："]
    for it in news[:3]:
        day = datetime.fromtimestamp(it.get("date") or 0).strftime("%m-%d")
        title = (it.get("title") or "").strip()
        body = re.sub(r"\[.*?\]", "", (it.get("contents") or "").replace("\r", "")).strip()
        out.append("[%s] %s\n%s" % (day, title, body[:700]))
    return cand, "\n".join(out)


PRIMARY_ENGINES = ["firecrawl", "keenable", "youcom", "serpbase"]
FALLBACK_ENGINES = ["bing", "duckduckgo", "anysearch"]


def pick_engines(q: str) -> list:
    """优先用免密钥商业搜索，失败再退回网页爬取。"""
    return list(PRIMARY_ENGINES)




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


@register("web_search_tool", "dsh", "联网搜索工具（免费，多引擎）", "1.2.0")
class WebSearchTool(Star):
    def __init__(self, context: Context):
        super().__init__(context)

    @filter.llm_tool(name="web_search")
    async def web_search(self, event: AstrMessageEvent = None, query: str = "") -> str:
        """联网搜索，查你不确定或可能过时的信息。搜索花时间和钱，只在需要时用。

        Args:
            query(string): 搜索关键词，写具体一点，可以带上“最新”“2026”这类限定
        """
        try:
            from search_mcp.aggregator import aggregate_search
        except Exception as e:
            logger.error(f"[web_search] 搜索库不可用: {e}")
            return "搜索功能不可用。"

        steam_block = None
        if GAME_INTENT.search(query):
            try:
                _name, steam_block = await steam_lookup(query)
            except Exception:
                steam_block = None

        kwargs = {}
        if RECENCY_RE.search(query):
            kwargs["freshness"] = "week" if re.search(r"(今天|昨天|这周)", query) else "month"

        engines = pick_engines(query)

        async def run(engs):
            try:
                r = await asyncio.wait_for(
                    aggregate_search(
                        query,
                        engines=engs,
                        max_results=6,
                        use_cache=not bool(RECENCY_RE.search(query) or GAME_INTENT.search(query)),
                        **kwargs,
                    ),
                    timeout=30,
                )
                return (r.get("results") if isinstance(r, dict) else r) or []
            except Exception as e:
                logger.warning(f"[web_search] {engs} 失败: {str(e)[:50]}")
                return []

        results = await firecrawl_search(query, 6, kwargs.get("freshness"))
        if results:
            logger.info(f"[web_search] Firecrawl 命中 {len(results)} 条")
        else:
            logger.info("[web_search] Firecrawl 空，退回网页搜索")
            results = await run(FALLBACK_ENGINES)

        items = results
        if not items:
            return "没有搜到相关内容。"

        lines = []
        for i, r in enumerate(items[:6], 1):
            if isinstance(r, dict):
                title = r.get("title") or ""
                url = r.get("url") or ""
                snip = (r.get("snippet") or r.get("lead_snippet") or "").strip().replace("\n", " ")
                date = r.get("date") or r.get("published") or ""
            else:
                title = getattr(r, "title", "")
                url = getattr(r, "url", "")
                snip = (getattr(r, "snippet", "") or "").strip().replace("\n", " ")
                date = getattr(r, "date", "") or ""
            snip = snip[:150]
            prefix = f"[{date}] " if date else ""
            lines.append(f"{i}. {prefix}{title}\n   {url}\n   {snip}")

        logger.info(f"[web_search] 查询「{query}」命中 {len(items)} 条")
        body = "搜索结果：\n" + "\n".join(lines)
        if steam_block:
            logger.info("[web_search] 已附加 Steam 官方公告")
            return "【官方公告优先】\n" + steam_block + "\n\n【网页搜索】\n" + body
        return body


    @filter.llm_tool(name="web_fetch")
    async def web_fetch(self, event: AstrMessageEvent = None, url: str = "") -> str:
        """打开一个网页，读取正文内容。搜索结果里看到可能有用的链接时，用它读具体内容再回答。

        Args:
            url(string): 完整网址，必须以 http 开头
        """
        if not str(url).startswith("http"):
            return "网址不对。"
        try:
            from search_mcp.fetcher import fetch_page
        except Exception as e:
            return f"抓取模块不可用：{e}"

        try:
            r = await asyncio.wait_for(fetch_page(url, render="http"), timeout=40)
        except asyncio.TimeoutError:
            return "打开网页超时了。"
        except Exception as e:
            return f"打不开这个页面：{str(e)[:120]}"

        body = (getattr(r, "content", "") or "").strip()
        if not body:
            return "这个页面没有可读的正文（可能需要登录或是视频页）。"
        title = getattr(r, "title", "") or ""
        date = getattr(r, "published_date", "") or ""
        head = (f"《{title}》" + (f"（{date}）" if date else "") + "\n") if title else ""
        logger.info(f"[web_fetch] 读取 {url[:60]} 正文 {len(body)} 字")
        return head + body[:2500]


    @filter.llm_tool(name="steam_news")
    async def steam_news(self, event: AstrMessageEvent = None, game: str = "") -> str:
        """查 Steam 游戏的官方更新公告（补丁说明原文）。问某游戏最近更新了什么、加强了谁、改了什么时优先用它，比网页搜索准。

        Args:
            game(string): 游戏名或 Steam appid，例如 apex / 彩虹六号 / 1172470
        """
        import aiohttp
        from datetime import datetime

        g = str(game or "").strip()
        if not g:
            return "要查哪个游戏？"

        appid = g if g.isdigit() else await resolve_appid(g)
        if not appid:
            return f"没找到「{g}」的 Steam 页面。"
        async with aiohttp.ClientSession() as sess:
            try:
                async with sess.get(
                    "https://api.steampowered.com/ISteamNews/GetNewsForApp/v2/",
                    params={"appid": appid, "count": 5, "maxlength": 1200},
                    timeout=aiohttp.ClientTimeout(total=20),
                ) as r:
                    d = await r.json()
            except Exception as e:
                return f"拉取公告失败：{str(e)[:80]}"

        news = (d.get("appnews") or {}).get("newsitems") or []
        if not news:
            return f"《{g}》没有公开的更新公告。"

        out = [f"《{g}》最近的官方公告（Steam）："]
        for it in news[:5]:
            ts = it.get("date") or 0
            day = datetime.fromtimestamp(ts).strftime("%m-%d") if ts else "?"
            title = (it.get("title") or "").strip()
            body = (it.get("contents") or "").replace("\r", "").strip()
            body = re.sub(r"\[.*?\]", "", body)
            out.append(f"\n[{day}] {title}\n{body[:900]}")
        logger.info(f"[steam_news] 《{g}》返回 {len(news)} 条")
        return "\n".join(out)
