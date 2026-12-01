import os
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sqlite3
import time
from datetime import datetime

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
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



TARGET_GROUP_ID = str(cfg("group_id", "0"))
WATCH_DB = f"{_ROOT}/data/plugins/group_watchdog/data/watch.db"


def _rows(limit: int, keyword: str, hours: int):
    if not os.path.exists(WATCH_DB):
        return []
    conn = sqlite3.connect(WATCH_DB)
    sql = "SELECT sender_name, text, ts, reply_to FROM messages WHERE group_id=?"
    args = [TARGET_GROUP_ID]
    if hours > 0:
        sql += " AND ts >= ?"
        args.append(time.time() - hours * 3600)
    if keyword:
        sql += " AND text LIKE ?"
        args.append(f"%{keyword}%")
    sql += " ORDER BY id DESC LIMIT ?"
    args.append(limit)
    rows = conn.execute(sql, args).fetchall()
    conn.close()
    return list(reversed(rows))


@register("group_read", "dsh", "让机器人能查到群里的聊天记录", "1.0.0")
class GroupRead(Star):
    def __init__(self, context: Context):
        super().__init__(context)

    @filter.llm_tool(name="group_recent")
    async def group_recent(
        self, event: AstrMessageEvent, limit: int = 15, keyword: str = "", hours: int = 24
    ) -> str:
        """查看群聊最近的聊天记录。当用户问“群里刚才在聊什么”“今天谁找过我”“他们提到过X吗”时使用。

        Args:
            limit(number): 返回多少条，默认 15，最多 50
            keyword(string): 只看包含这个词的消息，留空表示不过滤
            hours(number): 只看最近多少小时内的，默认 24
        """
        try:
            limit = max(1, min(int(limit or 15), 50))
        except Exception:
            limit = 15
        try:
            hours = max(0, min(int(hours or 24), 720))
        except Exception:
            hours = 24

        rows = _rows(limit, (keyword or "").strip(), hours)
        if not rows:
            return "没有找到符合条件的群聊记录。"

        lines = []
        for row in rows:
            name, text, ts = row[0], row[1], row[2]
            reply_to = row[3] if len(row) > 3 else None
            t = datetime.fromtimestamp(ts).strftime("%m-%d %H:%M")
            who = f"{name}（回复{reply_to}）" if reply_to else name
            lines.append(f"[{t}] {who}: {text[:120]}")
        logger.info(f"[group_read] 返回 {len(rows)} 条群记录")
        return "最近的群聊记录：\n" + "\n".join(lines)
