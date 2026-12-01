import asyncio
import json
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import time
from datetime import datetime

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")
os.makedirs(DATA, exist_ok=True)
FILE = os.path.join(DATA, "threads.json")
TRACE = f"{_ROOT}/data/plugins/trace/data/trace.log"
CHECK = 1200

JUDGE = """主人最近跟你聊了这些：
{lines}

请判断：里面有没有"没聊完、他还想继续说"的事？
（比如他说"等我想想""明天再说""回头告诉你"，或者情绪还没收住就走了）

如果有，用一个短句写出那件事（10 字内）；没有就输出"无"。
只输出那一句，不要解释。"""


def _load():
    try:
        return json.load(open(FILE, encoding="utf-8"))
    except Exception:
        return {}


def _save(d):
    json.dump(d, open(FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def recent(n=8):
    out = []
    try:
        for line in open(TRACE, encoding="utf-8").read().strip().splitlines()[-n * 2:]:
            try:
                d = json.loads(line)
            except Exception:
                continue
            i, o = str(d.get("in") or "").strip(), str(d.get("out") or "").strip()
            if i:
                out.append(f"他：{i[:40]}")
            if o:
                out.append(f"你：{o[:30]}")
    except Exception:
        pass
    return out[-n:]


@register("topic_thread", "dsh", "没聊完的事，隔天她能接着问", "1.0.0")
class TopicThread(Star):
    def __init__(self, context: Context):
        super().__init__(context)
        self._task = None

    async def initialize(self):
        self._task = asyncio.create_task(self._loop())
        logger.info("[topic] 未聊完话题跟踪已启动")

    async def terminate(self):
        if self._task:
            self._task.cancel()

    async def _loop(self):
        while True:
            try:
                await asyncio.sleep(CHECK)
                await self._check()
            except asyncio.CancelledError:
                return
            except Exception as e:
                logger.info(f"[topic] 循环异常: {str(e)[:40]}")

    async def _check(self):
        d = _load()
        if time.time() - float(d.get("_last", 0)) < 3 * 3600:
            return
        d["_last"] = time.time()
        _save(d)

        prov = None
        try:
            prov = await self.context.get_using_provider_async()
        except Exception:
            pass
        if prov is None:
            return
        lines = recent(8)
        if len(lines) < 4:
            return
        try:
            r = await asyncio.wait_for(
                prov.text_chat(prompt=JUDGE.format(lines="\n".join(lines)),
                               system_prompt="只输出一句话或'无'。", contexts=[]),
                timeout=30,
            )
            t = (getattr(r, "completion_text", "") or "").strip().splitlines()[0][:12]
        except Exception:
            return
        if not t or "无" == t or len(t) < 2:
            return
        if t in d:
            return
        d[t] = {"due": time.time() + 8 * 3600, "made": datetime.now().strftime("%m-%d %H:%M")}
        _save(d)
        logger.info(f"[topic] 记下没聊完的事：{t}")

    @filter.on_llm_request()
    async def inject(self, event: AstrMessageEvent, request) -> None:
        try:
            d = _load()
            now = time.time()
            due = [k for k, v in d.items() if not str(k).startswith("_") and float(v.get("due", 0)) <= now]
            if not due:
                return
            request.system_prompt = (
                (request.system_prompt or "")
                + "\n\n【之前没聊完的事】\n"
                + "\n".join(f"- {x}" for x in due[:2])
                + "\n（他自己提起来就接上；他没提，你可以顺口问一句，不用刻意）"
            )
            for k in due[:2]:
                d[k]["due"] = now + 72 * 3600
            _save(d)
        except Exception:
            pass
