"""Player-facing actions over the same case books, clocks and evidence ledgers.

The original experiments and every recorded action keep their original rules.
An interactive game uses this adapter from the outset or from a manual handoff.
"""
from __future__ import annotations

from dataclasses import replace
import re
import recipient

from casebook import DATA, read_json
from direction import Action
from engine import Game, KERNELS, PLAYABLE, RECORDINGS
from play_scenes import PlayScenes
from play_voice import Voices
import play_input


def player_replay(case, playback):
    from casebook import CASES
    if case not in CASES or playback not in PLAYABLE:
        raise ValueError("没有可用的录制。")
    path = RECORDINGS / playback / (case + ".json")
    if not path.is_file():
        raise ValueError("没有可用的录制。")
    tape = read_json(path)
    return PlayerGame(case, strategy=tape["strategy"], recording=tape, playback=playback)


class PlayerGame(Voices, PlayScenes, Game):
    def __init__(self, case, **kw):
        self.playing = False
        super().__init__(case, **kw)
        self.script = read_json(DATA / "player" / (case + ".json"))
        self.extras = {"local." + r["id"]: r for r in self.script["extras"]}
        self.chapter = ""
        if not self.replaying:
            self.begin_play(fresh=True)

    def begin_play(self, fresh=False):
        if self.playing:
            return
        self.playing = True
        self.observations = read_json(DATA / "player" / "observations.json")
        if self.case == "league":
            self.book.materials["directions.answer_door"]["text"] = "应门的年轻人把脸刮得很干净。"
        self.broker.schema = KERNELS["current"]
        self.broker.legacy = False
        if fresh:
            for i, text in enumerate(self.script.get("opening", [])):
                text = text.removeprefix("华生手记\n")
                self.story[i]["text"] = ("华生手记\n" if i == 0 else "") + text
            for who, person in self.people.items():
                person.opening = [row["text"].removeprefix("华生手记\n")
                                  for row, beat in zip(self.story, self.book.opening) if who in beat["heard"]]
            if room := self.script["places"].get(self.h.loc):
                self.tell("scene", room)
        for loc, description in self.script["places"].items():
            if loc in ("court", "first", "second"):
                description = self.places[loc]["arrival"] + "\n" + description
            self.places[loc]["arrival"] = description
        for loc in ("gallery", "merripit", "mire", "vault"):
            if loc in self.places:
                self.places[loc]["image"] = loc
        if self.case == "hound":
            self.setup_moor(fresh)
        self.phrase_records()
        self.chapter = self.phase()

    def available(self):
        choices = super().available()
        if not self.playing or self.done:
            return choices
        here, known = self.present(self.h.loc), self.known()
        actions = []
        for a in choices:
            if (not self.accessible(a, known)
                    or a.kind == "move" and self.travel_cost(a.key) >= self.minutes_left()):
                continue
            name = self.script["labels"].get(a.key, a.label) if a.kind != "solve" else a.label
            if a.kind == "solve" and self.case == "league" and (self.flags.get("hands_on") or self.tick >= 23):
                name = {"0": "从当铺柜台的失物着手，逐件核对典当清单",
                        "1": "根据地库守夜的见闻，说明有人借抄书调开店主、从当铺打通地道",
                        "3": "请董事长开箱清点金币，核查地库与当铺之间的地底"}.get(a.key, name)
            if a.kind == "ask" and self.attempts[a.key] and not name.startswith("再问"):
                if line := self.follow_up(a):
                    name = "追问" + self.name(a.target) + " · " + line
                    a = replace(a, text=line)
                else:
                    name = "再问一次 · " + name
            actions.append(replace(a, label=name))
        more = []
        for key, r in self.extras.items():
            if r["loc"] != self.h.loc or self.attempts[key] or r.get("who", "holmes") not in here:
                continue
            if not set(r.get("requires", ())) <= known:
                continue
            if key == "local.suspect" and "gloves.private_meeting" in known:
                continue
            if r["loc"] == "vault" and self.objects["paving_stone"]["state"] != "closed_over_void":
                continue
            more.append(Action("ask" if r.get("who") else "inspect", key, r["label"], r.get("who", "")))
        self.special_choices(actions, more, here, known)
        if self.flags.get("breach_pending") or self.flags.get("hound_close") and self.h.loc == "moor":
            return [a for a in actions if a.key in ("cover", "intercept", "wait")]
        # Surface alternatives after the core observations, ahead of movement.
        i = next((i for i, a in enumerate(actions) if a.kind in ("move", "wait")), len(actions))
        actions[i:i] = more
        return actions

    def parse(self, text, options):
        if not self.playing:
            return super().parse(text, options)
        a = play_input.interpret(self, text, options)
        if a is not None:
            return a
        return super().parse(text, options)

    def detect(self, options):
        if not self.playing:
            return super().detect(options)
        # The historical offline tour is a distinct, explicitly labelled policy.
        if not self.broker.live:
            if urgent := next((a for a in options if a.key in ("intercept", "cover")), None):
                return urgent
            return self.demo_choice(options)
        return super().detect([a for a in options if a.key not in self.extras and not a.key.startswith("scene.")])

    def _apply(self, action, text):
        if self.done:
            raise ValueError("调查已经结束。")
        if not self.playing and self.replaying and (text or action not in ("auto", "hint")):
            # Translate a visible button by identity before changing the menu.
            previous = next((a for i, a in enumerate(self.available()) if self.mask(i) == action), None)
            self.replaying = False
            self.broker.tape = self.transition = None
            self.begin_play()
            if previous and not text:
                action = next((self.mask(i) for i, a in enumerate(self.available())
                               if (a.kind, a.key) == (previous.kind, previous.key)), "")
                if not action:
                    raise ValueError("这项操作在接手时已不适用。可以先用输入框说明打算。")
        if not self.playing:
            result = super()._apply(action, text)
            if not self.replaying and not self.done:
                self.begin_play()
            return result
        if text and not recipient.is_speech(text) and not play_input.DECLARATION.match(text.strip()) and not play_input.REFUSE.search(text):
            if (play_input.DISPOSE.search(text) and not self.flags.get("breach_pending")
                    and not (self.flags.get("arrested") and "移交" in text)):
                if not any(a.kind == "solve" for a in self.available()):
                    raise ValueError("手里的证据还不足以正式结案。可以先用“我怀疑……”写进手记。")
                if self.expose_at == self.turns:
                    raise ValueError("请在「行动与结案」中核对处置，再确认提交。")
                action, text = self.mask("theories"), ""
        if action == "hint" and not text and (tip := self.local_hint()):
            self.tell("hint", tip)
            self.rev += 1
            return
        previous = self.turns
        result = super()._apply(action, text)
        if self.turns != previous:
            self.chapter = self.phase()
        return result

    def execute(self, a):
        if not self.playing:
            return super().execute(a)
        if a.key in self.extras:
            self.play_detail(a)
            duration = 1
        elif a.key in ("intercept", "cover", "protect", "get_watson", "hide", "ambush", "wait_dark",
                        "wait_light", "listen_again", "visit_later", "carry_lamp", "transfer",
                        "guard_henry", "watch_window", "supper"):
            return self.act_in_scene(a)
        elif a.kind == "wait":
            self.emit("wait", "holmes", self.wait_line(), {"holmes"}, style="action")
            return 1
        elif a.kind == "move":
            cost = self.travel_cost(a.key)
            if cost > self.minutes_left():
                raise ValueError("往这条路走，会赶不上时限。你仍可留在这里调查或查阅案卷。")
            super().execute(a)
            return 0
        else:
            duration = super().execute(a)
        if duration and not self.done:
            # Opening a letter or asking a question no longer costs an hour.
            minutes = {"read": 3, "ask": 6, "say": 4, "inspect": 9, "assign": 5, "other": 4}.get(a.kind, 5)
            if a.key.startswith("deduce.") or a.key == "boots":
                minutes = 3
            if a.key in ("kennel", "prints", "track"):
                minutes = 18
            if a.key == "signal":
                minutes = 60 - self.minute_offset
            self.elapse_minutes(minutes)
        return 0

    def inspect(self, a):
        if self.playing and a.key == "check_tracks":
            self.examine(["prints.track_side"])
            return
        if self.playing and a.key == "candle" and self.objects["candle"]["state"] == "lit":
            self.flags["watched"].add("holmes")
        super().inspect(a)

    def examine(self, keys, who="holmes", shared=False):
        # The public inquest did not contain Mortimer's confidential observation.
        if self.playing and self.case == "hound" and "doctor.hound_tracks" not in self.known(who):
            keys = [k for k in keys if k != "prints.track_side"]
        return super().examine(keys, who, shared)

    def describe_observation(self, keys, text):
        return self.observations.get(" ".join(keys), text) if self.playing else text

    def play_detail(self, a):
        r = self.extras[a.key]
        target = r.get("who")
        if target:
            if target not in self.present(self.h.loc):
                raise ValueError("那位说话人已经离开。")
            if a.text:
                self.speak("holmes", a.text, target=target, private=a.private, purpose="question")
            else:
                self.emit("aside", "holmes", "福尔摩斯" + a.label + "。", {"holmes"}, style="action")
            self.speak(target, r["text"], target="holmes", private=a.private, purpose="reply")
            source = self.name(target)
        else:
            self.emit("inspect", "holmes", "福尔摩斯" + a.label + "。", {"holmes"}, style="action")
            self.emit("fieldwork", "现场", r["text"], {"holmes"}, refs=r["refs"])
            source = self.place()
        self.note("见闻", r["text"], source)

    def minutes_left(self):
        return max(0, (self.deadline-self.tick)*self.book.world["minutes_per_tick"]-self.minute_offset)

    def travel_cost(self, dest, start=None):
        edge = {start or self.h.loc, dest}
        if self.case == "students":
            return 12 if "field" in edge else 4
        if self.case == "league":
            return 25 if edge & {"baker", "office"} else 4
        if edge == {"station", "hall"}:
            return 180
        if "gallery" in edge:
            return 5
        if "coombe" in edge:
            return 45
        return 40 if "mire" in edge else 25

    def schedule_arrival(self, duration, who, group, dest):
        if not self.playing or who != "holmes":
            return super().schedule_arrival(duration, who, group, dest)
        # A five-minute walk does not consume the rest of a full world tick.
        # Characters in transit cannot overhear a conversation at either end.
        minutes = self.travel_cost(dest, self.transit[who][0])
        self.elapse_minutes(minutes)
        self.arrive(dest, who, group)

    def view(self):
        v = super().view()
        left = self.minutes_left()
        h, m = divmod(left, 60)
        length = (str(h)+"小时" if h else "") + (str(m)+"分" if m or not h else "")
        v.update(turn=self.turns, timeLeft=length, remainingMinutes=left, intro=self.script["intro"],
                 company=[self.name(k) for k in sorted(self.visible_people())],
                 chapter=self.chapter, tapeLength=self.tape_end)
        if self.playing:
            options = {self.mask(i): a for i, a in enumerate(self.available())}
            for item in v["choices"]:
                a = options.get(item["id"])
                if not a:
                    item["preview"] = True
                    item["priority"] = 2
                    continue
                item["priority"] = self.suggestion_rank(a)
                if a.kind == "move":
                    minutes = self.travel_cost(a.key)
                    item["duration"] = str(minutes//60)+"小时" if minutes%60 == 0 else str(minutes)+"分"
                if a.kind == "read" and a.key in self.h.inbox:
                    time = next((e["time"] for e in self.events if e.get("mail") == a.key and e["kind"] == "send"), "")
                    if time:
                        item["label"] += " · 写于 " + time
        return v

    def suggestion_rank(self, a):
        """Prefer a time-sensitive event and things in the current room."""
        if a.key in ("cover", "intercept", "carry_lamp", "visit_later", "signal", "listen_again"):
            return 0
        if a.key in ("ambush", "supper"):
            return 1 if self.tick >= 26 else 7
        if a.kind == "read" or a.private or a.key in ("warning_outside", "initials", "correspondence", "hide"):
            return 1
        if a.key.startswith("deduce."):
            topic = a.key.split(".")[1]
            if self.book.tools.get(topic, {}).get("loc") != self.h.loc:
                return 7
        if a.key in ("boots", "warning") and self.h.loc not in ("station", "london"):
            return 7
        if a.kind == "move":
            return 5 if self.h.route.count(self.place(a.key)) == 0 else 6
        if a.kind in ("wait", "assign", "other") and a.key != "wait_dark":
            return 8
        return 3 if not self.attempts[a.key] else 4

    def visible_people(self):
        people = self.present(self.h.loc) - {"holmes"}
        if self.h.loc == "merripit" and self.closed_house():
            people.discard("stapleton")
        if self.h.loc == "moor" and (self.night() or not self.flags.get("met_neighbor")):
            people.discard("beryl")
        if "ross" in people and not self.flags.get("arrested"):
            people.remove("ross")
        if "clerk" in people and (self.flags.get("breach_pending") or
                                  not self.flags.get("ajar") and not self.flags.get("arrested")):
            people.remove("clerk")
        return people

    def present(self, loc):
        people = super().present(loc)
        if self.playing and self.case == "hound":
            if loc == "moor" and (self.night() or self.h.loc == "moor" and not self.flags.get("met_neighbor")):
                people.discard("beryl")
            if loc == "merripit" and (self.hour() >= 22 or self.hour() < 7):
                people.discard("stapleton")
            if loc == "coombe" and not 8 <= self.hour() < 19:
                people.discard("laura")
        return people
