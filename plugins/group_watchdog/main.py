import asyncio
import json
import os
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import re
import sqlite3
import time

import aiohttp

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



TARGET_USER_ID = str(need("owner_qq"))
TARGET_GROUP_ID = str(cfg("group_id", "0"))
ALIASES = list(cfg("owner_aliases", [])) or []
ONEBOT_HTTP = "http://127.0.0.1:3000"
ALERT_COOLDOWN = 15 * 60
MAX_ALERTS_PER_HOUR = 6

REPLY_PAT = re.compile(r"^(回他|回复他|回：|回:|在群里说|告诉群里|帮我回)\s*(.*)$", re.S)
BOT_ID = str(need("bot_qq"))
ASK_WINDOW = 4 * 3600
YES_WORDS = ("对", "对的", "正确", "没错", "准")
NO_WORDS = ("不对", "错了", "误判", "不准")

BASE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE, "data")
os.makedirs(DATA_DIR, exist_ok=True)
DB = os.path.join(DATA_DIR, "watch.db")
FEEDBACK = os.path.join(DATA_DIR, "feedback.json")
NOTICE_STATE = os.path.join(DATA_DIR, "notice.json")
LEARN_FILE = os.path.join(DATA_DIR, "learn.json")
NOTICE_LOG = os.path.join(DATA_DIR, "notices.jsonl")
WATCH_STATE = os.path.join(DATA_DIR, "watch_on.json")
CONTACTS = os.path.join(DATA_DIR, "contacts.json")


def load_contacts():
    try:
        return json.load(open(CONTACTS, encoding="utf-8"))
    except Exception:
        return {}


