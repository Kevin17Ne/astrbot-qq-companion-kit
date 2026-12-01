"""统一配置：所有个人相关的东西都在 settings.json 里。

用户只需要改这一份文件，插件全部自动适配。
"""
import json
import os

BASE = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(BASE, "settings.json")

DEFAULTS = {
    "owner_qq": "",            # 你的 QQ 号（必填）
    "owner_aliases": [],       # 你的群昵称/别名（可选，多个）
    "bot_qq": "",              # 机器人小号 QQ（必填）
    "group_id": "",            # 要观察的群号（可选）
    "school_city": "",         # 上学所在城市（可选）
    "home_city": "",           # 家在的城市（可选）
    "report_time": "21:30",    # 每日简报时间
    "eval_weekday": 6,         # 人格评测：0=周一 … 6=周日
    "eval_hour": 20,           # 人格评测时间（小时）
}

_cache = None


def _load():
    global _cache
    if _cache is not None:
        return _cache
    data = dict(DEFAULTS)
    try:
        if os.path.exists(FILE):
            data.update(json.load(open(FILE, encoding="utf-8")))
    except Exception:
        pass
    _cache = data
    return data


def cfg(key, default=None):
    """取配置。没填就返回 default（或内置默认）。"""
    v = _load().get(key)
    if v in (None, ""):
        return default if default is not None else DEFAULTS.get(key)
    return v


def need(key):
    """必填项，缺了就给出清晰提示。"""
    v = _load().get(key)
    if not v:
        raise RuntimeError(
            f"配置缺失：{key}。请编辑 plugins/_shared/settings.json 填上后再启动。"
        )
    return v
