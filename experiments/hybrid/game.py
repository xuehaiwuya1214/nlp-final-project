"""Keep the investigator's original planner. Tie voluntary turns to real changes."""
from __future__ import annotations

import re
from dataclasses import dataclass

from agents import words
from direction import SceneDirector
from live import LiveGame
from itinerary import Itinerary
import openings

from experiments.tempo.coupled import CoupledGame, Participant
from experiments.tempo.policy import RelayGame, SceneAgent, visible, line


# The acting channel is deliberately small. Object use, movement and permission
# are tools, never a side effect of a decorative clause in a line of dialogue.
EXPRESSION = re.compile(
    r"(?:轻轻|微微|略一|略|忽然|稍稍|不禁|慢慢|又|不由)?"
    r"(?:点(?:了点|点)?头|摇(?:了摇|摇)?头|一怔|愣了一下|迟疑片刻|顿了顿|"
    r"停了停|笑了笑|苦笑|叹了口气|抿了抿嘴|清了清嗓子|皱了皱眉|挑了挑眉|"
    r"偏了偏头|眨了眨眼|吸了口气|一笑|耸了耸肩)"
)


class Actor(Participant):
    def decide(self, scene, question, choices, fallback, *, kind="npc", extra=None):
        if kind in {"exchange", "initiative", "detective"}:
            extra = {**(extra or {}), "本次取舍": (
                "从刚才亲身遇到的一件事出发。对方的疑问不等于事实。该行动就使用对应操作，"
                "切勿把查验、移动和交付塞进闲谈。若有亲口许下而尚未做的事，先权衡它。"
                "答得明白就收住；想阻止对方时，说清自己真正介意的地方。")}
        return super().decide(scene, question, choices, fallback, kind=kind, extra=extra)

    def speak(self, scene, decision, question, default, *, revision="", listener=""):
        context = {**scene, "措辞": (
            "接着对方具体的一句话说，身份和隐情藏在态度里。通常一两句就够，能说短就说短。"
            "有利害冲突才追问。动作只可点头、摇头、迟疑等本人神态，绝不写碰触物件。")}
        text, gesture = super().speak(context, decision, question, default, revision=revision, listener=listener)
        return text, gesture if EXPRESSION.fullmatch(gesture or "") else ""


@dataclass(frozen=True)
class FollowUp:
    origin: str
    step: int
    place: str
    key: str
    label: str


def related_action(quote, options):
    """Only propose a distinctive local tool mentioned in the detective's own speech.

    No evidence text is consulted. An ambiguous verbal plan remains just words.
    """
    if not re.search(r"我(?:想|要|得|来|先|去|打算|准备)|让我|我们|咱们|不妨|劳驾|请你", quote):
        return None
    if re.search(r"不必|不用|暂且|算了|改天|取消|不打算|别再|若是|如果", quote):
        return None
    cues = words(quote) - words("我们想要看看这件东西怎么回事请你劳驾先生一下一眼这里检查一下")
    hits = [(len(cues & words(a.label)), a) for a in options if a.kind in {"inspect", "read"}]
    ranked = sorted(hits, key=lambda row: -row[0])
    if not ranked or ranked[0][0] < 2 or (len(ranked) > 1 and ranked[0][0] == ranked[1][0]):
        return None
    return ranked[0][1]


class Plan(Itinerary):
    """Give a just-stated local plan one decision before considering another trip."""
    def attempt(self, detective, scene, options, brief, remaining, step):
        if not self.active and scene.get("刚才亲口提到的查验"):
            self.last_decision = None
            return None
        return super().attempt(detective, scene, options, brief, remaining, step)


class Director(SceneDirector):
    def observe(self, loc, tick, action, events, new_evidence):
        old = self.enter(loc, tick).stalled
        state = super().observe(loc, tick, action, events, new_evidence)
        if state.change == "对方已表态，留意条件或拒绝":
            state.stalled = old + 1
            state.change = "只听到表态，尚未查验。考虑用行动核实或换一个来源"
        return state