def save_contacts(d):
    try:
        json.dump(d, open(CONTACTS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    except Exception:
        pass
NOISE_PAT = re.compile(r"(不用告诉我|别提醒|别喊我|别叫我|太吵|烦死|没必要|这种不用|不重要|别打断|少说)")
GOOD_PAT = re.compile(r"(有用|谢谢|记得告诉|对，就是|不错|继续|可以多告诉|及时)")


def load_fb():
    try:
        return json.load(open(FEEDBACK, encoding="utf-8"))
    except Exception:
        return {"ok": 0, "bad": 0}


def save_fb(fb):
    json.dump(fb, open(FEEDBACK, "w", encoding="utf-8"), ensure_ascii=False)


def _db():
    conn = sqlite3.connect(DB, timeout=10)
    conn.execute(
        """CREATE TABLE IF NOT EXISTS messages(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            group_id TEXT, sender_id TEXT, sender_name TEXT,
            text TEXT, ts REAL, msg_id TEXT)"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS alerts(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sender_id TEXT, digest TEXT, ts REAL, msg_id TEXT, text TEXT)"""
    )
    for tbl, col in (("messages", "msg_id"), ("messages", "reply_to"), ("alerts", "msg_id"), ("alerts", "text")):
        cols = [r[1] for r in conn.execute(f"PRAGMA table_info({tbl})")]
        if col not in cols:
            conn.execute(f"ALTER TABLE {tbl} ADD COLUMN {col} TEXT")
    return conn


@register("group_watchdog", "dsh", "盯群 + 代回 + 在群里说话", "1.4.0")
class Watchdog(Star):
    def __init__(self, context: Context):
        super().__init__(context)
        conn = _db()
        conn.commit()
        conn.close()

    # ---------- 基础 ----------
    async def _post(self, endpoint, payload):
        try:
            async with aiohttp.ClientSession() as s:
                async with s.post(f"{ONEBOT_HTTP}/{endpoint}", json=payload, timeout=10) as r:
                    return await r.json()
        except Exception as e:
            logger.error(f"[group_watchdog] {endpoint} 失败: {str(e)[:60]}")
            return None

    async def _dm(self, text: str):
        try:
            uid = int(TARGET_USER_ID)
        except ValueError:
            uid = TARGET_USER_ID
        await self._post("send_private_msg", {"user_id": uid, "message": text})

    async def _say_group(self, segs: list):
        return await self._post("send_group_msg", {"group_id": int(TARGET_GROUP_ID), "message": segs})

    def _recent(self, conn, limit=8):
        rows = conn.execute(
            "SELECT sender_name, text FROM messages WHERE group_id=? ORDER BY id DESC LIMIT ?",
            (TARGET_GROUP_ID, limit),
        ).fetchall()
        return list(reversed(rows))

    # ---------- 消息解析 ----------
    @staticmethod
    def _segs_text(segs, depth=0) -> str:
        if depth > 3 or not isinstance(segs, list):
            return ""
        out = []
        for seg in segs:
            if not isinstance(seg, dict):
                continue
            t, d = seg.get("type"), (seg.get("data") or {})
            if t == "text":
                out.append(str(d.get("text") or ""))
            elif t == "at":
                out.append("@" + str(d.get("qq") or ""))
            elif t == "image":
                out.append("[图片]")
            elif t == "video":
                name = str(d.get("file") or "").strip()
                out.append(f"[视频 {name}]" if name else "[视频]")
            elif t in ("record", "voice"):
                out.append("[语音]")
            elif t in ("face", "mface"):
                out.append("[表情]")
            elif t == "file":
                out.append("[文件]")
            elif t in ("json", "xml", "ark"):
                out.append("[卡片消息]")
            elif t == "forward":
                inner = d.get("content")
                got = False
                if isinstance(inner, list):
                    for node in inner:
                        if not isinstance(node, dict):
                            continue
                        name = (node.get("sender") or {}).get("nickname") or ""
                        body = Watchdog._segs_text(node.get("message") or node.get("content"), depth + 1).strip()
                        if body:
                            out.append(f"{name}：{body}" if name else body)
                            got = True
                if not got:
                    out.append("[合并聊天记录]")
        return " ".join(x for x in out if x)

    async def _quoted_text(self, reply_id: str) -> str:
        try:
            d = await self._post("get_msg", {"message_id": reply_id})
            segs = ((d or {}).get("data") or {}).get("message") or []
            txt = re.sub(r"\s+", " ", self._segs_text(segs)).strip()
            return txt[:200]
        except Exception as e:
            logger.info(f"[group_watchdog] 取引用失败: {str(e)[:50]}")
            return ""

    @staticmethod
    def _mime(data: bytes) -> str:
        if data[:3] == b"\xff\xd8\xff":
            return "image/jpeg"
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            return "image/png"
        if data[:6] in (b"GIF87a", b"GIF89a"):
            return "image/gif"
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            return "image/webp"
        return "image/jpeg"

    @staticmethod
    def _img_refs(event):
        refs = []
        try:
            for comp in event.get_messages():
                if "image" not in comp.__class__.__name__.lower():
                    continue
                for attr in ("url", "file", "path"):
                    v = getattr(comp, attr, None)
                    if isinstance(v, str) and v:
                        refs.append(v)
                        break
        except Exception:
            pass
        return refs[:2]

    async def _describe_image(self, ref: str) -> str:
        """下载群图并让模型看一眼，返回一句话描述。"""
        import base64
        import json as _json

        logger.info(f"[group_watchdog] 群图引用={str(ref)[:70]}")
        data = None
        try:
            if ref.startswith("/") and os.path.exists(ref):
                data = open(ref, "rb").read()
            else:
                async with aiohttp.ClientSession() as s:
                    async with s.get(ref, timeout=aiohttp.ClientTimeout(total=15)) as r:
                        if r.status == 200:
                            data = await r.read()
        except Exception:
            return ""
        if not data or len(data) > 8 * 1024 * 1024:
            return ""

        cfg = f"{_ROOT}/data/cmd_config.json"
        try:
            d = _json.load(open(cfg, encoding="utf-8-sig"))
            key = base = None
            for s0 in d.get("provider_sources", []):
                if s0.get("key"):
                    key, base = s0["key"][0], s0["api_base"]
                    break
            if not key:
                return ""
            body = {
                "model": "deepseek-flash",
                "messages": [{"role": "user", "content": [
                    {"type": "text", "text": "用一句话描述这张图，12 字以内，只输出描述。"},
                    {"type": "image_url", "image_url": {"url": f"data:{self._mime(data)};base64," + base64.b64encode(data).decode()}},
                ]}],
                "max_tokens": 80,
                "thinking": {"type": "disabled"},
            }
            async with aiohttp.ClientSession() as s:
                async with s.post(f"{base.rstrip('/')}/chat/completions",
                                  headers={"Authorization": f"Bearer {key}"},
                                  json=body, timeout=aiohttp.ClientTimeout(total=40)) as r:
                    j = await r.json()
            return (j["choices"][0]["message"].get("content") or "").strip()[:40]
        except Exception as e:
            logger.info(f"[group_watchdog] 看图失败: {str(e)[:50]}")
            return ""

    # ---------- 有人回话提醒 ----------
    @staticmethod
    def _learn():
        try:
            d = json.load(open(LEARN_FILE, encoding="utf-8"))
        except Exception:
            d = {}
        d.setdefault("quiet_keywords", {})
        d.setdefault("kind_score", {})
        d.setdefault("useful", 0)
        d.setdefault("noisy", 0)
        now = time.time()
        # 关键词 7 天后失效
        d["quiet_keywords"] = {
            k: v for k, v in d["quiet_keywords"].items()
            if isinstance(v, dict) and now - v.get("ts", 0) < 7 * 86400
        }
        return d

    @staticmethod
    def _save_learn(d):
        try:
            json.dump(d, open(LEARN_FILE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        except Exception:
            pass

    def _should_quiet(self, kind: str, text: str) -> bool:
        d = self._learn()
        if kind == "at":
            return False
        for kw, info in d.get("quiet_keywords", {}).items():
            if kw and kw in text:
                return True
        sc = d.get("kind_score", {}).get(kind, {})
        noisy = sc.get("noisy", 0)
        useful = sc.get("useful", 0)
        if noisy >= 3 and noisy >= useful * 2:
            return True
        return False

    async def _learn_feedback(self, text: str) -> bool:
        """根据主人的反馈调整提醒策略。返回 True 表示这条是反馈。"""
        noisy = bool(NOISE_PAT.search(text))
        useful = bool(GOOD_PAT.search(text))
        if not noisy and not useful:
            return False

        d = self._learn()
        recent = []
        try:
            lines = open(NOTICE_LOG, encoding="utf-8").read().strip().splitlines()[-8:]
            recent = [json.loads(l) for l in lines if l.strip()]
        except Exception:
            pass

        for it in recent[-4:]:
            kind = it.get("kind", "other")
            sc = d["kind_score"].setdefault(kind, {"noisy": 0, "useful": 0})
            if noisy:
                sc["noisy"] = sc.get("noisy", 0) + 1
            if useful:
                sc["useful"] = sc.get("useful", 0) + 1

        if noisy:
            d["noisy"] = d.get("noisy", 0) + 1
            topics = await self._topic_words([it.get("text", "") for it in recent[-4:]])
            for t in topics:
                d["quiet_keywords"][t] = {"ts": time.time()}
            self._save_learn(d)
            await self._dm("好，这类以后不喊你了")
            logger.info(f"[group_watchdog] 学习：安静关键词={topics}")
            return True

        if useful:
            d["useful"] = d.get("useful", 0) + 1
            self._save_learn(d)
            await self._dm("好，这类继续告诉你")
            return True
        return False

    async def _topic_words(self, texts):
        """从被嫌吵的提醒里抽出主题词。"""
        joined = " / ".join(t for t in texts if t)[:300]
        try:
            prov = None
            try:
                prov = await self.context.get_using_provider_async()
            except Exception:
                prov = None
            if prov is None:
                return []
            resp = await asyncio.wait_for(
                prov.text_chat(
                    prompt=f"这些是嫌吵的消息：\n{joined}\n\n"
                           "抽出 1-3 个能代表主题的名词或短语（2-4 字），只输出 JSON 数组。",
                    system_prompt="只输出 JSON 数组。",
                    contexts=[],
                ),
                timeout=30,
            )
            raw = (getattr(resp, "completion_text", "") or "").strip()
            i, j = raw.find("["), raw.rfind("]")
            if i < 0 or j <= i:
                return []
            arr = json.loads(raw[i:j + 1])
            return [str(x)[:6] for x in arr if isinstance(x, (str, int))][:3]
        except Exception:
            return []

    @staticmethod
    def _notice_state():
        try:
            return json.load(open(NOTICE_STATE, encoding="utf-8"))
        except Exception:
            return {}

    @staticmethod
    def _save_notice_state(st):
        try:
            json.dump(st, open(NOTICE_STATE, "w", encoding="utf-8"), ensure_ascii=False)
        except Exception:
            pass

    @staticmethod
    def _clean_ts(s: str) -> str:
        """去掉合并消息带的时间戳。"""
        t = re.sub(r"\[\d{1,2}:\d{2}(:\d{2})?\]\s*", "", str(s))
        return re.sub(r"\s+", " ", t).strip()

    @staticmethod
    def _display_name(sender_id: str, sender_name: str) -> str:
        c = load_contacts()
        info = c.get(sender_id) or {}
        nick = str(info.get("nick") or "").strip()
        if nick:
            return nick
        try:
            mem = f"{_ROOT}/data/plugins/memory_notes/data/memory.jsonl"
            for line in open(mem, encoding="utf-8").read().strip().splitlines()[-40:]:
                m = re.match(r"(.{1,8})[：:]\s*(.+)", json.loads(line).get("text", ""))
                if not m:
                    m = re.match(r"(.{1,8})就叫", json.loads(line).get("text", "")) and None
                    continue
                frag = re.sub(r"(那位|这位|那个|这个人)$", "", m.group(2)).strip()
                if frag and frag in sender_name:
                    return m.group(1)
        except Exception:
            pass
        return sender_name if len(sender_name) <= 10 else sender_name[:10] + "…"

    @staticmethod
    def _watching() -> bool:
        try:
            d = json.load(open(WATCH_STATE, encoding="utf-8"))
            return time.time() < float(d.get("until", 0))
        except Exception:
            return False

    async def _notice(self, kind: str, sender_name: str, text: str, extra: str = "", sender_id: str = ""):
        """统一提醒：@我 / 回复我 / 回复主人 / 回答我提的问题。"""
        if not self._watching():
            logger.info("[group_watchdog] 盯群已暂停，不提醒")
            return
        if self._should_quiet(kind, text):
            logger.info(f"[group_watchdog] 按学习结果跳过提醒：{kind}")
            return
        key = f"{kind}:{sender_name}:{text[:30]}"
        st = self._notice_state()
        now = time.time()
        if st.get("last_key") == key and now - st.get("last_ts", 0) < 120:
            return
        if now - st.get("last_ts", 0) < 20:
            return
        st["last_key"] = key
        st["last_ts"] = now
        self._save_notice_state(st)

        short = self._display_name(sender_id, sender_name)
        body = self._clean_ts(text)[:100]
        extra_l = self._clean_ts(extra or "")

        titles = {
            "at": "有人叫你",
            "reply_owner": "有人回你的消息",
            "reply_bot": "有人回你问的",
        }
        head = titles.get(kind, "有人回你")
        await self._dm(head)
        await asyncio.sleep(0.7)
        await self._dm(f"{short}：{body}")
        if kind == "at" and extra_l:
            await asyncio.sleep(0.7)
            await self._dm(extra_l[:60])
        if kind == "at":
            await asyncio.sleep(0.7)
            await self._dm("回他：内容")
        try:
            with open(NOTICE_LOG, "a", encoding="utf-8") as f:
                f.write(json.dumps({"ts": time.time(), "kind": kind,
                                    "text": text[:120], "from": sender_name},
                                   ensure_ascii=False) + "\n")
            lines = open(NOTICE_LOG, encoding="utf-8").read().strip().splitlines()
            if len(lines) > 300:
                open(NOTICE_LOG, "w", encoding="utf-8").write("\n".join(lines[-300:]) + "\n")
        except Exception:
            pass

    @staticmethod
    def _was_my_message(msg_id: str) -> bool:
        try:
            conn = _db()
            row = conn.execute(
                "SELECT 1 FROM messages WHERE sender_id='SELF' AND msg_id=? LIMIT 1", (str(msg_id),)
            ).fetchone()
            conn.close()
            return bool(row)
        except Exception:
            return False

    @staticmethod
    def _related(a: str, b: str) -> int:
        """粗略判断两句话是否相关：共有的汉字二元组数量。"""
        def grams(s):
            s = re.sub(r"[^\w\u4e00-\u9fff]", "", str(s))
            return {s[i:i + 2] for i in range(len(s) - 1)}
        return len(grams(a) & grams(b))

    async def _check_ask_followups(self, sender_name: str, text: str, sender_id: str = ""):
        """自己提过问、之后别人说话——把接话内容提醒给主人。"""
        try:
            conn = _db()
            ask = conn.execute(
                "SELECT ts, text FROM messages WHERE sender_id='SELF' AND ts > ? ORDER BY ts DESC LIMIT 1",
                (time.time() - ASK_WINDOW,),
            ).fetchone()
            conn.close()
            if not ask:
                return False
            ask_text = str(ask[1] or "")
            try:
                prov = None
                try:
                    prov = await self.context.get_using_provider_async()
                except Exception:
                    prov = None
                if prov is None:
                    return False
                prompt = (
                    f"你在群里问过：{ask_text[:80]}\n\n"
                    f"现在 {sender_name} 说：{text[:100]}\n\n"
                    "这条是不是在回答你刚才那个问题？只输出 true 或 false。"
                )
                r = await asyncio.wait_for(
                    prov.text_chat(prompt=prompt, system_prompt="只输出 true 或 false。", contexts=[]),
                    timeout=20,
                )
                ans = (getattr(r, "completion_text", "") or "").strip().lower()
                if not ("true" in ans or ans.startswith("是")):
                    logger.info(f"[group_watchdog] 判断不是在回答：{text[:24]}")
                    return False
            except Exception as e:
                logger.info(f"[group_watchdog] 追问判断失败: {str(e)[:40]}")
                return False
            await self._notice("reply_bot", sender_name, text, f"你问的是：{ask_text[:40]}", sender_id=sender_id)
            return True
        except Exception as e:
            logger.info(f"[group_watchdog] 追问检查失败: {str(e)[:50]}")
            return False

    # ---------- 群消息 ----------
    @filter.event_message_type(filter.EventMessageType.GROUP_MESSAGE)
    async def watch(self, event: AstrMessageEvent):
        gid = str(event.get_group_id() or "")
        if gid != TARGET_GROUP_ID:
            event.stop_event()
            return

        text = (event.message_str or "").strip()
        sender_id = str(event.get_sender_id() or "")
        sender_name = event.get_sender_name() or sender_id
        try:
            msg_id = str(event.message_obj.message_id)
        except Exception:
            msg_id = ""

        at_me = False
        reply_id = ""
        try:
            for comp in event.get_messages():
                qq = getattr(comp, "qq", None)
                if qq is not None and str(qq) == TARGET_USER_ID:
                    at_me = True
                rid = getattr(comp, "id", None)
                if rid and comp.__class__.__name__.lower().startswith("reply"):
                    reply_id = str(rid)
        except Exception:
            pass

        quoted_sender = ""
        quoted_name = ""
        if reply_id:
            try:
                qd = await self._post("get_msg", {"message_id": reply_id})
                qdata = (qd or {}).get("data") or {}
                quoted_sender = str(qdata.get("user_id") or "")
                _s = qdata.get("sender") or {}
                quoted_name = str(_s.get("card") or _s.get("nickname") or "")[:12]
                qt = re.sub(r"\s+", " ", self._segs_text(qdata.get("message") or [])).strip()
                if qt:
                    text = f"[引用：{qt[:200]}] {text}"
            except Exception as e:
                logger.info(f"[group_watchdog] 取引用失败: {str(e)[:40]}")

        img_refs = self._img_refs(event)
        if not text and img_refs:
            text = "[图片]"
        if not text:
            event.stop_event()
            return
        is_owner = sender_id == TARGET_USER_ID

        if img_refs and "[图片]" in text:
            descs = []
            for ref in img_refs:
                d = await self._describe_image(ref)
                if d:
                    descs.append(d)
            if descs:
                text = text.replace("[图片]", f"[图片：{'／'.join(descs)}]", 1)

        conn = _db()
        conn.execute(
            "INSERT INTO messages(group_id, sender_id, sender_name, text, ts, msg_id, reply_to) VALUES (?,?,?,?,?,?,?)",
            (gid, sender_id, sender_name, text, time.time(), msg_id, quoted_name),
        )
        conn.commit()
        conn.close()

        if is_owner:
            event.stop_event()
            return

        # 三种主动提醒：回复主人、回复自己、回答自己提的问题
        if quoted_sender == TARGET_USER_ID:
            await self._notice("reply_owner", sender_name, text[:150], sender_id=sender_id)
        elif quoted_sender == BOT_ID:
            if self._was_my_message(reply_id):
                await self._notice("reply_bot", sender_name, text[:150], sender_id=sender_id)
        elif not quoted_sender:
            await self._check_ask_followups(sender_name, text[:150], sender_id)


        conn = _db()
        digest = f"{sender_id}:{text[:40]}"
        now = time.time()
        dup = conn.execute(
            "SELECT 1 FROM alerts WHERE digest=? AND ts > ?", (digest, now - ALERT_COOLDOWN)
        ).fetchone()
        recent_cnt = conn.execute("SELECT count(*) FROM alerts WHERE ts > ?", (now - 3600,)).fetchone()[0]
        ctx_lines = self._recent(conn)
        conn.close()

        if dup or recent_cnt >= MAX_ALERTS_PER_HOUR:
            event.stop_event()
            return

        hint = "（这条@了主人）" if at_me else ""
        verdict = await self._judge(f"{text}{hint}", sender_name, ctx_lines)
        if not verdict or not verdict.get("asking"):
            event.stop_event()
            return

        short_name = sender_name if len(sender_name) <= 14 else sender_name[:14] + "…"
        quoted_line = ""
        mm = re.match(r"\[引用：(.*?)\]\s*(.*)$", text, re.S)
        if mm:
            qt = re.sub(r"\s+", " ", mm.group(1)).strip()
            quoted_line = f"\n引用：{qt[:80]}" + ("…" if len(qt) > 80 else "")
            body = mm.group(2).strip()
        else:
            body = text
        await self._notice("at", sender_name, body, quoted_line, sender_id=sender_id)

        conn = _db()
        conn.execute(
            "INSERT INTO alerts(sender_id, digest, ts, msg_id, text) VALUES (?,?,?,?,?)",
            (sender_id, digest, now, msg_id, text[:300]),
        )
        conn.commit()
        conn.close()
        logger.info(f"[group_watchdog] 已私信通知：{sender_name}")
        event.stop_event()

    async def _judge(self, target_text, target_name, context_lines):
        provider = None
        try:
            provider = await self.context.get_using_provider_async()
        except Exception:
            try:
                provider = self.context.get_using_provider()
            except Exception:
                provider = None
        if provider is None:
            return None
        fb = load_fb()
        ok_n, bad_n = fb.get("ok", 0), fb.get("bad", 0)
        calib = f"（历史校准：主人认可 {ok_n} 次，认为误判 {bad_n} 次）"
        if bad_n > ok_n:
            calib += "误判偏多，请更严格。"
        ctx_text = "\n".join(f"{n}: {t}" for n, t in context_lines)
        prompt = (
            f"QQ群最近聊天记录：\n{ctx_text}\n\n"
            f"现在 {target_name} 说：{target_text}\n\n"
            f"{calib}\n判断：这条消息是不是在找 {target_name}（QQ {TARGET_USER_ID}），需要他知道或回应？\n"
            "只是群里闲聊、说别人、调侃、@全体 → false\n"
            "明确@他、叫他名字、明显在对他说事、需要他答复 → true\n"
            "拿不准 → false\n"
            '只输出JSON：{"asking": true或false, "what": "一句话说清要他做什么"}'
        )
        try:
            resp = await asyncio.wait_for(
                provider.text_chat(prompt=prompt, system_prompt="你是严格的消息分类器，只输出 JSON。", contexts=[]),
                timeout=30,
            )
            raw = (getattr(resp, "completion_text", "") or "").strip()
            s, e = raw.find("{"), raw.rfind("}")
            return json.loads(raw[s:e + 1]) if s >= 0 and e >= 0 else None
        except Exception as ex:
            logger.error(f"[group_watchdog] 判定失败: {str(ex)[:60]}")
            return None

    # ---------- 在群里说话 ----------
    @filter.llm_tool(name="set_group_watch")
    async def set_group_watch(self, event: AstrMessageEvent, enable: bool) -> str:
        """开关"盯群提醒"。主人说自己在看群、不用你管了的时候关掉；说恢复时打开。

        Args:
            enable(boolean): true 打开提醒，false 关掉提醒（一直关，直到主人让你打开）
        """
        try:
            json.dump({"muted": not bool(enable)}, open(WATCH_STATE, "w", encoding="utf-8"))
            if enable:
                logger.info("[group_watchdog] 盯群已恢复")
                return "好，我继续帮你看着"
            logger.info("[group_watchdog] 盯群已关闭，直到主人让你打开")
            return "好，那我就不管群里了"
        except Exception as e:
            return f"设置失败：{str(e)[:50]}"

    @filter.llm_tool(name="group_say")
    async def group_say(self, event: AstrMessageEvent, text: str, mention_all: bool = False) -> str:
        """在目标群里说一句话。主人让你去群里问、去群里说、通知群里时用这个。

        Args:
            text(string): 要在群里发的内容，一两句话，别太长
            mention_all(boolean): 是否 @全体成员，只在需要通知所有人时为 true
        """
        body = str(text or "").strip()
        if not body:
            return "没内容就没发。"
        body = body[:200]

        if mention_all:
            segs = [{"type": "at", "data": {"qq": "all"}},
                    {"type": "text", "data": {"text": " " + body}}]
        else:
            segs = [{"type": "text", "data": {"text": body}}]

        d = await self._say_group(segs)
        if not d or d.get("status") != "ok":
            msg = (d or {}).get("message") or (d or {}).get("wording") or "未知原因"
            return f"发不出去：{msg}"

        mid = str(((d.get("data") or {}).get("message_id")) or "")
        conn = _db()
        conn.execute(
            "INSERT INTO messages(group_id, sender_id, sender_name, text, ts, msg_id) VALUES (?,?,?,?,?,?)",
            (TARGET_GROUP_ID, "SELF", "你", body, time.time(), mid),
        )
        conn.commit()
        conn.close()
        logger.info(f"[group_watchdog] 在群里说了：{body[:50]}")
        return f"已发到群里{'（@全体）' if mention_all else ''}：{body}"

    @filter.llm_tool(name="set_nickname")
    async def set_nickname(self, event: AstrMessageEvent, person: str, nickname: str) -> str:
        """给群里的某个人起个外号，以后提到他就用这个称呼。你自己决定叫他什么。

        Args:
            person(string): 那个人的群昵称或其中一段，用来找到他
            nickname(string): 你要叫的外号，2-4 个字
        """
        person = str(person or "").strip()
        nick = str(nickname or "").strip()[:8]
        if not person or not nick:
            return "名字没给全。"
        conn = _db()
        rows = conn.execute(
            "SELECT DISTINCT sender_id, sender_name FROM messages WHERE sender_name LIKE ? LIMIT 5",
            (f"%{person}%",),
        ).fetchall()
        conn.close()
        if not rows:
            return f"群里没找到叫「{person}」的人。"
        sid, name = rows[0]
        c = load_contacts()
        c[str(sid)] = {"name": name, "nick": nick}
        save_contacts(c)
        logger.info(f"[group_watchdog] 记住了外号：{name} → {nick}")
        return f"记住了，以后叫他{nick}"

    # ---------- 代回 ----------
    @staticmethod
    def _reported(body: str) -> str:
        t = body.strip().lstrip("：: 　").strip()
        for lead in ("他说", "她说"):
            if t.startswith(lead):
                t = t[len(lead):].lstrip("：: 　").strip()
                break
        t = t.replace("我们", "他们").replace("我", "他")
        return f"他说{t}"

    async def _compose(self, instruction: str, orig_text: str, ctx_lines) -> dict | None:
        provider = None
        try:
            provider = await self.context.get_using_provider_async()
        except Exception:
            try:
                provider = self.context.get_using_provider()
            except Exception:
                provider = None
        if provider is None:
            return None
        ctx = "\n".join(f"{n}: {t}" for n, t in ctx_lines) or "（没有）"
        prompt = (
            f"群里刚才的对话：\n{ctx}\n\n"
            f"最近有人找主人，原话：{orig_text or '（没有记录）'}\n\n"
            f"主人现在让你回他：「{instruction}」\n\n"
            "以第三人称转述主人的意思（主人的我变成他）。\n"
            "意思清楚就给出群里要发的原话；指向不明就提问确认，别瞎发。\n"
            '只输出 JSON：{"clear": true或false, "post": "群里要发的话", "ask": "要问的话"}'
        )
        try:
            resp = await asyncio.wait_for(
                provider.text_chat(prompt=prompt, system_prompt="你是严格的消息改写器，只输出 JSON。", contexts=[]),
                timeout=40,
            )
            raw = (getattr(resp, "completion_text", "") or "").strip()
            s, e = raw.find("{"), raw.rfind("}")
            return json.loads(raw[s:e + 1]) if s >= 0 and e >= 0 else None
        except Exception as ex:
            logger.error(f"[group_watchdog] 代回理解失败: {str(ex)[:60]}")
            return None

    @filter.event_message_type(filter.EventMessageType.PRIVATE_MESSAGE)
    async def relay(self, event: AstrMessageEvent):
        if str(event.get_sender_id() or "") != TARGET_USER_ID:
            return
        text = (event.message_str or "").strip()

        if await self._learn_feedback(text):
            event.stop_event(); return

        if text in YES_WORDS:
            fb = load_fb(); fb["ok"] = fb.get("ok", 0) + 1; save_fb(fb)
            event.stop_event(); return
        if text in NO_WORDS:
            fb = load_fb(); fb["bad"] = fb.get("bad", 0) + 1; save_fb(fb)
            event.stop_event(); return

        m = REPLY_PAT.match(text)
        if not m:
            return

        instruction = (m.group(2) or "").strip().lstrip("：: 　").strip()
        if not instruction:
            await self._dm("要回什么呀？用「回他：内容」")
            event.stop_event()
            return

        conn = _db()
        row = conn.execute(
            "SELECT msg_id, text FROM alerts WHERE ts > ? ORDER BY id DESC LIMIT 1",
            (time.time() - 7200,),
        ).fetchone()
        ctx_lines = self._recent(conn, 8)
        conn.close()

        msg_id = row[0] if row else ""
        orig = str(row[1])[:200] if row and len(row) > 1 and row[1] else ""

        plan = await self._compose(instruction, orig, ctx_lines)
        if plan is None:
            post = self._reported(instruction)
        elif not plan.get("clear"):
            await self._dm((plan.get("ask") or "你是想让我回什么？")[:150])
            event.stop_event()
            return
        else:
            post = (plan.get("post") or "").strip().lstrip("：: 　") or self._reported(instruction)

        segs = []
        if msg_id:
            segs.append({"type": "reply", "data": {"id": str(msg_id)}})
        segs.append({"type": "text", "data": {"text": post}})
        await self._say_group(segs)

        conn = _db()
        conn.execute(
            "INSERT INTO messages(group_id, sender_id, sender_name, text, ts, msg_id) VALUES (?,?,?,?,?,?)",
            (TARGET_GROUP_ID, "SELF", "你", post, time.time(), ""),
        )
        conn.commit()
        conn.close()

        await self._dm(f"群里回了：{post}")
        logger.info(f"[group_watchdog] 已代发到群：{post[:60]}")
        event.stop_event()
