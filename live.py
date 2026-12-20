"""Live Baker Street. Human and autonomous turns both run Game._apply.

The controller owns Holmes's words and actions only. All other characters
use the same individual memories, bidding, dialogue and timed jobs. No
scripted game or recording is used to recover a failed request.
"""
from __future__ import annotations

from dataclasses import replace
import re

from agents import Bid, Decision, short
from casebook import DATA, read_json
from dialogue import PHYSICAL
from direction import Action
from engine import Game
from itinerary import Itinerary
from live_moor import LiveMoor
from live_memory import enrich
from model import ModelError
import play_input


class LiveGame(LiveMoor, Game):
    playing = True  # third-person rendering of committed events
    def __init__(self, case, *, ask, tag="demo", strategy="react", strict=True):
        if not callable(ask) or not strict:
            raise ValueError("实时调查需要模型连接。可单独查看历史录制。")
        super().__init__(case, ask=ask, tag=tag, strategy=strategy, strict=True)
        self.broker.unified = True
        self.detective.field = Itinerary()
        self.broker.tag = f"{tag}/{self.id}"
        self._used_sources = set()
        # The common prologue ends before the first investigation step.
        # Whitelist descriptive material. Never offer an answer or an ending
        # from a scene file as a candidate for a character.
        data = read_json(DATA / "live" / (case + ".scene.json"))
        self.script = {key: data[key] for key in ("aliases", "intro", "labels")}
        self.extras = {"local." + row["id"]: row for row in data["extras"] if not row.get("who")}
        self.observations = read_json(DATA / "player" / "observations.json")
        for i, text in enumerate(data.get("opening", [])):
            self.story[i]["text"] = ("华生手记\n" if i == 0 else "") + text.removeprefix("华生手记\n")
        for who, person in self.people.items():
            person.opening = [row["text"].removeprefix("华生手记\n")
                              for row, beat in zip(self.story, self.book.opening) if who in beat["heard"]]
        for loc, description in data["places"].items():
            self.places[loc]["arrival"] = description
            if loc in ("gallery", "merripit", "mire", "vault"):
                self.places[loc]["image"] = loc
        self.tell("scene", self.places[self.h.loc]["arrival"])
        self.moor_questions = {}
        if case == "hound":
            self.setup_moor()
            # A search can find the right boot before Henry agrees to show
            # the left one. The ledger still checks both stamps and sides.
            self.book.tools["scent"]["requires"] = ["kennel"]
            self.book.tools["owner"]["requires"] = []
            self.script["aliases"]["scent"].extend(["路标旁", "棉花草"])
        enrich(self)
        for key, item in self.followups.items():
            self.script["aliases"][key] = item["aliases"]
        self.opening_count = len(self.story)

    def visible_people(self):
        return self.present(self.h.loc) - {"holmes"}

    def background_exchange(self, who, cue="", *, letter=False):
        # On long journeys a single action can cross several deadlines.
        # Do not interview the same witnesses twice before the player
        # arrives. The letter is still read and the scheduled decisions
        # resolve at their normal times.
        if self.flags.get("remote_turn") == self.broker.tick:
            return
        n = len(self.events)
        super().background_exchange(who, cue, letter=letter)
        if any(e["kind"] == "speech" for e in self.events[n:]):
            self.flags["remote_turn"] = self.broker.tick

    def minutes_left(self):
        return max(0, (self.deadline - self.tick) * self.book.world["minutes_per_tick"] - self.minute_offset)

    def travel_cost(self, dest, start=None):
        edge = {start or self.h.loc, dest}
        if self.case == "students":
            return 12 if "field" in edge else 4
        if self.case == "league":
            return 25 if edge & {"baker", "office"} else 4
        if "station" in edge:
            return 180 if "hall" in edge else 20
        if "gallery" in edge:
            return 5
        if "coombe" in edge:
            return 45
        return 40 if "mire" in edge else 25

    def available(self):
        if self.done:
            return []
        actions, known = [], self.known()
        for a in super().available():
            if a.kind == "move" and self.travel_cost(a.key) >= self.minutes_left():
                continue
            if a.key == "kin" and "signal.answer_light" not in known:
                continue
            if a.key == "howl" and not self.night():
                continue
            if a.key == "signal" and self.objects["candle"]["state"] != "lit":
                continue
            if a.key == "slabs" and self.objects["paving_stone"]["state"] != "closed_over_void":
                continue
            if a.kind in ("ask", "inspect"):
                label = self.script["labels"].get(a.key, a.label)
                if a.kind == "ask" and self.attempts[a.key] and not label.startswith("再问"):
                    label = "再问 · " + label
                a = replace(a, label=label)
            if a.key in ("gloves", "kin"):
                a = replace(a, private=True, label="私下" + a.label)
            actions.append(a)
        for key, row in self.extras.items():
            if (row["loc"] == self.h.loc and not self.attempts[key]
                    and set(row.get("requires", [])) <= known
                    and (row["loc"] != "vault" or self.objects["paving_stone"]["state"] == "closed_over_void")):
                actions.append(Action("inspect", key, row["label"]))
        if self.case == "hound":
            self.moor_choices(actions)
            if self.hour() >= 22 or self.hour() < 7:
                dawn = (7 - self.hour()) % 24 * 60 - self.minute_offset
                if dawn < self.minutes_left():
                    actions.append(Action("wait", "wait_light", "等到清晨七点，有动静便停下"))
            if (self.h.loc == "gallery" and self.objects["candle"]["state"] == "lit"
                    and "signal.answer_light" not in known and not any(a.key == "signal" for a in actions)):
                actions.append(Action("inspect", "signal", "守在西窗，留意远处是否有光亮"))
            if ("doctor.hound_tracks" in known and "prints.moor_gate" in known
                    and "prints.track_side" not in known and self.h.loc == "moor"):
                actions.append(Action("inspect", "check_tracks", "回到白木门旁，核对医生说的犬印方位"))
        for key, item in self.followups.items():
            if (item["loc"] == self.h.loc and item["who"] in self.visible_people()
                    and not self.attempts[key] and known.issuperset(item["requires"])):
                actions.append(Action("ask", key, item["label"], item["who"], private=item["private"]))
        if self.case == "league" and self.h.loc == "vault" and self.tick < 22:
            actions.append(Action("other", "hide", "伏在木箱后，守候到夜间有动静时"))
        return actions

    def parse(self, text, options):
        raw = text.strip()
        if not 1 <= len(raw) <= 300:
            raise ValueError("请用一至三百字说明一件事。")
        if re.fullmatch(r"(?:我想|准备|我要|申请|现在)?(?:提交结论|提交推断|结案|破案|结束调查)[！。]?", raw):
            raise ValueError("请在行动中展开已收集证据支持的推断，再确认一项。" if
                             any(a.kind == "solve" for a in options) else "手里的证据还不足以正式结案。")
        # Continue an adjacent pair without replacing a player's answer with
        # the menu's default question. The recipient must still be here.
        prefix = re.match(r"^(?:是的|不错|当然|有劳|正是|好[啊吧的]?|可以|那就|劳驾|请吧|请给我看|麻烦您)", raw)
        tail = raw[prefix.end():].lstrip("，,。 ") if prefix else raw
        addressed, body = play_input.identify(self, tail)
        # "华生，请去窗外看看" addresses Watson. It is not a move by Holmes.
        if (addressed == "watson" and self.case == "students" and self.h.loc == "study"
                and "watson" in self.visible_people() and "窗" in body and not re.search(r"一起|咱们|我们|一同", body)):
            private = play_input.recipient.is_private(tail)
            return Action("say", "say", "向华生问起格窗", addressed, body if private else raw, private)
        if prefix and not play_input.identify(self, raw)[0]:
            # A new vocative takes precedence over the last speaker's offer.
            if addressed or re.match(r"(?:请|让|派|叫)华生", tail):
                new = play_input.interpret(self, tail, options)
                if new and new.target:
                    return replace(new, text=new.text if new.private else raw)
                return new
            prev = next((e for e in reversed(self.events) if e["kind"] == "speech"
                         and e["step"] == self.turns and e["at"] == self.h.loc and "holmes" in e["to"]), None)
            if (prev and prev["target"] == "holmes" and prev["who"] in self.visible_people()
                    and (prev["purpose"] in ("offer", "ask") or "？" in prev["text"])):
                # Preserve an outstanding physical request, but never
                # authorize a different transaction on a bare "yes".
                return Action("say", "say", "答复" + self.name(prev["who"]), prev["who"], raw, prev["private"])
        try:
            a = play_input.interpret(self, raw, options)
        except ValueError:
            if self.player_turn:
                raise
            return None
        if a is None:
            a = super().parse(raw, options)
        if a and a.kind == "ask" and not a.text and re.search("您|你|请|劳驾|能否|有劳|[?？]", raw):
            a = replace(a, text=raw)
        return a

    def converse(self, a):
        # A request typed in free language and the same request from the
        # detective's planner have identical physical preconditions.
        if a.kind in ("ask", "say") and a.target and a.text and a.key not in PHYSICAL:
            matches = [o for o in self.available() if o.target == a.target and o.key in PHYSICAL
                       and self.request_matches(o.key, a.text)]
            if len(matches) == 1:
                a = replace(matches[0], text=a.text, private=a.private)
        if not a.text and self.player_turn:
            question = self.moor_questions.get(a.key) or self.followups.get(a.key, {}).get("question")
            if question:
                a = replace(a, text=question)
        if not a.text and not self.player_turn:
            # A selected conversational action is an intention, not a quote.
            d = self.detective.last_choice or Decision("ask")
            line, _ = self.h.speak(self.scene(), d, a.label, "")
            if not line:
                raise ModelError("empty_question")
            a = replace(a, text=line)
        return super().converse(a)

    def _source(self, who, kind, field, text):
        """Reject any NPC words that cannot be traced to this turn and role."""
        prefix = f"{self.broker.tick}.{who}.{kind}."
        for key in reversed(self.broker.output):
            if key.startswith(prefix) and key not in self._used_sources:
                row = self.broker.output[key]
                raw = short(row.get(field), 180) if row else ""
                # Verification can retain a contiguous clause of a draft.
                if text.strip() and text in raw:
                    self._used_sources.add(key)
                    return key
        raise ModelError("unattributed_" + kind)

    def speak(self, who, line, **kw):
        source = self._source(who, "speak", "原话", line) if who != "holmes" else (
            "player" if self.player_turn else "detective")
        # A private aside already carries the attribution in its verb.
        if kw.get("private") or re.search("蹙|眉头|垂下眼|神色|紧绷", kw.get("gesture", "")):
            kw["gesture"] = ""
        event = super().speak(who, line, **kw)
        event["source_call"] = source
        return event

    def send(self, who, target, body, delay=2):
        source = self._source(who, "letter", "正文", body) if who != "holmes" else (
            "player" if self.player_turn else "detective")
        code = super().send(who, target, body, delay)
        self.events[-1]["source_call"] = source
        return code

    def announce_conclusion(self, goal):
        # A person addressed in the room may react to the detective's
        # proposal. No one is told the answer key or the verdict.
        proposal = goal["label"]
        target = next((k for k in sorted(self.visible_people())
                       if self.name(k).split("·")[-1].removesuffix("爵士") in proposal), "")
        if not target:
            return super().announce_conclusion(goal)
        p = self.people[target]
        heard = "福尔摩斯提出一项处置意见，" + proposal + "。"
        self.emit("conclusion", "holmes", heard, {target, "holmes"}, style="action")
        d = p.decide(self.scene(target), heard,
                     {"reply": "就意见作答", "decline": "对其中的判断提出异议", "quiet": "不表态"},
                     Decision("quiet"), kind="exchange", extra={"实际听众": [self.h.name],
                     "提示": "这是他的提议，还没有执行。只说你本人能承认或反驳的事，不代任何人作决定。"})
        self.log("decision", target, d.verb, trigger=heard, basis=d.basis)
        if d.verb != "quiet":
            p.engage(d, self.tick, self.h.name)
            bid = Bid(target, d.verb, "holmes", self.tick, self.tick)
            line, gesture, spans = self.realize(bid, d, heard)
            if line:
                self.speak(target, line, target="holmes", private=True,
                           gesture=gesture, spans=spans, purpose=d.verb)

    def willing_to_join(self, who, dest):
        person = self.people[who]
        reason = "福尔摩斯准备动身前往" + self.place(dest) + "。根据自己的责任和你们刚说的话，自行决定是否同行。"
        d = person.decide(self.scene(who), reason, {"join": "一同前往", "stay": "留下办自己的事"},
                          Decision("stay"), kind="travel")
        person.adopt(d, self.tick, partner=self.h.name, dialogue=True)
        self.log("decision", who, d.verb, trigger=reason, basis=d.basis)
        return d.verb == "join"

    def move(self, who, dest, duration, companions=()):
        if who == "holmes":
            companions = [k for k in companions if self.willing_to_join(k, dest)]
        return super().move(who, dest, duration, companions)

    def schedule_arrival(self, duration, who, group, dest):
        if who != "holmes":
            return super().schedule_arrival(duration, who, group, dest)
        # A map edge consumes minutes. The party is absent from both rooms
        # while any intervening jobs are being resolved.
        self.elapse_minutes(self.travel_cost(dest, self.transit[who][0]))
        self.arrive(dest, who, group)

    def describe_observation(self, keys, text):
        description = self.observations.get(" ".join(keys), text)
        if self.h.loc == "mire" and self.night() and any(k.startswith("kennel.") for k in keys):
            return "福尔摩斯提灯照向脚边。" + description
        return description

    def examine(self, keys, who="holmes", shared=False):
        if self.case == "hound" and "doctor.hound_tracks" not in self.known(who):
            keys = [k for k in keys if k != "prints.track_side"]
        if self.case == "students" and keys == ["practice.stature"] and keys[0] in self.known(who):
            return ""
        return super().examine(keys, who, shared)

    def execute(self, a):
        if self.broker.tick and self.transit:
            self.en_route()
        if a.key == "wait_light" and self.case == "hound":
            self.emit("wait", "holmes", "福尔摩斯决定等到清晨，有动静便起身。", {"holmes"}, style="action")
            while self.tick < self.deadline and self.hour() != 7:
                start = len(self.events)
                self.advance(1)
                if any("holmes" in e["to"] and e["kind"] in {
                        "deliver", "speech", "report", "arrive", "leave", "event", "escort", "object"}
                       for e in self.events[start:]):
                    break
            if self.hour() == 7:
                self.tell("scene", "天光已透，清晨七点了。")
            return 0
        if a.kind == "move":
            if self.travel_cost(a.key) >= self.minutes_left():
                raise ValueError("这趟路来不及了。")
            group = [k for k in self.visible_people()
                     if (k == "watson" and self.case != "hound") or (k == "merryweather" and self.h.loc == "vault")]
            if self.case == "hound":
                self.flags["watched"].discard("holmes")
            self.move("holmes", a.key, 1, sorted(group))
            return 0
        if a.key == "check_tracks":
            self.examine(["prints.track_side"])
        elif a.key in self.extras:
            r = self.extras[a.key]
            self.emit("inspect", "holmes", "福尔摩斯" + a.label + "。", {"holmes"}, style="action")
            self.emit("fieldwork", "现场", r["text"], {"holmes"}, refs=r["refs"])
            self.note("见闻", r["text"], self.place())
        elif a.key == "hide" and self.h.loc == "vault":
            self.emit("wait", "holmes", "福尔摩斯在两排木箱之间伏下身来，朝地面侧过耳朵。", {"holmes"}, style="action")
            self.flags["protection"] = "伏击"
            return max(1, 24 - self.tick)
        elif self.case == "hound" and self.moor_execute(a):
            pass
        else:
            if a.key == "candle" and self.objects["candle"]["state"] == "lit":
                self.flags["watched"].add("holmes")
            duration = super().execute(a)
            if self.done or a.kind == "wait":
                return duration
        minutes = {"ask": 5, "say": 4, "read": 3, "inspect": 9, "assign": 5}.get(a.kind, 4)
        if a.key in ("kennel", "prints", "track"):
            minutes = 18
        if a.key == "signal":
            minutes = self.book.world["minutes_per_tick"] - self.minute_offset
        self.elapse_minutes(minutes)
        return 0

    def view(self):
        v = super().view()
        left = self.minutes_left()
        h, m = divmod(left, 60)
        length = (str(h)+"小时" if h else "") + (str(m)+"分" if m or not h else "")
        v.update(turn=self.turns, timeLeft=length, remainingMinutes=left, intro=self.script["intro"],
                 company=[self.name(k) for k in sorted(self.visible_people())],
                 chapter=self.outcome if self.done else self.place(), tapeLength=0,
                 openingCount=self.opening_count, calls=len(self.broker.output),
                 voiceDrafts=sum(".speak." in k and ".holmes." not in k for k in self.broker.output))
        # Only disclose lines that the detective actually heard. A reply
        # rejected by a verifier or spoken offstage must stay private.
        actions = [e for e in self.events if e["kind"] == "act" and e["who"] == "holmes"]
        v["delegatedTurns"] = sum(e.get("controller") == "agent" for e in actions)
        v["heardLines"] = [{"turn": e["step"], "speaker": self.name(e["who"]), "text": e["text"]}
                           for e in self.events if e["kind"] == "speech" and e["who"] != "holmes"
                           and "holmes" in e["to"] and e.get("source_call") in self.broker.output]
        options = {self.mask(i): a for i, a in enumerate(self.available())}
        for item in v["choices"]:
            a = options.get(item["id"])
            if not a:
                item.update(preview=True, priority=2)
                continue
            item["priority"] = (1 if a.kind == "read" or a.private or a.key == "signal" else
                                5 if a.kind == "move" else 7 if a.kind in ("wait", "other", "assign")
                                else 4 if self.attempts[a.key] else 3)
            if a.kind == "move":
                minutes = self.travel_cost(a.key)
                item["duration"] = str(minutes//60)+"小时" if minutes%60 == 0 else str(minutes)+"分"
        return v
