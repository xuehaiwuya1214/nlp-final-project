"""Local conversation. Bids, utterances, physical compliance and evidence are distinct."""
from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor

from agents import Bid, Decision, words
from direction import novel_terms
from grounding import draft_issue, duration_facts, fresh_line, grounded_clauses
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
            "directions": "开门指路后把门虚掩", "window_test": "亲自去窗外试看书桌，随后回来",
            "show_notice": "将刚才提起的告示给福尔摩斯过目"}


def verbatim_echo(trigger, line):
    """A long copied answer with no added speech act merits rephrasing."""
    if line.endswith(("?", "？")):
        return False
    def normalize(text):
        return re.sub(r"[^\w]", "", text)
    words = normalize(line)
    return len(words) >= 14 and words in normalize(trigger)


class Conversation(Timeline):
    @staticmethod
    def request_matches(topic, line):
        checks = {"borrow": ("笔", "刀"), "compare": ("笔", "刀"),
                  "proofs": ("校样|试卷|纸页|三页|三条", "看|给|拿|取|摆|摊|复原|重排|出示|示范"),
                  "practice": ("鞋", "看|给|翻|瞧|底"), "owner": ("靴|鞋", "看|瞧|检查|给|出示"),
                  "slabs": ("库|石板|下去|地下|存放|脚下|保管|库房", "去|看|领|带|听|下|进|查|瞧|探"),
                  "directions": ("路|河岸街|怎么走",)}
        return all(re.search(pattern, line) for pattern in checks.get(topic, ()))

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
        request = PHYSICAL.get(topic) if direct and self.request_matches(topic, question) else ""
        person = actor.decide(self.scene(who), question, options, base, kind="bid",
                              extra={"是否点名": direct, "当面希望你配合的动作": request or "无",
                                     "建议": "未经点名时，只有关系到你切身利益或你有独到意见才插话。"})
        bid = Bid(who, person.verb, "holmes", self.tick, self.tick + 1, qid if direct else "")
        return bid, person

    def realize(self, bid, intent, question):
        p = self.people[bid.who]
        scene = self.scene(bid.who)
        if self.broker.unified and bid.to in self.present(p.loc):
            scene["说话对象"] = self.name(bid.to)
        recipient = {"listener": bid.to} if self.broker.unified else {}
        audit = dict(recipient, intent=intent) if self.broker.unified else {}
        context = p.grounded(scene)
        default = "".join(p.personal[i]["text"] for i in intent.tokens)
        if not default:
            default = ("明天得考试！今晚我谁也不见！" if bid.who == "mclaren" else
                       "请随我来。" if intent.consent and bid.who == "merryweather" else
                       "请看吧，先生。" if intent.consent else "先生，您说的是哪一件事？")
        reason = ""
        for attempt in range(2):
            line, gesture = p.speak(scene, intent, question, default, revision=reason, **recipient)
            if self.broker.interactive:
                line = fresh_line(p, line)
                if self.broker.unified and verbatim_echo(question, line):
                    reason = "刚才几乎只复述了对方。用你自己的话回应其中一点顾虑，或只问尚未答到的那一点。"
                    self.log("rewrite", p.who, reason)
                    continue
                permitted = str([p.opening, p.card["background"], [p.personal[k]["text"] for k in intent.tokens],
                                 [o.text for o in p.obs if o.channel not in {"推测", "推断", "行动未执行"}]])
                if self.broker.responsive:
                    permitted += str(duration_facts(p.personal[k]["text"] for k in intent.tokens))
                reason = draft_issue(self.case, line, permitted)
                if self.broker.unified:
                    from grounding import leading_question_issue, live_issue, trace_issue
                    reason = (reason or leading_question_issue(p, question, line)
                              or trace_issue(self.case, p, line) or live_issue(self.case, p.who, line, permitted))
                if reason:
                    self.log("rewrite", p.who, reason)
                    continue
            if self.broker.interactive and re.search("手|掌|指尖|握|搓|衣|杖|钥匙|帽|怀表|门|茶|桌|椅|碰|抚|摸", gesture):
                gesture = ""
            if self.broker.verified and re.search("压低|低声|小声|悄悄|凑近|耳语", gesture):
                gesture = ""
            if re.search("放|取|纸|开门|箱|信封|翻|摊|递|物|交给|推|刀|鞋|锁|拿|扔|交出|说出|写|微微|似乎|语气|像是", gesture):
                gesture = ""
            if self.case == "league" and re.search(
                    r"(?:伙计|店员|学徒)(?:叫|是|名叫|姓|那位|邓肯·)?罗斯|罗斯.{0,4}(?:伙计|店员|当铺里做事)", line):
                reason = "请根据本人记忆核对雇佣关系，分清差事的经理和当铺店员。"
            elif novel_terms(line + gesture, context):
                reason = "出现未听过的人或物。"
                if self.broker.interactive:
                    kept = grounded_clauses(line, context)
                    if kept and (attempt or line.startswith(kept)):
                        issue, spans = p.check_speech(scene, question, kept, "", intent.tokens, **audit)
                        if not issue:
                            self.log("repair", p.who, "仅保留已重新核过的完整话语。")
                            intent.consent = False
                            return kept, "", spans
                    reason = ("有未曾听说的名词。优先把选定材料里能回答主问题的那一项用原来的称呼说清楚。"
                              "不要增加同类事物的比喻或额外人物做比较。")
            else:
                reason, spans = p.check_speech(scene, question, line, gesture, intent.tokens, **audit)
                if not reason:
                    return line, gesture, spans
            self.log("rewrite", p.who, reason)
        self.log("withheld", p.who, "两次表达均未通过核验。")
        if self.broker.interactive:
            intent.consent = False
            if self.broker.verified:
                return "", "", []
        return "这件事，我眼下还说不好。", "", []

    def converse(self, action):
        who, topic = action.target, action.key
        here = self.present(self.h.loc)
        if who and who not in here:
            raise ValueError("说话的人已经不在这里了。")
        question = action.text or QUESTIONS.get(topic, action.label)
        e = self.speak("holmes", question, target=who, private=action.private, purpose="question" if who else "remark")
        if topic in PHYSICAL and not self.request_matches(topic, question):
            topic = "say"
        candidates = [who] if who else []
        if who:
            self.floor.ask(who, self.tick, e["id"])
        if not action.private:
            # One eligible bystander may bid. Never expose an unspoken draft to them.
            repeated = self.floor.last[-1:] == [who]
            available = [k for k in sorted(here - {who, "holmes"}) if
                         self.name(k).split("·")[-1] in question or (k == "watson" and
                         (not who or repeated or self.tick % 3 == 1))]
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
            if winner.question and intent.verb == "reply" and winner.who == "watson":
                self.delegate(question, line, intent)
            if winner.question and intent.verb == "reply" and not private:
                self.elicit_followup(winner, line, verified)
            if self.director.stop(winner.kind, count):
                break
        self.pending_speech = {b: v for b, v in self.pending_speech.items() if b in self.floor.pending}

    def elicit_followup(self, winner, line, details):
        """An invited observer must respond to the actual answer, not a predicted line."""
        if (not self.broker.live or self.floor.pending or not details or "watson" not in self.present(self.h.loc)
                or winner.who == "watson" or self.tick < self.flags.get("follow_after", 0)):
            return
        if self.floor.last[-2:].count(winner.who) < 2 and self.tick:
            return
        p = self.people["watson"]
        trigger = self.name(winner.who) + "刚说：" + line
        options = {"join": "以医生或朋友的立场提出自己才会有的反应、异议或提醒",
                   "ask": "替读者向福尔摩斯追问一个疑点", "quiet": "暂无可补充的事"}
        intent = p.decide(self.scene("watson"), trigger, options, Decision("quiet"), kind="initiative")
        self.flags["follow_after"] = self.tick + 4
        if intent.verb == "quiet":
            return
        bid = Bid("watson", intent.verb, "holmes", self.tick, self.tick + 1)
        self.floor.submit(bid)
        self.pending_speech[bid] = (intent, trigger, "", False)

    def window_request(self, question):
        """Only an explicit request for a new trip, never a question about the past."""
        if self.case != "students" or self.h.loc != "study" or "watson" not in self.present("study"):
            return False
        if ("窗" not in question or re.search(
                r"不必|不用|不要|别去|无需|不许|不劳|假如|如果|刚才|先前|曾经|试过|试了|为何|为什么|"
                r"看见了|看到过|是不是|看见什么|去过|让别人|能否请人", question)):
            return False
        if any(self.name(k).split("·")[-1] in question for k in self.people if k not in ("holmes", "watson")):
            return False
        return bool(re.search(
            r"(?:请|劳驾|麻烦|有劳|愿意|可否|能否|能不能|帮我|替我|你|您|^)"
            r"[^，。！？?]{0,5}(?:去|到|往|走出)[^，。！？?]{0,5}(?:窗外|窗下|院子|石院)"
            r".{0,10}(?:看看|试|踮脚|瞧|望|观察|查看|核实)", question))

    def delegate(self, question, line, intent):
        if self.broker.unified:
            if (not intent.consent or intent.verb != "reply" or not self.window_request(question)
                    or re.search("不去|办不到|别去|不想|无法|没法|不能|不便|不行|不愿|不肯|若是|除非", line)):
                return
        elif not (self.case == "students" and self.h.loc == "study" and "窗" in question
                  and re.search("看看|试|踮脚|瞧|望|看清", question)
                  and (intent.consent or re.search("我去|就去|这就|试试|我来", line))
                  and not re.search("不去|办不到|别去|不想|无法", line)):
            return
        self.move("watson", "court", 1)
        self.schedule(1, "measure", "watson", priority=3)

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
        if self.broker.unified and re.search(r"没法|无法|不便|不给|不愿|拒绝|除非|若是|先说|等.{0,12}再", event["text"]):
            return
        if (topic == "show_notice" and who == "wilson" and self.h.loc == "baker"
                and self.objects["notice"]["at"] == who):
            self.examine(self.book.parts("notice", "observe", "event"))
        elif topic == "proofs" and self.objects["proofs"]["state"] == "locked":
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
            if "watson" in self.present("bank") and (
                    not self.broker.unified or self.willing_to_join("watson", "vault")):
                group.add("watson")
            for k in sorted(group):
                self.people[k].loc = "vault"
                self.people[k].route.append(self.place("vault"))
            self.witness("slabs.entry", group, who, "event")
            self.examine(["slabs.crates"])
            if self.objects["paving_stone"]["state"] == "closed_over_void":
                self.examine(["slabs.hollow_sound"])
