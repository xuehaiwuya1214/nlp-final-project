"""Baker Street MAS. Shared interaction boundary for players, agents and recordings."""
from __future__ import annotations

import copy
import re
import secrets
from collections import Counter
from pathlib import Path

import affordances
import pacing
import recipient
import reflection
import openings
from agents import Broker, KERNELS, attributes_claim
from casebook import CASES, DATA, CaseBook, Entry, read_json
from detective import Detective
from dialogue import PHYSICAL
from interactions import SceneConversation
from grounding import draft_issue, repair_action
from direction import Action, novel_terms
from itinerary import Itinerary

ROOT = Path(__file__).resolve().parent
RECORDINGS = ROOT / "recordings"
PLAYABLE = tuple(f"trial{i:02d}" for i in range(2, 13)) + (
    "stage02", "stage03", "stage04", "stage05", "stage06", "return1", "return2", "return3")

# A relevant atomic observation is required for consequential conclusions.
NEEDED = {
    "desk": {"desk.hollow_clay", "desk.cut_direction"}, "proofs": {"proofs.relocked"},
    "key": {"key.forgot_key"}, "gloves": {"gloves.hide_gloves", "gloves.private_meeting"},
    "practice": {"practice.training", "practice.shown_spikes"}, "track": {"track.spike_test"},
    "hours": {"hours.shift", "hours.no_leave"}, "notice": {"notice.dissolution"},
    "cellar": {"cellar.camera"}, "slabs": {"slabs.hollow_sound"}, "row": {"row.frontages"},
    "signal": {"signal.answer_light"}, "path": {"path.crossing"}, "scent": {"scent.right_stamp"},
    "owner": {"owner.left_stamp"}, "doctor": {"doctor.heart"}, "likeness": {"likeness.living_features"},
}


def catalog():
    return [{k: row[k] for k in ("id", "title", "lead")}
            for row in (read_json(DATA / "cases" / (c + ".json")) for c in CASES)]


