"""The detective has no access to the answer key, world flags or another mind."""
from __future__ import annotations

from dataclasses import replace

from agents import Decision, short
from direction import Action
from inquiry import Inquiry, label
from commitment import FieldPlan


# A classroom fallback policy. It has no role in the paired LLM study.
DEMO = {
    "students": ["return", "proofs", "desk", "pencil", "chair", "roster", "bedroom", "mud",
                 "study", "court", "window", "key", "evasion", "field", "track",
                 "court", "first", "practice", "borrow", "court", "gloves"],
    "league": ["ad", "hours", "cellar", "notice", "sponsor", "square", "paving", "shop",
               "directions", "knees", "square", "street", "row", "bank", "gold", "slabs"],
    "hound": ["warning", "boots", "london", "article", "ink", "station", "hall", "portrait",
              "doctor", "family", "owner", "moor", "prints", "howl", "merripit", "path",
              "likeness", "mire", "kennel", "scent", "paste"],
}


class Detective:
    def __init__(self, actor, broker, case, strategy):
        if strategy not in ("react", "plan"):
            raise ValueError("请选择 react 或 plan。")
        self.actor, self.broker, self.case, self.strategy = actor, broker, case, strategy
        self.plan = []
        self.actions = []
        self.seen = {}
        self.connections = {}
        self.cursor = 0
        self.last_choice = None
        self.rejected = []
        self.inquiry = Inquiry()
        self.field = FieldPlan()

    def reject(self, reason, time):
        """A blocked intention cannot become a memory of something that happened."""
        self.last_choice = None
        self.rejected.append(reason)
        self.actor.see(time, "现场", "行动未执行", reason)

    def commit(self, choice, now):
        if self.last_choice:
            action = self.last_choice
            action.verb = choice.label
            self.actor.adopt(action, now)
            self.last_choice = None
        self.actions.append(choice.label)

    def demo(self, options):
        for a in options:
            if a.kind == "read":
                return a
        route = DEMO[self.case]
        while self.cursor < len(route):
            key = route[self.cursor]
            self.cursor += 1
            if result := next((a for a in options if a.key == key), None):
                return result
        # Prefer the hypothesis accounting for more independent observations.
        candidates = [a for a in options if a.kind == "solve"]
        return max(candidates, key=lambda a: a.support) if candidates else options[0]

    def depart(self, scene, original, options, brief):
        """Give the actor a chance to reconsider, never execute a suggested route."""
        alternatives = self.inquiry.before_leaving(scene["地点"], options)
        if not alternatives:
            return original
        seen = {e.material for e in self.actor.ledger.entries if e.material}
        actions = [original, *alternatives]
        choices = {str(i): label(a, seen) for i, a in enumerate(actions)}
        q = "你正打算" + original.label + "。离开前掂量一下，有没有只在这里方便核实、直接关系委托的事？"
        scope = {"委托": brief, "原意": self.last_choice.goal if self.last_choice else "",
                 "临行一念": "保留原计划选0，若此刻核实更合算就换一项。不要假定结果，问人需写出请求原话。"}
        d = self.actor.decide(scene, q, choices, Decision("0"), kind="detective", extra=scope)
        chosen = actions[int(d.verb)]
        if chosen is original or chosen.kind == "ask" and not d.quote:
            return original
        self.last_choice = d
        return replace(chosen, text=d.quote if chosen.kind == "ask" else "")

    def frontiers(self, place, options):
        """Shortest known walks to unvisited exits. No access to the case map."""
        links = tuple(a.label[1:] for a in options if a.kind == "move" and a.label.startswith("去"))
        self.connections.setdefault(place, set()).update(links)
        todo = [(place, dest) for dest in links]
        visited, paths = {place}, []
        for path in todo:
            last = path[-1]
            if last in visited:
                continue
            visited.add(last)
            if last not in self.connections:
                paths.append(" → ".join(path))
            else:
                todo.extend((*path, dest) for dest in sorted(self.connections[last]) if dest not in visited)
        return paths[:4]

    def act(self, scene, brief, notes, remaining, options, *, allow_open=True):
        if not self.broker.live:
            return self.demo(options)
        local = scene["地点"]
        self.seen[local] = [a.label for a in options if a.kind in ("move", "ask", "inspect")]
        scope = {"委托": brief, "余时": remaining, "自己去过": self.actor.route[-10:],
                 "最近未完成的尝试（没有提供新事实）": self.rejected[-2:],
                 "近期行动": self.actions[-8:], "侦探手记": notes[-14:],
                 "曾见的地点与操作（可能变化）": {k: v for k, v in self.seen.items() if k != local}}
        if self.broker.verified:
            routes = self.frontiers(local, options)
            if routes and len(self.actions) >= 10:
                scope["先前见过的路口通向的未访地点（仅供查路）"] = routes
        if self.strategy == "plan" and (not self.plan or len(self.actions) % 5 == 0):
            response = self.broker.call("holmes.plan",
                "给这位侦探定一个可以修订的调查计划。分解为二至四个可验证的子目标，保留替代解释。"
                '仅用手记和可见操作，不许假定结果。返回 {"计划":["子目标"]}。',
                {**scope, "眼下": scene, "现在能做": [a.label for a in options]},
                accept=lambda x: isinstance(x.get("计划"), list) and bool(x["计划"]))
            if response:
                self.plan = [short(s, 60) for s in response["计划"][:4]]
        if self.plan:
            scope["待检验的计划"] = self.plan
        if allow_open:
            options = [*options, Action("free", "free", "自拟一步现场操作，或直接向在场的人说一句话")]
        if self.broker.guided:
            seen = {e.material for e in self.actor.ledger.entries if e.material}
            choices = {str(i): label(a, seen) for i, a in enumerate(options)}
            scope["已留下的物证与证词（按来源，不含未核实猜测）"] = [
                [e.source, e.text] for e in self.actor.ledger.entries if e.material][-45:]
        else:
            choices = {str(i): a.label for i, a in enumerate(options)}
        trigger = ("根据已定计划，下一项实际行动是什么？" if self.plan else
                   "观察刚才的反馈，选择一个现在最有信息价值的行动。")
        d = self.actor.decide(scene, trigger, choices, Decision("0"), kind="detective", extra=scope)
        chosen = options[int(d.verb)]
        self.last_choice = d
        if chosen.kind in ("free", "ask", "say", "solve") or chosen.key == "report":
            chosen = replace(chosen, text=d.quote)
        return chosen
