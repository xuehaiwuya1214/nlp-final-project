"""Local conversation. Bids, utterances, physical compliance and evidence are distinct."""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor

from agents import Bid, Decision, words
from direction import novel_terms
from schedules import Timeline

# Prompts for the human interface and deterministic fallback only. An autonomous
# detective phrases the questions himself. No answer text is attached to a prompt.
QUESTIONS = {
    "chair": "您离开屋子时，班尼斯特坐在哪儿？",
    "proofs": "请您取出校样，再演示一下回来时那三页各放在哪里，好吗？",
    "return": "您何时出门，回来走的哪条路？当时有什么异样？",
    "visitor": "校样送来以后，还有谁来过书房？",
    "roster": "楼上住着哪些应考的学生？身材和爱好有什么分别？",
    "key": "劳驾，门上那把钥匙怎么会留在那儿？",
    "evasion": "门边也有椅子。您头晕的时候，为什么偏挑了窗边的那一把？",
    "gloves": "里间也有一团泥。请您再想想，锁门前见了谁，窗边的椅子上原有些什么？",
    "practice": "您下午在何处练习？能让我看看当时带回来的鞋吗？",
    "borrow": "可否借您的铅笔画个草图，再借小刀削一削？",
    "revision": "您下午到主考人那里，为了什么事？",
    "compare": "劳驾，能借一支铅笔和削笔刀吗？",
    "door": "麦克拉伦先生，方便让我们进去一趟吗？",
    "hours": "您每天几点去，几点回？中途有事能离开么？",
    "cellar": "您那位伙计是怎样雇来的？平日喜欢做什么？",
    "sponsor": "是谁最先让您注意到这则广告的？",
    "pay": "八个礼拜里，谁给您发钱、查勤？您自己又花了多少？",
    "description": "您能形容一下伙计的身量和相貌吗？",
    "address": "取下告示以后，您又去了什么地方？",
    "tenant": "四号房那位租户怎么称呼？眼下搬到哪里去了？",
    "directions": "劳驾，从这里到河岸街怎么走？",
    "gold": "最近有什么贵重的存货，让诸位格外担心吗？",
    "slabs": "能否领我们到存放财物的地方，听听脚下的回声？",
    "weekend": "这周末贵行什么时候再开门？",
    "family": "请说说老爵士的几位兄弟，还有遗产的安排。",
    "doctor": "您检查查尔斯爵士遗体时发现了什么？附近呢？",
    "owner": "您那只剩下的旧黑靴，能给我看看里面的厂记吗？",
    "plans": "住回老宅以后，您先想添些什么？",
    "kin": "荒原上那一点亮光，是在等谁的信号？",
    "path": "去沼地采集标本，您怎么认得路？",
    "explanation": "我在荒原听见一声长啸，您能解释吗？",
    "weakness": "老爵士生前跟您提起过哪些令他害怕的事？",
}

PHYSICAL = {"proofs": "取出校样演示后上锁", "borrow": "借出笔和刀", "compare": "借出笔和刀",
            "owner": "出示余下的靴子", "practice": "翻出运动鞋给来客看", "slabs": "带来客下到地库听回声",
            "directions": "开门指路后把门虚掩"}


