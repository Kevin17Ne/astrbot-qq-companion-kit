import asyncio
import json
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



TIMEOUT = aiohttp.ClientTimeout(total=15)
FIXED = dict(cfg("city_coords_named", {}) or {})
CITY_CODE = dict(cfg("city_codes", {}) or {})


@register("daily_tools", "dsh", "实用工具：天气、时间、汇率", "1.0.0")
class DailyTools(Star):
    def __init__(self, context: Context):
        super().__init__(context)

    @filter.llm_tool(name="get_weather")
    async def get_weather(self, event: AstrMessageEvent, city: str) -> str:
        """查天气。主人问天气、要不要带伞、穿什么时用。

        Args:
            city(string): 城市名，中文即可
        """
        fixed = FIXED.get(city)
        if fixed:
            lat, lon, name = fixed
        else:
            lat = lon = None
        code = CITY_CODE.get(city)
        if code:
            import re as _re
            try:
                async with aiohttp.ClientSession(timeout=TIMEOUT) as s:
                    async with s.get(f"https://www.weather.com.cn/weather/{code}.shtml",
                                     headers={"User-Agent": "Mozilla/5.0"}) as r:
                        html = await r.text()
                blocks = _re.findall(r'<li class="sky[^"]*">(.*?)</li>', html, _re.S)
                out = []
                for i, b in enumerate(blocks[:2]):
                    wea = _re.search(r'class="wea"[^>]*>([^<]+)<', b)
                    tem = _re.search(r'<span>(-?\d+)℃?</span>\s*/\s*<i>(-?\d+)℃?</i>', b)
                    if not tem:
                        continue
                    tag = "今天" if i == 0 else "明天"
                    out.append(f"{tag} {wea.group(1) if wea else ''} {tem.group(2)}~{tem.group(1)}℃")
                if out:
                    return f"{FIXED[city][2]}：" + "；".join(out)
            except Exception:
                pass

        try:
            async with aiohttp.ClientSession(timeout=TIMEOUT) as s:
                if lat is None:
                    async with s.get("https://geocoding-api.open-meteo.com/v1/search",
                                     params={"name": city, "count": 8, "language": "zh"}) as r:
                        g = await r.json()
                    res = [x for x in (g.get("results") or []) if x.get("country_code") == "CN"] or (g.get("results") or [])
                    if not res:
                        return f"没找到{city}这个地方。"
                    best = max(res, key=lambda x: (x.get("population") or 0))
                    lat, lon = best["latitude"], best["longitude"]
                    prov = best.get("admin1") or ""
                    name = (prov + best.get("name", city)) if prov else (best.get("name") or city)
                async with s.get("https://api.open-meteo.com/v1/forecast",
                                 params={"latitude": lat, "longitude": lon,
                                         "current": "temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m",
                                         "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                                         "timezone": "Asia/Shanghai", "forecast_days": 3}) as r:
                    d = await r.json()
        except Exception as e:
            return f"查天气失败：{str(e)[:50]}"

        code_map = {0: "晴", 1: "多云", 2: "多云", 3: "阴", 45: "雾", 48: "雾凇",
                    51: "毛毛雨", 53: "小雨", 55: "中雨", 61: "小雨", 63: "中雨", 65: "大雨",
                    71: "小雪", 73: "中雪", 75: "大雪", 80: "阵雨", 81: "阵雨", 82: "暴雨",
                    95: "雷阵雨", 96: "雷阵雨", 99: "雷暴"}

        def wc(c):
            return code_map.get(c, f"天气代码{c}")

        cur = d.get("current") or {}
        out = [f"{name} 现在 {wc(cur.get('weather_code'))}，{cur.get('temperature_2m')}°C，"
               f"湿度 {cur.get('relative_humidity_2m')}%"]
        daily = d.get("daily") or {}
        for i, day in enumerate((daily.get("time") or [])[:3]):
            tmax = (daily.get("temperature_2m_max") or [None] * 3)[i]
            tmin = (daily.get("temperature_2m_min") or [None] * 3)[i]
            rain = (daily.get("precipitation_probability_max") or [None] * 3)[i]
            w = (daily.get("weather_code") or [None] * 3)[i]
            tag = "今天" if i == 0 else ("明天" if i == 1 else "后天")
            out.append(f"{tag} {wc(w)} {tmin}~{tmax}°C 降雨概率 {rain}%")
        return "\n".join(out)

    @filter.llm_tool(name="get_time")
    async def get_time(self, event: AstrMessageEvent, city: str = "") -> str:
        """查现在几点。主人问时间、或者你想知道现在什么时候时用。

        Args:
            city(string): 城市，可留空（默认北京时间）
        """
        now = datetime.now()
        week = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"][now.weekday()]
        return f"北京时间 {now.strftime('%Y-%m-%d %H:%M')} {week}"

    @filter.llm_tool(name="get_fx")
    async def get_fx(self, event: AstrMessageEvent, base: str = "USD", target: str = "CNY") -> str:
        """查汇率。

        Args:
            base(string): 源货币代码，如 USD
            target(string): 目标货币，如 CNY
        """
        try:
            async with aiohttp.ClientSession(timeout=TIMEOUT) as s:
                async with s.get("https://api.frankfurter.app/latest",
                                 params={"from": base.upper(), "to": target.upper()}) as r:
                    d = await r.json()
            rate = (d.get("rates") or {}).get(target.upper())
            if rate is None:
                return "查不到这个货币对"
            return f"1 {base.upper()} = {rate} {target.upper()}（{d.get('date')}）"
        except Exception as e:
            return f"查汇率失败：{str(e)[:40]}"
