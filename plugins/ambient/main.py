import asyncio
import json
import os
import time
from datetime import datetime

import aiohttp

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register
import os as _os
import sys as _sys
_sys.path.insert(0, _os.path.join(_os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))), "_shared"))
try:
    from settings import cfg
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
STATE = os.path.join(DATA, "state.json")

SCHOOL_CITY = str(cfg("school_city", ""))
HOME_CITY = str(cfg("home_city", ""))
COORDS = dict(cfg("city_coords", {}) or {})
CITY_CODE = dict(cfg("city_codes", {}) or {})
FETCH_HOURS = 4

CODE = {0: "晴", 1: "多云", 2: "多云", 3: "阴", 45: "雾", 48: "雾",
        51: "毛毛雨", 53: "小雨", 55: "中雨", 61: "小雨", 63: "中雨", 65: "大雨",
        71: "小雪", 73: "中雪", 75: "大雪", 80: "阵雨", 81: "阵雨", 82: "暴雨",
        95: "雷阵雨", 96: "雷阵雨", 99: "雷暴"}


def _configured() -> bool:
    return bool(SCHOOL_CITY and HOME_CITY)


def current_city() -> str:
    """按日期判断在学校还是在家。"""
    if not _configured():
        return ""
    now = datetime.now()
    md = (now.month, now.day)
    summer = (7, 1) <= md <= (8, 31)
    winter = md >= (1, 15) and md <= (2, 20)
    winter2 = md >= (12, 20)
    return HOME_CITY if (summer or winter or winter2) else SCHOOL_CITY


def load_state():
    try:
        return json.load(open(STATE, encoding="utf-8"))
    except Exception:
        return {}


def save_state(d):
    json.dump(d, open(STATE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


import re as _re


async def fetch_cma(city: str):
    """中国天气网（中国气象局数据），国内更准。"""
    code = CITY_CODE.get(city)
    if not code:
        return None
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=20)) as s:
            async with s.get(f"https://www.weather.com.cn/weather/{code}.shtml",
                             headers={"User-Agent": "Mozilla/5.0"}) as r:
                html = await r.text()
    except Exception as e:
        logger.info(f"[ambient] CMA 失败: {str(e)[:40]}")
        return None

    days = []
    for m in _re.finditer(r"<h1>([^<]+)</h1>(.{0,500})", html, _re.S):
        title, seg = m.group(1), m.group(2)
        if "日" not in title or "月" in title:
            continue
        wea = _re.search(r'class="wea"[^>]*>([^<]+)<', seg)
        hi = _re.search(r"<span>(-?\d+)℃?</span>", seg)
        lo = _re.search(r"/<i>(-?\d+)℃?</i>", seg)
        cur = _re.search(r'<p class="tem">\s*<i>(-?\d+)℃?</i>', seg)
        days.append({
            "title": title,
            "wea": (wea.group(1) if wea else "").strip(),
            "high": int(hi.group(1)) if hi else None,
            "low": int(lo.group(1)) if lo else None,
            "cur": int(cur.group(1)) if cur else None,
        })
    if not days:
        return None

    # 今天的块如果只有当前温度（夜里页面会这样），就顺延到下一天
    idx = 0
    for i, d in enumerate(days):
        if "今天" in d["title"]:
            idx = i
            break
    if days[idx]["high"] is None:
        nxt = [d for d in days[idx + 1:] if d["high"] is not None]
        if not nxt:
            return None
        today = nxt[0]
        tomo = nxt[1] if len(nxt) > 1 else {}
    else:
        today = days[idx]
        tomo = days[idx + 1] if len(days) > idx + 1 else {}

    return {
        "city": city,
        "src": "cma",
        "now_w": today["wea"],
        "now_t": today.get("cur"),
        "today_w": today["wea"],
        "today_min": today["low"],
        "today_max": today["high"],
        "today_rain": None,
        "tomo_w": tomo.get("wea"),
        "tomo_min": tomo.get("low"),
        "tomo_max": tomo.get("high"),
        "tomo_rain": None,
        "ts": time.time(),
    }