class HybridGame(LiveGame):
    """A single planning loop with short local exchanges and factual scene cuts."""
    explain_display = CoupledGame.explain_display

    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.people = {k: Actor(p) for k, p in self.people.items()}
        self.h = self.detective.actor = self.people["holmes"]
        self.detective.field = Plan()
        self.director = Director(self.broker)
        self.world_agent = SceneAgent(self.broker)
        self.follow_up = None
        self.last_reaction = {}
        self.VOICE_LIMIT = 4

    def scene(self, actor="holmes"):
        view = super().scene(actor)
        if self.broker.tick:
            loc = self.people[actor].loc
            heard = visible(self.events, loc, {actor}, 4)
            if heard:
                view["本人刚经历的事"] = [line(self, e) for e in heard]
            p = getattr(self, "follow_up", None)
            if actor == "holmes" and p and p.place == loc and self.broker.tick == p.step + 1:
                view["刚才亲口提到的查验"] = p.label + "。如仍有必要，可亲自操作，也可放弃。"
        return view

    def detect(self, options):
        plan = self.follow_up
        if plan and not any(a.key == plan.key and a.kind in {"inspect", "read"} for a in options):
            self.follow_up = None
        return super().detect(options)

    def execute(self, action):
        plan, self.follow_up = self.follow_up, None
        start = len(self.events)
        duration = super().execute(action)
        if plan and not self.player_turn and plan.step + 1 == self.broker.tick:
            done = (action.key == plan.key and action.kind in {"inspect", "read"}
                    and plan.place == self.h.loc and any(e["kind"] in {"observe", "read", "fieldwork", "test"}
                    and "holmes" in e["to"] and e["at"] == plan.place for e in self.events[start:]))
            self.log("follow_result", "holmes", "已查验" if done else "未确认",
                     {"holmes"}, source=plan.origin, confirmed=done)
        return duration

    def revisit_commitment(self, x):
        # The original engine retains authority over physical requests and NPC plans.
        super().revisit_commitment(x)
        if x.remote or self.player_turn or x.loc != self.h.loc or self.done:
            return
        for e in reversed(x.lines):
            if e["who"] != "holmes":
                continue
            a = related_action(e["text"], [o for o in self.available() if not self.attempts[o.key]])
            if a:
                self.follow_up = FollowUp(e["id"], e["step"], x.loc, a.key, a.label)
                self.log("follow_plan", "holmes", a.label, {"holmes"}, source=e["id"], option=a.key)
            break

    def next_bid(self, x):
        if len(x.lines) >= 2 and x.lines[-1]["id"] not in x.floor.unanswered and not self.live_request(x):
            if any(e.get("spans") for e in x.lines[1:]) or len(x.lines) >= 3:
                return None, "让行动承接"
        return super().next_bid(x)

    def invite_initiative(self, action):
        # Keep the original material owners' opportunity to offer a real item.
        # Outside those offers, only break silence at an arrival or after two
        # uninterrupted actions. Do not extend a dialogue that ended this step.
        loc, step = self.h.loc, self.broker.tick
        if not loc or self.outstanding() or self.tick >= self.deadline:
            return
        heard = [e for e in self.events if e["kind"] == "speech" and "holmes" in e["to"]]
        if heard and heard[-1]["step"] == step:
            return
        if any(openings.opportunity(self, k) for k in self.present(loc) - {"holmes"}):
            return super().invite_initiative(action)
        if self.detective.field.active or (heard and step - heard[-1]["step"] < 2):
            return
        if action.kind == "move" or step >= 2:
            RelayGame.invite_initiative(self, action)

    def emit(self, kind, who, text, *args, **kw):
        event = super().emit(kind, who, text, *args, **kw)
        if kind == "display" and who in self.people and who != "holmes" and "holmes" in event["to"]:
            self.explain_display(who, event)
        if kind == "arrive" and "holmes" in event.get("travelers", []) and self.broker.tick:
            # The observer sees the actual arrival even after an off-stage cut.
            # No off-stage location, arrival time or conversation is copied to them.
            self.tell("scene", self.clock() + "，" + event["text"], event["at"])
        return event

    def stage_line(self, kind, text, loc):
        # Cut back explicitly after a simultaneous scene. Reader text never feeds a mind.
        if (self.stage and loc and loc == self.h.loc and self.stage[-1]["place"] != self.place(loc)
                and not text.startswith(self.clock()) and not self.stage[-1]["text"].endswith("动身前往" + self.place(loc) + "。")):
            self.stage.append(dict(step=self.broker.tick, time=self.clock(), place=self.place(loc),
                                   kind="scene", text=self.place(loc) + "，" + self.clock() + "。"))
        super().stage_line(kind, text, loc)
