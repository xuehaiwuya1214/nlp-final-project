"""Give a local witness one chance to offer help. No transaction is executed here."""
from __future__ import annotations

import re

from agents import Bid


# owner, object, normal action, visible description, spoken reference
OFFERS = {
    "soames": ("proofs", "proofs", "锁着的校样", r"校样|试卷|卷子|三张纸"),
    "wilson": ("notice", "notice", "带来的解散告示", r"告示|硬纸板|纸牌|牌子"),
    "henry": ("left_black_boot", "owner", "留下的那只旧黑靴", r"靴"),
}


def opportunity(game, who):
    """The owner can volunteer what they physically control, without reading Holmes."""
    if who not in OFFERS or game.flags.get("offered_" + who):
        return
    obj, key, noun, _ = OFFERS[who]
    actor = game.people[who]
    if game.objects[obj]["at"] not in (who, actor.loc) or actor.loc != game.book.tools[key]["loc"]:
        return
    if any(who in e["to"] and e["kind"] in {"display", "inspect", "observe", "event"} and
           (e.get("part", "").startswith(key + ".") or game.book.tools[key]["label"] in e["text"])
           for e in game.events):
        return
    return noun


def volunteer(game, who, d, trigger):
    """Speaking is optional. Leave the hearer a full action to accept or ignore it."""
    actor = game.people[who]
    actor.engage(d, game.tick, game.h.name)
    d.consent = False
    d.tokens = []
    line, gesture, spans = game.realize(Bid(who, "offer", "holmes", game.tick, game.tick), d,
                                      trigger + " 只口头询问侦探是否要看，未执行操作，不说物件内容。")
    if not line or not re.search(OFFERS[who][3], line) or re.search(
            "已(?:经)?(?:拿|取|交|给)|我刚|递给您了|您看过了|摊开了|打开了", line):
        return
    game.speak(who, line, target="holmes", gesture=gesture, spans=spans, purpose="offer")
    game.elapse_minutes(1)


def hear(game, options):
    """Only an actual public line can create this conversational opportunity."""
    for e in reversed(game.events):
        if e["step"] < game.broker.tick - 1:
            break
        if (e["kind"] == "speech" and e["who"] in OFFERS and e["purpose"] == "offer"
                and e["at"] == game.h.loc and e["target"] == "holmes" and "holmes" in e["to"]
                and e["who"] in game.present(game.h.loc)):
            key = OFFERS[e["who"]][1]
            a = next((a for a in options if a.key == key), None)
            if a:
                return e, a
