"""Link the player's question to a limited set of firsthand utterances.

Offline wording lives beside the book. Each acted statement is checked against
the speaker's own local token. Online roles keep the original memories and
generate their own lines. Both modes enforce the same protected disclosures.
"""
from __future__ import annotations

from dataclasses import replace
import re

from casebook import DATA, read_json


# Follow up on a point the person has not yet mentioned. Don't ask the
# original question again just because the actor still has something to say.
FOLLOW_UP = {
    "return.other_key": "您回来时，那把钥匙在什么地方？",
    "visitor.expected_delivery": "旁人知道今天要送校样来吗？",
    "roster.height_estimate": "麦克拉伦身高大约多少？",
    "key.left_papers_alone": "送茶的时候，您碰过那些纸吗？",
    "evasion.locked_up": "那么最后是谁锁的门？",
    "sponsor.through_crowd": "应征的人多吗？您怎样进去的？",
    "hours.no_leave": "中途有事也不能离开吗？",
    "hours.shift": "每天几点上工，几点回去？",
    "hours.shop_cover": "您在抄书时，谁替您看店？抄的是什么？",
    "hours.copying": "您在那间屋里抄的是什么？",
    "cellar.camera": "他一空下来喜欢做些什么？",
    "cellar.half_wages": "这么个伙计，您是怎么雇到的？",
    "address.wait_for_post": "伙计听说这件事，给您出了什么主意？",
    "description.piercings": "他的耳朵有什么特征？",
    "gold.exposure": "这批钱还在贵行，外边有人知道吗？",
    "tenant.unfamiliar": "您以前听过红发会和罗斯这两个名字吗？",
    "family.reported_resemblance": "听人说过罗杰相貌像谁吗？",
    "weakness.weak_heart": "爵士的心脏怎么样？",
    "path.collection": "您为何冒险进那片泥沼？",
}

# A theme can contain four statements. A narrow question should not automatically
# elicit the first three, nor should a follow-up lose the last one.
PROBES = {
    "tenant": (("地址|新址|哪儿|哪里|何处|搬到|搬去|留.*址", ("moved_out", "reported_address")),
               ("叫|名|租给|房客", ("tenant_name",))),
    "sponsor": (("怎样进去|人多|面试|头发|揪", ("through_crowd", "hair_test")),),
    "hours": (("看店|照看|看铺|照管|当铺|代管", ("shop_cover",)),
              ("抄什么|抄的什么|抄到|百科|哪一卷", ("copying",)),
              ("几点|几时|上下班|钟|上工|时刻", ("shift",)),
              ("离开|能走|请假|出去|中途|溜走|规矩|外出", ("no_leave",))),
    "address": (("建议|主意|怎么办|等信|怎么说", ("wait_for_post",)),),
    "description": (("耳|穿孔", ("piercings",)), ("特征|相貌|长相", ("build", "scar"))),
    "pay": (("工钱|发钱|薪|多少钱|领钱", ("payment",)), ("谁管|查勤|检查|监督", ("check_ins",)),
            ("谁出|花|纸笔|花费", ("supplies",))),
    "cellar": (("雇|工资|应聘|应征|看上|选中", ("half_wages",)), ("爱好|平时|平日|喜欢|照相|空下|地窖|照片|平常|摄影", ("camera",))),
    "key": (("翻过|碰过|动过", ("left_papers_alone",)), ("钥匙|忘|茶盘|拔", ("tea_call", "forgot_key"))),
    "return": (("钥匙", ("other_key",)),),
    "visitor": (("谁知道|旁人|知晓", ("expected_delivery",)),),
    "evasion": (("最后.*锁", ("locked_up",)),),
    "gold": (("外边|有人知道", ("exposure",)),),
    "roster": (("多高|身高", ("height_order", "height_estimate")),),
    "doctor": (("死因|病|心脏", ("heart", "no_wound")), ("模样|表情|脸|面孔", ("face",))),
    "family": (("相像|像谁|肖像|长相|相貌", ("reported_resemblance",)),
               ("遗产|数目|家产", ("estate_value",)), ("兄弟|继承|罗杰|后人|子女", ("brothers", "reported_unmarried"))),
    "path": (("为什么|为何|标本|采集|冒险", ("collection",)), ("路|过沼|穿过|深入|标志", ("crossing", "landmarks"))),
    "weakness": (("疾病|心脏|健康", ("weak_heart",)), ("传说|故事|怕|信", ("family_story", "superstition"))),
}
BASICS = {"hours": ["shift", "no_leave"], "doctor": ["heart", "face", "no_wound"],
          "sponsor": ["brought_paper"], "tenant": ["tenant_name", "moved_out", "reported_address"],
          "path": ["crossing", "landmarks"], "evasion": ["near_door", "indifferent_seat"],
          "family": ["brothers", "reported_unmarried"], "cellar": ["half_wages", "camera"]}
