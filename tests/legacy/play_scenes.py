"""Situated responses and time-sensitive choices shared by manual and online play."""
from __future__ import annotations

from dataclasses import replace
from collections import deque
import re

from dialogue import QUESTIONS, PHYSICAL
from direction import Action
from play_input import REFUSE
from .play_moor import MoorStory


_VISITORS = {
    "court": "守门人探出半个身子，眯着眼往石阶上望。",
    "field": "看场人正把一根根横竿收进棚里。",
    "office": "办事员把一叠信按门牌分开，搁在楼梯口。",
    "street": "报童用一根带子把卖剩的晚报捆在一起。",
    "square": "一名车夫坐在辕上，等马低下头去喝水。",
    "bank": "银行听差正沿着大理石台阶往下放铜栏杆。",
    "station": "一个脚夫把行李车推上了站台。",
    "hall": "听差接过来客的帽子，转身挂到鹿角上。",
}

# Only used by the explicitly marked offline walkthrough. Every step still
# has to appear in the same menu as a player's action. The research policy
# and the recorded model runs never use this itinerary.
TOUR = {
    "students": "return proofs desk pencil chair roster bedroom mud study court window key evasion field "
                "track court first practice borrow court gloves",
    "league": "ad hours cellar notice sponsor square paving shop directions knees square street row "
              "deduce.row.adjacency bank gold slabs hide",
    "hound": "local.manuscript warning boots london article ink station hall portrait doctor family owner "
             "gallery candle wait_dark signal listen_again kin kin ashes hall initials moor prints howl "
             "coombe visit_later correspondence appointment absence hall moor warning_outside warning_outside "
             "merripit visit_later path likeness deduce.likeness.facial_match mire kennel scent paste "
             "deduce.scent.matching_pair merripit supper moor ambush"
}


