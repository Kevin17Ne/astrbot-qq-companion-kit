import asyncio
import json
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import re
import time
from datetime import datetime

import aiohttp

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")
os.makedirs(DATA, exist_ok=True)
CACHE = os.path.join(DATA, "seen.json")

FEEDS = {
    "少数派": "https://sspai.com/feed",
    "阮一峰": "https://www.ruanyifeng.com/blog/atom.xml",
    "知乎日报": "https://rsshub.app/zhihu/daily",
    "v2ex": "https://www.v2ex.com/index.xml",
    "36氪": "https://36kr.com/feed",
    "机核": "https://www.gcores.com/rss",
}


def load_seen():
    try:
        return json.load(open(CACHE, encoding="utf-8"))
    except Exception:
        return {}


def save_seen(d):
    json.dump(d, open(CACHE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def _load(path, name):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


_BILI = None


def _bili():
    global _BILI
    if _BILI is None:
        _BILI = _load(f"{_ROOT}/data/plugins/bili/main.py", "dsh_bili_helper")
    return _BILI


def bili_comments(keyword: str = "", bvid: str = "", limit: int = 8) -> str:
    b = _bili()
    sess = b._session()
    if not bvid:
        res = b.bili_search(keyword or "热门", "video", 1)
        m = re.search(r"/video/(BV[\w]+)", res)
        if not m:
            return "没搜到相关视频"
        bvid = m.group(1)
    try:
        r = sess.get("https://api.bilibili.com/x/web-interface/view",
                     params={"bvid": bvid}, timeout=15).json()
        if r.get("code") != 0:
            return f"拿不到视频信息：{r.get('message')}"
        aid = r["data"]["aid"]
        title = r["data"].get("title", "")
        owner = (r["data"].get("owner") or {}).get("name", "")
    except Exception as e:
        return f"视频信息失败：{str(e)[:40]}"

    try:
        j = sess.get("https://api.bilibili.com/x/v2/reply",
                     params={"type": 1, "oid": aid, "pn": 1,
                             "ps": max(5, min(limit, 20)), "sort": 1},
                     timeout=15).json()
    except Exception as e:
        return f"评论失败：{str(e)[:40]}"
    if j.get("code") != 0:
        return f"评论取不到：{j.get('message')}"

    replies = (j.get("data") or {}).get("replies") or []
    if not replies:
        return f"《{title}》暂时没评论"
    out = [f"《{title}》UP主 {owner} 的热门评论："]
    for c in replies[:limit]:
        msg = re.sub(r"\s+", " ", c["content"]["message"])[:70]
        out.append(f"- {c['member']['uname']}（赞{c.get('like')}）：{msg}")
    return "\n".join(out)


def read_feed(name: str, limit: int = 6) -> str:
    url = FEEDS.get(name)
    if not url:
        cand = [k for k in FEEDS if name and (name in k or k in name)]
        if not cand:
            return f"没有这个源。我有：{'、'.join(FEEDS)}"
        url = FEEDS[cand[0]]

    async def _fetch():
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20)) as s:
            async with s.get(url, headers={"User-Agent": "Mozilla/5.0"}) as r:
                return await r.text()

    try:
        xml = asyncio.run(_fetch())
    except Exception as e:
        return f"拉取失败：{str(e)[:40]}"

    items = re.findall(r"<item>(.*?)</item>|<entry>(.*?)</entry>", xml, re.S)
    seen = load_seen()
    out, fresh = [], []
    for a, b2 in items:
        seg = a or b2
        t = re.search(r"<title[^>]*>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</title>", seg, re.S)
        l = re.search(r"<link[^>]*href=\"([^\"]+)\"", seg) or re.search(r"<link>(.*?)</link>", seg)
        title = re.sub(r"<[^>]+>", "", t.group(1)).strip() if t else ""
        link = l.group(1).strip() if l else ""
        if title:
            out.append(f"- {title[:60]}")
            if link and link not in seen:
                fresh.append({"title": title[:80], "url": link, "t": time.time()})
        if len(out) >= limit:
            break
    if not out:
        return "这个源暂时没内容"
    for f in fresh:
        seen[f["url"]] = f["t"]
    save_seen(seen)
    head = f"{name} 最近 {len(out)} 条：\n" + "\n".join(out)
    if fresh:
        head += f"\n\n（其中 {len(fresh)} 条是新的）"
    return head


@register("community", "dsh", "逛社区：B站评论区、RSS 源", "1.0.0")
class Community(Star):
    def __init__(self, context: Context):
        super().__init__(context)

    @filter.llm_tool(name="bili_comments")
    async def bili_comments_tool(self, event: AstrMessageEvent,
                                 keyword: str = "", bvid: str = "") -> str:
        """看 B 站视频的热门评论。想知道大家怎么看某件事、某个视频时用。

        Args:
            keyword(string): 搜什么视频（给了 bvid 就留空）
            bvid(string): 视频号，如 BV1xx
        """
        res = await asyncio.to_thread(bili_comments, str(keyword)[:30], str(bvid)[:20], 8)
        logger.info(f"[community] B站评论 {keyword or bvid} → {len(res)} 字")
        return res

    @filter.llm_tool(name="read_feed")
    async def read_feed_tool(self, event: AstrMessageEvent, source: str = "少数派") -> str:
        """读订阅源的最新文章标题。想看看最近科技圈在聊什么时用。

        Args:
            source(string): 源名字，可选 少数派/阮一峰/36氪/机核/v2ex/知乎日报
        """
        res = await asyncio.to_thread(read_feed, str(source)[:10], 6)
        logger.info(f"[community] 读源 {source} → {len(res)} 字")
        return res
