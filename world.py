"""Authoritative state. No LLM has a write handle to this module."""
from __future__ import annotations

import copy
import heapq
import re
from collections import defaultdict
from dataclasses import dataclass, field

from agents import Character, Floor, Plan, short
from direction import Opportunity, SceneDirector, WorldAgent, novel_terms


@dataclass(order=True)
class Task:
    tick: int
    priority: int
    serial: int
    kind: str = field(compare=False)
    who: str = field(compare=False)
    data: dict = field(compare=False)
    version: int | None = field(compare=False, default=None)


@dataclass
class Letter:
    sender: str
    target: str
    body: str
    sent: int
    due: int
    delivered: int | None = None
    opened: int | None = None


class World:
    def __init__(self, book, broker):
        self.book, self.broker = book, broker
        self.data, self.case = book.scenario, book.case
        self.world_agent = WorldAgent(broker)
        self.director = SceneDirector(broker)
        self.floor = Floor()
        self.people = {k: Character(book, k, broker) for k in book.cast}
        self.h = self.people["holmes"]
        self.places = copy.deepcopy(self.data["places"])
        self.places.update({k: dict(name=v["name"], image=self.places[v["parent"]]["image"],
                                    arrival=v["access"], links=[v["parent"]])
                            for k, v in book.world["zones"].items()})
        self.objects = copy.deepcopy(book.world["entities"])
        self.versions = defaultdict(int)
        self.tasks: list[Task] = []
        # Turn rollback snapshots must be copyable on Python 3.14 and later.
        self.serial = 0
        self.letters: dict[str, Letter] = {}
        self.wakes = defaultdict(list)
        self.opportunities: dict[str, Opportunity] = {}
        self.tick = 0
        self.minute_offset = 0
        self.rev = 0
        self.transit = {}
        self.story, self.notes, self.events, self.stage = [], [], [], []
        self.flags = {}
        self.deadline = self.data["deadline"]
        self.done, self.outcome = False, ""
        for i, beat in enumerate(book.cold_start()):
            self.tell("scene", ("华生手记\n" if i == 0 else "") + beat)
        self.note("委托", self.data["brief"], "案由")
        for item in book.world["wake"]:
            self.schedule(item["tick"], "wake", item["actor"], task=item["task"])
        if self.case == "league":
            self.flags.update(risk="待定", protection="未布置", gold="在库", arrested=False)
            self.people["ross"].plan = Plan("meet", "约定时刻会合", "收到不利消息", 22)
            self.schedule(22, "rendezvous", "ross", version=0, priority=4)
        if self.case == "hound":
            self.flags.update(escort="待定", danger="未离庄", watched=set())
            self.schedule(1, "conversation", "watson")
        if self.case == "students":
            self.flags.update(withdrawn=False)

    def name(self, who):
        return self.people[who].name if who in self.people else who

    def place(self, loc=None):
        return self.book.zones.get(loc or self.h.loc, "途中")

    def hour(self):
        return (self.data["start_hour"] + (self.tick * self.book.world["minutes_per_tick"] + self.minute_offset) // 60) % 24

    def clock(self):
        minutes = self.data["start_hour"] * 60 + self.tick * self.book.world["minutes_per_tick"] + self.minute_offset
        days, today = divmod(minutes, 1440)
        return (["", "翌日 ", "第三日 "][min(days, 2)] + f"{today//60:02d}:{today%60:02d}")

    def present(self, loc):
        if loc is None:
            return set()
        return {k for k, p in self.people.items() if p.loc == loc and k not in self.transit}

    def scene(self, actor="holmes"):
        loc = self.people[actor].loc
        return {"地点": self.place(loc) if loc else "途中", "时间": self.clock(),
                "在场": [self.name(k) for k in sorted(self.present(loc))],
                "未拆的信": [self.name(m.sender) for m in self.people[actor].inbox.values()]}

    def tell(self, kind, text, loc=None):
        if text.strip():
            self.story.append(dict(time=self.clock(), place=self.place(loc), kind=kind, text=text.strip()))
            if self.broker.tick and kind != "hint":
                self.stage_line(kind, text, loc or self.h.loc)

    def stage_line(self, kind, text, loc):
        """A separate reader's script. The player and role prompts never read it."""
        if (self.broker.interactive and kind == "dialogue" and loc != self.h.loc
                and (not self.stage or self.stage[-1]["place"] != self.place(loc))):
            # A reader can follow a cut to Watson. Nobody in London hears it.
            self.stage.append(dict(step=self.broker.tick, time=self.clock(), place=self.place(loc),
                                   kind="scene", text=self.place(loc) + "，" + self.clock() + "。"))
        self.stage.append(dict(step=self.broker.tick, time=self.clock(), place=self.place(loc),
                               kind=kind, text=text.strip()))

    def note(self, kind, text, source="现场"):
        self.notes.append(dict(kind=kind, text=text, source=source, time=self.clock(), place=self.place()))

    def log(self, kind, who, text, recipients=(), at=None, **details):
        e = dict(id=f"E{len(self.events)+1}", tick=self.tick, step=self.broker.tick,
                 time=self.clock(), kind=kind, who=who, text=text, to=sorted(recipients),
                 at=at or (self.people[who].loc if who in self.people else self.h.loc), **details)
        self.events.append(e)
        return e

    def emit(self, kind, who, text, audience=None, *, loc=None, channel="目击", style="scene", **details):
        loc = loc or (self.people[who].loc if who in self.people else self.h.loc)
        audience = self.present(loc) if audience is None else set(audience)
        e = self.log(kind, who, text, audience, loc, **details)
        for k in sorted(audience):
            self.people[k].see(self.clock(), self.name(who), channel, text)
        if "holmes" in audience and kind != "arrive":
            self.tell(style, text, loc)
        elif "holmes" not in audience and kind != "arrive" and audience:
            self.stage_line(kind, text, loc)
        return e

    def change(self, obj, **updates):
        if obj not in self.objects:
            raise ValueError("现场没有这件物品。")
        old = self.objects[obj]
        before = {k: old.get(k) for k in updates}
        old.update(updates)
        self.versions[obj] += 1
        self.log("mutate", "世界", obj, version=self.versions[obj], before=before, after=updates)

    def speak(self, who, line, *, target="", private=False, spans=(), gesture="", purpose=""):
        loc = self.people[who].loc
        here = self.present(loc)
        if not line or who not in here or (target and target not in here) or (private and not target):
            raise ValueError("谈话对象不在场。")
        heard = {who, target} if private else here
        # Validate the complete set before recording any effects.
        if any(k not in self.book.local[who] or not s or s not in line for k, s in spans):
            raise ValueError("不能登记没有说出口的证词。")
        e = self.log("speech", who, line, heard, loc, private=private, target=target,
                     purpose=purpose, gesture=gesture, spans=list(spans))
        for k in sorted(heard):
            p = self.people[k]
            if self.broker.unified and k != who:
                self.people[who].said_to.setdefault(k, []).append(
                    {"时间": self.clock(), "方式": "私下" if private else "当众", "原话": line})
            p.hear(e["id"], self.clock(), self.name(who), self.name(target), private, line)
            p.ledger.speech(e["id"], who, heard, line, tuple(spans))
        name = self.name(who)
        intro = f"{name}向{self.name(target)}低声道" if private else name
        if gesture:
            intro += gesture.removeprefix(name).lstrip("，")
        if "holmes" in heard:
            self.tell("action" if who == "holmes" else "dialogue", f"{intro}：“{line}”")
            if who != "holmes" and spans:
                self.note("证词", "；".join(dict.fromkeys(s for _, s in spans)), name)
        else:
            self.stage_line("dialogue", f"{intro}：“{line}”", loc)
        self.people[who].spoken.update(k for k, _ in spans)
        if who != "clerk" and "clerk" in heard and self.case == "league" and who in ("holmes", "watson"):
            self.wakes["clerk"].append("店门口有人谈话。你确实听见了刚才那句话，权衡是否需要转告。")
        drive = "电灯" in line and not re.search("不|没|无", line)
        if drive and self.broker.verified:
            drive = any("电灯" in s and "车道" in s and re.search(r"我.{0,6}(?:准备|打算|计划|决定|要|想).{0,12}(?:装|安|架|立|设)", s)
                        and not re.search(r"[？?]|若是|如果|假如|据说|听说|他(?:说|问)|要是|[“”]", s)
                        for s in re.findall(r"[^。！？?!]+[。！？?!]?", line))
        if who == "henry" and loc == "hall" and drive:
            self.witness("plans.drive_lights", heard, who, "event")
        return e

    def witness(self, key, observers, who, mode, *, loc=None, show=True):
        row = self.book.materials[key]
        loc = loc or self.people[who].loc
        if row["mode"] != mode or mode not in ("observe", "event") or not set(observers) <= self.present(loc):
            raise ValueError("目击条件不符。")
        e = self.log(mode, who, row["text"], observers, loc, part=key)
        for k in sorted(observers):
            p = self.people[k]
            already = any(r.material == key for r in p.ledger.entries)
            p.ledger.witness(e["id"], key, observers, mode)
            p.see(self.clock(), self.place(loc), "亲历", row["text"])
            if k == "holmes":
                if not already:
                    self.note("物证", row["text"])
                if show:
                    self.tell("scene", row["text"], loc)
        if show and observers and "holmes" not in observers:
            self.stage_line("scene", row["text"], loc)
        return row["text"]

    def known(self, who="holmes"):
        return {e.material for e in self.people[who].ledger.entries if e.material}

    def topics(self):
        return {k.split(".")[0] for k in self.known()} | set(self.flags.get("deduced", ()))

    def examine(self, keys, who="holmes", shared=False):
        audience = self.present(self.people[who].loc) if shared else {who}
        keys = tuple(keys)
        text = "".join(self.witness(k, audience, who, self.book.materials[k]["mode"], show=False) for k in keys)
        if text and "holmes" in audience:
            self.tell("scene", self.describe_observation(keys, text))
        return text

    def describe_observation(self, keys, text):
        return text

    def compare(self, key):
        if not self.h.ledger.can_compare(key):
            raise ValueError("还没有亲眼看到可供比对的两端。")
        row = self.book.materials[key]
        self.flags.setdefault("deduced", set()).add(key.split(".")[0])
        self.flags.setdefault("inferences", set()).add(key)
        self.emit("inference", "holmes", row["text"], {"holmes"}, channel="推断", part=key)
        self.note("推测", row["text"], "比对")

    def schedule(self, delay, kind, who, *, version=None, priority=2, **data):
        if delay < 1:
            raise ValueError("任务必须在未来到期。")
        self.serial += 1
        task = Task(self.tick + delay, priority, self.serial, kind, who, data, version)
        heapq.heappush(self.tasks, task)
        self.log("schedule", who, kind, due=task.tick, task=task.serial, plan=version)
        return task

    def send(self, who, target, body, delay=2):
        if who not in self.people or target not in self.people or not body.strip() or delay < 1:
            raise ValueError("信件需要收件人、正文和送达时间。")
        code = f"L{len(self.letters)+1}"
        self.letters[code] = Letter(who, target, body, self.tick, self.tick + delay)
        self.schedule(delay, "deliver", target, priority=0, mail=code)
        self.emit("send", who, f"{self.name(who)}封好一封信，交人带走。", mail=code)
        self.people[who].see(self.clock(), self.name(target), "寄出", body)
        if who == "holmes":
            self.note("去信", body, "寄给" + self.name(target))
        return code

    def deliver(self, code):
        letter = self.letters[code]
        if letter.delivered is not None or letter.due > self.tick:
            return
        who = letter.target
        if who in self.transit:
            self.schedule(1, "deliver", who, priority=1, mail=code)
            return
        letter.delivered = self.tick
        self.people[who].inbox[code] = letter
        self.emit("deliver", who, f"一封署着{self.name(letter.sender)}名字的信送到{self.name(who)}手中。",
                  {who}, style="letter", channel="收到信封", mail=code)
        if who != "holmes":
            self.wakes[who].append("有一封尚未拆封的信，你可以选择现在拆读。")

    def read(self, who, code):
        p = self.people[who]
        if code not in p.inbox or who in self.transit:
            raise ValueError("没有这封待拆的信。")
        letter = p.inbox.pop(code)
        letter.opened = self.tick
        self.emit("read", who, self.name(who) + "拆开" + self.name(letter.sender) + "的来信。信上写道：“" + letter.body + "”",
                  {who}, style="letter", channel="拆信", mail=code)
        if who == "holmes":
            self.note("来信", letter.body, self.name(letter.sender))
        else:
            self.schedule(1, "wake", who, task="考虑刚拆读的来信，是否调整尚未执行的计划。")
        return letter.body

    def move(self, who, dest, duration, companions=()):
        loc = self.people[who].loc
        group = [who, *companions]
        if not loc or dest not in self.places[loc]["links"] or not set(group) <= self.present(loc):
            raise ValueError("这条路线眼下走不通。")
        if self.case == "students" and {dest, loc} == {"study", "court"}:
            self.door("open", who)
        names = "和".join(self.name(k) for k in group)
        self.emit("leave", who, names + "动身前往" + self.place(dest) + "。", style="action",
                  travelers=group, destination=dest)
        self.observe_visitors(loc, names + "离开了。")
        for k in group:
            self.people[k].intent = None
            self.people[k].loc = None
            self.transit[k] = (loc, dest, self.tick + duration)
        self.schedule_arrival(duration, who, group, dest)
        return duration

    def schedule_arrival(self, duration, who, group, dest):
        self.schedule(duration, "arrive", who, priority=0, group=group, dest=dest)

    def arrive(self, dest, who, group):
        for k in group:
            self.transit.pop(k)
            self.people[k].loc = dest
            self.people[k].route.append(self.place(dest))
        names = "和".join(self.name(k) for k in group)
        self.emit("arrive", who, names + "到了" + self.place(dest) + "。", loc=dest, travelers=group)
        self.observe_visitors(dest, names + "到了。")
        if "holmes" in group:
            revisiting = self.broker.paced and self.h.route.count(self.place(dest)) > 1
            if not revisiting:
                self.emit("setting", "现场", self.places[dest]["arrival"], set(group), loc=dest)
            self.new_opportunity(dest)
        if self.case == "hound" and "henry" in group:
            outside = dest == "moor" or self.broker.unified and dest == "merripit"
            self.flags["danger"] = ("有伴" if "watson" in group else "独行") if outside else "在庄"
            if "watson" in group and dest == "moor":
                self.schedule(1, "wake", "watson", task="已陪爵士到达，考虑把亲见的情况报告伦敦。")

    def door(self, op, who="holmes", method="纸条"):
        loc = self.people[who].loc
        if self.case != "students" or loc not in ("study", "court"):
            raise ValueError("这里不是那道书房外门。")
        door = self.objects["study_door"]
        audience = self.present(loc)
        if op == "seal":
            if door["state"] != "closed":
                return self.emit("blocked", who, "门敞着，标记横不到门缝上，须先把门掩好。", {who})
            if door.get("mark") == "intact":
                return self.emit("blocked", who, "门上的标记还在。", {who})
            if method == "纸条":
                if self.objects["paper"]["at"] != who:
                    return self.emit("blocked", who, "手边没有可用的纸条。", {who})
                self.change("paper", at="study_door", state="attached")
            self.change("study_door", mark="intact", method=method)
            msg = f"{self.name(who)}将一{('根' if method == '头发' else '张')}{method}夹在门缝里。"
        elif op == "check":
            audience = {who}
            msg = {"intact": "先前留下的标记还好好地夹在门缝里。",
                   "fallen": "标记已经落在地上。仅凭它还看不出是谁动过门。"}.get(door.get("mark"), "门上没有标记。")
        else:
            value = {"open": "open", "close": "closed"}[op]
            if door["state"] == value:
                return
            self.change("study_door", state=value)
            msg = self.name(who) + ("推开了书房门。" if op == "open" else "轻轻掩上了书房门。")
            if op == "open" and door.get("mark") == "intact":
                self.change("study_door", mark="fallen")
                if self.objects["paper"]["state"] == "attached":
                    self.change("paper", at=loc, state="fallen")
                msg += "门缝里的" + door["method"] + "掉了下来。"
        return self.emit("object", who, msg, audience)

    def new_opportunity(self, loc):
        visits = self.h.route.count(self.place(loc))
        nearby = [n for n in self.opportunities.values() if n.at == loc and n.expires > self.tick]
        proposal = self.world_agent.propose(self.scene(), loc, self.hour(), visits, nearby)
        if not proposal:
            return
        name, phrase, kind, ttl = proposal
        code = f"V{len(self.opportunities) + 1}"
        self.opportunities[code] = Opportunity(code, loc, kind, name, phrase, self.tick + ttl)
        self.emit("offer", "现场", phrase, opportunity=code, expires=self.tick+ttl)
        self.schedule(ttl, "expire", "现场", opportunity=code)

    def accept_offer(self, code):
        o = self.opportunities[code]
        if o.at != self.h.loc or o.expires <= self.tick or o.accepted:
            raise ValueError("那位过客已经不能接下这件事了。")
        if o.kind == "捎信":
            if self.people["watson"].loc == self.h.loc:
                raise ValueError("华生就在身边。")
            self.send("holmes", "watson", "请把你亲眼所见的新情况写信告诉我。", delay=1)
        else:
            self.emit("accepted", "holmes", "福尔摩斯请" + o.who + "留心片刻，记下来往的人。", opportunity=code)
        o.accepted = True

    def observe_visitors(self, loc, text):
        for o in self.opportunities.values():
            if o.at == loc and o.accepted and o.kind == "留意" and self.tick < o.expires:
                o.notes.append((self.tick, text))

    def visitor_report(self, o):
        """A temporary witness has just one local memory, with no access to the case."""
        present = self.h.loc == o.at
        field = "原话" if present else "正文"
        key = "visitor." + o.id
        seen = [text for _, text in o.notes]
        packet = {"身份": o.who, "地点": self.place(o.at), "留意期间亲眼所见的来往": seen,
                  "方式": "当面汇报" if present else "留一封便条"}
        answer = self.broker.call(key + (".speak" if present else ".letter"),
            "你受托短暂留意来往的人，现要离开。决定是否告诉委托人观察结果。"
            "只可谈亲眼看到的来往，没人经过时可说明观察期间的情况。不能猜身份、去向或来意。"
            f'以自己的口吻写一句话，返回 {{"{field}":"一句话，不汇报时留空"}}。',
            packet, accept=lambda r: isinstance(r.get(field), str) and len(r[field]) <= 140)
        line = short(answer[field], 140)
        if not line or novel_terms(line, str(seen)):
            return ""
        check = self.broker.call(key + ".audit",
            '逐项核实这句话是否仅报告所见。没有记录时只可说在留意期间没看见来往。'
            '捏造或弄反人物、时间、地点、方向均不通过。只返回 {"通过":true或false}。',
            {**packet, "待核": line}, temp=0, accept=lambda r: isinstance(r.get("通过"), bool))
        return line if check["通过"] else ""

    def expire(self, code):
        o = self.opportunities[code]
        if o.accepted and o.kind == "留意":
            trace = {}
            if self.broker.unified:
                desc = self.visitor_report(o)
                if desc:
                    kind, field = ("speak", "原话") if self.h.loc == o.at else ("letter", "正文")
                    trace["source_call"] = self._source("visitor." + o.id, kind, field, desc)
            else:
                desc = "".join(t for _, t in o.notes) or "我留神的这段工夫，没看见有人经过。"
            if not desc:
                self.log("withheld", o.who, "本次未留下报告。", at=o.at, opportunity=code)
            else:
                self.log("report", o.who, desc, at=o.at, opportunity=code, **trace)
                if self.h.loc == o.at:
                    self.emit("temp_speech", o.who, o.who + "说：“" + desc + "”", loc=o.at, **trace)
                    self.note("证词", desc, o.who)
                else:
                    # A temporary witness may report only her recorded observations.
                    key = f"L{len(self.letters)+1}"
                    self.letters[key] = Letter(o.who, "holmes", desc, self.tick, self.tick + 1)
                    self.schedule(1, "deliver", "holmes", priority=0, mail=key)
        self.emit("depart", o.who, o.who + "走了。", loc=o.at, opportunity=code)
