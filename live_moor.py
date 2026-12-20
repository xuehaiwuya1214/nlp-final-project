"""Additional Dartmoor witnesses, locations and evidence for the live MAS."""
from __future__ import annotations

import heapq
from dataclasses import replace

from agents import Character
from casebook import DATA, read_json


class LiveMoor:
    def setup_moor(self):
        """Extend this session's CaseBook before the first live decision.

        New witnesses use the same private token namespace, decision prompt,
        dialogue exchange and evidence audit as the original cast. No lines
        or precomputed outcomes are attached to a witness.
        """
        self.moor_questions = {}
        self.moor_tools = {}
        if self.case != "hound":
            return
        book = self.book
        data = read_json(DATA / "live" / "hound.json")
        for key, place in data["places"].items():
            self.places[key] = place
            book.zones[key] = place["name"]
            for neighbor in place["links"]:
                self.places[neighbor]["links"].append(key)
        for who, definition in data["people"].items():
            book.cast[who] = card = definition["card"]
            book.at_start[who] = card["loc"]
            book.voices[who] = definition["voices"]
            book.roles[who] = definition["role"]
            book.local[who] = {}

        # Register topics before creating the new characters. Append privately
        # held facts without resetting existing actors' observations or plans.
        self.moor_tools = data["tools"]
        for key, item in self.moor_tools.items():
            book.tools[key] = {"id": key, "loc": item["loc"], "ask": item.get("ask"),
                               "label": item["label"], "aliases": item["aliases"], "requires": []}
            if "question" in item:
                self.moor_questions[key] = item["question"]
        for key, item in data["materials"].items():
            owner = item.get("holder")
            book.materials[key] = {"id": key.split(".", 1)[1], "holder": owner,
                                   "mode": "memory" if owner else "observe", "origin": "source", **item}
            if owner:
                local = book.local[owner]
                token = f"m{len(local) + 1}"
                local[token] = key
                if owner in self.people:
                    actor = self.people[owner]
                    memory = {"token": token, "text": item["text"], "cue": item["gate"]}
                    actor.card[item.get("mode", "memory")].append(memory)
                    actor.personal[token] = memory
        for who in data["people"]:
            self.people[who] = Character(book, who, self.broker)
        self._depart_paddington()

    def _depart_paddington(self):
        """The prologue ends with the passengers' departure, not their arrival.

        Their train reaches the hall at tick 2, an hour before the earliest
        train Holmes can catch. The original first decisions stay due at tick 2.
        Arrival precedes mail delivery and any conversation at the manor.
        """
        group = ["henry", "mortimer", "watson"]
        arrival = 2
        for who in group:
            self.people[who].loc = None
            self.people[who].route = [self.place("station")]
            self.transit[who] = ("station", "hall", arrival)
        self.tasks = [replace(task, tick=arrival) if task.kind == "conversation"
                      and task.who in group and task.tick < arrival else task for task in self.tasks]
        heapq.heapify(self.tasks)
        self.schedule(arrival, "arrive", "henry", priority=0, group=group, dest="hall")

    def en_route(self):
        """Let passengers sharing one reserved compartment react to departure.

        This is an acoustic scope only. All travel times and scheduled
        deliveries keep their original deadlines. Neither the player nor
        an agent on the platform has access to this conversation.
        """
        if self.case != "hound" or self.flags.get("compartment_bid"):
            return
        lead = "watson"
        trip = self.transit.get(lead)
        if not trip or trip[:2] != ("station", "hall") or self.tick >= trip[2]:
            return
        group = next((t.data["group"] for t in self.tasks if t.kind == "arrive" and t.tick == trip[2]
                      and lead in t.data.get("group", ()) and t.data["dest"] == trip[1]), ())
        riders = {k for k in group if self.transit.get(k) == trip and self.people[k].loc is None}
        if lead not in riders or "holmes" in riders or len(riders) < 2:
            return
        self.flags["compartment_bid"] = True
        self._passengers = riders
        try:
            for k in riders:
                self.people[k].loc = "compartment"
            self.background_exchange(lead, "列车刚刚驶离月台。考虑临行的嘱咐和同伴的态度，"
                                     "旅途中有什么实际顾虑值得与当事人商量？只问一件事。"
                                     "可选择沉默。你尚未见到目的地的情形。")
        finally:
            for k in riders:
                self.people[k].loc = None
            del self._passengers

    def present(self, loc):
        if loc == "compartment":
            return set(getattr(self, "_passengers", ()))
        return super().present(loc)

    def place(self, loc=None):
        return "开往德文郡的列车上" if loc == "compartment" else super().place(loc)

    def moor_choices(self, actions):
        """Offer follow-ups only after a matching, verified statement.

        A typed guess or even a correct private note cannot unlock a label.
        Open questions remain possible to anyone who is physically present.
        """
        if self.case != "hound":
            return
        known = self.known()
        available = []
        for a in actions:
            item = self.moor_tools.get(a.key)
            if item:
                if not known.issuperset(item.get("after", ())):
                    continue
                if item.get("private"):
                    a = replace(a, private=True)
            available.append(a)
        actions[:] = available

    def moor_execute(self, a):
        """Resolve only physical observations. All speech uses Game.converse."""
        if self.case != "hound" or a.kind != "inspect" or a.key not in self.moor_tools:
            return False
        item = self.moor_tools[a.key]
        parts = self.book.parts(a.key, "observe")
        if (not parts or self.h.loc != item["loc"] or "holmes" not in self.present(self.h.loc)
                or not self.known().issuperset(item.get("after", ()))):
            raise ValueError("须在能亲眼核对的地方才能查验。")
        self.emit("inspect", "holmes", "福尔摩斯" + item["label"] + "。", style="action",
                  refs=sorted({ref for key in parts for ref in self.book.materials[key]["refs"]}))
        self.examine(parts)
        return True
