"""Scene focus and role-owned performance under the same physical transaction rules."""
from __future__ import annotations

import re

from agents import Character, short
from direction import resembles
from inquiry import safe_thought
from reflection import admissible_notes
from .policy import RelayGame, SceneAgent


class SceneCharacter(Character):
    def __init__(self, initial):
        # Preserve the original, case-enriched card and all private memories.
        vars(self).update(vars(initial))

    def decide(self, scene, question, choices, fallback, *, kind="npc", extra=None):
        if kind == "detective" and "本场承接" in scene:
            extra = {**(extra or {}), "场面": (
                "沿着刚才一人说的话或一处亲见的反常处，做一件能让它有下文的事。"
                "若是问人，让对方明白你为何偏在此时向他问这一件。默默转场或查验时，"
                "可另填“念头”，写出促使你选这一步的内心疑问。只从已知细节提出一个疑问，"
                "不要推测结果、泄露答案、宣告行动或重复已有的问句。没有新想法时留空。")}
        return super().decide(scene, question, choices, fallback, kind=kind, extra=extra)

    def speak(self, scene, decision, question, default, *, revision="", listener=""):
        # A grant of access has operational consequences. Retain the stricter
        # wording path for grants, rewrites and physical demonstrations.
        if revision or decision.consent:
            return super().speak(scene, decision, question, default, revision=revision, listener=listener)
        packet = self.view(scene, question)
        for k in ("memory", "cover"):
            packet["本人"].pop(k, None)
        packet.update({"刚接到的话或动作": question, "我决定": [decision.verb, decision.goal, decision.response],
                       "当前愿意透露的经历": {k: self.personal[k]["text"] for k in decision.tokens},
                       "我此前对这个人说过": self.said_to.get(listener, [])[-3:]})
        prompt = (
            "身在眼前这一幕，演一次完整的反应。沿用人物本人的说话方式，用自然的中文。"
            "听清最后半句，抓住使你在意的地方作答，或当面纠正不妥的假设。主动开口时说清你有何顾虑。"
            "人的目的可以藏在措辞里。解释切身经历时，给对方一个能接着追究的细节或条件，"
            "急着打断时几字也够。该停就停，不要每次都反问或重新称呼。"
            "新事实仅用当前愿意透露的经历和个人亲见。别人的说法要分清来源。计划、疑问都没有成为事实。"
            "不要认领别人的动作，不透露私语、未来剧情，未执行的交付、检查和许可不得说成已做。"
            "可在话前写一个与这次反应直接相关的姿态或声调。仅限本人的身体表现，不能改变位置、"
            "碰触物品、改变音量令他人听不见、代写他人反应或含有推理。动作不必每句都有。"
            '返回 {"原话":"本人说的话，不带引号和姓名","动作":"可选的简短谓语，接在说话人姓名后，不超过20字"}。')
        obj = self.broker.call(self.who + ".speak", prompt, packet,
                               accept=lambda r: 0 < len(short(r.get("原话"), 155)) < 155)
        text = short(obj["原话"], 155).strip("“”\"")
        gesture = short(obj.get("动作"), 24).strip("，。")
        if (len(gesture) > 20 or re.search(r"[？。！：；“”‘’]|离开|回到|他人|伸向|指向|走|跨|下车|起身|坐下|进屋", gesture)):
            gesture = ""
        return text, gesture


class FocusAgent(SceneAgent):
    def suggest(self, place, actors, material, options, recent):
        # This request observes the detective's information, so its only
        # permitted effect is a pointer back into that same person's menu.
        choices = {str(i): a.label for i, a in enumerate(options)}
        result = self.broker.call("world.focus",
           "为当前视角选择一个能承接上文的行动机会。只选编号，绝不能写出接下来的内容。"
           "先看眼前人的切身难处，听过一个反常细节就设法检验，见到异常就想想能问谁。"
           "当两项查验已经有结果时，尽快转入与人核对。若附近只有孤立的细枝末节，考虑换场。"
           "不要为了凑对话打断一个可立即完成的行动。无合适行动就选stop。"
           '返回 {"承接":"编号或stop"}。',
           {"地点": place, "在场": actors, "亲闻": material, "刚做过": recent, "机会": choices},
           accept=lambda r: str(r.get("承接")) in {*choices, "stop"}, temp=.25)
        key = str(result["承接"])
        return options[int(key)] if key != "stop" else None