async def fetch_weather(city: str):
    lat, lon = COORDS.get(city, (None, None))
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as s:
            if lat is None:
                async with s.get("https://geocoding-api.open-meteo.com/v1/search",
                                 params={"name": city, "count": 5, "language": "zh"}) as r:
                    g = await r.json()
                res = (g.get("results") or [])
                if not res:
                    return None
                best = max(res, key=lambda x: (x.get("population") or 0))
                lat, lon = best["latitude"], best["longitude"]
            async with s.get("https://api.open-meteo.com/v1/forecast",
                             params={"latitude": lat, "longitude": lon,
                                     "current": "temperature_2m,weather_code",
                                     "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code",
                                     "timezone": "Asia/Shanghai", "forecast_days": 2}) as r:
                d = await r.json()
    except Exception as e:
        logger.info(f"[ambient] 天气失败: {str(e)[:40]}")
        return None
    cur = d.get("current") or {}
    daily = d.get("daily") or {}
    def idx(k, i):
        arr = daily.get(k) or []
        return arr[i] if len(arr) > i else None
    return {
        "city": city,
        "now_t": cur.get("temperature_2m"),
        "now_w": CODE.get(cur.get("weather_code"), "?"),
        "today_min": idx("temperature_2m_min", 0),
        "today_max": idx("temperature_2m_max", 0),
        "today_rain": idx("precipitation_probability_max", 0),
        "today_w": CODE.get(idx("weather_code", 0), "?"),
        "tomo_min": idx("temperature_2m_min", 1),
        "tomo_max": idx("temperature_2m_max", 1),
        "tomo_rain": idx("precipitation_probability_max", 1),
        "tomo_w": CODE.get(idx("weather_code", 1), "?"),
        "ts": time.time(),
    }


@register("ambient", "dsh", "潜意识知道他那边的天气，但不主动说", "1.0.0")
class Ambient(Star):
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
                await asyncio.sleep(900)
                if not _configured():
                    continue
                st = load_state()
                city = current_city()
                fresh = st.get("weather") or {}
                today = datetime.now().strftime("%F")
                same_day = fresh.get("day") == today
                if (same_day and fresh.get("city") == city
                        and time.time() - fresh.get("ts", 0) < FETCH_HOURS * 3600):
                    continue
                w = await fetch_cma(city) or await fetch_weather(city)
                if w:
                    w["day"] = datetime.now().strftime("%F")
                    st["weather"] = w
                    save_state(st)
                    logger.info(f"[ambient] 更新 {city} 天气：{w['now_w']} {w['now_t']}℃")
            except asyncio.CancelledError:
                return
            except Exception as e:
                logger.info(f"[ambient] 循环异常: {str(e)[:50]}")

    @filter.on_llm_request()
    async def inject(self, event: AstrMessageEvent, request) -> None:
        if not _configured():
            return
        st = load_state()
        w = st.get("weather") or {}
        city = current_city()
        if w.get("city") != city:
            w = {}
        where = "学校" if city == SCHOOL_CITY else "家里"
        if not w:
            line = f"他现在应该在{city}（{where}）。"
        else:
            bits = []
            if w.get("now_t") is not None:
                bits.append("现在" + str(w.get("now_w") or "") + " " + str(w.get("now_t")) + "℃")
            if w.get("today_max") is not None and w.get("today_min") is not None:
                bits.append("今天" + str(w.get("today_w") or "") + "最高 " + str(w.get("today_max")) + "℃、最低 " + str(w.get("today_min")) + "℃")
            if w.get("tomo_max") is not None and w.get("tomo_min") is not None:
                bits.append("明天" + str(w.get("tomo_w") or "") + "最高 " + str(w.get("tomo_max")) + "℃、最低 " + str(w.get("tomo_min")) + "℃")
            if w.get("today_rain") is not None:
                bits.append("今天降雨概率 " + str(w.get("today_rain")) + "%")
            line = f"他现在应该在{city}（{where}）。" + "；".join(bits) + "。"
        logger.info(f"[ambient] 背景注入：{line[:60]}")
        try:
            request.system_prompt = (
                (request.system_prompt or "")
                + "\n\n【你心里知道的背景】" + line
                + "别主动说出来，除非他提到天气、冷热、下雨、出门。他直接问就正常答。"
            )
        except Exception:
            pass