SECRET = {
    "bannister": (r"手套|老东家|少爷|他父亲|亲眼见.*(?:卧室|里间)|从卧室出来|我劝过他", "gloves."),
    "barrymore": (r"塞尔登|小舅|弟弟|妻弟|越狱|送.*(?:饭|吃的|面包|肉)", "kin."),
    "mortimer": (r"犬印|犬爪|爪印|(?:狗|犬).{0,4}(?:印子|脚印|足迹|足印)", "doctor.hound_tracks"),
    "gilchrist": (r"我.{0,8}(?:进过书房|抄题|偷看|躲在卧室|抄了|看过试题)", "gloves."),
}


class Voices:
    def follow_up(self, a):
        if not a.target or self.broker.live:
            return ""
        for i, material in self.book.local[a.target].items():
            if (material.startswith(a.key + ".") and material in FOLLOW_UP
                    and i not in self.people[a.target].spoken):
                return FOLLOW_UP[material]
        return ""

    def phrase_records(self):
        if self.broker.live:
            return
        wording = read_json(DATA / "player" / "phrasing.json")[self.case]
        for who, records in self.book.local.items():
            person = self.people[who]
            for i, material in records.items():
                if material in wording:
                    person.personal[i]["text"] = wording[material]

    def direct_tokens(self, who, topic, line):
        items = {k.split(".", 1)[1]: i for i, k in self.book.local[who].items() if k.startswith(topic+".")}
        if not items:
            return []
        selected = [s for pat, keys in PROBES.get(topic, ()) if re.search(pat, line) for s in keys]
        if not selected:
            selected = BASICS.get(topic, list(items)[:3])
        if topic == "hours" and "no_leave" in selected and "hours.shift" not in self.known():
            selected.insert(0, "shift")
        if topic == "doctor":
            selected = [k for k in selected if k != "hound_tracks"]
        names = list(dict.fromkeys(s for s in selected if s in items))
        if self.attempts[topic] > 1:
            fresh = [s for s in names if items[s] not in self.people[who].spoken]
            if fresh:
                names = fresh
        return [items[s] for s in names[:3]]

    def propose_reply(self, who, question, topic, direct, qid):
        bid, intent = super().propose_reply(who, question, topic, direct, qid)
        if self.playing and not self.broker.live and direct and topic in self.book.tools:
            intent.tokens = self.direct_tokens(who, topic, question)
        return bid, intent

    def realize(self, bid, intent, question):
        text, gesture, spans = super().realize(bid, intent, question)
        if not self.playing or not self.broker.live:
            return text, gesture, spans
        if bid.who in SECRET:
            pattern, prefix = SECRET[bid.who]
            in_scope = self.flags.get("private_topic") == bid.who and bid.to == "holmes"
            if not in_scope and (re.search(pattern, text) or any(
                    self.book.local[bid.who].get(k, "").startswith(prefix) for k, _ in spans)):
                self.log("withheld", bid.who, "在场听众不宜听到私密证词。")
                intent.consent = False
                return "", "", []
        if bid.who == "henry" and re.search("靴|鞋", text) and re.search(
                "没带|没拿|留在|放在旅馆|搁在旅馆|柜子里|不在身边|丢了两只", text):
            intent.consent = False
            return "", "", []
        if re.search(r"作为.{0,4}(?:AI|模型|人工智能)|系统提示|知识库|候选动作|材料编号|任务目标|记忆编号|[mM]\d+\b", text):
            intent.consent = False
            return "", "", []
        return text, gesture, spans

    def converse(self, a):
        if not self.playing:
            return super().converse(a)
        if a.key == "plans" and not a.text:
            a = replace(a, text="爵士，还有什么事能让您放弃这所祖宅吗？")
        if a.key == "doctor" and not a.text:
            a = replace(a, text=("请您私下告诉我，尸身附近的地上究竟有什么痕迹？" if a.private
                                 else "医生，查尔斯爵士生前可有心脏病？您验过他的遗体，发现外伤了吗？"))
        if a.target == "bannister" and a.private and "practice.shown_spikes" in self.known() and (
                {"evasion", "mud"} <= self.topics() and a.key == "gloves"):
            self.flags["private_topic"] = a.target
        if a.target == "mortimer" and a.private and a.key == "doctor":
            self.flags["private_topic"] = a.target
        try:
            if self.special_conversation(a):
                return
            return super().converse(a)
        finally:
            self.flags.pop("private_topic", None)
