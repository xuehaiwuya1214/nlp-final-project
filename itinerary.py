"""Prospective memory for an autonomous character, without a world reference.

Record what the actor *could* do on a previous visit. The actor chooses which
opportunity to pursue, the route is reconstructed from seen exits, and only the
committed event can finish an intention. A question never counts as a finding.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import replace

from agents import Decision, short, words
from commitment import FieldPlan, Promise
from inquiry import LINKS, Question, label


class Itinerary(FieldPlan):
    def __init__(self):
        super().__init__()
        self.visible = {}
        self.arrivals = Counter()
        self.last_place = None
        self.here_since = 0
        self.retry_after = {}
        self.prepared = None
        self.started = 0
        self.last_visit = None
        self.answers = {}

    def remember_exchange(self, action, place, person, observations, step):
        """Bind the audible answer to the opportunity, never a backstage decision."""
        heard = [o for o in observations if o.source == person and o.channel in ("原话", "低语")]
        if not heard:
            return
        k = place, action.key
        self.answers[k] = (person, heard[-1].text)
        self.retry_after[k] = max(step + 4, self.retry_after.get(k, 0))

    def remember(self, site, options):
        if site != self.last_place:
            self.last_place = site
            self.arrivals[site] += 1
            self.here_since = 0
        self.here_since += 1
        # Replace, do not union. A witness can leave and a letter can be read.
        self.visible[site] = tuple(a for a in options if a.kind in ("inspect", "read", "ask"))
        self.prepared = None

    def catalogue(self, memory, site, entries, step=0):
        evidence = {e.material: e for e in entries if e.material}
        seen = set(evidence)
        ranked = {}
        for place, actions in self.visible.items():
            route = memory.walk(site, place)
            if site != place and (not route or len(route) > 6):
                continue
            for a in actions:
                if a.key.startswith(("local.", "probe.", "field.")) and a.key not in memory.open.get(place, {}):
                    continue
                if a.key.startswith("deduce.") and route:
                    continue
                if self.retry_after.get((place, a.key), 0) > step:
                    continue
                n = memory.visits[a.key]
                # An incomplete interview may have a concrete follow-up. A
                # successful comparison or an exhausted question should rest.
                if n and (a.kind != "ask" or n >= 3 or a.key not in memory.open.get(place, {})):
                    continue
                q = memory.open.get(place, {}).get(a.key)
                # A new observation can illuminate an *old* opportunity
                # in another room. Re-evaluate the link at retrieval time.
                if q and q.source == "可见操作" and a.key in LINKS:
                    anchor, question = LINKS[a.key]
                    if anchor in evidence:
                        q = replace(q, text=question, source=evidence[anchor].event)
                linked = bool(q and q.source != "可见操作")
                if n and not q:
                    continue
                score = 4 + 2 * linked + (a.kind == "read") + a.key.startswith("deduce.") - n
                text = label(a, seen)
                if linked:
                    text += "。先前留意到的问题：" + q.text
                token = (place, a.key)
                if token in self.answers:
                    person, quote = self.answers[token]
                    text += "。上次" + person + "说：“" + quote + "”"
                ranked[token] = Question(a.key, place, text, q.source if linked else "可见操作", score, route)
        # An exit can be considered before its contents have been observed.
        # Preserve every reachable frontier even several steps from here.
        for exits in memory.links.values():
            for dest in exits:
                if dest in memory.links:
                    continue
                route = memory.walk(site, dest)
                key = "visit." + dest
                if route and len(route) <= 6 and self.retry_after.get((dest, key), 0) <= step:
                    # The only possible bridge is an observation containing
                    # the name of this already visible exit. Its contents
                    # are unknown until the agent actually goes there.
                    terms = words(dest)
                    evidence_at = [e for e in evidence.values() if terms & words(e.text)]
                    if evidence_at:
                        source = max(evidence_at, key=lambda e: len(terms & words(e.text)))
                        clue = "我的记录提到这里：" + source.text + " 到当地能否印证？"
                        q = Question(key, dest, clue, source.event, 6, route)
                    else:
                        q = Question(key, dest, "此前看到过入口，尚未到访", "可见操作", 4, route)
                    ranked[dest, key] = q
        test = memory.hypothesis_test

        def priority(q):
            nominated = test and test[1] >= step and (test[0].place, test[0].key) == (q.place, q.key)
            novel = step - memory.last_new >= 3 and q.key.startswith("visit.")
            return q.score + (2 if nominated else 0) + novel - .25 * len(q.way)

        # Keep the best option per site before filling from the pool. Never
        # let a room with many minor checks crowd out the only exit.
        pool = sorted(ranked.values(), key=priority, reverse=True)
        by_place = {}
        for q in pool:
            by_place.setdefault(q.place, q)
        first = list(by_place.values())
        return (first + [q for q in pool if q not in first])[:13]

    def select(self, detective, scene, brief, remaining, step):
        actor, mem = detective.actor, detective.inquiry
        here = scene["地点"]
        choices = self.catalogue(mem, here, actor.ledger.entries, step)
        if not choices:
            return
        local = [q for q in choices if q.place == here and not mem.visits[q.key]]
        dry = step - mem.last_new >= 3
        if self.here_since == 1 and local:
            # First look around. Do not replace the purpose of a journey
            # with an unrelated intention on the doorstep.
            return
        if not dry and self.arrivals[here] == 1 and local and self.here_since <= 2:
            return
        if not dry and step - self.last < 3:
            return
        self.last = step
        menu = {str(i): [q.place, len(q.way), q.text] for i, q in enumerate(choices)}
        menu["skip"] = "暂不作此打算，自己另选"
        packet = {"委托": brief, "开场亲历": actor.opening, "眼下": scene, "余时": remaining,
                  "最近所做": detective.actions[-8:], "可选": menu,
                  "本人所知": [[e.channel, e.source, e.text] for e in actor.ledger.entries if e.material][-36:],
                  "连续未新增证据的步数": max(0, step - mem.last_new - 1)}
        if mem.hypothesis_test and mem.hypothesis_test[1] >= step:
            q = mem.hypothesis_test[0]
            suggested = next((str(i) for i, opt in enumerate(choices)
                              if (opt.place, opt.key) == (q.place, q.key)), "")
            if suggested:
                packet["我复盘时考虑过的检验（可以改变主意）"] = suggested
        if dry:
            packet["此前没有新发现"] = ("先考虑未到访的线索来源。要验证一个设想，最好到另一处寻找"
                                    "同类痕迹，或请不同的知情人出示实物。")
        raw = detective.broker.call("holmes.intention",
            "你是福尔摩斯。为委托选一项值得亲自办到的查证。可选项为地点、相隔几段路、曾有的机会。"
            "选定就要走过去，到了仍可能落空。先想当前解释缺少哪种独立的印证，挑一件能分辨两种解释的事。"
            "优先补主现场遗漏的痕迹，查阅能检验他人证言的实物。不要为审问一个旁枝问题而多次折返。"
            "已经核对的事无需再问。若对方曾拒绝，除非你有新根据说服他，换个来源。若一直无进展，"
            "换一处来源，别在同两间房间兜圈子。不得假定未查验的结果，不借用读过的小说。"
            "若已有更有价值的具体安排，可选skip。另用自己的口吻写一句源于已知细节的疑问，"
            '不指控、不预测，也可留空。返回 {"选":"可选中的键","念头":"35字内"}。',
            packet, accept=lambda r: str(r.get("选")) in menu, temp=0.48, limit=1500)
        key = str(raw.get("选"))
        if key == "skip":
            self.last_decision = "skip"
            return
        q = choices[int(key)]
        self.last_decision, self.started = q.key, step
        self.active = Promise(q, step + min(8, len(q.way) + 3), short(raw.get("念头"), 60))

    def pause(self, step):
        q = self.active.question
        self.retry_after[(q.place, q.key)] = step + 3
        self.active = None

    def attempt(self, detective, scene, options, brief, remaining, step):
        self.last_decision = None
        if remaining <= 0 or step < 5:
            return
        if self.active and step > self.active.expiry:
            self.pause(step)
        if not self.active and step - self.last >= 2:
            self.select(detective, scene, brief, remaining, step)
        if not self.active:
            return
        q = self.active.question
        mem, here = detective.inquiry, scene["地点"]
        way = mem.walk(here, q.place)
        if here != q.place:
            item = next((a for a in options if a.kind == "move" and way and a.label == "去" + way[0]), None)
        else:
            item = next((a for a in options if a.key == q.key and a.kind in ("inspect", "ask", "read")), None)
        if not item:
            self.pause(step)
            return
        d = Decision("0", goal="核对先前的疑问")
        if item.kind == "ask":
            seen = {e.material for e in detective.actor.ledger.entries if e.material}
            d = detective.actor.decide(scene, "你曾想核对这件事：" + q.text,
                    {"0": label(item, seen), "1": "现在不便问，换个办法"}, Decision("1"), kind="detective",
                    extra={"这次的请求": "向眼前的人简短开口。你需要看实物时，明确征求本人同意，不预设结果。"})
            if d.verb != "0" or not d.quote:
                self.pause(step)
                self.retry_after[(q.place, q.key)] = step + 7
                return
            item = replace(item, text=d.quote)
        fresh = step == self.started
        d.thought = self.active.line if fresh else ""
        detective.last_choice = d
        mem.current = (replace(q, way=way), item, fresh)
        self.prepared = (item.kind, item.key)
        return item

    def commit(self, action, location, step, *, player=False):
        """Completion is neither implied by selection nor by arriving nearby."""
        if player:
            self.active = None
        if not self.active or not self.prepared:
            return
        selected = self.prepared
        self.prepared = None
        if (action.kind, action.key) != selected:
            self.pause(step)
            return "replaced"
        q = self.active.question
        if action.kind == "move" and location != q.place:
            return "travelling"
        if action.kind == "move" and not q.key.startswith("visit."):
            return "arrived"
        if action.kind != "move" and action.key != q.key:
            self.pause(step)
            return "replaced"
        self.tried.add(q.key)
        if action.kind == "move":
            self.last_visit = q
        self.retry_after[(q.place, q.key)] = step + 4
        self.active = None
        return "visited" if action.kind == "move" else "attempted"
