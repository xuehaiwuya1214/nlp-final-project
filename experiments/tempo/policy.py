"""Opt-in scene handoffs, using the existing evidence and character runtimes.

Only event ids are kept between turns. No hidden state, predicted clue, dialogue
or inferred result is transmitted by the scheduler.
"""
from __future__ import annotations

import re

from agents import Decision
from direction import WorldAgent
from live import LiveGame
import openings


CUES = {"arrive", "inspect", "display", "object", "test", "intend"}
OBSERVABLE = CUES | {"speech", "event", "observe", "setting", "leave", "fieldwork", "look", "listen"}


def visible(events, loc, viewers, limit=6):
    """Chronological, joint view since the latest arrival of a viewer."""
    if not loc or not viewers:
        return []
    out = []
    for e in reversed(events):
        if e["at"] != loc or e["kind"] not in OBSERVABLE:
            continue
        if viewers.issubset(e["to"]):
            out.append(e)
        if len(out) == limit or (e["kind"] == "arrive" and viewers.intersection(e.get("travelers", []))):
            break
    return out[::-1]


def line(game, e):
    who = game.name(e["who"])
    if e["kind"] == "speech":
        return who + ("私下说" if e["private"] else "说") + "“" + e["text"] + "”"
    return e["text"]


class SceneAgent(WorldAgent):
    def turn(self, place, beats, candidates, *, reaction=False, waiting=()):
        if not candidates or not beats:
            return ""
        instruction = (
            "给这场戏选下一位行动者。最后一条是刚发生的事。找谁有理由改变接下来的行动。"
            "一次查验刚发生时，见证人可以质疑它与自己有何相干，同伴可以问查验者到底注意到了什么，"
            "查验者可以拿自己的所见向在场的人求证。旁观者只看见动作，未必知道结果。"
            "谈话中要让一个回应改变另一个人的下一步选择。优先有切身利害、能纠正误解或能检验说法的人。"
            "如果已有可行的下一步、只剩寒暄或重复、没有合适的人，就选 stop。"
            '返回 {"下一个":"候选中的键或stop"}，不得写出内容。')
        packet = {"地点": place, "经过": beats, "候选": candidates,
                  "等着发言": list(waiting), "时机": "目击后的反应" if reaction else "承接对话"}
        reply = self.broker.call("world.reaction" if reaction else "world.floor", instruction,
                                 packet, temp=.25, accept=lambda r: str(r.get("下一个")) in {*candidates, "stop"})
        return "" if reply["下一个"] == "stop" else reply["下一个"]

    def next_voice(self, place, lines, candidates, deferred):
        return self.turn(place, lines, candidates, waiting=deferred)


class RelayGame(LiveGame):
    """Connect a witnessed action to another speaker. Never force a line."""
    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.world_agent = SceneAgent(self.broker)
        self.last_reaction = {}

    def scene(self, actor="holmes"):
        view = super().scene(actor)
        if self.broker.tick:
            loc = self.people[actor].loc
            heard = visible(self.events, loc, {actor}, 5)
            if heard:
                view["这一幕亲历的先后"] = [line(self, e) for e in heard]
        return view

    def invite_initiative(self, action):
        loc, now = self.h.loc, self.broker.tick
        if (not loc or self.tick >= self.deadline or self.outstanding() or
                self.last_reaction.get(loc, -2) + 1 >= now):
            return
        here = self.present(loc)
        if "holmes" not in here or len(here) < 2:
            return
        # Give a material owner the same first chance as in the current system.
        choices = {}
        cue = None
        for e in reversed(self.events):
            if e["step"] != now:
                break
            if e["at"] != loc or e["kind"] not in CUES or "holmes" not in e["to"]:
                continue
            eligible = {p for p in here.intersection(e["to"]) - {"holmes"}
                        if self.people[p].plan.due <= self.tick}
            if eligible:
                choices = {p: self.name(p) for p in sorted(eligible)}
                cue = e
                break
        if not choices:
            return
        offers = {k: v for k in choices if (v := openings.opportunity(self, k))}
        witnesses = set(choices) | {"holmes"}
        beats = visible(self.events[:int(cue["id"][1:])], loc, witnesses)
        if not beats or beats[-1]["id"] != cue["id"]:
            return
        if not self.player_turn and action.kind == "inspect":
            choices["holmes"] = self.h.name
        if offers:
            who = min(offers)
        else:
            who = self.world_agent.turn(self.place(loc), [line(self, r) for r in beats], choices,
                                        reaction=True)
        self.log("nominate", "导演", who or "stop", at=loc, cue=cue["id"],
                 viewed=[r["id"] for r in beats], audience=sorted(witnesses))
        if not who:
            return
        self.last_reaction[loc] = now
        trigger = ("刚才的动作是“" + cue["text"] + "”。"
                   "只就这个动作或你本人亲历的事开口。问对方一个足以影响下一步的疑问，"
                   "也可以自发说出自己眼下关心的具体利害。不要泛泛询问进展，没话可说就选quiet。")
        if who == "holmes":
            # The detective chooses a listener for a first-hand observation.
            options = {k: "联系刚才亲见的一点，向" + v + "求证或请他想想其中的蹊跷"
                       for k, v in choices.items() if k != who}
            options["quiet"] = "自己保留，继续调查"
        else:
            options = {"ask": "凭自己的身份，向侦探提出具体疑问或顾虑",
                       "join": "补充能改变他下一步打算的一件亲历", "quiet": "保留意见"}
            trigger += "只看见别人查验的动作，不能声称知道查验结果。"
            if who in offers:
                self.flags["offered_" + who] = True
                options["offer"] = "询问是否需要看你掌管的" + offers[who] + "，先不拿出"
        d = self.people[who].decide(self.scene(who), trigger, options, Decision("quiet"), kind="initiative")
        self.log("bid", who, d.verb, cue=cue["id"])
        if d.verb == "quiet":
            return
        if d.verb == "offer":
            openings.volunteer(self, who, d, trigger)
            return
        target = "holmes"
        if who == "holmes":
            target, d.verb = d.verb, "ask"
        self.initiate(who, target, d, trigger)

    def revisit_commitment(self, x):
        # Background delivery and evidence stay isolated. One additional
        # adjacency pair can resolve a challenge before returning to the POV.
        if x.remote and not x.private and len(x.lines) == 2:
            self.extend_remote(x)
        super().revisit_commitment(x)

    def extend_remote(self, x):
        while len(x.lines) < 4:
            prev = x.lines[-1]
            if prev["purpose"] == "decline":
                break
            bid, why = self.next_bid(x)
            if not bid or bid.who == "holmes":
                break
            x.floor.submit(bid)
            winner = x.floor.pick(self.present(x.loc), self.tick)
            if not winner:
                break
            d, answer = self.respond(x, winner, "")
            self.log("response", winner.who, (d.response or d.verb) if answer else "沉默",
                     question=prev["id"], answer=answer["id"] if answer else "", selection=why, at=x.loc)
            x.floor.close(winner)
            if not answer:
                break
            question = bool(re.search(r"[？?][’”」]?$", answer["text"]))
            x.add(answer, question)
            if not question and (d.verb == "decline" or d.response == "收束" or d.consent):
                break
        self.log("remote_return", "导演", "交还现场", at=x.loc, turns=len(x.lines), start=x.lines[0]["id"])


policies = {"relay": RelayGame}