class Conversation(Timeline):
    def background_exchange(self, who):
        """An independently chosen, locally audible exchange, even off camera."""
        here = self.present(self.people[who].loc)
        recipients = [k for k in sorted(here - {who, "holmes"})]
        if not self.broker.live or not recipients or "holmes" in here:
            return
        actor = self.people[who]
        choices = {k: "找" + self.name(k) + "谈一件与你的目标有关的事" for k in recipients}
        choices["quiet"] = "暂且不说话"
        intent = actor.decide(self.scene(who), "抵达后有一小段空闲，可以先与一位同伴交换看法。",
                              choices, Decision("quiet"), kind="initiative")
        if intent.verb == "quiet":
            return
        target = intent.verb
        intent.verb = "ask"
        line, gesture, spans = self.realize(Bid(who, "ask", target, self.tick, self.tick),
                                            intent, "主动向" + self.name(target) + "开口。")
        self.speak(who, line, target=target, spans=spans, gesture=gesture, purpose="initiative")
        other = self.people[target]
        reply = other.decide(self.scene(target), line,
                             {"reply": "答话", "decline": "婉拒", "quiet": "沉默"},
                             Decision("quiet"), kind="bid")
        self.log("bid", target, reply.verb)
        if reply.verb != "quiet":
            answer, move, verified = self.realize(Bid(target, reply.verb, who, self.tick, self.tick),
                                                   reply, line)
            self.speak(target, answer, target=who, spans=verified, gesture=move, purpose="reply")

    def invite_initiative(self, action):
        """Offer the local floor after an arrival or inspection. Silence costs no extra tick."""
        if not self.broker.live or self.tick >= self.deadline or self.pending_speech:
            return
        if self.tick < self.flags.get("next_bid", 0):
            return
        candidates = []
        for who in sorted(self.present(self.h.loc) - {"holmes"}):
            p = self.people[who]
            if not p.obs or p.obs[-1].channel not in ("目击", "亲历"):
                continue
            # A time-sensitive promise takes precedence over optional small talk.
            if p.plan.due > self.tick:
                continue
            candidates.append(who)
        if not candidates:
            return
        k = min(candidates, key=lambda c: (self.floor.last[-4:].count(c), c == "watson"))
        p = self.people[k]
        reason = "你刚刚亲眼所见的是" + p.obs[-1].text + "。如果有紧要、独到的反应，可以主动发言。"
        options = {"quiet": "不打扰调查", "join": "补充一条相关亲历或提醒", "ask": "向侦探提出具体的问题"}
        d = p.decide(self.scene(k), reason, options, Decision("quiet"), kind="initiative")
        self.flags["next_bid"] = self.tick + 3
        self.log("bid", k, d.verb, basis=d.basis)
        if d.verb != "quiet":
            b = Bid(k, d.verb, "holmes", self.tick, self.tick + 1)
            self.floor.submit(b)
            self.pending_speech[b] = (d, reason, "", False)
            self.handle_floor()

    def propose_reply(self, who, question, topic, direct, qid):
        actor = self.people[who]
        options = ({"reply": "回答，可保留一部分", "decline": "拒答或回避", "ask": "反问侦探",
                    "quiet": "保持沉默"} if direct else
                   {"join": "主动补充一个亲眼见到的细节", "ask": "向侦探追问一句", "quiet": "不打岔"})
        records = self.book.local[who]
        ids = [i for i, key in records.items() if key.startswith(topic + ".")]
        if not ids and direct and topic == "say":
            ranked = sorted(records, key=lambda i: -len(words(question) & words(actor.personal[i]["cue"])))
            ids = [i for i in ranked if words(question) & words(actor.personal[i]["cue"])][:2]
        if topic == "evasion":
            ids = [i for i in ids if i in ("m5", "m6")]
        if topic == "gloves":
            ids = [i for i in ids if i in ("m9", "m10", "m11")]
        if topic == "hours" and not re.search("离开|中途|规矩|外出|请假", question):
            ids = ids[:1]
        base = Decision("decline" if who == "mclaren" else "reply" if direct else "quiet",
                        tokens=ids[:3], consent=topic in PHYSICAL)
        request = PHYSICAL.get(topic) if direct else ""
        person = actor.decide(self.scene(who), question, options, base, kind="bid",
                              extra={"是否点名": direct, "当面希望你配合的动作": request or "无",
                                     "建议": "未经点名时，只有关系到你切身利益或你有独到意见才插话。"})
        bid = Bid(who, person.verb, "holmes", self.tick, self.tick + 1, qid if direct else "")
        return bid, person

    def realize(self, bid, intent, question):
        p = self.people[bid.who]
        scene = self.scene(bid.who)
        context = p.grounded(scene)
        default = "".join(p.personal[i]["text"] for i in intent.tokens)
        if not default:
            default = ("明天得考试！今晚我谁也不见！" if bid.who == "mclaren" else
                       "请随我来。" if intent.consent and bid.who == "merryweather" else
                       "请看吧，先生。" if intent.consent else "先生，您说的是哪一件事？")
        reason = ""
        for _ in range(2):
            line, gesture = p.speak(scene, intent, question, default, revision=reason)
            if re.search("放|取|纸|开门|箱|信封|翻|摊|递|物|交给|推|刀|鞋|锁|拿|扔|交出|说出|写", gesture):
                gesture = ""
            if novel_terms(line + gesture, context):
                reason = "出现未听过的人或物。"
            else:
                reason, spans = p.check_speech(scene, question, line, gesture, intent.tokens)
                if not reason:
                    return line, gesture, spans
            self.log("rewrite", p.who, reason)
        self.log("withheld", p.who, "两次表达均未通过核验。")
        return "这件事，我眼下还说不好。", "", []

    def converse(self, action):
        who, topic = action.target, action.key
        here = self.present(self.h.loc)
        if who and who not in here:
            raise ValueError("说话的人已经不在这里了。")
        question = action.text or QUESTIONS.get(topic, action.label)
        e = self.speak("holmes", question, target=who, private=action.private, purpose="question" if who else "remark")
        candidates = [who] if who else []
        if who:
            self.floor.ask(who, self.tick, e["id"])
        if not action.private:
            # One eligible bystander may bid. Never expose an unspoken draft to them.
            available = [k for k in sorted(here - {who, "holmes"}) if
                         self.name(k).split("·")[-1] in question or (k == "watson" and
                         (not who or self.tick % 3 == 1))]
            candidates += available[:1]
        if not candidates:
            return
        decisions = {}

        def propose(k):
            return self.propose_reply(k, question, topic if k == who else "", k == who, e["id"])

        if len(candidates) > 1 and self.broker.live:
            with ThreadPoolExecutor(max_workers=2) as pool:
                bids = list(pool.map(propose, candidates))
        else:
            bids = list(map(propose, candidates))
        for b, d in bids:
            p = self.people[b.who]
            p.adopt(d, self.tick, partner="福尔摩斯")
            self.log("bid", b.who, b.kind, question=b.question, basis=p.plan.basis)
            if b.kind == "quiet":
                self.floor.close(b)
                if b.question:
                    self.emit("silence", p.who, p.name + "并没有答话。", set(e["to"]))
                continue
            decisions[b] = (d, question, topic if b.question else "", action.private)
            self.floor.submit(b)
        self.pending_speech.update(decisions)
        self.handle_floor()

    def handle_floor(self):
        count = 0
        while count < 3:
            here = self.present(self.h.loc)
            winner = self.floor.pick(here, self.tick, urgent=self.flags.pop("interrupt", []))
            if not winner:
                break
            intent, question, topic, private = self.pending_speech.pop(winner)
            line, gesture, verified = self.realize(winner, intent, question)
            event = self.speak(winner.who, line, target="holmes", private=private, spans=verified,
                               gesture=gesture, purpose=winner.kind)
            self.floor.close(winner)
            count += 1
            if winner.question:
                self.cooperate(topic, winner.who, intent, event)
            if self.director.stop(winner.kind, count):
                break
        self.pending_speech = {b: v for b, v in self.pending_speech.items() if b in self.floor.pending}

    def cooperate(self, topic, who, intent, event):
        """Consent is not testimony. The transaction checks presence, state and access again."""
        heard = set(event["to"])
        if who not in self.present(self.h.loc):
            return
        if topic == "door":
            if intent.verb == "decline" and re.search("不见|不让|请回|走开|别来|不接待|滚|不便|不行|谢绝", event["text"]):
                self.witness("door.turned_away", heard, who, "event")
                if "考" in event["text"]:
                    self.witness("door.reason_given", heard, who, "event")
            return
        if topic in ("chair", "revision"):
            self.examine(self.book.parts(topic, "observe"))
        if topic == "practice":
            self.examine(["practice.stature"])
        if not intent.consent or intent.verb != "reply" or re.search(
                "不能|不许|不方便|不肯|办不到|不借|恕难|无权|说不好|没带|不行", event["text"]):
            return
        if topic == "proofs" and self.objects["proofs"]["state"] == "locked":
            self.change("proofs", state="displayed")
            self.emit("display", who, "苏姆斯打开锁，取出三张校样给众人过目。")
            self.change("proofs", state="locked")
            self.witness("proofs.relocked", self.present("study"), who, "event")
        elif topic in ("borrow", "compare"):
            self.examine(self.book.parts(topic, "event"))
        elif topic == "practice" and self.objects["spiked_shoes"]["at"] == who:
            self.examine(["practice.shown_spikes"])
        elif topic == "owner" and self.objects["left_black_boot"]["at"] == who:
            self.examine(self.book.parts(topic, "observe"))
        elif topic == "directions":
            self.examine(["directions.answer_door", "directions.door_ajar"])
            self.flags["ajar"] = True
        elif topic == "slabs" and self.h.loc == "bank" and who == "merryweather":
            group = {"holmes", who}
            if "watson" in self.present("bank"):
                group.add("watson")
            for k in sorted(group):
                self.people[k].loc = "vault"
                self.people[k].route.append(self.place("vault"))
            self.witness("slabs.entry", group, who, "event")
            self.examine(["slabs.crates"])
            if self.objects["paving_stone"]["state"] == "closed_over_void":
                self.examine(["slabs.hollow_sound"])