class PlayScenes(MoorStory):
    def phase(self):
        loc = self.h.loc
        if self.done:
            return self.outcome
        if self.case == "students":
            return {"study": "被翻动的校样", "bedroom": "门帘后面", "field": "跳远坑旁",
                    "court": "窗外的视线"}.get(loc, "石阶上的三扇门")
        if self.case == "league":
            return {"baker": "星期六的来客", "office": "空办公室", "square": "科堡广场",
                    "shop": "问路", "street": "街角的另一面", "bank": "周末歇业", "vault": "地库守候"}.get(loc, "")
        return {"station": "送别", "london": "剪下来的字", "hall": "祖宅", "gallery": "西窗",
                "coombe": "打字机旁",
                "moor": "白木门外", "mire": "格林彭小径", "merripit": "博物学家", "hut": "矮石墙后"}.get(loc, "")

    def accessible(self, a, known):
        if a.key == "kin":
            return "signal.answer_light" in known
        if a.key == "signal":
            return "signal.answer_light" not in known and self.objects["candle"]["state"] == "lit"
        if a.key == "gloves":
            return "gloves.private_meeting" not in known
        if a.key == "evasion" and "gloves.private_meeting" in known:
            return False
        if a.key == "howl":
            return self.night()
        if a.key in ("path", "weakness", "explanation", "likeness") and self.closed_house():
            return False
        if a.key in ("kennel", "paste", "scent") and not self.safe_light():
            return False
        if a.key == "slabs" and self.objects["paving_stone"]["state"] != "closed_over_void":
            return False
        return True

    def special_choices(self, actions, more, here, known):
        loc = self.h.loc
        keys = {a.key for a in actions}
        if self.case == "hound":
            self.moor_choices(actions, more, here, known, keys)
        elif self.case == "students":
            if "gloves" in keys and "practice.shown_spikes" in known:
                i = next(i for i, a in enumerate(actions) if a.key == "gloves")
                actions[i] = replace(actions[i], private=True, label="把班尼斯特请到一旁，私下追问锁门前的事")
            if "soames" in here and self.flags["withdrawn"] and not self.flags.get("withdrawal_told"):
                more.append(Action("ask", "register", "请苏姆斯私下核对考生登记簿", "soames",
                                   "先生，请私下告诉我，考生的登记可有什么变动？", True))
            if "gilchrist" in here and self.can_confront() and not self.flags.get("confessed"):
                more.insert(0, Action("ask", "confront", "避开旁人，请吉尔克里斯特解释书房里的痕迹",
                                      "gilchrist", "关上门吧，先生。书房和卧室里的两团泥，您愿意解释一下吗？", True))
        elif self.case == "league":
            if loc == "baker" and "wilson" in here and not {"hours.shift", "hours.no_leave"} <= known and "hours" not in keys:
                more.insert(0, Action("ask", "hours", "向威尔逊核对上工时刻和请假规矩", "wilson"))
            if loc == "baker" and "wilson" in here and "cellar.camera" not in known and "cellar" not in keys:
                more.append(Action("ask", "cellar", "请威尔逊谈谈伙计闲时的爱好", "wilson"))
            if self.flags.get("hands_on"):
                more.append(Action("other", "transfer", "移交警方，暂留委托中的疑点"))
            if loc == "baker" and "sponsor" not in keys | self.topics() and "wilson" in here:
                more.insert(0, Action("ask", "sponsor", "问威尔逊，谁让他注意到这则广告", "wilson"))
            if self.flags.get("breach_pending") and loc == "vault":
                actions.insert(0, Action("other", "intercept", "趁来人刚探出身子，合力截住他"))
            if loc == "vault" and self.flags["gold"] == "在库" and self.tick < 22 and not self.flags["arrested"]:
                more.append(Action("other", "hide", "藏到木箱后，守候至地库里有动静"))

    def local_hint(self):
        p, seen = self.h.loc, self.known()
        if self.case == "hound":
            if tip := self.moor_hint():
                return tip
        if p == "bank" and "row.frontages" not in seen:
            return "梅里韦瑟要听个缘故。先到背街看看，隔着这堵墙的是哪一家？"
        if p == "court" and self.attempts["gloves"] and "gloves.private_meeting" not in seen:
            return ("班尼斯特总在看旁人。换个只有两个人能听见的说法呢？"
                    if "practice.shown_spikes" in seen else
                    "班尼斯特不肯再谈。楼上几位学生下午都在做什么，谁肯把随身的物件拿出来？")
        if self.flags.get("breach_pending"):
            return "石板上已经有只手探出来了。再等下去，那人就会摸到木箱。"
        if self.h.inbox:
            return "有封信还没拆。写信的人最近一次见到爵士，是在什么地方？" if self.case == "hound" else "有封新信还压在手边。"
        return ""

    def demo_choice(self, options):
        """Resume the offline tour even if the human left it in a side room."""
        bykey = {a.key: a for a in options if a.kind != "solve"}
        if mail := next((a for a in options if a.kind == "read"), None):
            return mail
        if "carry_lamp" in bykey:
            return bykey["carry_lamp"]
        tour = TOUR[self.case].split()
        while self.detective.cursor < len(tour):
            key = tour[self.detective.cursor]
            self.detective.cursor += 1
            if key in bykey:
                return bykey[key]
        # After an early takeover the itinerary may have skipped the steps
        # needed to compare things from two separate places. Look for a
        # missing visit instead of repeatedly choosing the first exit.
        if candidates := [a for a in options if a.kind == "solve" and a.support >= 3]:
            return max(candidates, key=lambda a: a.support)
        if self.case == "hound":
            for name in ("deduce.scent.matching_pair", "deduce.likeness.facial_match"):
                if name in bykey:
                    return bykey[name]
        targets = {
            "hound": {"hall": ["portrait", "family", "owner"], "moor": ["prints"],
                      "merripit": ["path", "likeness"], "mire": ["kennel", "scent", "paste"]},
            "league": {"baker": ["hours", "cellar", "notice"], "square": ["paving"], "shop": ["directions", "knees"],
                       "street": ["row"], "bank": ["gold", "slabs"]},
            "students": {"study": ["proofs", "desk"], "bedroom": ["mud"], "field": ["track"], "first": ["practice"]},
        }[self.case]
        for key in targets.get(self.h.loc, []):
            if key in bykey and self.attempts[key] < 3:
                return bykey[key]
        if "visit_later" in bykey and self.h.loc in targets:
            return bykey["visit_later"]
        visited, queue = {self.h.loc}, deque([(self.h.loc, "")])
        while queue:
            room, first = queue.popleft()
            if first and any(self.attempts[k] < 3 and k not in self.topics() for k in targets.get(room, ())):
                return bykey[first]
            for dest in self.places[room]["links"]:
                if dest not in visited and (first or dest in bykey):
                    visited.add(dest)
                    queue.append((dest, first or dest))
        return bykey["wait"]

    def can_confront(self):
        facts = self.known()
        context = {"proofs.relocked", "practice.shown_spikes", "mud.floor_clay", "desk.hollow_clay"} <= facts
        return context and ("track.spike_test" in facts or "gloves.private_meeting" in facts)

    def student_confidence(self, a, q):
        # A change of registration says who withdrew, not what happened.
        if a.target == "soames" and (a.key == "register" or re.search("退考|登记簿|登记.*变动|退出考试|弃考", q)):
            letter = next((m for m in self.letters.values() if m.sender == "gilchrist"
                           and m.target == "soames" and m.opened is not None), None)
            if not letter or not self.flags["withdrawn"]:
                line = "登记簿上还没有改动。要是有人来信，我会留心的。"
            elif not a.private:
                line = "的确有一封来信。事关学生的名誉，能否私下再谈？"
            else:
                line = "是吉尔克里斯特。他写信说不来应考了，信里没说他碰过校样。"
                self.flags["withdrawal_told"] = True
            self.reply(a, q, line)
            if letter and a.private and self.flags["withdrawn"]:
                self.note("证词", line, self.name("soames"))
            return True
        if a.target != "gilchrist" or not (a.key == "confront" or re.search(
                "偷看|抄题|作弊|试卷|校样|书房.*泥|去过书房|手套|退考|不参加考试|认罪", q)):
            return False
        if not self.can_confront():
            line = "先生，您这样问，可知道这份奖学金对于我意味着什么？您有什么凭据？"
        elif not a.private:
            line = "这楼梯上下都听得见。若是您肯单独听我说，我愿意解释。"
        elif self.flags.get("confessed"):
            line = "我会亲自向苏姆斯先生说清楚。请别让班尼斯特替我受过。"
        else:
            sent = any(m.sender == "gilchrist" and m.target == "soames" and "考" in m.body
                       for m in self.letters.values())
            line = ("是我。练完跳远回来，经过窗子时我看到了校样。听见开门声，我抓起鞋就躲进了卧室。"
                    + ("我给苏姆斯先生写过信了。那份奖学金，我决不能再争了。" if sent else "我不能拿偷看来的题目去应考。"))
            self.flags["confessed"] = True
            self.note("证词", line, self.name("gilchrist"))
        self.reply(a, q, line)
        return True

    def special_conversation(self, a):
        target = a.target
        if not target:
            return False
        key = a.key
        q = a.text or QUESTIONS.get(key, a.label)
        if key == "warning_outside" and not a.text:
            q = "现在没人了，小姐，您怕的到底是谁？" if a.private else "小姐，您急着让爵士离开，究竟出了什么事？"
        if self.case == "students" and self.student_confidence(a, q):
            return True
        if key in PHYSICAL and REFUSE.search(q):
            self.reply(a, q, "好，先生，先照您的意思，东西不动。")
            return True
        if target == "clerk" and self.flags.get("arrested") and self.h.loc == "vault":
            self.reply(a, q, "我倒很想知道，福尔摩斯先生，您是怎么猜到今晚的？")
            return True
        if (target == "bannister" and "gloves.private_meeting" in self.known()
                and (key in ("gloves", "evasion", "local.suspect") or key == "say")):
            self.reply(a, q, "您已经知道我为什么要坐那把椅子了。请给孩子一个自己开口的机会。" if a.private else
                       "先生，我们方才私下讲过了。请别在这里叫出他的名字。")
            return True
        if target == "bannister" and (key == "gloves" or
                key == "say" and re.search("锁门前|见到谁|手套|少爷|主人走后|遮掩", q)):
            close = {"evasion", "mud", "practice"} <= self.topics() and "practice.shown_spikes" in self.known()
            if not close or not a.private:
                refused = ("先生，容我多一句嘴。这院子四面都是窗，您一定要在这儿问吗？" if close else
                           "我只说我把门锁上了，先生。几句猜测就能毁掉一个学生的前程，恕我不能多嘴。"
                           if "mud" in self.topics() else "我只管门上的钥匙。楼上几位先生的事，您还是问他们本人吧。")
                self.reply(a, q, refused)
                return True
            if not self.broker.live:
                self.private_record(a, q, ("gloves.old_service", "gloves.hide_gloves", "gloves.private_meeting"))
                return True
        if self.case == "hound" and self.moor_conversation(a, q):
            return True
        if self.broker.live:
            return False
        if target == "soames":
            line = ""
            if re.search("报警|警察|报案", q):
                line = "万一只是虚惊，警察一来，学院的名誉也完了。我才先来请您。"
            elif "考试" in q and re.search("什么时候|几时|多久|何时|几点|时间", q):
                line = ("明早" if self.hour() >= 12 else "今早") + "就要开考。试题若泄了出去，我得赶在学生入场前通知学院。"
            elif re.search("叫.*(?:班尼斯特|仆人)|请.*(?:班尼斯特|仆人).*来", q):
                line = "他就在门外的石院。您若有话要单独问他，我留在书房便是。"
            elif re.search("丢失|缺了|少了|丢了", q):
                line = "三条都在，一条没少。让我不安的是它们放的位置。"
            if line:
                self.reply(a, q, line)
                return True
        if target == "watson" and self.case == "students" and self.h.loc == "study" and "窗" in q and re.search("去|踮脚|试试", q) and not REFUSE.search(q):
            self.reply(a, q, "好。我到院里试一试，你在这里等我的消息。")
            self.move("watson", "court", 1)
            self.schedule(1, "measure", "watson", priority=3)
            return True
        if key == "say":
            # Free conversation offline must not retrieve a secret by the overlap
            # of a few words, or claim a third party complied.
            if target == "watson" and self.case == "league" and re.search("守|警察|巡警|埋伏", q):
                self.reply(a, q, "咱们小点声。先把进出的路弄清楚，省得打草惊蛇。")
                return True
            if target == "watson" and self.case == "league" and re.search("怎么看|觉得|怀疑|以为|看法|意见|线索", q):
                seen = self.known("watson")
                self.reply(a, q, "他的裤膝磨成那样，总不会是跪在地上给人拍照吧？" if "knees.trouser_wear" in seen else
                           "说来也怪，要找个会抄书的人容易得很，何必专挑红头发的，还出这样高的价钱？")
                return True
            if target == "wilson" and re.search("损失|损害|亏了", q):
                self.reply(a, q, "八个礼拜的工钱倒是都给了。可我一个星期四镑的差事，说没就没了！")
                return True
            if target == "wilson" and re.search("什么时候来|来了多久|来店里多久|来多久", q):
                self.reply(a, q, "登广告那阵子，他到我铺子里才一个月。")
                return True
            if target == "wilson" and "罗斯" in q:
                self.reply(a, q, "个子小小的，头发比我还红。面试那天揪住我的头发，硬说要试试真假。")
                return True
            if target == "clerk" and re.search("地窖|地下|照相|拍照|摄影|底片|相片|照片", q):
                self.private_record(a, q, ("cellar.developing",))
                return True
            if target == "watson" and self.case == "students" and re.search("怎么看|觉得|怀疑|以为|看法|意见", q):
                if "door.turned_away" in self.known("watson") or "door.turned_away" in self.known():
                    line = "要问我，刚才连门都不肯开的那一位，倒最叫我起疑。可单凭脾气坏，也不能定他的罪。"
                elif "desk.cut_direction" in self.known("watson"):
                    line = "这道割痕越往里去就越深。我想，若是有人在慌忙中拖动了什么东西呢？"
                else:
                    line = "我得先弄清从门口到窗边这段路，究竟能不能让人听见来客的脚步。"
                self.reply(a, q, line)
                return True
            if k := self.recalled_topic(a, q):
                if k == "gloves" or k == "kin":
                    return False
                self.reply(a, q, "刚才我说的是这句话。"+k)
                return True
            if re.search("你好|您好|早安|晚安|下午好|谢谢|多谢|劳驾|打扰", q):
                self.reply(a, q, "您请说，先生。" if "谢" not in q else "您太客气了。")
                return True
            self.speak("holmes", q, target=target, private=a.private, purpose="question")
            self.emit("silence", target, self.name(target)+"没有接这句话。", {"holmes"})
            return True
        # If the person declined, the transaction is still missing even if
        # they discussed the object. A follow-up explicitly asks to see it.
        if key in PHYSICAL and not self.request_matches(key, q):
            if key in ("owner", "practice", "proofs", "slabs", "borrow", "compare", "directions"):
                if key == "directions" and re.search("路|河岸街|怎么走", q):
                    return False
                if key == "slabs" and re.search("地库|库房|金库", q) and re.search("领|带|让|下|看", q):
                    return False
                self.flags["follow_request"] = (self.turns+1, self.h.loc, key, a.private)
                self.speak("holmes", q, target=target, private=a.private, purpose="question")
                line = {"practice": "我去运动场练跳远了。那双鞋我也带回来了。",
                        "owner": "另一只就在行李里，先生。要我取出来吗？",
                        "proofs": "校样已经锁起来了。您要不要我把三张纸照原样摆出来？",
                        "slabs": "钥匙在我这儿。您要我领你们下去吗？",
                        "directions": "先生有何贵干？"}.get(key, "画门楣吗？笔和刀都在手边。")
                self.speak(target, line, target="holmes", private=a.private, purpose="reply")
                return True
        return False

    def recalled_topic(self, a, q):
        if not re.search("重说|再说|重复|刚才说|方才说", q):
            return ""
        return next((e["text"] for e in reversed(self.events)
                     if e["kind"] == "speech" and e["who"] == a.target and "holmes" in e["to"]
                     and (a.private or not e["private"])), "")

    def reply(self, a, q, answer):
        self.speak("holmes", q, target=a.target, private=a.private, purpose="question")
        self.speak(a.target, answer, target="holmes", private=a.private, purpose="reply")
        if self.broker.interactive:
            self.elapse_minutes(4)

    def private_record(self, a, question, keys):
        p = self.people[a.target]
        records = [(i, p.personal[i]["text"]) for i, material in self.book.local[a.target].items() if material in keys]
        self.speak("holmes", question, target=a.target, private=a.private, purpose="question")
        self.speak(a.target, "".join(s for _, s in records), target="holmes", private=a.private,
                   spans=records, purpose="reply")
        if self.broker.interactive:
            self.elapse_minutes(4)

    def wait_line(self):
        if self.h.loc == "vault":
            return ("木箱之间传来一阵窸窣声，随后连呼吸声也听不见了。" if not self.attempts["wait"] % 2 else
                    "福尔摩斯侧耳贴近地面，等了一阵。")
        if self.h.loc == "gallery":
            return "福尔摩斯退到门后，等着窗边有动静。"
        return ("福尔摩斯合上表盖，又等了一会儿。" if self.attempts["wait"] % 2 else
                "又过了一阵，四下仍是老样子。")

    def act_in_scene(self, a):
        if a.key == "transfer":
            self.tell("scene", "警察接过俘虏。梅里韦瑟清点完金币，一箱也没有短少。至于那份奇怪的差事，仍有待查证。")
            self.outcome, self.done = "阻止失窃，案情待查", True
            return 0
        if a.key == "hide" and self.case == "league":
            self.emit("wait", "holmes", "福尔摩斯让众人躲到木箱后头，遮住手提灯。", {"holmes"}, style="action")
            self.advance(23 - self.tick)
            if not self.flags.get("breach_pending") and not self.flags["arrested"]:
                self.tell("scene", "表针已过八点半。地面始终没有传来第二种声响。")
            return 0
        if a.key == "intercept":
            if not self.flags.pop("breach_pending", False) or self.h.loc != "vault":
                raise ValueError("人已不在跟前。")
            self.flags.update(arrested=True, protection="现场拦截", hands_on=True)
            self.arrest_intruder()
            return 1
        return self.moor_action(a)

    def dispatch(self, who, d):
        super().dispatch(who, d)
        if (self.playing and self.case == "league" and who == "ross" and self.flags["risk"] == "已出发"
                and "ross" in self.transit and self.people["clerk"].loc == "shop"):
            self.emit("begin", "clerk", "伙计放下柜上的账本，提着灯下了地窖。")
            self.people["clerk"].loc = None
            self.transit["clerk"] = ("shop", "vault", self.transit["ross"][2])

    def arrest_intruder(self):
        if self.people["clerk"].loc == "vault":
            recognition = ("白天指过路的那张脸从洞口露了出来。" if "directions.answer_door" in self.known()
                           else "灯光照亮了一张年轻的脸。")
            action = ("福尔摩斯一把揪住他的衣领，手杖打在他拔枪的手腕上。" if self.flags.get("hands_on")
                      else "守在两旁的人抢上一步，扣住了他的手腕。")
            self.emit("arrest", "现场", recognition + action + "后面那个红头发的同伙一缩身，钻回了地道。", loc="vault")
            self.people["ross"].loc = "cellar"
            self.flags["caught_clerk"] = True
        else:
            self.emit("arrest", "现场", "来人刚一露头，就被守在木箱旁的人扣住了手腕。", loc="vault")

    def breach(self):
        if not self.playing:
            return super().breach()
        if "clerk" in self.transit:
            self.transit.pop("clerk")
            self.people["clerk"].loc = "cellar" if self.flags["protection"] == "封库" else "vault"
        if self.flags["protection"] == "封库":
            return super().breach()
        self.transit.pop("ross", None)
        self.people["ross"].loc = "vault"
        self.change("paving_stone", state="open")
        self.flags.update(risk="到场")
        lead = "clerk" if self.people["clerk"].loc == "vault" else "ross"
        self.emit("breach", lead, "石板抬高了一寸。一只手探了出来，摸住了木箱的边。", loc="vault")
        if self.flags["protection"] in ("伏击", "安排守夜"):
            self.flags["arrested"] = True
            self.arrest_intruder()
        else:
            self.flags["breach_pending"] = self.h.loc == "vault"
            self.schedule(1, "empty_box", "ross")

    def complete(self, kind, who, data):
        if self.playing and kind == "empty_box":
            self.flags.pop("breach_pending", False)
            if not self.flags["arrested"]:
                self.flags["gold"] = "失窃"
                self.change("bullion", state="removed", at="ross")
                self.emit("theft", "ross", "来人撬开箱子，把一袋金币拖进洞里。", loc="vault")
                self.people["ross"].loc = "cellar"
                if self.people["clerk"].loc == "vault":
                    self.people["clerk"].loc = "cellar"
            return
        if self.playing and self.case == "hound" and self.moor_task(kind, who, data):
            return
        return super().complete(kind, who, data)

    def new_opportunity(self, loc):
        if not self.playing or self.broker.live:
            return super().new_opportunity(loc)
        if loc in _VISITORS and loc not in ("hall", "bank") and 6 <= self.hour() < 20:
            return super().new_opportunity(loc)

    def emit(self, kind, who, text, *args, **kwargs):
        if self.playing:
            if kind == "leave" and who == "holmes":
                dest = kwargs.get("destination")
                # On a return journey the previous location gives the action
                # its meaning. Don't recite the full train announcement again.
                if dest and self.place(dest) in self.h.route:
                    transition = {
                        ("bedroom","study"): "福尔摩斯放下帘子，穿过里间的门，回到写字台旁。",
                        ("first","court"): "福尔摩斯沿石阶下了楼，又站在书房的长窗外。",
                        ("field","court"): "福尔摩斯离开跳远坑，穿过拱门，回到石院。",
                        ("shop","square"): "福尔摩斯退下门阶，回到广场中央。",
                        ("gallery","hall"): "脚下的木板又响了一声。福尔摩斯扶着栏杆下到大厅。",
                        ("mire","moor"): "直到两脚都踏上了石南丛间的硬地，福尔摩斯才放开手里的探路杖。",
                        ("mire","merripit"): "福尔摩斯循来路绕出沼地，隔着果树又望见了梅里琵的烟囱。",
                        ("moor","hall"): "穿过紫杉夹道，福尔摩斯推开了庄园的橡木大门。",
                        ("hut","moor"): "福尔摩斯弯腰钻出石屋，沿着山脊向白木门走去。",
                        ("london","station"): "一辆双轮马车把福尔摩斯送回帕丁顿。"
                    }
                    text = transition.get((self.h.loc, dest), text.replace("动身前往", "折回"))
            if kind in ("read", "deliver") and who == "holmes" and "mail" in kwargs:
                key = kwargs["mail"]
                time = next((e["time"] for e in self.events if e.get("mail") == key and e["kind"] == "send"), "")
                if time:
                    author = self.name(self.letters[key].sender)
                    text = ("信封上是" + author + "的笔迹，角上记着写信的时刻，" + time + "。" if kind == "deliver"
                            else f"{author}来信　写于 {time}\n" + self.letters[key].body)
            if kind == "conclusion" and self.case == "league" and self.tick >= 23:
                text = "福尔摩斯把几处痕迹逐一讲给赶来的警察听。"
            if kind == "offer" and not self.broker.live:
                text = _VISITORS.get(self.h.loc, text)
                self.opportunities[kwargs["opportunity"]].phrase = text
            if kind in ("leave", "arrive") and len(kwargs.get("travelers", [])) >= 3:
                text = text.replace("和", "、", len(kwargs["travelers"])-2)
            if kind == "setting" and self.h.route.count(self.place()) > 1:
                return self.log("revisit_place", "现场", self.place(), {"holmes"})
            if kind == "setting" and self.case == "hound":
                text = self.moor_setting(text)
        return super().emit(kind, who, text, *args, **kwargs)

    def note(self, kind, text, source="现场"):
        if self.playing and kind == "证词":
            text = re.sub(r"([。！？])；", r"\1", text)
        return super().note(kind, text, source)

    def finish(self, a=None):
        if not self.playing:
            return super().finish(a)
        if self.case == "league" and a and self.flags.get("breach_pending"):
            if a.key == "1" and self.h.loc == "vault":
                self.act_in_scene(Action("other", "intercept", "截住来人"))
            else:
                self.advance(1)
        super().finish(a)
        # The world has finished resolving all scheduled actions. A last scene
        # must describe those consequences, including an unsuccessful defence.
        ep = self.script["epilogues"]
        if self.case == "league":
            lost = self.flags["gold"] == "失窃"
            if lost and self.solved:
                self.outcome = "查明原委，未能阻止失窃"
            if self.flags["arrested"] and any(e["kind"] == "arrest" and "holmes" in e["to"] for e in self.events):
                result = "手铐扣紧了。梅里韦瑟提灯清点，箱里的金币分文不少。"
            else:
                result = ep["theft" if lost else "arrested" if self.flags["arrested"] else "safe"]
            if a and self.solved:
                if self.flags.get("caught_clerk"):
                    result += "\n“约翰·克莱！”警察叫出了俘虏的本名。威尔逊先生一直管他叫斯波尔丁。"
                elif self.flags["arrested"]:
                    result += "\n第二天威尔逊一见那头红发就叫了起来：“这不就是每天看我抄书的罗斯先生吗！”"
                result += "\n福尔摩斯：“每星期四镑，买的是威尔逊先生每天离开当铺的那几个钟头。"
                result += "东家一走，伙计就能从地窖向隔壁掘进。"
                if "knees.trouser_wear" in self.known():
                    result += "还记得他那两条磨得发白的裤膝吗，华生？"
                result += "”"
        elif self.case == "students":
            result = (ep["gloves" if a.key == "3" else "spikes"] if self.solved else ep["wrong"] if a else
                      "苏姆斯封好延期通知，请人送往学院。考生们得再等一天。")
            if self.flags["withdrawn"] and self.solved:
                result += ("\n登记簿里夹着那封退考信。" if self.flags.get("withdrawal_told") else
                           "\n苏姆斯从登记簿里抽出一封早些时候收到的信。吉尔克里斯特已经写信请求退出这场考试。")
            if self.solved and self.flags.get("confessed"):
                result = ("回到书房，吉尔克里斯特没等福尔摩斯开口，便把方才私下说过的话又讲了一遍。"
                          "说到躲进卧室，他朝班尼斯特看了一眼。\n苏姆斯把校样收回抽屉。"
                          "“我会向学院说明，另外两位先生可以照常应试。”")
                if self.flags["withdrawn"]:
                    result += "\n他没有撕掉那封退考信，只把信纸沿着原来的折痕叠好，夹回登记簿里。"
        else:
            result = self.moor_end(a, ep)
        if not a:
            result = "调查时限已到。\n" + result
        self.story[-1]["text"] = result
        if self.stage:
            self.stage[-1]["text"] = result
