import asyncio
import hashlib
import re
import time
import urllib.parse

import requests

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36"
MIXIN = [46,47,18,2,53,8,23,32,15,50,10,31,58,3,45,35,27,43,5,49,33,9,42,19,29,28,14,39,12,38,41,13,37,48,7,16,24,55,40,61,26,17,0,1,60,51,30,4,22,25,54,21,56,59,6,63,57,62,11,36,20,34,44,52]
TAG = re.compile(r"</?em[^>]*>")


def _session():
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Referer": "https://www.bilibili.com/"})
    try:
        j = s.get("https://api.bilibili.com/x/frontend/finger/spi", timeout=10).json()
        s.cookies.set("buvid3", j["data"]["b_3"], domain=".bilibili.com")
        s.cookies.set("buvid4", j["data"]["b_4"], domain=".bilibili.com")
    except Exception:
        pass
    return s


def _keys(s):
    try:
        d = s.get("https://api.bilibili.com/x/web-interface/nav", timeout=10).json()
        wbi = d.get("data", {}).get("wbi_img", {})
        img = wbi.get("img_url", "").rsplit("/", 1)[-1].split(".")[0]
        sub = wbi.get("sub_url", "").rsplit("/", 1)[-1].split(".")[0]
        return img, sub
    except Exception:
        return "", ""


def _sign(params, img, sub):
    raw = img + sub
    key = "".join(raw[i] for i in MIXIN)[:32]
    params["wts"] = int(time.time())
    q = urllib.parse.urlencode(sorted(params.items()))
    params["w_rid"] = hashlib.md5((q + key).encode()).hexdigest()
    return params


def bili_search(keyword: str, kind: str = "video", limit: int = 6) -> str:
    s = _session()
    img, sub = _keys(s)
    if not img or not sub:
        return "B站接口暂时取不到签名"
    params = _sign({"search_type": kind, "keyword": keyword, "page": 1}, img, sub)
    try:
        r = s.get("https://api.bilibili.com/x/web-interface/search/type",
                  params=params, timeout=15)
        j = r.json()
    except Exception as e:
        return f"B站搜索失败：{str(e)[:50]}"
    if j.get("code") != 0:
        return f"B站返回错误：{j.get('message') or j.get('code')}"
    items = (j.get("data") or {}).get("result") or []
    if not items:
        return "B站没搜到"
    out = []
    for it in items[:limit]:
        title = TAG.sub("", str(it.get("title") or ""))
        if kind == "video":
            url = f"https://www.bilibili.com/video/{it.get('bvid')}"
            extra = f"播放{it.get('play')} 弹幕{it.get('video_review')} 时长{it.get('duration')}"
        else:
            url = f"https://www.bilibili.com/read/cv{it.get('id')}"
            extra = f"阅读{it.get('view')}"
        out.append(f"- {title}\n  {url}（{extra}，作者 {it.get('author') or it.get('name')}）")
    return "B站搜索结果：\n" + "\n".join(out)


@register("bili", "dsh", "B站搜索：视频和专栏", "1.0.0")
class Bili(Star):
    def __init__(self, context: Context):
        super().__init__(context)

    @filter.llm_tool(name="bili_search")
    async def bili_search_tool(self, event: AstrMessageEvent, keyword: str, kind: str = "video") -> str:
        """搜 B 站。查游戏攻略、番剧、UP 主、二次元相关内容时用，比通用搜索更准。

        Args:
            keyword(string): 关键词
            kind(string): video 搜视频（默认），article 搜专栏文章
        """
        kind = "article" if str(kind).lower().startswith("art") else "video"
        res = await asyncio.to_thread(bili_search, str(keyword)[:40], kind)
        logger.info(f"[bili] 搜索 {keyword[:20]} -> {res[:40]}")
        return res
