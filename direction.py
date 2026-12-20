"""World proposals are data, never code. Only World may commit a change."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from agents import short, words


@dataclass(frozen=True)
class Action:
    kind: str
    key: str
    label: str
    target: str = ""
    text: str = ""
    private: bool = False
    support: int = 0


@dataclass
class Opportunity:
    id: str
    at: str
    kind: str
    who: str
    phrase: str
    expires: int
    accepted: bool = False
    notes: list[tuple[int, str]] = field(default_factory=list)


# Available only in public places and at appropriate hours. Never witnesses to the past.
VISITORS = {"office": ["办事员", "送件人"], "court": ["守门人", "校工"],
            "street": ["报童", "送件人"], "square": ["车夫", "巡警"], "station": ["脚夫", "车站职员"],
            "hall": ["听差", "马夫"], "bank": ["银行听差"], "field": ["看场人"]}

PROTECTED = ("吉尔克里斯特", "拉斯", "手套", "班尼斯特", "麦克拉伦", "钉鞋",
             "斯波尔丁", "斯波丁", "莫里斯", "梅里韦瑟", "斯泡尔丁", "威廉·", "斯伯丁",
             "地道", "克莱", "金库", "地库", "罗斯", "金币", "阴谋", "凶手", "罪犯",
             "斯台普顿", "塞尔登", "猎犬", "犬印", "靴", "绳索", "铁链", "尸体", "盗贼")


def novel_terms(text, context):
    return [k for k in PROTECTED if k in text and k not in context]


def resembles(a, b):
    one, two = words(a), words(b)
    return len(one & two) / max(1, len(one | two))


class WorldAgent:
    def __init__(self, broker):
        self.broker = broker

    def propose(self, local, site, time, visits, nearby):
        """A passer-by, a chance to wait, or nothing. No goal cards or case solution."""
        visitors = VISITORS.get(site, []) if 6 <= time < 21 else []
        if not visitors or nearby or visits > 1:
            return None
        packet = {"本地": local, "可自然出现的人": visitors, "第一次经过": True}
        raw = self.broker.call("world.offer",
            "你处理十九世纪英国一处正在运转的日常场景。只根据现场，决定是否有一名普通人碰巧在此逗留。"
            "他不认识案中人、不知道过去，没有线索。只容许正在做的寻常小事、可否稍后留意过客或捎信。"
            "让场景具体克制，杜绝主动送线索、预告、专题提示。若不合适就留空。"
            '返回 {"来客":"从可自然出现的人中选一个或空","所见":"一句20字以内的白描，包含来客称呼，留空亦可",'
            '"可托":"留意/捎信","停留":3}，停留2至5格。',
            packet, accept=lambda r: isinstance(r.get("来客"), str))
        if raw is None:
            if self.broker.live:
                return None
            raw = {"来客": visitors[0], "所见": f"一名{visitors[0]}正掸着袖口的灰。", "可托": "留意", "停留": 4}
        name, phrase = short(raw["来客"], 12), short(raw.get("所见"), 42)
        if name not in visitors or name not in phrase or novel_terms(phrase, "") or "“" in phrase:
            return None
        if phrase[-1] not in "。！？":
            phrase += "。"
        duration = raw.get("停留")
        ttl = duration if type(duration) is int and 2 <= duration <= 5 else 3
        return name, phrase, "捎信" if raw.get("可托") == "捎信" else "留意", ttl

    def interpret(self, text, scene, actions, people, aliases, verbs):
        """Return a capability of the current observer. IDs only have local scope."""
        text = text.strip()
        if not 1 <= len(text) <= 300:
            raise ValueError("请用一至三百字说明一件事。")
        if re.match(r"^(我怀疑|我猜|推测|我推测|我认为)", text):
            return Action("note", "note", text, text=text)
        people = {k: v for k, v in people.items() if k != "holmes"}
        private = bool(re.search(r"低声|悄悄|耳语|私下|只对|附耳", text))
        named = next((k for k, name in people.items() if name.split("·")[-1] in text or name in text), "")
        if re.match(r"^(我说|说[，：:]|低声说|我低声说|悄悄说|私下说|大声说)", text):
            speech = re.sub(r"^(我?低声说|我说|说|悄悄说|私下说|大声说)[ ，：:“]*", "", text).rstrip("”")
            if not speech or (private and not named):
                return None
            return Action("say", "say", text, named, speech, private)
        safe = [a for a in actions if a.kind != "solve"]
        for a in safe:
            if a.label == text:
                return a
        if re.search("门", text):
            op = None
            if re.search("查看|检查|复查|看看", text) and re.search("纸|封|标记|头发", text):
                op = "check"
            elif re.search("贴|夹|塞|封|标记|头发", text):
                op = "seal"
            elif re.search("关|合上|掩上", text):
                op = "close"
            elif re.search("打开|开门|推开", text):
                op = "open"
            if op and op in verbs:
                return Action("other", op, text, text=text)
        if text in ("等待", "等一会儿", "等一会", "等", "原地等待"):
            return Action("wait", "wait", "等一会儿")
        raw = self.broker.call("world.interpret",
            "只解释意图，不代替当事人决定。优先把意图落实为一项现场可用的操作编号。"
            "发问可选相应的询问操作，也可向在场编号说话。私语需精确指定唯一对象。"
            "新办法可用提供的原语实现，标记附着在可操作的门上，观察只及当下。"
            "不支持的超自然、跨地点、预设成功、越权结案、复合行动或歧义一律澄清。"
            '返回 {"操作":"编号或原语键或say或clarify","对象":"人物编号或空","原话":"实际说出口的一句话或空","私语":false}。',
            {"意图": text, "本地": scene, "人物": people, "可用原语": verbs,
             "可用操作": {str(i): a.label for i, a in enumerate(safe)}},
            accept=lambda r: isinstance(r.get("操作"), (str, int)))
        if raw is not None:
            op, target = str(raw["操作"]), short(raw.get("对象"))
            quote = short(raw.get("原话"), 180)
            private = private or raw.get("私语") is True
            if op.isdigit() and len(op) < 5 and int(op) < len(safe):
                a = safe[int(op)]
                if private and not a.target:
                    return None
                if a.kind == "ask":
                    return Action(a.kind, a.key, a.label, a.target, quote or text, private)
                return a
            if op == "say" and quote and (target in people or (not target and not private)):
                return Action("say", "say", text, target, quote, private)
            if op in verbs:
                return Action("other", op, text, text=text)
            return None

        def rank(a):
            labels = [a.label, *aliases.get(a.key, [])]
            hits = [len(k) for k in labels if k and (k in text or (len(text) >= 2 and text in k))]
            return max(hits + [0]) + resembles(a.label, text)
        if safe:
            a = max(safe, key=rank)
            if rank(a) >= 1.9 and not (private and not a.target):
                if a.kind == "ask" and private:
                    return Action(a.kind, a.key, a.label, a.target, text, True)
                return a
        if named and re.search(r"问|说|告诉|对|[？?]", text):
            return Action("say", "say", text, named, text, private)
        return None


class SceneDirector:
    """Select a pause and, if useful, one read-only line of atmospheric prose."""
    def __init__(self, broker):
        self.broker = broker
        self.recent = []

    def frame(self, scene, records, style):
        if not records or not self.broker.live:
            return ""
        body = [r["text"] for r in records]
        data = {"地点与时刻": scene, "已经发生": body, "文风": style}
        raw = self.broker.call("narrator",
            "为中文侦探小说写一句简短的过渡。借眼前具体物件、动作或神态，照应对方刚说的话或刚做的事。"
            "不要复述对话，不可替人物思考，不出现新证据、人物、物品、身体接触、新行动或事件结局。"
            "不写光线、暮色、壁炉、影子、沉默、静止和钟声。避免故弄玄虚、明喻、套话。宁可留空。"
            '返回 {"旁白":"12至38字或空字符串"}。', data, accept=lambda r: isinstance(r.get("旁白"), str))
        if not raw:
            return ""
        value = short(raw["旁白"], 68)
        if (not value or novel_terms(value, str(data)) or re.search("[“”「」光影]|暮色|没动|壁炉|一寸|静了", value) or
                any(resembles(value, v) > 0.38 for v in body + self.recent[-3:])):
            return ""
        self.recent.append(value)
        return value

    @staticmethod
    def stop(bid_kind, count, pending_choice=False):
        return pending_choice or bid_kind == "ask" or count >= 3