class FocusGame(RelayGame):
    def __init__(self, *args, **kw):
        super().__init__(*args, **kw)
        self.world_agent = FocusAgent(self.broker)
        self.people = {k: SceneCharacter(p) for k, p in self.people.items()}
        self.h = self.detective.actor = self.people["holmes"]
        self.suggestion = None
        self.thought_step = -3
        self.focus_question = ""
        self.VOICE_LIMIT = 4

    def scene(self, actor="holmes"):
        scene = super().scene(actor)
        if actor == "holmes" and getattr(self, "suggestion", None) and not self.player_turn:
            scene["本场承接"] = {"从刚才的事情可以想到的做法，仍由本人决定": self.suggestion.label}
        return scene

    def detect(self, options):
        state = self.director.enter(self.h.loc, self.tick)
        need = not state.actions or len(state.actions) % 2 == 0 or state.actions[-1] in ("move", "ask")
        candidates = [a for a in options if a.kind in {"ask", "move", "read", "inspect"}
                      and (a.kind == "move" or not self.attempts[a.key])]
        if need and len(candidates) >= 2 and not self.outstanding():
            trace = [(o.source, o.channel, o.text) for o in self.h.obs[-6:]] or self.h.opening
            self.suggestion = self.world_agent.suggest(self.place(), self.scene()["在场"], trace,
                                                       candidates, state.actions[-3:])
        try:
            action = super().detect(options)
            d = self.detective.last_choice
            self.focus_question = d.thought if d else ""
            if self.suggestion:
                self.log("focus", "导演", self.suggestion.label, {"holmes"}, option=self.suggestion.key,
                         followed=self.suggestion.key == action.key, actual=action.key)
            return action
        finally:
            self.suggestion = None

    def execute(self, a):
        if not self.player_turn and a.kind in ("move", "inspect"):
            self.link(a)
        return super().execute(a)

    def link(self, action):
        if not self.focus_question or self.thought_step + 3 > self.broker.tick:
            return
        old = [e for e in self.events if e["kind"] == "thought"]
        if old and (old[-1]["step"] >= self.broker.tick - 2 or resembles(old[-1]["text"], self.focus_question) > .6):
            return
        source = [self.h.opening, admissible_notes(self.notes)[-8:], self.scene(), action.label]
        text = self.focus_question.strip("“”")
        if not safe_thought(self.case, text, str(source)):
            return
        row = self.broker.call("review.link",
            "疑问能否由已知材料和眼前这一步自然引出？拒绝虚构的前提、直接暗示答案、"
            "无根据的新关系或无关想法。可提出需要验证的疑问。"
            '返回 {"可用":true或false}。', {"所见": source, "心中疑问": text},
            temp=0, limit=1024, accept=lambda x: isinstance(x.get("可用"), bool))
        if row["可用"]:
            self.thought_step = self.broker.tick
            self.log("thought", "holmes", text, {"holmes"}, source="intention", action=action.key)
            self.tell("scene", "福尔摩斯心想，" + text)

    def revisit_commitment(self, x):
        # A direct question at the nominal limit earns one reply. A player
        # retains the floor and no physical action is silently authorized.
        if (not x.remote and len(x.lines) == 4 and self.tick < self.deadline
                and not self.live_request(x)):
            prev = x.lines[-1]
            bid = x.floor.unanswered.get(prev["id"])
            if bid and bid.who != "holmes" and x.include(bid.who, self.present(x.loc)):
                self.elapse_minutes(1)
                here = self.present(x.loc)
                if self.tick < self.deadline and {bid.who, bid.to, "holmes"} <= here:
                    d, answer = self.respond(x, bid, "")
                    x.floor.close(bid)
                    self.log("response", bid.who, (d.response or d.verb) if answer else "沉默",
                             question=prev["id"], answer=answer["id"] if answer else "",
                             selection="限额末答", at=x.loc)
                    if answer:
                        x.add(answer, bool(re.search(r"[？?][’”」]?$", answer["text"])))
        super().revisit_commitment(x)
