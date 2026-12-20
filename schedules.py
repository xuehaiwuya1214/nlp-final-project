"""One clock for all locations. Deliver first, freeze views, decide, then commit."""
from __future__ import annotations

import heapq
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

from agents import Bid, Decision
from direction import novel_terms
from grounding import draft_issue
from world import World


def guard_claim(line):
    """Conservative offline interpretation. A quote never deploys a guard."""
    if not re.search(r"守|埋伏|看住|把守|盯|警察|警员|巡警|查封|蹲点|设防|围堵|搜查", line):
        return "未知"
    if re.search(r"无人|没(?:有)?人|不会|不派|别|不必|撤走|没安排|不守|不去|不设|不打算", line):
        return "否定"
    if "？" in line or "?" in line:
        return "存疑"
    return "肯定"


class Timeline(World):
    def advance(self, duration):
        self.resolve_wakes()
        for _ in range(duration):
            if self.tick >= self.deadline:
                break
            # Tick tasks have a fixed wall-clock deadline. A conversation can
            # start partway through the current interval.
            self.minute_offset = 0
            self.tick += 1
            while self.tasks and self.tasks[0].tick <= self.tick:
                task = heapq.heappop(self.tasks)
                if task.version is not None and task.version != self.people[task.who].plan.version:
                    self.log("cancel", task.who, task.kind, task=task.serial, old_version=task.version)
                    continue
                self.log("due", task.who, task.kind, task=task.serial)
                self.complete(task.kind, task.who, task.data)
            self.resolve_wakes()

    def elapse_minutes(self, minutes):
        """Run each boundary at its exact time, then spend any remainder."""
        unit = self.book.world["minutes_per_tick"]
        while minutes and self.tick < self.deadline:
            remaining = unit - self.minute_offset
            if minutes < remaining:
                self.minute_offset += minutes
                break
            minutes -= remaining
            self.advance(1)

    def complete(self, kind, who, data):
        if kind == "arrive":
            self.arrive(data["dest"], who, data["group"])
        elif kind == "conversation":
            if data.get("consult") and self.broker.interactive:
                self.background_exchange(who,
                    "你刚拆读了福尔摩斯的来信。若信中有一项在场者可以澄清的具体疑点，"
                    "选最合适的人当面核实。不要公开私信或托付的内容。无须询问就选quiet。", letter=True)
            elif "cue" in data and self.broker.interactive:
                self.background_exchange(who, data["cue"])
            else:
                self.background_exchange(who)
        elif kind == "measure":
            if self.people[who].loc == "court":
                self.emit("test", who, "华生踮起脚，从格窗外试了两回。", loc="court")
                self.people[who].see(self.clock(), "格窗", "亲历", "不踮脚便看不全书房里的桌面。")
                self.move(who, "study", 1)
                self.schedule(1, "report_test", who)
        elif kind == "report_test":
            if self.people[who].loc == "study":
                if self.broker.unified:
                    return self.report_measurement(who)
                line = "站在窗下，我得踮起脚才看得全那张桌面。"
                if self.h.loc == "study":
                    self.speak(who, line, target="holmes", purpose="report")
                else:
                    self.send(who, "holmes", line)
        elif kind == "wake":
            if self.broker.unified and who == "barrymore" and self.hour() == 18:
                tomorrow = 24 * 60 // self.book.world["minutes_per_tick"]
                if self.tick + tomorrow < self.deadline:
                    self.schedule(tomorrow, "wake", who, task="又到傍晚。按眼下情形重新考虑家中的托付。")
            self.wakes[who].append(data["task"])
        elif kind == "deliver":
            self.deliver(data["mail"])
        elif kind == "expire":
            self.expire(data["opportunity"])
        elif kind == "rendezvous":
            if self.flags["risk"] != "暂缓":
                self.flags["risk"] = "会合"
                self.wakes[who].append("原定会合时刻已到。结合你自己的消息选择继续或暂缓。")
        elif kind == "breach":
            self.breach()
        elif kind == "go_out":
            if self.broker.unified:
                self.depart_excursion(data["visit"])
            else:
                self.depart_hall()
        elif kind == "prepare_outing":
            self.prepare_outing()
        elif kind == "outing_leg":
            if self.people[who].loc == data["origin"]:
                group = [k for k in data["companions"] if k in self.present(data["origin"])]
                self.move(who, data["dest"], 1, group)
        elif kind == "receive_guest":
            if {"stapleton", "henry"} <= self.present("merripit"):
                self.consult_henry("stapleton", "新邻居应邀到了门前。按你的打算决定是否与他交谈。")
        elif kind == "homeward":
            if self.people["henry"].loc == "moor":
                companions = ["watson"] if self.people["watson"].loc == "moor" else []
                self.move("henry", "hall", 1, companions)
        elif kind == "echo":
            self.lamp_reply()
        elif kind == "extinguish":
            self.change("candle", state="unlit")
            self.emit("lamp_out", "barrymore", "西窗的烛光熄了。")
        elif kind == "publish":
            if not self.flags["withdrawn"]:
                self.flags["withdrawn"] = True
                self.emit("withdraw", who, "苏姆斯把一封退考申请夹进了登记簿。")
        else:
            raise ValueError("未知的到期任务。")

    def report_measurement(self, who):
        """The window test produces a private observation, not a line of dialogue."""
        p = self.people[who]
        nearby = "holmes" in self.present(p.loc)
        options = {"wait": "暂不汇报", "report": "当面说明试看的结果" if nearby else "写信说明试看的结果"}
        cue = "刚从格窗外试看过书房。根据自己实际看到的情形，决定是否向福尔摩斯汇报。"
        d = p.decide(self.scene(who), cue, options, Decision("wait"), kind="dispatch")
        self.log("decision", who, d.verb, trigger=cue, basis=d.basis)
        if d.verb == "wait":
            return
        if not nearby:
            return self.dispatch(who, d)
        p.engage(d, self.tick, self.h.name)
        bid = Bid(who, "report", "holmes", self.tick, self.tick)
        line, gesture, spans = self.realize(bid, d, cue)
        if line:
            self.speak(who, line, target="holmes", purpose="report", gesture=gesture, spans=spans)

    def draft_letter(self, who, recipient, decision):
        """Only a draft made by the sender can be mailed. Never repair it with a stock message."""
        p = self.people[who]
        scene = self.scene(who)
        context = p.grounded(scene)
        draft = decision
        for _ in range(2):
            body = p.letter(scene, self.name(recipient), draft)
            issue = draft_issue(self.case, body, context) if body else "没有正文。"
            if novel_terms(body, context):
                issue = "信中有未曾听闻的专名。"
            if not issue:
                return body
            self.log("guard", who, issue)
            draft = replace(decision, goal=decision.goal + " 上一稿作废。" + issue + "只写自己能确认的情况。", quote="")
        self.log("withheld", who, "两次拟信均未通过核验，未寄出。")
        return ""

    def menus(self, who):
        """Return local capabilities and a deterministic policy for demonstrations."""
        p = self.people[who]
        if p.inbox:
            return {"read": "拆开最早一封信", "defer": "稍后再读"}, Decision("read")
        options = {"wait": "照常做事，暂不采取新行动"}
        fallback = Decision("wait")
        if who == "gilchrist":
            options.update(withdraw="给主考人寄出退考信", consult="写信向班尼斯特请教")
            fallback = Decision("withdraw", quote="先生，我不打算参加明天的考试了。")
        elif who == "soames":
            received = any(o.channel == "拆信" and "考" in o.text for o in p.obs)
            if received and not self.flags["withdrawn"]:
                options.update(register="登记收到的退考申请", forward="将收到的消息写信转告侦探")
                fallback = Decision("register")
            elif self.objects["proofs"]["state"] == "locked":
                options["recheck"] = "再查一遍锁着的校样"
                fallback = Decision("recheck")
        elif who == "clerk":
            heard = next((o for o in reversed(p.obs) if o.channel in ("原话", "低语") and o.source != p.name), None)
            options.update(work="继续招呼客人，不惊动同伴")
            if not self.flags.get("clerk_sent"):
                options.update(warn="将自己听见或观察到的风险消息写给同伴罗斯")
            if heard and guard_claim(heard.text) == "肯定" and "warn" in options:
                fallback = Decision("warn", goal="给同伴示警", basis=heard.id,
                                    quote="刚听客人说，" + heard.text + "请当心。", idea="店面可能有人把守")
            else:
                fallback = Decision("work")
        elif who == "ross":
            if self.flags["risk"] in ("已出发", "作罢", "到场"):
                return options, fallback
            options = {"abort": "暂停今晚尚未开始的行动", "proceed": "按原定时刻继续，不提前出发"}
            if self.broker.unified:
                options["proceed"] = "按原定时刻穿过通道，在没有阻拦的情况下取走金币"
            warning = next((o for o in reversed(p.obs) if o.channel == "拆信"), None)
            alarm = warning and (guard_claim(warning.text) == "肯定" or "当心" in warning.text)
            if alarm or (not warning and self.flags["risk"] == "暂缓"):
                fallback = Decision("abort", "暂缓", basis=warning.id if warning else "")
            else:
                fallback = Decision("proceed")
        elif who == "merryweather":
            options.update(check="亲自复核库门", watch="放弃牌局并安排守夜")
            fallback = Decision("check")
        elif who == "henry":
            if p.loc == "hall" and not self.flags.get("henry_due"):
                options.update(out="穿上外套，两格后出门去荒原", stay="留在庄园等候")
                if self.broker.unified:
                    options["out"] = ("根据已拆的请帖，次日下午四点经荒原赴梅里琵之约，稍作停留后原路返回"
                                      if self.visit_due() else "两小时后去荒原散步，稍作停留后原路返回")
                fallback = Decision("out")
        elif who == "watson" and self.case == "hound":
            options["report"] = "把本人已知的新情况写信报告福尔摩斯，再安排照看"
            if p.loc == "hall":
                options.update(escort="留在主人身边准备陪同", investigate="花一格时间去西回廊调查")
            if p.loc == "gallery":
                options.update(return_home="返回大厅照看亨利", watch="亲自守在西窗边一段时间")
            if any("外套" in o.text for o in p.obs[-4:]) and "escort" in options:
                fallback = Decision("escort")
            elif any("已经到" in o.text or "到了" in o.text for o in p.obs[-4:]):
                fallback = Decision("report")
            else:
                fallback = Decision("investigate" if p.loc == "hall" else "report")
        elif who == "barrymore":
            if p.loc == "gallery" and self.night() and self.objects["candle"]["state"] == "unlit":
                options.update(signal="在西窗举烛，等候远处是否有回应", delay="再等一段时间")
                fallback = Decision("signal")
        elif who == "stapleton":
            options.update(invite="寄一封简短的邀请信给亨利", stay="留在家中，暂不露面")
            if self.broker.unified:
                options["invite"] = "寄信邀请亨利明日傍晚到梅里琵做客，何时动身由他自己决定"
            fallback = Decision("invite", quote="若有闲暇，盼您到梅里琵来。")
        elif who == "bannister":
            options.update(answer="给来信人回一封短信")
        return options, fallback

    def resolve_wakes(self):
        """Do not reveal same-batch decisions to another worker, even on a slow network."""
        batch = []
        for who, reasons in sorted(self.wakes.items()):
            if who == "holmes" or not reasons:
                continue
            if who in self.transit:
                self.schedule(1, "wake", who, task="；".join(dict.fromkeys(reasons)))
                continue
            options, default = self.menus(who)
            batch.append((who, self.scene(who), "；".join(dict.fromkeys(reasons)), options, default))
        self.wakes.clear()
        if not batch:
            return

        def decide(item):
            k, local, why, allowed, base = item
            if len(allowed) == 1:
                return base
            return self.people[k].decide(local, why, allowed, base, kind="dispatch")

        if len(batch) > 1 and self.broker.live:
            with ThreadPoolExecutor(max_workers=min(4, len(batch))) as pool:
                results = list(pool.map(decide, batch))
        else:
            results = list(map(decide, batch))
        for (who, _, reason, _, _), answer in zip(batch, results):
            self.log("decision", who, answer.verb, trigger=reason, basis=answer.basis)
            self.dispatch(who, answer)

    def background_exchange(self, who):
        """Overridden by Conversation when the local floor is available."""

    def dispatch(self, who, d):
        p, op = self.people[who], d.verb
        if op == "read" and p.inbox:
            mail = next(iter(p.inbox))
            sender = p.inbox[mail].sender
            self.read(who, mail)
            if (self.broker.verified and self.broker.interactive and who == "watson"
                    and sender == "holmes" and not self.flags.get("consulted_by_mail")):
                # One local check before reconsidering the reply. Watson may
                # decline or be alone by then. No evidence is granted here.
                self.flags["consulted_by_mail"] = True
                self.schedule(1, "conversation", who, priority=1, consult=True)
            return
        if op == "defer":
            self.schedule(1, "wake", who, task="封口仍完好，考虑是否拆信。")
            return
        if op == "wait":
            return
        if who == "ross" and self.flags["risk"] in ("已出发", "到场", "作罢"):
            return
        if op in ("warn", "withdraw", "consult", "forward", "invite", "report", "answer"):
            recipient = {"warn": "ross", "withdraw": "soames", "consult": "bannister", "answer": "gilchrist",
                         "forward": "holmes", "invite": "henry", "report": "holmes"}[op]
            if self.broker.unified:
                body = self.draft_letter(who, recipient, d)
                if not body:
                    return
                p.adopt(d, self.tick)
            else:
                p.adopt(d, self.tick)
                body = p.letter(self.scene(who), self.name(recipient), d)
                if body and novel_terms(body, p.grounded(self.scene(who))):
                    self.log("guard", who, "信件含未曾得知的专名。")
                    body = ""
            if not body:
                if op == "report":
                    detail = next((o for o in reversed(p.obs)
                                   if o.channel in ("目击", "亲历", "原话") and o.source != p.name), None)
                    body = "我在" + self.place(p.loc) + "。"
                    if detail:
                        body += (detail.source + "刚说过，" if detail.channel == "原话" else "") + detail.text
                    else:
                        body += "我暂时没有别的发现。"
                else:
                    body = {"withdraw": "请撤下我明天的应考名额。", "consult": "能否再指点我一次？",
                            "answer": "请依照你良心的指引行事。", "forward": "我这里收到一封有关考试的信。",
                            "invite": "欢迎到梅里琵来访。", "warn": "来人打听事情，请小心。"}[op]
            if op == "warn":
                self.flags["clerk_sent"] = True
            if op == "report":
                self.flags["reported"] = True
            code = self.send(who, recipient, body, 2)
            if self.broker.unified and op == "invite":
                self.flags["invitation"] = code
            if op == "report" and p.loc == "hall" and self.flags.get("henry_due", 0) > self.tick:
                self.schedule(1, "wake", who, task="信已寄出，重新安排照看爵士。")
            return
        plan = p.adopt(d, self.tick)
        if op == "register":
            self.schedule(1, "publish", who, version=plan.version)
        elif op == "recheck":
            self.emit("check", who, "苏姆斯试了试存放校样的锁。锁扣纹丝不动。")
        elif op in ("abort", "proceed"):
            if op == "abort":
                self.flags["risk"] = "暂缓"
                self.log("replan", who, "尚未出发，取消原定会合。")
            elif self.tick < 22:
                plan.due = 22
                self.schedule(22 - self.tick, "rendezvous", who, version=plan.version, priority=4)
                self.flags["risk"] = "待定"
            else:
                self.flags["risk"] = "已出发"
                self.emit("begin", who, "罗斯从地窖钻进通道。")
                self.people[who].loc = None
                self.transit[who] = ("cellar", "vault", self.tick + 1)
                self.schedule(1, "breach", who, priority=0)
        elif op == "watch" and who == "merryweather":
            self.flags["protection"] = "安排守夜"
            self.emit("deploy", who, "梅里韦瑟吩咐银行的人今晚留守。")
        elif op == "check":
            self.emit("check", who, "梅里韦瑟取出了那串长钥匙，挨道检查门锁。")
        elif op == "out":
            if self.broker.unified:
                visit = self.visit_due()
                plan.due = visit or self.tick + 2
                self.flags["henry_due"] = plan.due
                self.schedule(plan.due - self.tick - 1, "prepare_outing", who, version=plan.version)
                self.schedule(plan.due - self.tick, "go_out", who, version=plan.version, visit=bool(visit))
                return
            self.flags["henry_due"] = self.tick + 2
            plan.due = self.tick + 2
            self.emit("intend", who, "亨利爵士取下外套，朝门外望了一眼。")
            self.schedule(2, "go_out", who, version=plan.version)
            if self.people["watson"].loc == p.loc:
                self.schedule(1, "wake", "watson", task="你见爵士拿起外套，考虑是否调整安排。")
                if self.broker.interactive and self.h.loc != p.loc:
                    self.schedule(1, "conversation", "watson", priority=1,
                                  cue="刚才爵士取下外套，你答应照看他。若需要，和当事人商量下一步。")
        elif op == "escort":
            self.flags["escort"] = "准备陪同"
            self.emit("escort", who, "华生把帽子拿在手里，留在爵士身边。")
            if (self.broker.interactive and not self.flags.get("henry_due") and
                    not self.flags.get("spoken_escort") and self.h.loc != p.loc):
                self.flags["spoken_escort"] = True
                self.schedule(1, "conversation", who, priority=3,
                              cue="你留下照看爵士。出发前的警告对他的安排有何影响？若拿不准，不妨问本人。")
            if not self.flags.get("reported") and not self.flags.get("escort_reminder"):
                self.flags["escort_reminder"] = True
                self.schedule(3, "wake", who, task="考虑给伦敦报告亲眼见到的情况。")
        elif op == "investigate":
            self.flags["escort"] = "调查中"
            self.move(who, "gallery", 1)
            self.schedule(2, "wake", who, task="到回廊后，决定守候、离开还是寄信。")
        elif op == "return_home":
            self.move(who, "hall", 1)
        elif op == "watch" and who == "watson":
            if self.people[who].loc == "gallery":
                self.flags["watched"].add(who)
                self.schedule(2, "wake", who, task="回顾西窗守候期间的亲眼所见。")
        elif op == "signal":
            self.raise_lamp()
        elif op == "delay":
            self.schedule(2, "wake", who, task="重新考虑西窗的事。")

    def breach(self):
        self.transit.pop("ross", None)
        if self.flags["protection"] == "封库":
            self.people["ross"].loc = "cellar"
            self.flags["risk"] = "作罢"
            self.emit("blocked", "ross", "另一头走不通，罗斯只得折回地窖。")
            return
        self.people["ross"].loc = "vault"
        self.change("paving_stone", state="open")
        self.flags["risk"] = "到场"
        self.emit("breach", "ross", "一方石板歪向一边，罗斯从缝里探出身来。")
        if self.flags["protection"] in ("伏击", "安排守夜"):
            self.flags["arrested"] = True
            self.emit("arrest", "现场", "守夜的人一齐上前，截住了刚钻出地面的人。", loc="vault")
        else:
            if self.broker.unified and self.present("vault") - {"ross"}:
                # The theft was planned for an empty vault. A bystander
                # changes what Ross can see, even without a formal ambush.
                p = self.people["ross"]
                cue = "揭开石板时发现地库里有人。决定是否还要冒险。"
                d = p.decide(self.scene("ross"), cue, {"retreat": "沿通道折返", "take": "冒险取走金币"},
                             Decision("wait"), kind="dispatch")
                self.log("decision", "ross", d.verb, trigger=cue, basis=d.basis)
                p.adopt(d, self.tick)
                if d.verb == "retreat":
                    self.emit("retreat", "ross", "罗斯猛地缩回石板底下。")
                    p.loc = "cellar"
                    self.flags["risk"] = "作罢"
                    return
            self.flags["gold"] = "失窃"
            self.change("bullion", state="removed", at="ross")
            self.emit("theft", "ross", "罗斯撬开了箱盖，将金币装袋。")

    def visit_due(self):
        """A sealed envelope cannot change Henry's plans. The moor crossing takes two hours."""
        letter = self.letters.get(self.flags.get("invitation"))
        if not letter or letter.opened is None:
            return None
        due = letter.sent + (24 + 16 - (self.data["start_hour"] + letter.sent) % 24)
        return due if self.tick + 2 <= due and due + 5 <= self.deadline else None

    def prepare_outing(self):
        if self.people["henry"].loc != "hall":
            return
        self.emit("intend", "henry", "亨利爵士取下外套，朝门外望了一眼。")
        if "watson" not in self.present("hall"):
            return
        cue = "你见爵士取下外套，考虑要不要同他商量接下来的安排。"
        self.consult_henry("watson", cue)
        if self.flags.get("henry_due"):
            self.wakes["watson"].append("爵士准备出门，考虑是否按先前的约定同行。")

    def consult_henry(self, who, cue):
        """Keep negotiations in the same conversation loop even if Holmes is present."""
        p = self.people[who]
        options = {"ask": "向亨利本人确认一件事", "join": "主动说出自己的想法", "quiet": "暂不开口"}
        d = p.decide(self.scene(who), cue, options, Decision("quiet"), kind="initiative")
        self.log("bid", who, d.verb)
        if d.verb != "quiet":
            self.initiate(who, "henry", d, cue)

    def depart_excursion(self, visit):
        """Commit the route chosen by Henry. Watson joins only on his own escort decision."""
        self.flags.pop("henry_due", None)
        if self.people["henry"].loc != "hall":
            return
        escort = self.flags["escort"] == "准备陪同" and "watson" in self.present("hall")
        group = ["watson"] if escort else []
        self.flags["danger"] = "有伴" if escort else "独行"
        self.move("henry", "moor", 1, group)
        if visit:
            self.schedule(1, "outing_leg", "henry", origin="moor", dest="merripit", companions=group)
            self.schedule(2, "receive_guest", "stapleton")
            self.schedule(3, "outing_leg", "henry", origin="merripit", dest="moor", companions=group)
        self.schedule(4 if visit else 3, "outing_leg", "henry", origin="moor", dest="hall", companions=group)

    def depart_hall(self):
        if self.people["henry"].loc != "hall":
            return
        escort = self.flags["escort"] == "准备陪同" and self.people["watson"].loc == "hall"
        self.move("henry", "moor", 1, ["watson"] if escort else [])
        self.schedule(3, "homeward", "henry")
        if not escort:
            self.flags["danger"] = "独行"

    def night(self):
        return self.hour() >= 18 or self.hour() < 6

    def raise_lamp(self):
        if not self.night() or self.people["barrymore"].loc != "gallery" or self.objects["candle"]["state"] != "unlit":
            return
        self.change("candle", state="lit")
        self.witness("signal.raised_candle", self.present("gallery"), "barrymore", "event")
        self.schedule(1, "echo", "barrymore")
        self.schedule(2, "extinguish", "barrymore")

    def lamp_reply(self):
        if (not self.night() or self.objects["candle"]["state"] != "lit" or
                self.flags.get("obscured") or self.people["barrymore"].loc != "gallery"):
            return
        observers = self.present("gallery") & (self.flags["watched"] | {"barrymore"})
        self.witness("signal.answer_light", observers, "barrymore", "event")
        both = {k for k in observers if "signal.raised_candle" in self.known(k)}
        if both:
            self.witness("signal.mirrored_motion", both, "barrymore", "event")
        if "watson" in observers:
            self.schedule(1, "wake", "watson", task="你在守候时见到了光，考虑是否继续观察。")
