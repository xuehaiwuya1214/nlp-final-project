"""An actor may take up a committed action, never the private result of an action."""
from __future__ import annotations

import re
from dataclasses import replace

from agents import Bid, Decision
from dialogue import PHYSICAL
from direction import novel_terms
from grounding import draft_issue, trace_issue
from .scene import FocusGame, SceneCharacter


def leading(text):
    """Only redraft high-risk, self-authored questions. Never rewrite a player."""
    return bool(re.search(r"比方|譬如|比如|举例|例如|诸如|有没有.{1,15}(?:或者|一类|之类)", text)
                or text.count("？") > 1 or len(text) >= 88 and "？" in text)


class Participant(SceneCharacter):
    def decide(self, scene, question, choices, fallback, *, kind="npc", extra=None):
        if kind in {"initiative", "exchange", "detective"}:
            extra = {**(extra or {}), "发言依据": (
                "分开三件事：你亲见了什么、别人说了什么、你还想知道什么。"
                "看见人查验不等于看见结果。时间地点以亲见记录为准，别把不同处所的细节接在一起。"
                "先让对方自己说出细节，别在问题里列举可能的答案。只提出一件现场办得到的请求。"
                "刚办过的事，没有新理由就让它过去。")}
        return super().decide(scene, question, choices, fallback, kind=kind, extra=extra)

    def speak(self, scene, decision, question, default, *, revision="", listener=""):
        text, gesture = super().speak(scene, decision, question, default, revision=revision, listener=listener)
        # Gestures are expression only. Never use them as a second channel
        # for adding a prop, blocking a walk or making a new observation.
        if gesture and re.search(r"靠|倚|盯|凝|望|移向|落在|栏|炉|墙|架|窗|对面|门|[左右]侧|远处|指着|朝着|"
                                 r"宛如|像|仿佛|泛白|发白|压得很低|耳边|低到|转过身|推开", gesture):
            gesture = ""
        return text, gesture

    def neutral_question(self, scene, topic, listener):
        # Withhold the first draft to avoid an example in the draft becoming
        # an unsupported fact in the second version.
        view = self.view(scene)
        packet = {"听者": listener, "方向": topic, "开场": self.opening,
                  "最近亲闻": view["个人记录"][-6:], "亲眼查过": view["本人已查验或目击"][-4:]}
        obj = self.broker.call(self.who + ".rephrase",
            "你是办案的侦探。沿着一件亲闻，向在场的人问一个具体的小问题，让对方自己补足缺口。"
            "方向仅是待核实的想法，不是已知事实。不暗示答案，不列举例子，"
            "不借旧小说中的物件或人名，不提出新的实物操作。只用自然简洁的一句。"
            '返回 {"原话":"一句问话，也可留空"}。', packet,
            accept=lambda r: isinstance(r.get("原话"), str), temp=.35)
        return obj["原话"].strip('“”" ')


class CoupledGame(FocusGame):
    """A perceptual cue, a nomination, then the chosen person's own act."""
    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.people = {k: Participant(p) for k, p in self.people.items()}
        self.h = self.detective.actor = self.people["holmes"]

    def link(self, action):
        # Speculation is kept private. A short question can be rendered on
        # an actual change of location if it leaves the cause open.
        q = self.focus_question
        if (action.kind == "move" and q and not re.search(
                r"既然|表明|说明|证实|显出|必然|确实|指向|特意|分不清|断定|刻意|显然|倒像|还是|——", q)):
            super().link(action)

    def detect(self, options):
        act = super().detect(options)
        if (act.kind not in {"ask", "say"} or not act.target or act.key in PHYSICAL
                or not leading(act.text) or act.key == "closing"):
            return act
        label = act.label if act.kind == "ask" else "承接对方刚才所说"
        scene = self.scene()
        prompt = self.h.neutral_question(scene, label, self.name(act.target))
        allowed = self.h.grounded(scene)
        if (prompt.endswith("？") and len(prompt) < 88 and not leading(prompt) and
                not novel_terms(prompt, allowed) and not draft_issue(self.case, prompt, allowed)
                and not trace_issue(self.case, self.h, prompt)):
            issue, _ = self.h.check_speech(scene, "", prompt, "", list(self.h.personal), listener=act.target)
            if not issue:
                self.log("question_reframed", "holmes", "改为开放提问", {"holmes"})
                return replace(act, text=prompt)
        # When the replacement fails validation, do not leak a rejected
        # hypothesis to a witness. Let the original engine plan another step.
        other = [a for a in options if a.kind in ("inspect", "read", "move")]
        if other:
            self.log("question_deferred", "holmes", "改作现场查验", {"holmes"})
            self.detective.reject("刚才的疑问缺少依据。", self.clock())
            self.focus_question = ""
            return self.detective.act(scene, self.data["brief"], self.notes, self.deadline - self.tick,
                                      other, allow_open=False)
        return act

    def emit(self, kind, who, text, *args, **kwargs):
        e = super().emit(kind, who, text, *args, **kwargs)
        if kind == "display" and who in self.people and who != "holmes" and "holmes" in e["to"]:
            self.explain_display(who, e)
        return e

    def explain_display(self, who, display):
        # A reconstruction belongs to the witness. The viewer acquires
        # testimony, not omniscient evidence about how the past really was.
        request = next((e for e in reversed(self.events) if e["step"] == self.broker.tick
                        and e["kind"] == "speech" and e["who"] == "holmes" and e["target"] == who
                        and who in e["to"] and e["at"] == display["at"]), None)
        if (not request or request["private"] or not re.search(
                r"还原|演示|照.{0,8}(?:原样|当时)|摆|重现|怎么放|哪儿|哪里|何处|位置", request["text"])):
            return
        p = self.people[who]
        why = ("你刚做了这件事：" + display["text"] + "来客原先请你：" + request["text"] +
               "若还需解释，愿意当着在场的人说清你当时亲眼看到的顺序或位置吗？"
               "决定说明时选出涉及的本人材料。只想给对方过目、已回答或不愿公开就保留。")
        d = p.decide(self.scene(who), why, {"reply": "依本人记忆作说明", "quiet": "只展示，不再解释"},
                     Decision("quiet"), kind="demonstrate")
        self.log("display_bid", who, d.verb, cause=display["id"])
        if d.verb != "reply" or not d.tokens:
            return
        d.consent = False
        p.engage(d, self.tick, self.h.name)
        line, gesture, spans = self.realize(Bid(who, "reply", "holmes", self.tick, self.tick), d, why)
        if not line or not spans or not self.present(display["at"]).issuperset({who, "holmes"}):
            return
        reply = self.speak(who, line, target="holmes", gesture=gesture, spans=spans, purpose="demonstrate")
        self.log("display_reply", who, "当面说明", cause=display["id"], answer=reply["id"])
