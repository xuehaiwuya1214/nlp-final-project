"""A local exchange is nested in an action. Only committed speech crosses minds."""
from __future__ import annotations

from dataclasses import dataclass, field
import re
import pacing
import openings
import recipient

from agents import Bid, Decision, Floor
from dialogue import Conversation, PHYSICAL, QUESTIONS
from direction import Action, resembles


def unconditional_permission(line):
    """An independent question need not revoke an earlier permission.

    This only resolves mixed speech acts. A positive model decision and
    an actual request to the owner are still required for every transaction.
    """
    if re.search(r"除非|等你|等您|先说|说清楚再|若是|倘若|如果|只要|才(?:能|让|给)|不(?:许|给|能|行|可)|别动", line):
        return False
    for clause in re.findall(r"[^。！？?!]+[。！？?!]?", line):
        if not re.search("[?？]", clause) and re.search(
                r"尽管|我同意|当然可以|这就|愿意|给您看|拿去|您请|请(?:看|拿|跟|随|过目|翻)|跟我来|由您|依您", clause):
            return True
    return False


def live_request_text(line):
    """Limit an operation to the current request, not an earlier mention.

    An unrelated refusal can precede a new explicit request. A later
    cancellation has precedence. Recheck the object on the surviving text.
    """
    clauses = re.split(r"[。？；！?!;，,]|[—]{1,2}", line)
    cancelled = -1
    for i, clause in enumerate(clauses):
        if re.search(r"别(?:拿|给|带|取|领|走|开|让|动|翻|去|下)|不要|不必|不用|无需|不劳|且慢|暂缓|"
                     r"看过|见过|最后一次|曾经|出示过|拿出过|给过|以前|假如|假设|如果|倘若|当时有谁", clause):
            cancelled = i
    if cancelled < 0:
        return line.replace("一下", "")
    for i in range(cancelled + 1, len(clauses)):
        if re.search(r"请|劳驾|劳烦|麻烦|能否|可否|能不能|可不可以|现在能|眼下能|这就", clauses[i]):
            return "，".join(clauses[i:]).replace("一下", "")
    return ""


@dataclass
class Exchange:
    loc: str
    floor: Floor
    private: bool
    remote: bool
    lines: list[dict] = field(default_factory=list)
    audience: set[str] = field(default_factory=set)
    waiting: dict[Bid, Decision] = field(default_factory=dict)
    declined: set[str] = field(default_factory=set)

    def add(self, e, question):
        self.lines.append(e)
        self.audience = set(e["to"]) if len(self.lines) == 1 else self.audience.intersection(e["to"])
        if e["target"] and question:
            self.floor.ask(e["target"], e["tick"], e["id"], sender=e["who"])

    def include(self, who, here):
        return who in self.audience and who in here and who != self.lines[-1]["who"]


