"""Player events on Dartmoor. A warning, a letter, and acting on it are separate events."""
from __future__ import annotations

import heapq
import re

from agents import Character, Decision
from direction import Action
from .play_letter import BurnedLetter


def invitation_text(body):
    return bool(re.search("梅里琵|拜访|邀请|赴宴|晚餐|做客|作客|光临|舍下|共赏", body)
                and not re.search("取消|改日|作罢|谢绝|不必|请勿|推迟", body))


class MoorStory(BurnedLetter):
    def setup_moor(self, fresh):
        self.setup_letter()
        self.places["hut"] = dict(name="山脊石屋", links=["moor"], image="moor",
                                  arrival="石墙只到胸口那么高，门楣是块整石。石缝里插着些蕨草，勉强挡得住风。")
        self.book.zones["hut"] = self.places["hut"]["name"]
        self.places["moor"]["links"].append("hut")
        self.script["aliases"]["hut"] = ["去石屋", "去石棚", "进石屋", "上山脊"]
        self.book.cast["beryl"] = {
            "name": "斯台普顿小姐", "loc": "moor", "voice": "起初匆忙直言，听到来人便转谈不相干的小事。",
            "memory": ["我私下设法劝亨利离开这里。有人盯着我的一举一动。",
                       "邻居都当我是斯台普顿的妹妹。在外人面前我不能当面揭穿他。"],
            "refs": ["H07-090", "H07-119"]}
        self.book.at_start["beryl"] = "moor"
        self.book.roles["beryl"] = dict(drive="让亨利远离危险", tension="警告被人听见会惹祸上身",
            when="独处时才有机会向来人传话", prefer="劝他回伦敦，追问理由时谨慎退让",
            unless="旁人听得见就谈花草")
        self.book.voices["beryl"] = []
        self.book.local["beryl"] = {}
        self.people["beryl"] = Character(self.book, "beryl", self.broker)
        # The public prologue ends at the station. The three passengers cannot
        # answer a letter at the manor before the train has arrived there.
        if fresh:
            self.tasks = [t for t in self.tasks if t.who not in ("henry", "watson")]
            heapq.heapify(self.tasks)
            group = ["watson", "henry", "mortimer"]
            for k in group:
                self.people[k].loc = None
                self.people[k].route = [self.place("station")]
                self.transit[k] = ("station", "hall", 3)
            self.schedule(3, "arrive", "henry", priority=0, group=group, dest="hall")
            self.schedule(3, "conversation", "watson")
            self.schedule(4, "wake", "watson", task="到庄园后，决定如何照看爵士，何时写信给福尔摩斯。")
            self.schedule(6, "wake", "henry", task="已安顿好，权衡是否出门。")
        else:
            if self.flags.get("henry_due", 0) < self.tick:
                self.flags.pop("henry_due", None)
            # Continue only invitations actually read in the recorded prefix.
            for letter in self.letters.values():
                if (letter.sender == "stapleton" and letter.target == "henry"
                        and letter.opened is not None and invitation_text(letter.body)):
                    self.flags["invited"] = True
            if {"kin.brother", "kin.food_pact"} <= self.known():
                self.flags.update(butler_confided=True, questioned_butler=True)
        # A scheduled visit still needs an invitation and a willing guest.
        for tick in (8, 28, 32):
            if tick > self.tick:
                self.schedule(tick-self.tick, "lamp_again", "barrymore")
        if self.tick < 26:
            self.schedule(26-self.tick, "dinner", "henry")
        self.extras.update({
            "scene.hut": dict(loc="hut", label="俯身往石板床下看看", aliases=["床下", "石板床", "屋里", "屋内", "屋中", "石板下面"],
                              text="一块平石垫在高处，刚好够一个人躺下。门后堆了些干蕨，风吹不着的墙角还能搁几件行李。",
                              refs=["H11-108", "H11-109"]),
            "scene.horizon": dict(loc="hut", label="从石缝间辨认荒原上的路径", aliases=["眺望", "瞭望", "观察道路", "监视", "石缝", "望远镜"],
                                   text="视线越过低矮的石墙，一直落到白木门。人一走上山脊，天光便把整个轮廓衬了出来。",
                                   refs=["H10-086", "H11-107", "H11-112"]),
        })

    def closed_house(self):
        return self.case == "hound" and self.h.loc == "merripit" and (self.hour() >= 22 or self.hour() < 7)

    def safe_light(self):
        return not self.night() or self.flags.get("lantern")

    def moor_choices(self, actions, more, here, known, keys):
        p = self.h.loc
        self.letter_choices(more, here)
        if p == "coombe" and "laura" not in here and self.tick < 18:
            actions.insert(0, Action("other", "visit_later", "在镇上留宿，早上八点再去拜访"))
        if self.closed_house():
            more[:] = [a for a in more if not a.target]
            if self.tick + (7-self.hour()) % 24 < self.deadline:
                actions.insert(0, Action("other", "visit_later", "离开门廊避风，天亮再来拜访"))
        if p == "hall":
            if "mortimer" in here and (self.flags.get("doctor_aside") or "doctor.heart" in known) and "doctor.hound_tracks" not in known:
                actions[:] = [a for a in actions if a.key != "doctor"]
                actions.insert(0, Action("ask", "doctor", "请医生借一步说话，私下问地上的痕迹", "mortimer", private=True))
            elif "mortimer" in here and "doctor.heart" not in known and "doctor" not in keys:
                more.append(Action("ask", "doctor", "请医生谈谈查尔斯生前的心脏病", "mortimer"))
            if "henry" in here and "owner" not in keys and "owner.left_stamp" not in known and self.attempts["owner"] < 3:
                more.insert(0, Action("ask", "owner", "请亨利拿出余下那只旧黑靴", "henry"))
            if "henry" in here and not self.flags.get("sheltered") and not self.flags.get("encounter"):
                more.append(Action("other", "protect", "把危险告诉亨利，劝他夜里留在庄园"))
            if "watson" not in here and self.people["watson"].loc == "gallery":
                more.append(Action("other", "get_watson", "请人去西回廊叫华生下来"))
            if "watson" in here and not self.flags.get("encounter"):
                if not self.flags.get("asked_escort"):
                    more.append(Action("assign", "guard_henry", "请华生留下，出门时陪同亨利"))
                if not self.flags.get("asked_watch"):
                    more.append(Action("assign", "watch_window", "请华生去西回廊守候，留意窗外的动静"))
        if p == "gallery":
            if "signal.answer_light" not in known and self.night():
                actions[:] = [a for a in actions if a.key != "signal"]
                if any(t.kind == "echo" for t in self.tasks):
                    actions.insert(0, Action("inspect", "signal", "退到门后，留神窗外有没有回应"))
                elif self.tick < 33:
                    more.insert(0, Action("other", "listen_again", "守在西窗边，等一阵动静（最多四小时）"))
            if "signal.answer_light" not in known and not self.night() and self.tick < 28:
                more.append(Action("other", "wait_dark", "留在回廊，等天黑再看西窗"))
            if "signal.answer_light" in known and "kin.brother" not in known and self.flags.get("questioned_butler"):
                actions[:] = [a for a in actions if a.key != "kin"]
                actions.insert(0, Action("ask", "kin", "把管家叫到一旁，问他究竟在护着谁", "barrymore", private=True))
        if p == "moor":
            if {"prints.moor_gate", "doctor.hound_tracks"} <= known and "prints.track_side" not in known:
                more.append(Action("inspect", "check_tracks", "把医生私下说的犬印位置同小门对一对"))
            if "beryl" in here and not self.flags.get("beryl_left"):
                if self.flags.get("beryl_diverted"):
                    more.insert(0, Action("ask", "warning_outside", "等脚步声远去，低声追问斯台普顿小姐", "beryl", private=True))
                else:
                    more.append(Action("ask", "warning_outside", "问斯台普顿小姐，为何劝人离开这里", "beryl"))
            if not self.night() and "howl" not in self.topics() and self.tick < 28:
                more.append(Action("other", "wait_dark", "等到天黑，听荒原上的动静"))
            if self.flags.get("hound_close"):
                actions.insert(0, Action("other", "cover", "冲出石墙，拉住亨利，把他护在身后"))
            elif (self.flags.get("invitation_seen") and self.tick <= 29 and not self.flags.get("sheltered")
                  and not self.flags.get("encounter") and not self.flags.get("watching_road")):
                when = "翌日" if self.tick < 10 else "今晚"
                more.append(Action("other", "ambush", f"在白木门附近守候爵士，等到{when}八点"))
        if (p == "merripit" and self.tick < 28 and self.flags.get("invitation_seen")
                and not self.flags.get("sheltered") and not self.closed_house()):
            when = "翌日" if self.tick < 10 else "今晚"
            more.append(Action("other", "supper", f"在梅里琵附近等候晚宴，等到{when}六点"))
        if p == "hut" and not self.flags.get("lodging"):
            more.append(Action("other", "hide", "在石屋安顿下来，给华生留个暗号"))
        if p == "mire" and not self.safe_light():
            actions.insert(0, Action("other", "carry_lamp", "点起随身的提灯，沿硬地辨路"))
            if self.tick < 16:
                more.append(Action("other", "wait_light", "退到泥沼边的高地，等天亮再走"))
        if p == "mire" and "kennel.mine" in known and "scent" not in keys and "scent.right_stamp" not in known and self.safe_light():
            more.append(Action("inspect", "scent", "查看路标旁的棉花草丛"))

    def moor_setting(self, text):
        if self.h.loc == "coombe" and "laura" not in self.present("coombe"):
            return "马车停在镇中心。打字行已经歇业，门上钉着一块小牌，写着早上八点开门。"
        if self.closed_house():
            return "梅里琵的百叶窗全关着。门环在夜风里轻轻磕了一下，屋里没有人来应门。"
        if self.h.loc == "mire" and not self.safe_light():
            return "沼地没入了夜色。脚边有水咕嘟一响，福尔摩斯立刻收住脚。这一带不能摸黑走。"
        if self.h.loc == "moor" and self.night():
            return "白木门在黑夜里分外显眼。两侧的紫杉篱向远处合拢，荒原上看不清人影。"
        return text

    def arrive(self, dest, who, group):
        revisiting = "holmes" in group and self.place(dest) in self.h.route
        super().arrive(dest, who, group)
        if not self.playing:
            return
        if self.case == "league" and "holmes" in group and dest == "bank" and "row.frontages" not in self.known():
            self.speak("merryweather", "您刚从背街过来？这一带的商号门面全挨在一起，弄错门牌的客人可不少。", target="holmes")
        if self.case != "hound":
            return
        if "henry" in group and dest == "hall":
            self.flags.pop("henry_due", None)
            if self.flags.get("invited"):
                self.invitation()
        if "henry" in group and dest == "merripit":
            self.flags["danger"] = "赴宴"
            self.emit("dinner", "现场", "餐室里两支蜡烛已经点上。斯台普顿从桌旁迎出来，接过亨利爵士的帽子。", loc=dest)
        if "henry" in group and dest == "moor" and self.flags.get("to_supper"):
            self.flags.pop("to_supper")
            self.move("henry", "merripit", 1, [k for k in group if k != "henry"])
        if "holmes" not in group:
            return
        self.flags.pop("outside_supper", None)
        if dest in ("hall", "gallery", "london", "station"):
            pending = self.flags.pop("held_letters", [])
            if pending:
                self.tell("scene", "听差把这段时间积下的信交给福尔摩斯。" if dest in ("hall", "gallery") else
                          "寄到伦敦的信总算转到了福尔摩斯手里。")
                for code in pending:
                    super().deliver(code)
        if dest == "gallery" and self.objects["candle"]["state"] == "lit":
            self.tell("scene", "西窗玻璃上映着一点火。巴里摩尔背朝楼梯，正用手护着烛焰。")
        if dest == "merripit" and revisiting and not self.closed_house():
            self.tell("scene", "这回门开着。斯台普顿从果园小径上迎下来，把福尔摩斯让进屋里。")
        if self.closed_house() and self.h.route.count(self.place()) > 1:
            self.tell("scene", "门仍然闩着。福尔摩斯把手从门环上收了回来。")
        if dest == "coombe" and "laura" not in self.present(dest) and self.h.route.count(self.place()) > 1:
            self.tell("scene", self.moor_setting(""))
        if dest == "moor":
            self.meet_neighbor()
            if self.flags.get("hound_close"):
                self.tell("scene", "薄雾里传来一阵急促的脚步，亨利在白木门前回过头。")
        if dest == "hall" and self.people["henry"].loc == "hall" and self.flags.get("invited"):
            self.invitation()

    def deliver(self, code):
        letter = self.letters[code]
        if (self.playing and self.case == "hound" and letter.target == "holmes"
                and letter.delivered is None and letter.due <= self.tick
                and self.h.loc in ("mire", "moor", "merripit", "hut", "coombe")):
            # A messenger can leave a note at the house. He cannot find a
            # detective hiding on the moor, or read it on the detective's behalf.
            held = self.flags.setdefault("held_letters", [])
            if code not in held:
                held.append(code)
                self.log("held", "现场", "信留在庄园，等福尔摩斯回来。", at="hall", mail=code)
            return
        return super().deliver(code)

    def meet_neighbor(self):
        if (self.h.loc != "moor" or self.night() or self.flags.get("met_neighbor")
                or self.people["beryl"].loc != "moor"):
            return
        self.flags["met_neighbor"] = True
        self.emit("encounter", "beryl", "一个年轻女子快步穿过石南丛。她望了望山脊，忽然朝福尔摩斯走来。")
        # A public warning never contains the identity of the person she fears.
        self.speak("beryl", "请转告亨利爵士，快回伦敦，今天就走！别说您见过我。", target="holmes", private=True)

    def moor_conversation(self, a, q):
        entering = self.h.loc == "merripit" and self.flags.pop("outside_supper", False)
        if entering:
            self.emit("enter", "holmes", "福尔摩斯离开果园，绕到正门敲了两下。开门的是斯台普顿。", {"holmes"})
            if a.target != "stapleton":
                self.tell("scene", "他把客人让进餐室。亨利爵士从壁炉旁的椅子里站了起来。")
        if self.letter_talk(a, q):
            return True
        if a.target == "stapleton" and self.closed_house():
            raise ValueError("门里没有人应声。等到天亮再来，或先回荒原。")
        if a.target == "barrymore" and (a.key == "kin" or re.search(r"灯|烛|暗号|信号|荒原|越狱|逃犯|亲弟|保护谁|护着谁|联系|联络|传话", q)):
            if "signal.answer_light" not in self.known():
                self.reply(a, q, "夜里巡视是我的本分，先生。您还有别的吩咐吗？")
            elif not self.flags.get("questioned_butler"):
                self.flags["questioned_butler"] = True
                self.reply(a, q, "要是只牵涉我自己，我早就说了。可是……先生，您能否借一步说话？")
            elif not a.private:
                self.reply(a, q, "隔着这道门，楼下都听得见。请您小声些。")
            elif self.flags.get("butler_confided"):
                self.reply(a, q, "那头有人举灯，我便知道他还活着。旁的消息，我们一句也没传过。"
                           if re.search("联系|联络|传话", q) else "我已经全告诉您了。请看在我太太的分上，别把她也牵进来。")
            else:
                self.private_record(a, q, ["kin.brother", "kin.food_pact"])
                self.flags["butler_confided"] = True
            return True
        if a.target == "beryl" and (self.night() or not self.flags.get("met_neighbor")):
            raise ValueError("石南丛边没有人影。")
        if a.target == "beryl" and not self.broker.live:
            if a.private:
                self.reply(a, q, "我已经冒了很大的险。请您只记住一件事，他留在这里多一天，就多一天的危险。")
                self.emit("leave", "beryl", "她匆匆绕过矮墙，没等福尔摩斯再开口。")
                self.people["beryl"].loc = None
                self.flags["beryl_left"] = True
            elif not self.flags.get("beryl_diverted"):
                self.flags["beryl_diverted"] = True
                self.emit("sound", "现场", "山脊那边传来一阵脚步声。她猛地转过脸，指向路旁一丛草。")
                self.reply(a, q, "我说的是那些兰花。眼下还不到开花的时候，来得太早了。")
            else:
                self.reply(a, q, "求您小声些！等那边的人走远了再说。")
            return True
        if a.target == "stapleton" and re.search("请帖|晚餐|晚饭|做客|作客|客人|赴宴|宴请|在您府上|请了谁", q):
            if self.people["henry"].loc == "merripit":
                line = "爵士正坐在壁炉旁。请进，您也来一杯咖啡吧。"
            elif self.flags.get("dined"):
                line = "他已经告辞了。怎么，您在路上没遇见他？"
            elif any(e["kind"] == "send" and e["who"] == "stapleton" for e in self.events):
                line = "我请了亨利爵士过来吃顿便饭。这里难得有个客人。"
            else:
                line = "天气好的话，我倒想邀新邻居来小坐。"
            self.reply(a, q, line)
            if entering and self.people["henry"].loc == "merripit":
                self.tell("scene", "福尔摩斯跟着主人进了餐室。亨利爵士欠身招呼他，往旁边给他让了个座。")
            return True
        if a.target == "stapleton" and not self.broker.live and re.search("营生|职业|工作|生计|从前.*做|干什么的", q):
            self.reply(a, q, "我从前在北部办过一所学校。现在么，荒原上的昆虫就够我忙的了。")
            return True
        if a.target == "henry" and re.search("失物|失窃|丢.*靴|丢.*鞋|旅馆.*靴|丢过什么|丢了什么|失踪.*靴", q) and a.key != "owner":
            self.reply(a, q, "先丢了一只新棕靴，后来又丢了一只旧黑靴。偏偏那只新的又在衣柜底下找着了。")
            return True
        if a.target == "henry" and re.search("跟踪|尾随|盯梢|监视", q):
            self.reply(a, q, "您是说在伦敦？我只顾着看橱窗里的东西，哪想到还得留心身后。")
            return True
        if a.target == "henry" and self.h.loc == "merripit" and re.search("回|路|走|离开|打算", q):
            self.reply(a, q, "还走白木门那条路。起了雾也不怕，只要贴着石墙走，就不会错。")
            return True
        if a.target == "henry" and self.flags.get("encounter") and (
                a.key == "plans" or re.search("没事|受伤|还好|可好|可曾|看清|还打算|赴约|赴宴|邀请|回去|怎么了|猎犬|那东西|那怪物", q)):
            line = {"hurt": "手掌擦破了皮。那东西扑过来时，我只看见两点亮光。劳驾，扶我一把。",
                    "escorted": "我没事，多亏华生陪我走这一程。一路上我总觉得雾里还有脚步声。",
                    "rescued": "只是腿还有点发软。您拉我那一下救了我的命。它的嘴边像是有火，您看见了吗？"}
            self.reply(a, q, "晚饭早就用过了。今晚我哪儿也不去了。" if re.search("邀|赴|请帖", q)
                       else line[self.flags["encounter"]])
            return True
        if (a.target == "henry" and self.h.loc == "hall" and not re.search("没说|不必留|不用留|不想留|别留", q)
                and re.search("别去|不要去|不要出|留在|别出|不要独|不要一个人|别独自", q)):
            self.protect_henry(a, q)
            return True
        if a.target == "henry" and self.flags.get("invited") and re.search("邀请|请帖|拜访|做客|赴宴|晚餐", q):
            self.flags["invitation_seen"] = True
            self.reply(a, q, "请帖确是梅里琵送来的。既然我已答应了您，今晚便不去了。" if self.flags.get("sheltered") else
                       "是啊，梅里琵请我去吃晚饭。我还打算沿着白木门那条路回来。"
                       if self.tick < 26 else "那张请帖是梅里琵送来的，先生。")
            return True
        if a.target == "watson" and not self.broker.live and re.search("亨利|爵士|哪里|报告|情形|跟着|陪同|发现|照看|守.*西|回廊|线索|谁干|谁做|怎么看|看法|进展|靴", q):
            if "靴" in q and not re.search("保护|陪同|守候", q):
                self.reply(a, q, "旅馆远在伦敦。倒是爵士把行李带来了，要不先问问他？")
                return True
            if re.search("谁干|谁做|谁是凶手", q):
                self.reply(a, q, "我还不敢指认谁。你在车站叮嘱过我，写下亲眼见到的事，别光凭猜测。")
                return True
            if (self.h.loc in ("hall", "gallery") and not self.flags.get("encounter")
                    and re.search("陪|护|守|别离开|跟着|照看|查查|去西", q)
                    and not re.search("你在|你有|你是否|了吗|不必|不用|不要陪|别陪|没说", q)):
                self.ask_watson(q, a.private)
                return True
            reply = self.report_body()
            if self.flags.get("encounter") == "escorted" and re.search("可好|如何|没事|受伤", q):
                reply = "我替他看过了，脉搏快了些，歇一会儿就好。"
            self.reply(a, q, reply)
            return True
        if a.key == "doctor" and re.search("足迹|犬印|脚印|足印|痕迹|庭上|周围|隐瞒|旁边|还看见|爪印|地上", q):
            if not a.private:
                self.flags["doctor_aside"] = True
                self.reply(a, q, "尸身上没有伤。不过，地上有样东西……福尔摩斯先生，请借一步说话。")
                return True
            if not self.broker.live:
                self.private_record(a, q, ["doctor.hound_tracks"])
                return True
        if not self.broker.live and a.key == "family" and re.search("相像|像谁|肖像|相貌", q):
            self.private_record(a, q, ["family.reported_resemblance"])
            return True
        return False

    def report_body(self):
        p = self.people["watson"]
        if self.flags.get("encounter") == "escorted" and "henry" in self.present(p.loc):
            return "爵士没受伤。白木门那边起了大雾，幸好我一直跟在他身边。"
        if self.tick < 26 and self.flags.get("invited") and not self.flags.get("sheltered") and any(o.source == self.name("henry") and "梅里琵" in o.text for o in p.obs):
            return "爵士接了梅里琵的请帖，打算傍晚去吃饭。回程要横过荒原。"
        if "signal.answer_light" in self.known("watson"):
            return "我在西回廊守了一阵。窗边的烛火一动，树隙里竟也有一小点黄光。"
        if "henry" in self.present(p.loc):
            if p.loc == "merripit":
                return "我陪爵士到了梅里琵，他在餐室里。"
            return ("我和爵士在荒原上，一直没有分开。" if p.loc == "moor" else
                    "我在庄园大厅，爵士就在我身旁。进门时我留心看了看，楼梯上边还有两条长廊。")
        # Only witnessed journeys count. A question mentioning Henry is not a sighting.
        last = next((e for e in reversed(self.events) if "watson" in e["to"]
                     and e["kind"] in ("leave", "arrive") and "henry" in e.get("travelers", ())), None)
        here = "我眼下在" + self.place(p.loc) + "。" if p.loc else ""
        if last:
            where = self.place(last.get("destination", last["at"]))
            return here + (f"我看见爵士动身往{where}去了。" if last["kind"] == "leave" else
                           f"我最后见到爵士的地方是{where}。")
        return here + "我还没有亲眼见到爵士去了哪里。"

    def dispatch(self, who, d):
        if not self.playing or self.case != "hound":
            return super().dispatch(who, d)
        if who == "henry" and d.verb == "out" and (self.flags.get("sheltered") or self.flags.get("invited")):
            return
        if who == "watson" and d.verb == "report" and not self.broker.live:
            body = self.report_body()
            requested = self.flags.pop("answer_letter", False)
            if self.flags.get("last_report") != body or requested:
                self.flags.update(last_report=body, reported=True)
                if self.h.loc == self.people[who].loc:
                    self.speak(who, body, target="holmes", purpose="report")
                else:
                    self.send(who, "holmes", body)
            return
        return super().dispatch(who, d)

    def menus(self, who):
        options, fallback = super().menus(who)
        if self.playing and self.case == "hound" and who == "watson":
            if self.flags.get("asked_watch"):
                if "investigate" in options:
                    fallback = Decision("investigate")
                elif "watch" in options and who not in self.flags["watched"] and self.night():
                    fallback = Decision("watch")
            elif self.flags.get("asked_escort"):
                if "escort" in options and self.flags["escort"] != "准备陪同":
                    fallback = Decision("escort")
                elif "return_home" in options:
                    fallback = Decision("return_home")
                elif "report" in options:
                    fallback = Decision("report")
        return options, fallback

    def read(self, who, code):
        letter = self.people[who].inbox.get(code)
        body = super().read(who, code)
        if self.playing and self.case == "hound" and letter:
            if who == "watson" and letter.sender == "holmes":
                self.flags["answer_letter"] = True
                if not self.broker.live and re.search("陪|护|别让|不要离开|别离开|守|跟着|照看|回廊", body):
                    self.ask_watson(body, True, letter=True)
            if who == "henry" and letter.sender == "stapleton" and invitation_text(body):
                self.flags["invited"] = True
                if self.people[who].loc == "hall":
                    self.invitation()
            if who == "holmes" and letter.sender == "watson" and "梅里琵" in body:
                self.flags["invitation_seen"] = True
        return body

    def invitation(self):
        if self.flags.get("invitation_seen") or self.flags.get("sheltered") or self.tick >= 26:
            return
        if self.h.loc != "hall" and "watson" not in self.present("hall"):
            return
        when = "明天" if self.tick < 10 else "今天"
        self.speak("henry", "梅里琵的请帖到了。" + when + "傍晚我想去拜访他们，回来的路我认得。", purpose="remark")
        if self.h.loc == "hall":
            self.flags["invitation_seen"] = True
        elif "watson" in self.present("hall") and not self.flags.get("reported_visit"):
            self.flags["reported_visit"] = True
            self.send("watson", "holmes", self.report_body())

    def ask_watson(self, question, private, letter=False):
        watch = bool(re.search("西窗|回廊|监视管家|留意灯", question))
        if not letter:
            self.speak("holmes", question, target="watson", private=private, purpose="question")
            line = "好，我到西窗去。有了动静再来找你。" if watch else "好，爵士一动身，我就陪他走一趟。"
            self.speak("watson", line, target="holmes", private=private, purpose="reply")
        self.flags.update(asked_watch=watch, asked_escort=not watch)
        if watch:
            self.flags["escort"] = "调查中"
            if self.people["watson"].loc == "hall":
                self.move("watson", "gallery", 1)
            self.flags["watched"].add("watson")
        else:
            self.call_watson()

    def call_watson(self):
        p = self.people["watson"]
        if p.loc == "gallery":
            self.flags["watched"].discard("watson")
            self.move("watson", "hall", 1)
        if p.loc == "hall" or "watson" in self.transit:
            self.flags["escort"] = "准备陪同"

    def protect_henry(self, a, question):
        self.speak("holmes", question, target="henry", private=a.private, purpose="question")
        # A warning alone does not ground an accusation. Henry may resist it.
        good_reason = "prints" in self.topics() or "signal.answer_light" in self.known() or self.flags.get("met_neighbor")
        if good_reason:
            self.flags["sheltered"] = True
            self.speak("henry", "好吧。既然您亲自来劝我，今晚我不出这道门。", target="holmes", private=a.private)
        else:
            self.speak("henry", "那封信还吓不倒我。您若找到了实在的缘故，请直说。", target="holmes", private=a.private)

    def moor_action(self, a):
        key = a.key
        if key in ("guard_henry", "watch_window"):
            q = "华生，劳驾你去西回廊，替我守着窗户。" if key == "watch_window" else "华生，拜托你留在亨利身边，陪他出门。"
            if self.broker.live:
                self.converse(Action("say", "say", a.label, "watson", q, True))
            else:
                self.ask_watson(q, True)
                self.elapse_minutes(5)
        elif key == "listen_again":
            self.flags["watched"].add("holmes")
            self.emit("watch", "holmes", "福尔摩斯躲进凹窗旁的暗处，隔着窗玻璃盯住树间的空隙。", {"holmes"}, style="action")
            for _ in range(4):
                if self.tick >= self.deadline or not self.night() or "signal.answer_light" in self.known():
                    break
                self.advance(1)
            if "signal.answer_light" not in self.known():
                self.tell("scene", "风从窗钩旁的缝里透进来，树那头仍是一片漆黑。")
        elif key == "protect":
            self.protect_henry(a, "爵士，晚上请留在宅内。即使接到邀请，也请先推一推。")
            self.elapse_minutes(6)
        elif key == "get_watson":
            self.flags["asked_watch"] = False
            self.call_watson()
            self.tell("scene", "脚步声从西翼的楼梯上传来。")
            return 1
        elif key in ("visit_later", "wait_dark", "wait_light"):
            hour = {"visit_later": 8 if self.h.loc == "coombe" else 7, "wait_dark": 18, "wait_light": 6}[key]
            duration = (hour-self.hour()) % 24
            if self.tick + duration >= self.deadline:
                raise ValueError("等到那时已经过了调查时限，先换个去处吧。")
            place = {"coombe": "福尔摩斯请车夫把马车送到客店，在打字行对面过了一夜。",
                     "gallery": "福尔摩斯把椅子搬离窗前，独自坐在房间最暗的角落。"}
            self.emit("wait", "holmes", place.get(self.h.loc, "福尔摩斯找了个避风处，收起怀表。"), {"holmes"}, style="action")
            self.advance(duration)
            if self.h.loc == "coombe":
                self.tell("scene", "楼上的打字机响了。女佣开门把福尔摩斯引上楼，莱昂斯太太从一台雷明顿打字机前站了起来。")
            elif key == "visit_later":
                self.tell("scene", "一扇百叶窗向外推开了。斯台普顿穿着粗呢外衣，出来迎客。")
            elif key == "wait_light":
                self.tell("scene", "棉花草上挂满了露水，弯曲的一行脚印渐渐露了出来。")
            elif self.h.loc == "moor":
                self.tell("scene", "最后一线日光从山脊上消失了。")
        elif key == "carry_lamp":
            self.flags["lantern"] = True
            self.emit("light", "holmes", "提灯贴着地面扫过去，几块坚实的草墩从水洼中显了出来。")
            self.elapse_minutes(5)
        elif key == "hide":
            self.flags["lodging"] = True
            self.emit("hide", "holmes", "石缝间塞进一张折好的便条，上面画了华生认得的记号。", {"holmes"})
            if "watson" not in self.present("hut"):
                self.send("holmes", "watson", "我在山脊石屋。请照看爵士，不要向旁人提起我的住处。")
            self.elapse_minutes(10)
        elif key == "supper":
            self.emit("wait", "holmes", "福尔摩斯沿果园外的石墙走了一遭，找了个能看见前门的地方。", {"holmes"})
            self.advance(28-self.tick)
            self.flags["outside_supper"] = True
            if self.people["henry"].loc != "merripit":
                self.tell("scene", "到了开饭的时刻，餐室里的椅子还空着。")
        elif key == "ambush":
            self.flags["watching_road"] = True
            self.emit("wait", "holmes", "福尔摩斯伏在矮墙后。雾沿着地面压过来，白木门还勉强看得清。", {"holmes"})
            while self.tick < min(30, self.deadline) and not self.flags.get("hound_close") and not self.flags.get("encounter"):
                self.advance(1)
            if not self.flags.get("hound_close") and not self.flags.get("encounter"):
                self.tell("scene", "最后一点天光也暗了。预想中的脚步声迟迟没有来。")
        elif key == "cover":
            if self.h.loc != "moor" or not self.flags.pop("hound_close", False):
                raise ValueError("已经错过了这一刻。")
            self.flags["encounter"] = "rescued"
            self.emit("rescue", "holmes", "福尔摩斯一把将亨利拉到门后。木门撞上门闩，黑影擦着木栅扑了过去。"
                      "雾中留下两道幽蓝的亮痕，消失在石南丛里。", loc="moor")
            self.schedule(1, "homeward", "henry")
        else:
            raise ValueError("这里还没有这样的机会。")
        return 0

    def moor_task(self, kind, who, data):
        if kind == "go_out":
            self.flags.pop("henry_due", None)
            if self.flags.get("sheltered") or self.flags.get("invited"):
                return True
        if kind == "lamp_again":
            if not self.flags.get("butler_confided") and "signal.answer_light" not in self.known():
                self.wakes["barrymore"].append("还没收到口信，考虑要不要再点一次蜡烛。")
            return True
        if kind == "dinner":
            if self.flags.get("invited") and not self.flags.get("sheltered") and self.people["henry"].loc == "hall":
                escort = self.people["watson"].loc == "hall" and self.flags["escort"] == "准备陪同"
                self.flags["to_supper"] = True
                self.move("henry", "moor", 1, ["watson"] if escort else [])
                self.schedule(3, "leave_dinner", "henry")
            return True
        if kind == "leave_dinner":
            if self.people["henry"].loc == "merripit":
                self.flags["dined"] = True
                self.speak("henry", "多谢款待。雾来得好快，我得趁还看得清小路赶回去。", purpose="remark")
                escort = self.people["watson"].loc == "merripit"
                self.move("henry", "moor", 1, ["watson"] if escort else [])
                self.schedule(1, "cross", "henry")
            return True
        if kind == "cross":
            if self.people["henry"].loc == "moor":
                self.emit("mist", "现场", "雾从泥沼那头漫过来了。亨利爵士沿着白木门外的小径，越走越快。", loc="moor")
                if self.people["watson"].loc == "moor":
                    self.flags["encounter"] = "escorted"
                    self.emit("escort", "watson", "华生赶上来挽着爵士的胳膊。两人一同折回庄园。", loc="moor")
                    self.schedule(1, "homeward", "henry")
                else:
                    self.flags["hound_close"] = True
                    self.emit("howl", "现场", "雾里有东西在奔跑。一个硕大的黑影从小径上窜出，直奔亨利爵士！", loc="moor")
                    self.schedule(1, "pursuit", "henry")
            return True
        if kind == "pursuit":
            if self.flags.pop("hound_close", False):
                self.flags["encounter"] = "hurt"
                self.emit("danger", "henry", "爵士踉跄着越过门槛，跌倒在沙砾路上。门外的喘息声绕了半圈，退回雾里。", loc="moor")
                self.schedule(1, "homeward", "henry")
            return True
        return False

    def moor_hint(self):
        if self.flags.get("hound_close") and self.h.loc == "moor":
            return "白木门就在手边，来得及把人拉到门后吗？"
        if self.closed_house():
            return ("窗子还黑着。等到早晨，屋主也许肯开门谈谈。" if self.tick < 17 else
                    "来不及等到天亮了。回去核对已经取得的线索吧。")
        if self.h.loc == "gallery":
            if self.flags.get("questioned_butler") and not self.flags.get("butler_confided"):
                return "他先瞧了瞧门口。这里有些话，是不是该只让两个人听见？"
            if "signal.answer_light" not in self.known():
                return "他看得见外头，外头的人能不能看见他？天黑时再从这里望出去呢？"
        if self.h.loc == "mire" and not self.safe_light():
            return "夜里哪一块地能落脚，带来的提灯能不能照清？"
        return ""

    def moor_end(self, a, ep):
        result = ep["boot" if a.key == "1" else "family"] if self.solved else ep["wrong"] if a else ""
        state = self.flags.get("encounter")
        if self.solved and "appointment" in self.flags["testimony"]:
            result += "\n他在夹道的草图上点了一下。十点钟。莱昂斯太太没有赴约，等她的人却在门边站了很久。"
        if state == "hurt":
            result += "\n后来医生在亨利的手掌上挑出好几粒沙砾。爵士保住了性命，那晚的惊吓却让他病了好几天。"
            if self.solved:
                self.outcome = "查明原委，亨利受伤"
        elif state == "rescued":
            result += "\n亨利的外衣给门闩撕开了一道口子。医生仔细检查过，他身上一处伤也没有。"
        elif state == "escorted":
            result += "\n华生陪着爵士回来时，外套上凝满了雾珠。"
        elif self.flags.get("sheltered"):
            result += "\n亨利守了诺言。那一晚，门厅里他的外套一直挂在钩子上。"
        elif self.solved:
            result += "\n庄园接到警讯，把人派到了岔路口。当天夜里，亨利没有独自穿过荒原。"
        else:
            result += "\n荒原上的雾遮住了小径。那封剪字信的来历依然没有查清。"
        return result.strip()
