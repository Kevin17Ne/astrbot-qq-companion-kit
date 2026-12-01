import json
import os
import random
import time

import aiohttp

ONEBOT = "http://127.0.0.1:3000"

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star, register

BASE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(BASE, "data")
os.makedirs(DATA, exist_ok=True)
STATE = os.path.join(DATA, "games.json")

SUITS = ["♠", "♥", "♣", "♦"]
RANKS = ["A", "2", "3", "4", "5", "6", "7", "8", "9", "10", "J", "Q", "K"]


def load():
    try:
        return json.load(open(STATE, encoding="utf-8"))
    except Exception:
        return {}


def save(d):
    json.dump(d, open(STATE, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def new_deck():
    deck = [r + s for s in SUITS for r in RANKS]
    random.shuffle(deck)
    return deck


def value(hand):
    total = 0
    aces = 0
    for card in hand:
        r = card[:-1]
        if r == "A":
            total += 11
            aces += 1
        elif r in ("J", "Q", "K"):
            total += 10
        else:
            total += int(r)
    while total > 21 and aces:
        total -= 10
        aces -= 1
    return total


def show(hand, hide=False):
    if hide:
        return f"{hand[0]} + ?"
    return " ".join(hand) + f"（{value(hand)}点）"


@register("blackjack", "dsh", "21点：她当庄，陪主人玩", "1.0.0")
class Blackjack(Star):
    def __init__(self, context: Context):
        super().__init__(context)

    async def _push(self, event, text: str):
        """把牌面事实直接发出去，绕过模型转述。"""
        try:
            origin = event.unified_msg_origin or ""
            tail = origin.split(":")[-1]
            if not tail.isdigit():
                return False
            if "GroupMessage" in origin:
                ep, payload = "send_group_msg", {"group_id": int(tail), "message": text}
            else:
                ep, payload = "send_private_msg", {"user_id": int(tail), "message": text}
            async with aiohttp.ClientSession() as s:
                async with s.post(f"{ONEBOT}/{ep}", json=payload, timeout=10) as r:
                    d = await r.json()
            return d.get("status") == "ok"
        except Exception:
            return False

    def _key(self, event):
        return str(event.unified_msg_origin or "default")

    def _game(self, event):
        return load().get(self._key(event))

    def _set(self, event, g):
        d = load()
        if g is None:
            d.pop(self._key(event), None)
        else:
            d[self._key(event)] = g
        save(d)

    @filter.llm_tool(name="bj_start")
    async def bj_start(self, event: AstrMessageEvent) -> str:
        """开一局21点。她当庄家，主人当闲家。主人说"玩21点""来一局"时用。"""
        deck = new_deck()
        player = [deck.pop(), deck.pop()]
        dealer = [deck.pop(), deck.pop()]
        g = {"deck": deck, "player": player, "dealer": dealer,
             "ts": time.time(), "over": False}
        self._set(event, g)

        pv = value(player)
        if pv == 21:
            dv = value(dealer)
            self._set(event, None)
            fact = f"主人：{show(player)}\n我（庄家）：{show(dealer)}\n结果：{'平手' if dv == 21 else '主人赢，我输'}"
            return fact + "\n（照这个说）"

        return (f"主人：{show(player)}\n"
                f"我（庄家）：{show(dealer, hide=True)}\n\n"
                "要牌吗")

    @filter.llm_tool(name="bj_hit")
    async def bj_hit(self, event: AstrMessageEvent) -> str:
        """给主人发一张牌。主人说要牌、再来一张时用。"""
        g = self._game(event)
        if not g:
            return "现在没在玩，先开一局吧"
        g["player"].append(g["deck"].pop())
        pv = value(g["player"])
        self._set(event, g)

        if pv > 21:
            self._set(event, None)
            fact = (f"主人抽到 {g['player'][-1]}，现在 {pv} 点，爆了，这局主人输\n"
                    f"主人的牌：{show(g['player'])}")
            return fact + "\n（照这个说，别改主语）"
        if pv == 21:
            return (f"主人：{show(g['player'])}\n"
                    f"我（庄家）：{show(g['dealer'], hide=True)}\n\n21点，要停吗")
        return (f"主人：{show(g['player'])}\n"
                f"我（庄家）：{show(g['dealer'], hide=True)}\n\n还 要 吗")

    @filter.llm_tool(name="bj_stand")
    async def bj_stand(self, event: AstrMessageEvent) -> str:
        """主人停牌，庄家补牌并结算。主人说停、不要了、开牌时用。"""
        g = self._game(event)
        if not g:
            return "现在没在玩，先开一局吧"
        while value(g["dealer"]) < 17:
            g["dealer"].append(g["deck"].pop())

        pv, dv = value(g["player"]), value(g["dealer"])
        self._set(event, None)

        if dv > 21:
            res = f"我（庄家）{dv} 点，我爆了 → 结果：主人赢，我输"
        elif pv > 21:
            res = f"主人 {pv} 点，主人爆了 → 结果：主人输，我赢"
        elif dv > pv:
            res = f"我（庄家）{dv} 点，主人 {pv} 点 → 结果：我赢，主人输"
        elif dv < pv:
            res = f"我（庄家）{dv} 点，主人 {pv} 点 → 结果：主人赢，我输"
        else:
            res = f"都是 {pv} 点 → 结果：平手"
        fact = (f"{res}\n主人的牌：{show(g['player'])}\n我的牌：{show(g['dealer'])}")
        return fact + "\n（照这个说，别改主语）"

    @filter.llm_tool(name="bj_state")
    async def bj_state(self, event: AstrMessageEvent) -> str:
        """看当前这局的牌。"""
        g = self._game(event)
        if not g:
            return "现在没在玩"
        return (f"主人：{show(g['player'])}\n"
                f"我（庄家）：{show(g['dealer'], hide=True)}")