class SceneConversation(Conversation):
    """The v3 path stays available for the published recording and offline demo."""
    VOICE_LIMIT = 6  # including the initiating utterance
    player_turn = False

    def outstanding(self):
        """Only questions actually addressed to this detective at this location."""
        self.floor.valid(self.present(self.h.loc), self.tick)
        ids = {k for k, b in self.floor.unanswered.items() if b.who == "holmes"}
        return [e for e in self.events if e["id"] in ids and e["at"] == self.h.loc]

    def pick_up(self, old):
        """One chance to close the last question after a cap, never a second loop."""
        target = old["who"]
        prompt = self.name(target) + "最后问：" + old["text"]
        d = self.h.decide(self.scene(), prompt,
                          {"reply": "用一句话回答，或礼貌解释为何不便说", "quiet": "有意保留，让行动回答"},
                          Decision("quiet"), kind="exchange", extra={"提示": "简短收尾，不再追问。"})
        self.floor.unanswered.pop(old["id"], None)
        if d.verb == "quiet":
            self.log("response", "holmes", "暂不回答，转为行动", question=old["id"], answer="")
            return None
        line, _, _ = self.realize(Bid("holmes", "reply", target, self.tick, self.tick), d, prompt)
        if not line:
            return None
        if self.broker.paced and (pacing.repeated(self.h, line) or line.endswith(("?", "？"))):
            self.log("repeat_blocked", "holmes", "收尾时不再启动盘问。")
            return None
        self.detective.last_choice = d
        return Action("say", "closing", "答复" + self.name(target), target, line, old["private"])

    def acknowledge(self, event):
        # A player or new action can pick up a counter-question after a pause.
        if event["who"] != "holmes":
            return
        if re.fullmatch(r"[^。！？?]+[？?]", event["text"]):
            return
        for old in reversed(self.outstanding()):
            if old["who"] == event["target"] and old["private"] == event["private"]:
                self.floor.unanswered.pop(old["id"], None)
                self.log("response", "holmes", "恢复先前交谈", question=old["id"], answer=event["id"])
                break

    def live_request(self, x):
        """A counter-question may postpone, but cannot grant, physical access."""
        e = x.lines[-1]
        if e["who"] != "holmes" or x.remote:
            return None
        for qid, (old, topic) in reversed(self.requests.items()):
            if (qid in x.floor.unanswered and old["at"] == x.loc and
                    old["target"] == e["target"] and old["private"] == x.private and
                    old["target"] in self.present(x.loc) and e["step"] - old["step"] <= 1):
                if qid != e["id"] and re.fullmatch(r"[^。！？?]+[？?]", e["text"]):
                    return None
                return old, topic
        return None

    def accepted_offer(self, who, line, private):
        """Recover one concrete request from an adjacent offer. The owner still decides."""
        if not re.fullmatch(r"(?:好[啊吧的]?|是的|当然|可以|正是|有劳您?了?|劳驾|请吧|请给我看(?:看)?|麻烦您了)"
                            r"(?:[，, ]*(?:请吧|请给我看(?:看)?|有劳您?了?|麻烦您了|谢谢))?[。！!]?", line):
            return ""
        offer = openings.hear(self, self.available())
        if not offer:
            return ""
        e, action = offer
        last = next((r for r in reversed(self.events) if r["kind"] == "speech" and "holmes" in r["to"]), None)
        if last is not e or e["step"] != self.turns or e["who"] != who or e["private"] != private:
            return ""
        obj, _, _, match = openings.OFFERS[who]
        if self.objects[obj]["at"] not in (who, self.h.loc) or not re.search(match, e["text"]):
            return ""
        return "show_notice" if action.key == "notice" else action.key

    def converse(self, action):
        if not self.broker.interactive:
            return super().converse(action)
        who, topic = action.target, action.key
        line = action.text or QUESTIONS.get(topic, action.label)
        if topic == "closing":
            self.speak("holmes", line, target=who, private=action.private, purpose="reply")
            self.elapse_minutes(1)
            return
        if topic in PHYSICAL and not self.request_matches(topic, line):
            topic = "say"
        accepted = ""
        if self.broker.unified and who:
            accepted = self.accepted_offer(who, line, action.private)
            if accepted:
                topic = accepted
            elif who == "watson" and self.window_request(line):
                topic = "window_test"
            elif topic in PHYSICAL and (self.book.tools.get(topic, {}).get("ask") != who or
                    not (current := live_request_text(line)) or not self.request_matches(topic, current)):
                # A question about who saw something in the past is not a
                # request to hand it over now.
                topic = "say"
        e = self.speak("holmes", line, target=who, private=action.private,
                       purpose="question" if who else "remark")
        self.acknowledge(e)
        self.exchange(e, topic, accepted=bool(accepted))

    def background_exchange(self, who, cue="", *, letter=False):
        if not self.broker.interactive:
            return super().background_exchange(who)
        p = self.people[who]
        here = self.present(p.loc)
        if len(here) < 2 or "holmes" in here or who not in here:
            return
        if cue and not letter and "henry" not in here:
            return
        options = {k: "同" + self.name(k) + "核实一个与你当前职责有关的疑点" for k in sorted(here - {who})}
        options["quiet"] = "场合不合适或没有要紧事，不打扰同伴"
        why = ("选一件你亲闻的反常现象，找同伴核对其亲见的细节。选择说话时打算里要指出具体的根据。"
               "别泛泛查问邻里名单，不向当事人透露别人的隐私。")
        if cue:
            why = cue
            if not letter:
                options = {k: v for k, v in options.items() if k in {"henry", "quiet"}}
        d = p.decide(self.scene(who), why, options, Decision("quiet"), kind="initiative")
        if d.verb != "quiet":
            target, d.verb = d.verb, "ask"
            self.initiate(who, target, d, why)

    def revisit_commitment(self, x):
        """Only the owner can revise an impending, versioned departure."""
        if self.case != "hound" or self.flags.get("henry_due", 0) <= self.tick:
            return
        p = self.people["henry"]
        heard = [r for r in x.lines if "henry" in r["to"] and r["who"] != "henry"]
        if p.plan.action != "out" or not heard or p.loc != "hall" or x.loc != p.loc:
            return
        d = p.decide(self.scene("henry"), "刚才的谈话结束了。履行自己刚作出的明确承诺。你原本打算出门，现在仍要去吗？",
                     {"keep": "照原定时间出门", "stay": "取消刚才的外出安排，留在庄里"},
                     Decision("keep"), kind="reconsider")
        self.log("reconsider", "henry", d.verb, heard=[r["id"] for r in heard])
        if d.verb == "stay":
            p.adopt(d, self.tick)
            self.flags.pop("henry_due", None)
            self.emit("replan", "henry", "亨利爵士把外套挂了回去，暂且打消了出门的念头。")

    def initiate(self, who, target, d, trigger):
        p = self.people[who]
        p.engage(d, self.tick, self.name(target))
        trigger += " 现在主动向" + self.name(target) + "开口。"
        line, gesture, spans = self.realize(Bid(who, d.verb, target, self.tick, self.tick), d, trigger)
        if not line:
            return
        e = self.speak(who, line, target=target, gesture=gesture, spans=spans, purpose="initiative")
        self.exchange(e, "", initiating=d.verb)

    def invite_initiative(self, action):
        if not self.broker.interactive:
            return super().invite_initiative(action)
        if self.tick >= self.deadline or self.tick < self.flags.get("next_bid", 0) or self.outstanding():
            return
        # Invite reactions only to actions actually perceived. A silent private
        # inspection or the detective's deduction is never a public cue.
        seen = {}
        for e in reversed(self.events):
            if e["step"] != self.broker.tick:
                break
            if e["kind"] not in {"inspect", "arrive", "object", "display", "test", "intend"}:
                continue
            for k in sorted(self.present(self.h.loc).intersection(e["to"]) - {"holmes"}):
                if len(e["to"]) > 1 and self.people[k].plan.due <= self.tick:
                    seen.setdefault(k, e["text"])
        if not seen:
            return
        who = min(seen, key=lambda k: (self.floor.last[-4:].count(k), k != "watson", k))
        offers = {}
        if self.broker.responsive:
            offers = {k: item for k in seen if (item := openings.opportunity(self, k))}
            if offers:
                who = min(offers)
        why = "你看见：" + seen[who] + "。只依据你能亲见的动作，确有独特疑问或顾虑才开口。"
        options = {"quiet": "暂不打扰", "ask": "对刚才的做法提出质疑或追问", "join": "主动补充一项亲历"}
        if offers:
            self.flags["offered_" + who] = True
            why += "你本人可以让人查看" + offers[who] + "。考虑自己求助的初衷，愿不愿意提醒他这件事？"
            options["offer"] = "趁眼前的停顿，问他要不要亲眼看看" + offers[who] + "，暂不拿出"
        d = self.people[who].decide(self.scene(who), why, options,
                Decision("quiet"), kind="initiative")
        self.flags["next_bid"] = self.tick + 3
        self.log("bid", who, d.verb)
        if d.verb == "offer":
            openings.volunteer(self, who, d, why)
        elif d.verb != "quiet":
            self.initiate(who, "holmes", d, why)

    def offer_aside(self, x):
        """Retain one optional bid while a direct reply has priority. Re-evaluate it later."""
        e = x.lines[0]
        eligible = sorted(x.audience - {e["who"], e["target"]})
        if self.broker.unified and self.player_turn:
            eligible = [who for who in eligible if who != "holmes"]
        key = "aside_after_" + x.loc
        if (x.private or not eligible or self.broker.tick < self.flags.get(key, 0)
                or self.broker.unified and x.remote):
            return
        who = min(eligible, key=lambda k: (x.floor.last[-5:].count(k), k))
        if self.people[who].plan.due > self.tick:
            return
        trigger = self.name(e["who"]) + "刚说：" + e["text"]
        d = self.people[who].decide(self.scene(who), trigger,
              {"quiet": "专心听，不必发言", "join": "有切身利益或独特的亲历，待对方答后再开口"},
              Decision("quiet"), kind="initiative")
        self.flags[key] = self.broker.tick + 3
        if d.verb == "join":
            b = Bid(who, "join", e["who"], self.tick, self.tick)
            x.waiting[b] = d
            self.log("bid_deferred", who, b.kind, after=e["id"])
        elif self.broker.unified:
            x.declined.add(who)

    def next_bid(self, x):
        e = x.lines[-1]
        here = self.present(x.loc)
        if (e["who"] not in here or e["target"] and e["target"] not in here
                or ("holmes" not in here) != x.remote):
            return None, "地点改变"
        direct = x.floor.unanswered.get(e["id"])
        if (self.broker.paced and not direct and len(x.lines) >= 2
                and not self.live_request(x) and pacing.exhausted(e["text"])):
            return None, "已说明所知限度"
        if not direct and (request := self.live_request(x)):
            direct = x.floor.unanswered[request[0]["id"]]
        if not direct and len(x.lines) == 1 and e["who"] == "holmes" and e["target"]:
            direct = Bid(e["target"], "reply", e["who"], self.tick, self.tick)
        if direct and x.include(direct.who, here):
            if direct.who == "holmes" and self.player_turn:
                return None, "交还玩家"
            return direct, "点名"
        if len(x.lines) >= 4:
            return None, "告一段落"
        # Don't solicit a response on the player's behalf. An NPC can still
        # react to what the player did in a public scene.
        possible = {k: self.name(k) for k in sorted(here) if x.include(k, here)
                    and not (k == "holmes" and self.player_turn) and k not in x.declined}
        if not possible:
            return None, "让出话轮"
        lines = [self.name(r["who"]) + "：" + r["text"] for r in x.lines]
        nxt = self.world_agent.next_voice(self.place(x.loc), lines, possible,
                                          [b.who for b in x.waiting if b.who in possible])
        if nxt not in possible:
            return None, "导演收束"
        return Bid(nxt, "join", e["who"], self.tick, self.tick), "接话"

    def respond(self, x, bid, topic):
        e = x.lines[-1]
        p = self.people[bid.who]
        options = {"reply": "回应对方，可只说一部分", "ask": "紧扣对方刚说的事追问或反问",
                   "decline": "明确拒绝或回避", "quiet": "无须再说或决定沉默"}
        pending = next((b for b in x.waiting if b.who == bid.who), None)
        prior = x.waiting.pop(pending).goal if pending else ""
        old = self.live_request(x)
        request = PHYSICAL.get(topic, "") if old and old[0]["target"] == bid.who else ""
        trigger = self.name(e["who"]) + "对" + (self.name(e["target"]) or "在场众人") + "说：" + e["text"]
        extra = {"正在与谁交谈": self.name(bid.to), "是否点名": bool(bid.question),
                 "当面希望你配合的动作": request or "无", "此前想说（先确认是否仍有必要）": prior,
                 "尚余话轮": self.VOICE_LIMIT - len(x.lines),
                 "提示": "最后一个话轮只收束，不另起问题。旁听者不得冒充被问的人。"}
        if request:
            extra["先前请求的原话"] = old[0]["text"]
        if self.broker.unified:
            extra["交谈方式"] = "两人私语" if x.private else "在场者可听见"
            extra["实际听众"] = [self.name(k) for k in sorted(x.audience - {bid.who})]
            if x.private:
                trigger = "私下交谈，只有你们二人能听到。" + trigger
        if len(x.lines) >= 3:
            extra["收束"] = "不要再问已说不清的细节。已有办法查验时，简短回应或收束，让下一步由行动完成。"
        if self.broker.paced:
            extra["话题边界"] = ("提问中的假定不能算作亲历。核实说法后应让行动承接。"
                             "能查物就不在原地猜地点、编发现。若对方已说不清，应改用别的办法。")
            if len(x.lines) >= 3 and not request:
                options.pop("ask")
                extra["收束"] = "简短答复刚才所问。说明你能确定的事实或具体顾虑，说完即止，不追问。"
        d = p.decide(self.scene(bid.who), trigger, options, Decision("quiet"), kind="exchange", extra=extra)
        d.consent = d.consent and bool(request or bid.who == "watson" and topic)
        p.engage(d, self.tick, self.name(bid.to))
        if d.verb == "quiet":
            return d, None
        # Widen only for an explicit enumeration or demonstration. Actual
        # evidence still requires the selected token AND an audited text span.
        if topic not in {"proofs", "roster"}:
            d.tokens = d.tokens[:2]
        line, gesture, spans = self.realize(bid, d, trigger)
        if not line:
            return d, None
        if ((self.broker.paced and pacing.repeated(p, line)) or
                any(r["who"] == bid.who and resembles(r["text"], line) > 0.67 for r in x.lines)):
            self.log("repeat_blocked", bid.who, "重复之前的话，停止。")
            return d, None
        target = bid.to
        if self.broker.schema >= 7 and not x.private:
            # Responding to A and asking B are compatible. The owner of a
            # pending physical request stays unchanged, even when B answers.
            listeners = {k: self.name(k) for k in x.audience.intersection(self.present(x.loc)) if k != bid.who}
            target = recipient.called_on(line, listeners) or target
        ans = self.speak(bid.who, line, target=target, private=x.private, gesture=gesture,
                         spans=spans, purpose=d.verb)
        return d, ans

    def exchange(self, e, topic, initiating="", *, accepted=False):
        remote = "holmes" not in e["to"]
        x = Exchange(e["at"], Floor() if remote else self.floor, e["private"], remote)
        x.add(e, initiating == "ask" or topic not in ("", "say") or bool(re.search(r"[？?]$", e["text"])))
        if (e["who"] == "holmes" and topic in PHYSICAL and e["target"]
                and (accepted or self.request_matches(topic, e["text"]))):
            for qid, (old, _) in list(self.requests.items()):
                if old["target"] == e["target"]:
                    self.requests.pop(qid)
                    x.floor.unanswered.pop(qid, None)
            self.requests[e["id"]] = (e, topic)
        self.offer_aside(x)
        reason = "话轮上限"
        limit = self.VOICE_LIMIT
        if self.broker.unified:
            # Keep off-stage exchanges to one adjacency pair. Any pending
            # matter remains in the actors' memories for the next wake.
            limit = 2 if remote else 4
        while len(x.lines) < limit:
            if not remote and len(x.lines) % 2:
                # Off-camera dialogue runs concurrently. A local exchange
                # yields to due tasks, then checks both parties again.
                self.elapse_minutes(1)
                if self.tick >= self.deadline:
                    reason = "时限"
                    break
            bid, why = self.next_bid(x)
            if not bid:
                reason = why
                break
            x.floor.submit(bid)
            winner = x.floor.pick(self.present(x.loc), self.tick)
            current = x.lines[-1]
            physical_topic = topic if len(x.lines) == 1 and winner.question and e["who"] == "holmes" else ""
            request = self.live_request(x)
            if request and request[0]["target"] == winner.who:
                physical_topic = request[1]
            d, answer = self.respond(x, winner, physical_topic)
            status = d.response if d.response in {"作答", "部分回答", "回避", "拒绝", "反问", "追问", "补充", "收束"} else d.verb
            self.log("response", winner.who, status if answer else "沉默", question=current["id"],
                     answer=answer["id"] if answer else "", selection=why, at=x.loc)
            if not answer:
                if winner.question:
                    self.emit("silence", winner.who, self.name(winner.who) + "没有答话。", set(current["to"]))
                x.floor.close(winner)
                reason = "沉默"
                break
            counter = bool(re.search(r"[？?][’”」]?$", answer["text"])) or d.verb == "ask" and status in {"反问", "追问"}
            granted = (self.broker.unified and request and physical_topic in PHYSICAL and
                       request[0]["target"] == winner.who and d.verb == "reply" and d.consent
                       and unconditional_permission(answer["text"]))
            if request and physical_topic in PHYSICAL and (granted or not counter or d.verb == "decline"):
                qid = request[0]["id"]
                self.requests.pop(qid, None)
                x.floor.unanswered.pop(qid, None)
            if not counter or (status not in {"部分回答", "回避", "反问"} and not request):
                x.floor.close(winner)
            x.add(answer, counter)
            if physical_topic:
                if not granted and (counter or status in {"回避", "拒绝", "反问", "追问"}):
                    d.consent = False
                self.cooperate(physical_topic, winner.who, d, answer)
                if (d.verb == "reply" and winner.who == "watson" and not counter
                        and status not in {"回避", "拒绝"}):
                    if not self.broker.unified:
                        self.delegate(current["text"], answer["text"], d)
                    elif physical_topic == "window_test" and request:
                        self.delegate(request[0]["text"], answer["text"], d)
            if not counter and (d.verb == "decline" or status == "收束" or d.consent):
                reason = "转为行动或明确表态"
                break
        self.log("exchange_end", "导演", reason, at=x.loc, start=e["id"], turns=len(x.lines),
                 pending=[r["id"] for r in x.lines if r["id"] in x.floor.unanswered])
        self.revisit_commitment(x)