class Game(SceneConversation):
    def __init__(self, case, *, ask=None, tag="demo", strategy="react", strict=False, recording=None,
                 playback="trial03", kernel="current"):
        if case not in CASES:
            raise ValueError("没有这份委托。")
        if playback not in PLAYABLE:
            raise ValueError("没有这次录制。")
        if kernel not in KERNELS:
            raise ValueError("没有这套交互策略。")
        self.playback = playback
        broker = Broker(ask, tag, strict)
        broker.schema = KERNELS[kernel]
        super().__init__(CaseBook(case), broker)
        self.id = secrets.token_hex(16)
        self.outcomes = read_json(DATA / "outcomes" / (case + ".json"))
        self.pending_speech = {}
        self.requests = {}
        self.detective = Detective(self.h, self.broker, case, strategy)
        self.attempts = Counter()
        self.expose_at = -1
        self.solved = None
        self.tape_end = 0
        self.turns = 0
        self.replaying = False
        self.problems = []
        self.transition = None
        if recording:
            if recording.get("case") != case or recording.get("schema") not in (3, *KERNELS.values()) or ask:
                raise ValueError("这份录制无法播放。")
            self.broker.schema = recording["schema"]
            if "transition" in recording:
                after = recording["transition"]
                if not isinstance(after, int) or recording["schema"] != 11 or not 0 < after < recording["steps"]:
                    raise ValueError("录制的续演位置无效。")
                self.transition = after
                self.broker.schema = 6
            self.broker.legacy = recording["schema"] == 3
            self.replaying = True
            self.broker.tape = recording["calls"]
            self.tape_end = recording["steps"]

    def supported(self, goal):
        known, topics = self.known(), self.topics()
        if not all(k in topics and NEEDED.get(k, set()) <= known for k in goal["requires"]):
            return False
        for t in ("scent", "likeness"):
            if t in goal["requires"] and not any(
                    k.startswith(t + ".") for k in self.flags.get("inferences", ())):
                return False
        return True

    def verbs(self):
        if self.case != "students" or self.h.loc not in ("study", "court"):
            return {}
        return {"close": "掩上书房门", "open": "推开书房门", "seal": "在关好的门缝上作标记",
                "check": "复查自己先前留下的标记"}

    def local_checks(self):
        """Only objects already visible, and only after the first inspection if required."""
        seen = self.known()
        for item in self.book.fieldwork.get(self.h.loc, ()):
            if set(item.get("requires", ())) <= seen:
                yield item

    def available(self):
        if self.done:
            return []
        here, known, topics = self.present(self.h.loc), self.known(), self.topics()
        actions, followups = [], []
        for code, msg in self.h.inbox.items():
            actions.append(Action("read", code, "拆阅" + self.name(msg.sender) + "的信"))
        if self.floor.pending:
            self.floor.valid(here, self.tick)
            if self.floor.pending:
                actions.append(Action("other", "resume", "听刚才要开口的人把话说完"))
        for key, row in self.book.tools.items():
            portable = key == "boots" or (key == "warning" and self.objects["warning"]["at"] == "holmes")
            if (row["loc"] != self.h.loc and not portable) or not set(row["requires"]) <= topics:
                continue
            target = row.get("ask")
            if key == "signal" and not self.night():
                continue
            if key == "likeness" and "stapleton" not in here:
                continue
            if key == "knees" and "clerk" not in here:
                continue
            if target:
                if target not in here:
                    continue
                aux = set(self.book.parts(key, "memory", "cover"))
                full = aux and aux <= known
                if self.broker.schema >= 7 and key in PHYSICAL:
                    # A witness can talk about both shoes without displaying
                    # either. Their knowledge is not a receipt for the act.
                    observed = set(self.book.parts(key, "observe", "event"))
                    full = bool(observed) and observed <= known
                incomplete = self.broker.unified and not NEEDED.get(key, set()) <= known
                if not incomplete and key in topics and (full or self.attempts[key] >= 2 or key in ("borrow", "compare", "door", "slabs")):
                    continue
                a = Action("ask", key, ("再问一次 · " if self.attempts[key] else "") + row["label"], target)
                (followups if self.attempts[key] else actions).append(a)
            elif key not in topics:
                actions.append(Action("inspect", key, row["label"]))
        for k, needed in self.book.world["requires"].items():
            if k not in self.flags.get("inferences", set()) and self.h.ledger.can_compare(k):
                topic = k.split(".")[0]
                subject = {"row":"当铺和背街各家的位置", "cuff":"左右袖口的磨痕", "article":"剪口的接痕",
                           "ink":"笔画上的墨迹", "likeness":"古画和眼前的面孔", "scent":"两只靴子的厂记",
                           "window":"站在格窗外的视线", "paving":"石板的回声", "pencil":"笔屑形态",
                           "borrow":"借来的文具和桌上的笔屑", "compare":"拉斯的文具和笔屑"}
                actions.append(Action("inspect", "deduce." + k, "仔细比对" + subject[topic]))
        for item in self.local_checks():
            if item["object"] == "军用地形图" and not self.attempts["field.军用地形图"]:
                actions.append(Action("inspect", "field.军用地形图", "摊开军用地形图，核对庄园四周的地势"))
        if not self.broker.legacy:
            actions.extend(affordances.choices(self))
        for dest in self.places[self.h.loc]["links"]:
            actions.append(Action("move", dest, "去" + self.place(dest)))
        actions.extend(followups)
        for uid, item in self.opportunities.items():
            if item.at != self.h.loc or item.expires <= self.tick or item.accepted:
                continue
            if item.kind == "捎信" and "watson" in here:
                continue
            ask = "捎一封催询近况的信给华生" if item.kind == "捎信" else "帮忙留意接下来的过客"
            actions.append(Action("assign", uid, "请" + item.who + ask))
        if self.case == "hound" and "watson" not in here:
            actions.append(Action("assign", "report", "寄信请华生报告最新情况"))
        if self.verbs():
            door = self.objects["study_door"]
            ops = ["close"] if door["state"] == "open" else ["open", "seal"]
            if door.get("mark"):
                ops = [op for op in ops if op != "seal"] + ["check"]
            actions.extend(Action("other", op, self.verbs()[op]) for op in ops)
        actions.append(Action("wait", "wait", "在这里等一会儿"))
        for i, goal in enumerate(self.outcomes):
            if self.supported(goal):
                actions.append(Action("solve", str(i), goal["label"], support=len(goal["requires"])))
        return actions

    def parse(self, text, options):
        here = self.present(self.h.loc)
        people = {k: self.name(k) for k in sorted(here)}
        aliases = {k: v["aliases"] for k, v in self.book.tools.items()}
        if (self.player_turn or self.broker.verified) and recipient.is_speech(text):
            # Do not turn quoted references to mail, doors or objects into actions.
            return self.world_agent.interpret(text, self.scene(), options, people, aliases, self.verbs(),
                                               player=self.player_turn)
        special = re.match("^(我说|低声|我怀疑|我猜|我推测|我认为|推测|我问|告诉|问)", text)
        if not special:
            if not self.broker.legacy and (probe := affordances.match(text, options)):
                return probe
            for item in self.local_checks():
                if (any(k in text for k in item["aliases"]) and not any(
                        name.split("·")[-1] in text for k, name in people.items() if k != "holmes")):
                    obj = item["object"]
                    return Action("inspect", "field." + obj, "查验" + obj, text=text)
        if self.case == "hound" and "watson" not in here and "华生" in text and re.search("信|电报", text):
            if not special:
                return Action("assign", "report", "写信给华生", text=text)
        return self.world_agent.interpret(text, self.scene(), options, people, aliases, self.verbs(),
                                           player=self.player_turn)

    def detect(self, options):
        if not self.broker.live:
            return self.detective.demo(options)
        if self.broker.guided:
            options = [a for a in options if a.kind != "solve"]
            # The director can prioritize an ordinary choice. An intention
            # already selected by the actor must see every legal exit.
            feasible = tuple(options)
            self.detective.inquiry.current = None
            self.detective.inquiry.refresh(self.place(), options, self.h.ledger.entries, self.broker.tick)
            if self.broker.pursues:
                self.detective.field.remember(self.place(), options)
        # The player keeps every action. With no new information an autonomous
        # detective must switch tactics before resuming an identical wait.
        history = [e["action"] for e in self.events if e["kind"] == "act"]
        recent = history[-3:]
        shortlist = [x for x in options if
                     not (x.key == "wait" and "wait" in recent) and
                     not (x.key == "report" and "report" in history[-5:]) and
                     not (x.kind in ("ask", "other") and recent.count(x.key) >= 2)]
        options = shortlist or options
        scene = self.scene()
        journey = self.detective.field
        if isinstance(journey, Itinerary) and journey.here_since == 1 and history:
            scene["到达后的打算"] = ("刚来到这里，若有直接相关的痕迹，先亲眼看一看。"
                                "受人照看的物品须问本人。没有值得核实的事也可离开。")
            if journey.last_visit and journey.last_visit.place == self.place():
                scene["刚才想核实的事"] = journey.last_visit.text
            journey.last_visit = None
        scene["现场还能核对"] = [x["object"] for x in self.local_checks()
                                  if not self.attempts["field." + x["object"]]]
        scene["可操作的环境"] = list(self.verbs().values())
        if self.broker.interactive:
            pending = self.outstanding()
            if pending and pending[-1]["step"] == self.broker.tick - 1:
                if reply := self.pick_up(pending[-1]):
                    return reply
            offer = openings.hear(self, options) if self.broker.responsive else None
            if self.broker.guided and not pending and not offer:
                verdict = reflection.consider(self)
                if verdict:
                    return verdict
            state = self.director.enter(self.h.loc, self.tick)
            self.director.advise(self.world_agent, state, options,
                                 [(r.source, r.channel, r.text) for r in self.h.obs[-8:]])
            if self.broker.unified and len(state.actions) >= 4:
                scene["调查节奏"] = ("已在这里做了多次调查。单一来源的说法即便重复也不能互相印证。"
                                     "考虑去别处找独立证人或物证。还有急需亲眼核实的东西才继续留在现场。")
            pending = self.outstanding()
            scene["待回应"] = [self.name(e["who"]) + "：" + e["text"] for e in pending]
            scene["本幕进展"] = state.change
            scene["目前关注"] = state.focus
            scene["可考虑的下一步（可另选）"] = state.suggestion
            if state.suggestion:
                self.log("redirect", "导演", state.suggestion, {"holmes"}, stalled=state.stalled)
            # A social move need not match a pre-authored clue, even after
            # the last tool for this witness has been exhausted.
            if recent.count("say") < 2:
                for who in sorted(self.present(self.h.loc) - {"holmes"}):
                    if (not any(a.target == who for a in options) and
                            (not state.actions or state.actions[-1] != "say")) or any(e["who"] == who for e in pending):
                        options.append(Action("say", "say", "接着眼下的事向" + self.name(who) +
                                              "说一句话，填原话，不执行实物操作", who))
            if (not pending and len(state.actions) >= 2 and
                    all(k in ("ask", "say") for k in state.actions[-2:])):
                # A witness can still volunteer a correction after an inspection.
                # The autonomous detective has investigated the same scene for
                # two consecutive interviews. Verify something before a third.
                alternatives = [a for a in options if a.kind in ("read", "inspect", "move", "solve")]
                if alternatives:
                    options = alternatives
            # Avoid an immediate return to a just-abandoned location when
            # another productive branch exists. Never hide the only exit.
            if len(history) >= 2 and len(self.h.route) >= 2:
                last = self.h.route[-2]
                alternatives = [a for a in options if a.kind != "move" or self.place(a.key) != last]
                if (recent[-1] == self.h.loc and
                        any(a.kind in ("read", "ask", "inspect", "move") for a in alternatives)):
                    options = alternatives
            if self.broker.paced:
                options = pacing.alternatives(self, options, state, pending)
                if state.suggestion not in {o.label for o in options}:
                    scene.pop("可考虑的下一步（可另选）", None)
        planned = None
        if self.broker.pursues and not pending and not offer:
            planner = self.detective.field
            planned = planner.attempt(self.detective, self.scene(),
                                      feasible if isinstance(planner, Itinerary) else options, self.data["brief"],
                                      self.deadline - self.tick, self.broker.tick)
            if planner.last_decision:
                self.log("commitment", "holmes", "自行选择待核问题", {"holmes"}, choice=planner.last_decision)
        if planned:
            scene.pop("可考虑的下一步（可另选）", None)
        elif self.broker.responsive and offer:
            e, action = offer
            if action not in options:
                options.append(action)
            scene["当事人刚刚主动提起"] = self.name(e["who"]) + "：“" + e["text"] + "”"
            scene["回应选择"] = "若愿意，可当场" + action.label + "。也可另有打算。"
            scene.pop("可考虑的下一步（可另选）", None)
        elif self.broker.reflective and not pending and (
                method := self.detective.inquiry.pursue(scene, options, self.broker.tick)):
            scene.pop("可考虑的下一步（可另选）", None)
            self.log("testing", "holmes", method.label, {"holmes"}, method=method.key)
        elif self.broker.guided and not pending:
            self.detective.inquiry.attend(scene, options, self.broker.tick, responsive=self.broker.responsive)
            if self.detective.inquiry.current:
                scene.pop("可考虑的下一步（可另选）", None)
        allow_open = not self.broker.paced or pacing.open_slot(state, pending)
        if (isinstance(self.detective.field, Itinerary) and not pending and
                self.detective.field.here_since == 1 and any(
                    a.kind in ("inspect", "ask", "read") and not self.attempts[a.key] for a in options)):
            allow_open = False
        a = planned or self.detective.act(scene, self.data["brief"], self.notes, self.deadline - self.tick, options,
                                          allow_open=allow_open)
        if a.kind == "say" and not a.text:
            options = [o for o in options if o.kind != "say"]
            self.detective.reject("刚才没有说出口，先查验别处。", self.clock())
            a = self.detective.act(scene, self.data["brief"], self.notes, self.deadline-self.tick,
                                   options, allow_open=False)
        if a.kind == "free":
            original = a
            if self.broker.interactive:
                options = [o for o in options if o.kind != "say"]
            a = self.parse(a.text, options) if a.text else None
            if not a or a.kind == "note" or (
                    self.broker.interactive and a.key.startswith("field.") and self.attempts[a.key]) or (a.key in recent and
                    (a.key in {"wait", "report"} or a.key.startswith("field."))):
                self.log("clarify", "holmes", original.text, {"holmes"})
                self.problems.append((self.turns + 1, "open_action_unresolved"))
                self.detective.reject("刚才的做法在这里不可行，没有获得新消息。换一个可以查验的方向。", self.clock())
                if not self.broker.interactive:
                    options = [o for o in options if o.key not in ("wait", "report")] or options
                else:
                    # A free proposal is allowed to fail, but it does not
                    # produce evidence or force the detective to travel.
                    scene["尚未执行"] = original.text
                a = self.detective.act(scene if self.broker.interactive else self.scene(), self.data["brief"], self.notes,
                                       self.deadline - self.tick, options, allow_open=False)
        if self.broker.responsive and a.kind == "move" and not pending and not planned:
            prev = a
            checked = self.detective.inquiry.departures.copy()
            a = self.detective.depart(self.scene(), a, options, self.data["brief"])
            if checked != self.detective.inquiry.departures:
                self.log("departure", "holmes", "临行复议", {"holmes"}, intended=prev.key, choice=a.key)
        if a.text and a.kind in ("ask", "solve", "say", "assign"):
            allowed = self.h.grounded(self.scene()) + (a.label if a.kind != "say" else "")
            issue = draft_issue(self.case, a.text, allowed) if self.broker.interactive else ""
            if self.broker.unified:
                from grounding import trace_issue
                issue = issue or trace_issue(self.case, self.h, a.text)
            unseen = novel_terms(a.text, allowed)
            if self.broker.paced and not issue and not unseen:
                if a.kind in ("say", "ask") and pacing.repeated(self.h, a.text):
                    issue = "同侦探刚说过的内容重复，转去核实。"
                    self.log("repeat_blocked", "holmes", issue)
                elif pacing.needs_verification(a) or (self.broker.verified and attributes_claim(a.text)):
                    issue, _ = self.h.check_speech(self.scene(), "", a.text, "", list(self.h.personal))
            if unseen or issue:
                self.log("guard", "holmes", issue or "提问或结案包含未知专名。")
                if self.broker.interactive:
                    self.detective.last_choice = None
                    corrected = repair_action(self, a) if not issue or not self.broker.paced else None
                    if corrected:
                        self.log("repair", "holmes", "核对并保留有依据的回应。")
                        return corrected
                    self.detective.reject("说法缺乏根据，未执行。换个可在现场核实的办法。", self.clock())
                    self.problems.append((self.turns + 1, "guard_failed"))
                    safe = [o for o in options if o.kind in ("read", "inspect", "move", "wait")]
                    if self.broker.paced:
                        safe = [o for o in safe if o.kind != "wait"] or safe
                    return self.detective.act(scene, self.data["brief"], self.notes, self.deadline-self.tick,
                                              safe, allow_open=False) if safe else Action("wait", "wait", "原地等候")
                self.problems.append((self.turns + 1, "unseen_term"))
                self.detective.reject("这项说法尚未查明，请依据自己掌握的材料提问。", self.clock())
                if a.kind == "say":
                    a = self.detective.act(self.scene(), self.data["brief"], self.notes,
                                           self.deadline - self.tick, options, allow_open=False)
                a = Action(a.kind, a.key, a.label, a.target)
        if a.kind == "ask" and a.text and not self.request_matches(a.key, a.text):
            # Don't turn a generic question into a loan or consent to a search.
            a = Action("say", "say", a.label, a.target, a.text, a.private)
        if a.kind == "say" and a.text:
            # A free-form line must not disguise a failed or absent addressee.
            a = Action(a.kind, a.key, "向" + (self.name(a.target) if a.target else "在场的人") + "发言",
                       a.target, a.text, a.private)
        return a

    def inspect(self, a):
        if a.key.startswith("probe."):
            return affordances.execute(self, a)
        key, loc = a.key, self.h.loc
        private = key.startswith("deduce.") or key == "boots"
        self.emit("inspect", "holmes", "福尔摩斯" + a.label + "。", {"holmes"} if private else None, style="action")
        if key.startswith("field."):
            item = next((r for r in self.local_checks() if key == "field." + r["object"]), None)
            if not item:
                raise ValueError("需要先查验原物。")
            # Supplementary observations have a source, but cannot unlock an ending.
            self.emit("fieldwork", "现场", item["description"], {"holmes"}, refs=item["refs"])
            self.note("查验", item["description"], item["object"])
            if item["object"] == "军用地形图":
                self.note("推测", "林缘这一线或许就是紫杉夹道，仍须到现场核实。", "地图比照")
                self.flags["mapped"] = True
            return
        if key.startswith("deduce."):
            self.compare(key[7:])
            return
        if key == "boots":
            # Personal recollection, not a statement acquired from an absent witness.
            for i, token in self.book.local["holmes"].items():
                if token.startswith("boots."):
                    text = self.book.materials[token]["text"]
                    e = self.emit("recall", "holmes", "手记上写着，“" + text + "”", {"holmes"}, channel="回忆", part=token)
                    self.h.ledger.entries.append(Entry(e["id"], "回忆", "本人", text, token))
                    self.note("回忆", text, "福尔摩斯")
            return
        if key == "signal":
            self.flags["watched"].add("holmes")
            self.emit("look", "holmes", "隔着玻璃，福尔摩斯盯住两棵树间的空隙。", {"holmes"})
            return
        if key == "howl" and not self.night():
            self.emit("listen", "现场", "此刻风里听不到什么。", {"holmes"})
            return
        self.examine(self.book.parts(key, "observe", "event"))
        if key == "scent":
            self.change("right_black_boot", state="held", at="holmes")
        if key == "track":
            self.flags["sample"] = True

    def execute(self, a):
        duration = 1
        if a.kind == "move":
            duration = next((r["ticks"] for r in self.book.world["travel"]
                             if {self.h.loc, a.key} == {r["a"], r["b"]}), 1)
            if self.tick + duration > self.deadline:
                self.emit("blocked", "现场", "留给这趟路的时间已经不够了。", {"holmes"})
                return self.deadline - self.tick
            companions = []
            if self.case != "hound" and "watson" in self.present(self.h.loc):
                companions.append("watson")
            if self.h.loc == "vault" and "merryweather" in self.present("vault"):
                companions.append("merryweather")
            if self.case == "hound":
                self.flags["watched"].discard("holmes")
            self.move("holmes", a.key, duration, companions)
        elif a.kind in ("ask", "say"):
            self.converse(a)
            if self.broker.interactive:
                duration = 0  # the local exchange has already advanced the clock
        elif a.kind == "inspect":
            self.inspect(a)
        elif a.kind == "wait":
            self.emit("wait", "holmes", "福尔摩斯停下脚步，静听了一会儿。", {"holmes"}, style="action")
        elif a.kind == "read":
            self.read("holmes", a.key)
        elif a.kind == "assign":
            if a.key == "report":
                self.send("holmes", "watson", a.text or "请尽快把最近亲眼所见的情况写信告诉我。")
            else:
                self.accept_offer(a.key)
        elif a.kind == "other":
            if a.key == "resume":
                self.handle_floor()
            else:
                self.door(a.key, method="头发" if "头发" in a.text else "纸条")
        elif a.kind == "solve":
            self.finish(a)
            return 0
        else:
            raise ValueError("请说明下一步行动。")
        return duration

    def announce_conclusion(self, goal):
        self.emit("conclusion", "holmes", "福尔摩斯作出决定，" + goal["label"] + "。", {"holmes"}, style="action")

    def finish(self, a=None):
        if a is None:
            self.outcome = "调查时限已到"
            text = "时限已过，眼下收集的材料还没有化成一份正式结论。"
        else:
            index = int(a.key)
            goal = self.outcomes[index]
            if not self.supported(goal):
                raise ValueError("目前的材料还不足以提交这份结论。")
            self.solved = goal["correct"]
            self.announce_conclusion(goal)
            if a.text and self.broker.unified:
                self.emit("memo", "holmes", "福尔摩斯在案卷中写道：“" + a.text + "”", {"holmes"}, style="action")
            elif a.text:
                self.speak("holmes", a.text, purpose="conclusion")
            self.outcome = "推断成立" if self.solved else "推断有误"
            text = "这份解释与案发前留下的痕迹相合。" if self.solved else "这份说法没能解释案发前留下的全部痕迹。"
        if self.case == "league":
            if self.solved:
                self.flags["protection"] = "伏击" if a.key == "1" else "封库"
                self.log("deploy", "holmes", self.flags["protection"], {"holmes"})
            if self.tick < 24:
                self.advance(24 - self.tick)
            if self.flags["gold"] == "失窃":
                text += "分行清点时，箱里的金币已经少了。"
            elif self.flags["arrested"]:
                text += "守夜的人在地库截住了从地下钻出来的来客，金币仍在箱里。"
            else:
                text += "清点的结果是金币无缺，守卫未能当场拿到人。"
        elif self.case == "students" and self.flags.get("withdrawn"):
            text += "登记簿里已经夹进了一份退考申请。"
        elif self.case == "hound":
            text += "结案时亨利爵士" + {"独行": "仍在独自外出。", "有伴": "有华生随行。"}.get(
                self.flags["danger"], "在庄园里。")
        self.tell("scene", text)
        self.done = True

    def step(self, action="auto", text=""):
        """Keep a failed request from committing a partial turn. Paid calls stay in the ledger."""
        switching = self.replaying and hasattr(self, "begin_play") and (text or action not in ("auto", "hint"))
        if not self.broker.live and not getattr(self, "playing", False) and not switching:
            return self._apply(action, text)
        locked = [self.broker.client, self.broker.lock, self.broker.tape]
        if not switching:
            locked.append(self.book)
        before = copy.deepcopy(self.__dict__, {id(obj): obj for obj in locked})
        try:
            return self._apply(action, text)
        except Exception:
            self.__dict__ = before
            raise

    def _apply(self, action, text):
        if self.done:
            raise ValueError("调查已经结束。")
        if action == self.mask("theories") and not text and self.broker.schema >= 8:
            if self.expose_at == self.turns or not any(a.kind == "solve" for a in self.available()):
                raise ValueError("暂时没有新的推断可供查阅。")
            self.expose_at = self.turns
            self.tell("hint", "可在「行动与结案」里对照不同推断。继续调查后，选项会重新收起。")
            self.rev += 1
            return
        if self.replaying and (action not in ("auto", "hint") or text):
            self.replaying = False
            self.broker.tape = None
            self.transition = None
        options = self.available()
        if not self.broker.live:
            # Decode a takeover click using the menu the player actually
            # saw. Further player actions use the current eligibility rules.
            self.broker.schema = KERNELS["current"]
        self.player_turn = action != "auto" or bool(text.strip())
        self.broker.human = self.player_turn
        self.broker.tick = self.turns + 1
        if self.transition and self.turns < self.transition and not self.player_turn:
            # Shadow memory has no influence on the original prefix.
            self.detective.inquiry.refresh(self.place(), options, self.h.ledger.entries, self.broker.tick)
            self.detective.field.remember(self.place(), options)
        if action == "hint":
            item = next((a for a in options if a.kind in ("inspect", "ask", "read")), options[0])
            tip = "不妨试试这一步，" + item.label + "。"
            if self.broker.schema >= 8:
                # Looking at a hint must not advance an investigation or a replay.
                memory = copy.deepcopy(self.detective.inquiry)
                memory.refresh(self.place(), options, self.h.ledger.entries, self.broker.tick)
                q = memory.choose(self.place(), options, self.broker.tick, manual=True)
                if q:
                    tip = ("想到先前在" + q.place + "的情形，" if q.way else "") + q.text
                elif item.kind == "move":
                    tip = self.place(item.key) + "那边，还有谁能印证这件事？"
                else:
                    tip = "还有哪些话只凭转述，能找一件原物来印证吗？"
                self.tell("hint", tip)
                self.rev += 1
                return
            self.tell("hint", tip)
            self.note("提示", tip, "案卷")
            self.rev += 1
            return
        if text.strip():
            a = self.parse(text, options)
            if a is None:
                raise ValueError("这一步还不够明确。请指明眼前的人、物或地点，或从全部行动中选一项。")
        elif action == "auto":
            a = self.detect(options)
        else:
            a = next((a for i, a in enumerate(options) if action == self.mask(i)), None)
            if not a:
                raise ValueError("动作已过期，请重新选择。")
        if a.kind == "note":
            self.note("推测", a.text, "福尔摩斯")
            self.h.see(self.clock(), "本人", "推测", a.text)
            self.tell("hint", "记下待核实的推测。")
            self.rev += 1
            return
        start = len(self.story)
        before = len(self.events)
        known = self.known()
        if self.player_turn and self.broker.schema >= 8:
            self.detective.inquiry.refresh(self.place(), options, self.h.ledger.entries, self.broker.tick)
        if self.broker.guided and not self.player_turn:
            reflection.publish_thought(self, a)
        if self.broker.schema >= 8 or self.transition:
            self.detective.inquiry.record(a)
            if self.broker.reflective and self.detective.inquiry.hypothesis_test and (
                    a.key == self.detective.inquiry.hypothesis_test[0].key):
                self.detective.inquiry.hypothesis_test = None
        if self.broker.interactive:
            state = self.director.enter(self.h.loc, self.tick)
            d = self.detective.last_choice
            if d and not self.player_turn:
                self.h.engage(d, self.tick)
            if not state.focus or a.kind in ("ask", "say"):
                state.focus = a.label
        enacted = self.log("act", "holmes", a.label, {"holmes"}, action=a.key, tool=a.kind)
        if self.broker.unified:
            enacted["controller"] = "player" if self.player_turn else "agent"
        self.detective.commit(a, self.tick)
        self.attempts[a.key] += 1
        seen_before = len(self.h.obs)
        duration = self.execute(a)
        route = self.detective.field
        if isinstance(route, Itinerary) and a.kind == "ask" and a.target:
            route.remember_exchange(a, self.place(enacted["at"]), self.name(a.target),
                                    self.h.obs[seen_before:], self.broker.tick)
        self.advance(duration)
        if isinstance(route, Itinerary) and route.active:
            origin = route.started
            goal = route.active.question.key
            status = route.commit(a, self.place(), self.broker.tick, player=self.player_turn)
            if status:
                self.log("intention_step", "holmes", status, {"holmes"}, origin=origin, goal=goal,
                         action=a.key, execution=enacted["id"], new_information=len(self.known() - known))
        self.floor.valid(self.present(self.h.loc), self.tick)
        if self.broker.interactive:
            self.requests = {k: v for k, v in self.requests.items()
                             if k in self.floor.unanswered and self.broker.tick - v[0]["step"] < 2
                             and v[0]["at"] == self.h.loc}
        if not self.done and a.kind in ("move", "inspect"):
            self.invite_initiative(a)
        if self.broker.interactive and not self.done:
            state = self.director.observe(self.h.loc, self.tick, a, self.events[before:], self.known() - known)
            self.log("scene_progress", "导演", state.change, {"holmes"}, stalled=state.stalled,
                     started=state.start, actions=len(state.actions))
        if not self.done and self.tick >= self.deadline:
            self.finish()
        if (not self.done and a.kind in ("ask", "say", "inspect", "other")
                and self.tick >= self.flags.get("frame_after", 0)
                and not (self.broker.unified and (self.outstanding() or any(
                    e["kind"] in {"speech", "silence"} for e in self.events[before:])))
                and len(self.story[start:]) <= 3):
            style = self.book.style_cues("watson", narration=True)
            if getattr(self, "playing", False):
                style = [{"use": "第三人称现场白描", "style": "只描述此地可见的动静。不使用我、你或读者称呼。"}]
            frame = self.director.frame(self.scene(), self.story[start:], style)
            if getattr(self, "playing", False) and (re.search("[我你您咱]|读者|各位|谁知|殊不知", frame) or
                    any(self.name(k).split("·")[-1] in frame for k in self.people if k not in self.present(self.h.loc))):
                frame = ""
            self.flags["frame_after"] = self.tick + 3
            if frame:
                self.tell("scene", frame)
        self.turns += 1
        if self.transition == self.turns:
            self.broker.schema = 11
        if self.replaying and self.turns >= self.tape_end:
            self.replaying = False
            self.broker.tape = None
            self.broker.schema = KERNELS["current"]
            if not self.done:
                self.tell("hint", "本段自主录制到此为止。案卷和现场已保留，接下来由你接手。")
        self.rev += 1

    def mask(self, i):
        return f"t{self.rev}-{i}"

    def view(self):
        choices = [dict(id=self.mask(i), kind=o.kind, label=o.label) for i, o in enumerate(self.available())]
        if (self.broker.schema >= 8 or hasattr(self, "begin_play")) and self.expose_at != self.turns and any(
                c["kind"] == "solve" for c in choices):
            choices = [c for c in choices if c["kind"] != "solve"]
            choices.append(dict(id=self.mask("theories"), kind="other", label="展开可提交的推断（含案情假设）"))
        review = [dict(time=e["time"], place=self.book.zones.get(e["at"], "途中"),
                       text=("当时未见 · " if "holmes" not in e["to"] else "") + e["text"]) for e in self.events
                  if self.done and e["kind"] in ("send", "read", "replan", "withdraw", "intend", "breach",
                      "arrest", "theft", "conclusion", "inference", "blocked", "object", "escort", "report",
                      "dinner", "mist", "rescue", "danger", "testimony", "encounter")]
        return copy.deepcopy(dict(id=self.id, rev=self.rev, case=self.case, title=self.data["title"],
            place=self.place(), image=self.places[self.h.loc]["image"], time=self.clock(),
            brief=self.data["brief"], online=bool(self.broker.client), replay=self.replaying,
            canReplay=(RECORDINGS / self.playback / f"{self.case}.json").is_file(),
            playback=self.playback, story=self.story,
            choices=choices, notes=self.notes, mail=[o for o in choices if o["kind"] == "read"],
            done=self.done, outcome=self.outcome, review=review, deadline=self.deadline,
            remaining=self.deadline-self.tick))


def open_replay(case, playback="trial03"):
    if case not in CASES or playback not in PLAYABLE or not (RECORDINGS / playback / f"{case}.json").is_file():
        raise ValueError("没有可用的录制。")
    tape = read_json(RECORDINGS / playback / f"{case}.json")
    return Game(case, strategy=tape["strategy"], recording=tape, playback=playback)
