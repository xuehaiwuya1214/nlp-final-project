"""Let Holmes choose and pursue an outstanding check across multiple actions.

Only remembered labels, passages he himself heard and walked exits are used.
This module never sees the map behind a door, goal definitions or NPC minds.
"""
from __future__ import annotations

from dataclasses import dataclass, replace

from agents import Decision, short
from inquiry import Question, label


@dataclass
class Promise:
    question: Question
    expiry: int
    line: str = ""


class FieldPlan:
    def __init__(self):
        self.active = None
        self.tried = set()
        self.links = {}
        self.last = -10
        self.last_decision = None

    def remember(self, site, options):
        """Remember access to an object, not the result of the future transaction."""
        for a in options:
            if a.kind in ("inspect", "ask") and not a.key.startswith(("field.", "probe.")):
                self.links[site, a.key] = a

    def catalogue(self, memory, site, entries):
        seen = {e.material: e.event for e in entries if e.material}
        questions = {(q.place, q.key): q for qs in memory.open.values() for q in qs.values()}
        # What a person described and what was actually handed over may differ.
        # A remembered opportunity can be stale. The engine checks again on arrival.
        for (place, key), a in self.links.items():
            if key == "practice" and "practice.carried_shoes" in seen and "practice.shown_spikes" not in seen:
                q = "他说过带回了鞋。亲眼看看鞋底，能替他排除嫌疑吗？"
                questions[place, key] = Question(key, place, q, seen["practice.carried_shoes"], 6)
            if key == "owner" and "owner.remaining_boot" in seen and "owner.left_foot" not in seen:
                q = "另一只既然还在，靴子内侧会有辨认的记号吗？"
                questions[place, key] = Question(key, place, q, seen["owner.remaining_boot"], 6)
            if key == "path" and "path.collection" in seen and "path.crossing" not in seen:
                q = "他只谈采集的东西。走入沼地多远，他自己走得过去吗？"
                questions[place, key] = Question(key, place, q, seen["path.collection"], 4)
        # Unvisited exits are questions, not promises that a person or a clue awaits.
        for place, exits in memory.links.items():
            for dest in exits:
                if dest in memory.links:
                    continue
                q = "还有一处没亲自走过，" + dest + "那边呢？"
                key = "visit." + dest
                score = 2
                if dest.endswith("运动场") and "desk.hollow_clay" in seen:
                    q = "运动场就在那边，土质跟桌上的黑泥一样吗？"
                    score = 5
                questions[dest, key] = Question(key, dest, q, "可见操作", score)
        candidates = []
        for q in questions.values():
            if q.key in self.tried:
                continue
            way = memory.walk(site, q.place)
            if site != q.place and (not way or len(way) > 5):
                continue
            if q.key.startswith("deduce.") and memory.visits[q.key]:
                continue
            if q.key.startswith("deduce.") and q.place != site:
                continue
            if q.key == "hours" and {"hours.shift", "hours.no_leave"} <= seen.keys():
                continue
            # Prefer testing a tangible claim, while preserving competing explanations.
            rank = q.score + (q.source != "可见操作") + (not way) - 0.2*len(way)
            if q.key in ("proofs", "notice", "owner", "borrow", "compare", "practice", "slabs"):
                rank += 1
            if q.key.startswith("deduce.") and q.key.endswith(("comparison", "matching_pair", "facial_match")):
                rank += 2
            if rank >= 2:
                candidates.append((rank, q))
        return [q for score, q in sorted(candidates, key=lambda row: -row[0])[:4]]

    def select(self, detective, scene, brief, remaining, step):
        actor = detective.actor
        memory = detective.inquiry
        options = self.catalogue(memory, scene["地点"], actor.ledger.entries)
        if not options:
            return
        self.last = step
        choices = {str(i): [q.place, q.text] for i, q in enumerate(options)}
        choices["skip"] = "另有安排，眼下不追这几条"
        packet = {"委托": brief, "时间余量": remaining, "刚才做过": detective.actions[-6:],
                  "开场": actor.opening, "眼下": scene,
                  "自己的查验与证言": [[e.source, e.text] for e in actor.ledger.entries if e.material][-45:],
                  "可考虑的查证方向": choices}
        raw = detective.broker.call("holmes.intention",
            "你是福尔摩斯。回看委托人最初的难处，眼下哪处疏漏能让你的解释完全站不住？"
            "从这些亲历过的机会中选择一件值得专程回去核实的事，也可选skip继续原来的打算。"
            "选定意味着亲自走过去试一试，到了也可能落空。把听人说和亲眼看见分开。"
            "不要从原著补齐任何事实，疑问不指控任何人，不提答案。"
            '返回 {"选":"编号或skip","念头":"用自己的口吻写一句不超过35字的内心疑问，用问号结尾"}。',
            packet, accept=lambda r: str(r.get("选")) in choices, temp=0.55, limit=1400)
        if not raw or str(raw.get("选")) == "skip":
            self.last_decision = "skip"
            return
        q = options[int(raw["选"])]
        self.tried.add(q.key)
        self.last_decision = q.key
        self.active = Promise(q, step + 5, short(raw.get("念头"), 60))

    def attempt(self, detective, scene, options, brief, remaining, step):
        self.last_decision = None
        if step < 14 or remaining <= 0:
            return
        memory = detective.inquiry
        if self.active and step > self.active.expiry:
            self.active = None
        if self.active is None:
            if step - self.last < 2 or len(self.tried) >= 9:
                return
            self.select(detective, scene, brief, remaining, step)
        if not self.active:
            return
        q = self.active.question
        here = scene["地点"]
        if here != q.place:
            way = memory.walk(here, q.place)
            move = next((a for a in options if way and a.kind == "move" and a.label[1:] == way[0]), None)
            if not move:
                self.active = None
                return
            accepted = move
        else:
            accepted = next((a for a in options if a.key == q.key), None)
            if not accepted:
                self.active = None
                return
            way = ()
        d = Decision("0", goal="核实先前留意的疑点", thought=self.active.line)
        if not way and accepted.kind == "ask":
            # The question is voiced *here*. Do not invent the testimony or agree on behalf of another.
            seen = {e.material for e in detective.actor.ledger.entries}
            choices = {"0": label(accepted, seen), "1": "此刻不便开口，另想办法"}
            d = detective.actor.decide(scene, "你曾打算核实这个疑问：" + q.text,
                    choices, Decision("1"), kind="detective",
                    extra={"打算": "若决定开口，写出一条实际请求，只问眼前的人。索看实物必须亲口说清。"})
            if d.verb != "0" or not d.quote:
                self.active = None
                return
            d.thought = self.active.line
            accepted = replace(accepted, text=d.quote)
        fresh = bool(self.active.line)
        self.active.line = ""
        if not way or q.key.startswith("visit.") and len(way) == 1:
            self.active = None
        detective.last_choice = d
        memory.current = (replace(q, way=way), accepted, fresh)
        return accepted
