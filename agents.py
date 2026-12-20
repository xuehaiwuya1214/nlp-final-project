"""Per-character cognition, speech arbitration and independent testimony checks."""
from __future__ import annotations

import copy
import re
import threading
from collections import Counter
from dataclasses import asdict, dataclass, field

from casebook import Ledger
from model import BudgetError, ModelError

KERNELS = {"scenes": 4, "tuned": 5, "verified": 6, "unguided": 7, "prompted": 8,
           "responsive": 9, "reflective": 10, "field": 11, "closing": 12, "current": 13}


def short(value, size=100):
    return " ".join(value.split())[:size] if isinstance(value, str) else ""


def words(text):
    return set(re.findall(r"(?=([\u4e00-\u9fff]{2}))", text))


def attributes_claim(text):
    """High-certainty claims that somebody made an admission or promise."""
    return bool(re.search(r"承认|亲口(?:说|讲|答)|亲自(?:说|讲)过|招认|坦白过|明明说|明确说过|亲口答应", text))


def supports_attribution(rows, result, speaker):
    ref, part = result.get("转述依据"), result.get("原句")
    if not isinstance(part, str) or len(part.strip()) < 3:
        return False
    for row in rows:
        if row["id"] != ref or part not in row["text"]:
            continue
        if row["channel"] not in ("原话", "低语", "拆信"):
            return False
        if row["channel"] != "拆信" and row["source"] == speaker:
            return False
        # Check the enclosing sentence, so citing just the middle of a
        # refusal cannot make it an affirmative statement.
        for clause in re.findall(r"[^。！？?!]+[。！？?!]?", row["text"]):
            if part in clause and not re.search(
                    r"[？?]|不.{0,6}(?:交代|奉告|方便说|愿说|承认)|无可奉告|没(?:有)?承认|记不清|不清楚|"
                    r"拒绝|也许|是否|好像|说不准|未必|说不好|可能|据说|听说", clause):
                return True
    return False


class Broker:
    """Key responses by logical request, independent of worker completion order.

    The tape contains structured final answers only. Replaying it still runs the
    world rules, perception and validation. A missing response is never fabricated.
    """
    def __init__(self, client=None, tag="demo", strict=False):
        self.client, self.tag, self.strict = client, tag, strict
        self.tick = 0
        self.lock = threading.Lock()
        self.output, self.failures, self.counts = {}, [], Counter()
        self.tape = None
        # v3 tapes must consume exactly their original requests and actions.
        self.legacy = False
        self.unified = False
        self.human = False
        self.schema = KERNELS["current"]

    @property
    def pursues(self):
        return self.live and self.schema >= 11

    @property
    def reflective(self):
        return self.live and self.schema >= 10

    @property
    def responsive(self):
        return self.live and self.schema >= 9

    @property
    def guided(self):
        return self.live and self.schema >= 8

    @property
    def verified(self):
        """Keep the published tapes on the exact rules they were generated with."""
        return self.schema >= 6

    @property
    def interactive(self):
        return self.live and not self.legacy

    @property
    def paced(self):
        return self.live and self.schema >= 5 and not self.legacy

    @property
    def live(self):
        return self.client is not None or self.tape is not None

    def call(self, role, instruction, packet, *, accept=lambda d: True, temp=0.6, limit=1600):
        if self.unified and not self.live:
            raise ModelError("no_live_client")
        if self.unified and self.human and role.startswith("holmes."):
            raise ModelError("human_controls_holmes")
        if not self.live:
            return None
        with self.lock:
            prefix = f"{self.tick}.{role}"
            self.counts[prefix] += 1
            key = prefix + "." + str(self.counts[prefix])
        if self.tape is not None:
            if key not in self.tape:
                raise ValueError(f"录制与当前逻辑不一致（{key}）。")
            data = self.tape[key]
            if data is not None and (not isinstance(data, dict) or not accept(data)):
                raise ValueError("录制中有无效字段。")
            return copy.deepcopy(data)
        # A second invalid selection may be a stale number from another
        # room. Let the detective choose once from the current menu alone.
        menu_retry = self.unified and role == "holmes.detective" and packet.get("可选")
        for trial in range(3 if menu_retry else 2):
            try:
                data = self.client(instruction, packet, f"{self.tag}/{key}/{trial}",
                                   temp=temp, limit=limit + 512 * trial)
                if not isinstance(data, dict) or not accept(data):
                    raise ModelError("schema")
                with self.lock:
                    self.output[key] = copy.deepcopy(data)
                return data
            except BudgetError:
                raise
            except ModelError as exc:
                with self.lock:
                    self.failures.append((key, str(exc)))
                if str(exc).startswith(("http_401", "http_403", "http_400_data_inspection_failed")):
                    raise
                if (self.schema >= 7 and role == "holmes.detective" and not trial
                        and str(exc) == "schema" and packet.get("可选")):
                    # A format retry has no state effects. Put the *current*
                    # legal keys last, in case the model copied an earlier list.
                    instruction += ("上次所选编号不在本次候选中。忽略之前见过的操作编号。"
                                    "只在本次有效操作中选择，用键填入“选”，不能用描述代替。")
                    packet = {**packet, "本次有效操作": packet["可选"]}
                    temp = 0.1
                if trial == 1 and menu_retry and str(exc) == "schema":
                    packet = {"本人": packet.get("本人"), "眼下": packet.get("眼下"),
                              "个人记录": packet.get("个人记录", [])[-4:], "可选": packet["可选"]}
                    instruction = ('你是福尔摩斯。根据眼下的情形从可选中挑一个行动。'
                                   '只返回 {"选":"可选中的键","原话":"提问时写你自己的问题，否则留空"}。')
                    temp = 0.1
                    continue
                if trial and (self.strict or self.unified):
                    raise
        self.output[key] = None
        return None


@dataclass(frozen=True)
class Observation:
    id: str
    time: str
    source: str
    channel: str
    text: str


@dataclass(frozen=True)
class Belief:
    subject: str
    claim: str
    stance: str
    basis: str
    since: int
    revises: int | None = None


@dataclass
class Plan:
    action: str = ""
    aim: str = ""
    reconsider: str = ""
    due: int = 0
    version: int = 0
    basis: str = ""


@dataclass(frozen=True)
class Bid:
    who: str
    kind: str
    to: str
    since: int
    expires: int
    question: str = ""


class Floor:
    """Only public bids are submitted here. Motives and text stay with their owner."""
    def __init__(self):
        self.pending: list[Bid] = []
        self.last: list[str] = []
        self.unanswered: dict[str, Bid] = {}

    def ask(self, target, now, question, sender="holmes"):
        self.unanswered[question] = Bid(target, "reply", sender, now, now + 2, question)

    def submit(self, bid):
        if bid not in self.pending:
            self.pending.append(bid)

    def valid(self, present, now):
        self.pending = [b for b in self.pending if b.who in present and b.to in present and b.expires >= now]
        self.unanswered = {k: b for k, b in self.unanswered.items()
                           if b.who in present and b.to in present and b.expires >= now}

    def pick(self, present, now, urgent=()):
        self.valid(present, now)
        if not self.pending:
            return None

        def priority(b):
            return (b.who in urgent, b.question in self.unanswered,
                    now - b.since, -self.last[-3:].count(b.who))
        winner = max(self.pending, key=priority)
        self.pending.remove(winner)
        self.last.append(winner.who)
        return winner

    def close(self, bid):
        self.unanswered.pop(bid.question, None)


@dataclass
class Decision:
    verb: str
    goal: str = ""
    when: str = ""
    basis: str = ""
    quote: str = ""
    tokens: list[str] = field(default_factory=list)
    stance: str = "存疑"
    idea: str = ""
    relation: str = ""
    consent: bool = False
    subject: str = ""
    motive: str = ""
    condition: str = ""
    response: str = ""
    thought: str = ""


@dataclass
class SceneIntent:
    """Private to this actor. A conversation never supersedes a timed commitment."""
    location: str
    aim: str
    condition: str
    since: int
    partner: str = ""
    last: str = ""


class Character:
    """One instance per named person. No reference to Game or any other mind."""
    def __init__(self, book, who, broker):
        self.who, self.card = who, book.actor_view(who)
        self.name, self.broker = self.card["name"], broker
        self.ledger = Ledger(book, who)
        self.opening = book.cold_start(who)
        self.personal = {r["token"]: r for mode in ("memory", "cover") for r in self.card[mode]}
        self.obs: list[Observation] = []
        self.hearing = {}
        self.beliefs: list[Belief] = []
        self.relations: dict[str, list[tuple[str, str]]] = {}
        self.plan = Plan()
        self.loc = book.at_start[who]
        self.inbox = {}
        self.history = []
        self.spoken = set()
        self.said_to = {}
        self.route = [self.card["place"]]
        self.intent = None

    def engage(self, d, now, partner=""):
        current = self.intent
        if not current or current.location != self.loc:
            current = SceneIntent(self.loc, d.motive or d.goal or self.card["policy"]["drive"],
                                  d.condition or d.when, now)
            self.intent = current
        elif d.motive:
            current.aim = d.motive
        if d.condition:
            current.condition = d.condition
        current.last, current.partner = d.goal, partner
        if partner:
            # Update beliefs and trust without cancelling, for example, a
            # departure already scheduled by this actor's dispatch policy.
            self.adopt(d, now, partner=partner, dialogue=True)

    def grounded(self, scene):
        """Plans and guesses cannot be their own source of newly introduced names."""
        return str([scene, self.opening, self.card["background"],
                    [r["text"] for r in self.personal.values()],
                    [r.text for r in self.obs if r.channel not in ("推测", "推断")
                     and not (self.broker.verified and r.channel == "行动未执行")]])

    def see(self, time, source, channel, text):
        ref = f"r{len(self.obs) + 1}"
        self.obs.append(Observation(ref, time, source, channel, text))
        return ref

    def hear(self, event, time, speaker, target, private, text):
        ref = self.see(time, speaker, "低语" if private else "原话", text)
        if self.broker.unified:
            if speaker == self.name:
                relation = ("我私下说给" if private else "我当众说给") + (target or "在场的人") + "听"
            elif private:
                relation = speaker + "私下对我说，我是收话人，已亲耳听见"
            elif target == self.name:
                relation = speaker + "当众对我说"
            else:
                relation = "我在场，听见" + speaker + "对" + (target or "众人") + "说"
            # Global event IDs stay in the audit log. Giving them to an
            # actor would indirectly expose the presence of other events.
            self.hearing[ref] = (event, relation)

    def retrieve(self, query, limit=12):
        """Keep recent events. Retrieve relevant older observations and grounds for disagreements."""
        terms = words(query)
        pinned = {b.basis for b in self.beliefs if b.stance in ("存疑", "不信")}
        old = self.obs[:-6]
        ordered = sorted(range(len(old)), key=lambda i:
                         (2 * len(terms & words(old[i].text)) + (old[i].id in pinned), i),
                         reverse=True)
        result = [old[i] for i in sorted(ordered[:max(0, limit-6)])] + self.obs[-6:]
        return [{**asdict(r), **({"传递关系": self.hearing[r.id][1]} if r.id in self.hearing else {})}
                for r in result]

    def view(self, scene, query=""):
        card = copy.deepcopy(self.card)
        card["place"] = scene["地点"]
        packet = {"本人": card, "开场亲历": self.opening, "眼下": scene,
                "个人记录": self.retrieve(query, 16 if self.who == "holmes" else 10),
                "个人判断（可能有误）": [asdict(b) for b in self.beliefs[-4:]],
                "交往": {k: v[-3:] for k, v in self.relations.items()},
                "计划": asdict(self.plan), "近期行动": self.history[-5:]}
        if self.broker.unified:
            # Keep physical findings outside the dialogue retrieval window.
            # An old suggestion, even if repeated, never becomes an observation.
            packet["本人已查验或目击"] = list(dict.fromkeys(
                row.text for row in self.ledger.entries if row.channel == "亲历"))[-18:]
            packet["本人的比对推断"] = [row.text for row in self.obs if row.channel == "推断"][-4:]
        if self.broker.interactive:
            if self.intent and self.intent.location == self.loc:
                packet["本幕私下动机（不是事实）"] = asdict(self.intent)
            packet["我已说出的资料"] = sorted(self.spoken)
        return packet

    def adopt(self, decision, now, due=0, partner="", *, dialogue=False):
        refs = {o.id for o in self.obs} | self.personal.keys()
        basis = decision.basis if decision.basis in refs else ""
        p = Plan(decision.verb, decision.goal, decision.when, due, self.plan.version + 1, basis)
        if not dialogue:
            self.plan = p
        self.history.append((now, decision.verb, decision.goal))
        if decision.idea and basis:
            subject = decision.subject or partner or self.name
            prev = next((i for i in reversed(range(len(self.beliefs)))
                         if self.beliefs[i].subject == subject and
                         words(decision.idea) & words(self.beliefs[i].claim)), None)
            self.beliefs.append(Belief(subject, decision.idea, decision.stance, basis, now, prev))
        if partner and decision.relation and basis:
            self.relations.setdefault(partner, []).append((basis, decision.relation))
        return p

    def decide(self, scene, question, choices, fallback, *, kind="npc", extra=None):
        """Decide privately. A speech bid does not yet contain any dialogue for the audience."""
        packet = self.view(scene, question)
        packet.update({"触发": question, "可选": choices})
        if extra:
            packet.update(extra)
        prompt = (
            "你是维多利亚时期案中的本人。仅用个人经历与亲闻作决定，不借读者知道的答案。"
            "依据处境权衡目标与风险，可以改变打算。未听说的事无从知道，问句、猜测、自己的看法和传闻不等于事实。"
            "从可选的键中选一项。若选择说话，先定用意和愿意透露的本人材料编号，暂时不写台词。"
            "私有记忆里的cue是适用场合，不是已经发生的事。不要因为受询就一口气坦白所有秘密。"
            "不得编造事实。仅当真愿意执行眼下请求的具体实物动作才令同意为true。"
            '格式 {"选":"键","打算":"接下来想达到的具体目的，20字内","复议":"何时改变主意",'
            '"依据":"本人一条r或m号","资料":["m1"],"同意":false,'
            '"对象":"人物或事物","看法":"可留空的当前判断","态度":"采信/存疑/不信","交往":"对面前人的态度或留空"}。'
        )
        if kind == "detective":
            prompt += (
                "你就是侦探。依刚获知的细节做试探、验证或转场，避免按清单挨个盘问。"
                "对同一人连问两次后，若无紧迫的悬念，先亲自取证或听别人的说法。"
                "遇到反问先回应。可用幽默或礼貌的迂回，带出自己的观察，避免重复‘先生，您’。"
                "选择实体操作时，必须真的在话里提出该项请求，借笔和借刀要分别说清楚。"
                "每次只执行一件事。调查过的地点不必反复绕行。等信期间也要开展新的实地工作。"
                "没有新动静时换一个方向查，不为臆想的声响停留。可自拟现场查验或与在场的人说话。"
                "只有问话、写信或自拟行动时，额外给出“原话”字段，填一句自然对话、实际信文或操作描述。"
                "问题尽量短。动作不含结果。选提交结论须有足够根据，并在原话中作自己的简短推理。"
            )
        if kind == "dispatch":
            prompt += "选择寄信时必须再写“原话”字段作为真实信文，40字内，限本人已知的具体消息，勿泄露自己的意图给无关人。"
        if kind == "initiative":
            prompt += "你自己决定是否开启一段谈话。必须有眼前明确缘由，选择开口后由你自己组织措辞。"
        if self.broker.interactive and kind != "dispatch":
            prompt += (
                "另填“本幕目的”和“让步条件”，各18字以内。前者贯穿眼前这段事，后者指什么新情况会让你改变态度。"
                "保持自己对人的顾虑，辨明谁听得见。看清刚说话的人、他真正想要什么和仍未答的问题。"
                "根据亲疏、场合与对方拿出的根据，决定透露哪一部分。一次只谈一个有用细节，留出追问余地。"
                "不把资料目录、动机或行动名说出口。不重复已说的句子。"
                "“本幕目的”是可以跨多次行动持续的打算，并非一个动作名。若当前仍有同一目的，要保留它。"
            )
            if kind == "exchange":
                prompt += (
                    "你在一段还没结束的交谈里。回应对方最后一句的要害，允许有意隐瞒、反驳或反问。"
                    "另填“回应”取值 作答/部分回答/回避/拒绝/反问/追问/补充/收束。若已经说透或没必要开口就选quiet。"
                    "遇到疑点只追问一个关键，切勿把两个无关的调查问题连起来。不能替他人接受条件或完成操作。"
                    "若接下来应该查物、走动、交付、写信而非说话，选quiet让出话轮。"
                )
            if kind == "detective":
                prompt += (
                    "优先接住未回答的质问，再由刚听到的异常引出验证。先看实际物件，再试探比你知道更多的人。"
                    "在不同手段间变换，查出新东西就拿去印证，不要连读清单。已查过两处且有人在场，优先向他核实。"
                    "仅向人说话时也要写原话，不得杜撰先前发生的事情。不要把两个人的请求放在同一行动里。"
                    "连续孤身查验后，除非收到要紧来信或已能定案，优先去尚未勘查的地方找当事人核对。"
                    "陌生的姓名与事物不得从原著补齐。避免在两个地方间折返和重复催信。"
                )
        if self.broker.paced:
            prompt += (
                "只依据材料断言具体细节。你刚听到的问题只是问题，不能顺着它编造亲历。"
                "对方说没看清、记不得时，不换着说法再问一次。适时以行动验证他的说法。"
                "若正在告别、暂缓、同意现场操作，务必收束。说过的嘱咐不用再说。"
            )
            if kind == "detective":
                prompt += (
                    "本幕要把一个疑点变成一次核实。优先亲自动用现场工具，见到新的东西再找知情人。"
                    "若刚听到一个反常的细节，用它做下一句的起点，不重复称呼。回答要简洁，留下听者能接住的地方。"
                    "向同伴讨论时只谈已见的细节和可能性。查验的结果等实际行动返回，不能在问题中编出。"
                    "避免暗示查明了动机、地点之间的关系或幕后计划。"
                )
        if self.broker.verified and kind == "detective":
            prompt += ("行动要能检验一个具体猜想。分清证人拒绝交代与证人承认事实。"
                       "证人能做的事须等他本人答复。若已有足够互证，请作决断，别为凑齐细节耽误时机。"
                       "走到尽头就回想去过的路，优先去尚有关键疑点的地点。不要向同伴重复打听双方都不知道的事。")
        if self.broker.guided and kind == "detective":
            prompt += (
                "先回到委托人真正的难处。原件在眼前时把它和口述分开核实。不同证人的片段可比照，"
                "如果一个人讲了过程但没让你看实物，明确说出请求。问及日常规矩，问清具体时段和例外。"
                "同一件事的两个紧密相关的条件可以合在一句里问。听过的答案就不再问，只追缺少的一半。"
                "若有一闪而过的疑点，衡量是否值得核实，自己作选择。尚未试过的具体检验胜过空谈。"
                "别把动机猜测写成事实。可选中不列出结案答案，你会另有机会独立归纳。"
            )
            if "忽然想到，未必值得追究" in scene:
                prompt += ("若正要沿着这个疑点行动，可以另填“念头”，用福尔摩斯自己的口吻写一句短短的内心疑问，"
                           "借一项已知细节引出另一个问题。只用见过听过的东西，绝不预测结果、点出嫌疑或写下一步指令。"
                           "不照抄提示，不与即将说的话重复。若并无触动就留空。")
            if self.broker.responsive:
                prompt += ("当事人主动提出可以看某物时，若与案情相关就把握这次机会。要看时仍须亲口请求或亲手查验。"
                           "你可以暂时不同意谈话的方向。在各地奔走两次仍没新收获，就回到有具体待核问题的地点，"
                           "不要为等信或闲谈耽误现场。见过的原件、现场、新证词应互相印证。")
        if self.broker.guided and kind == "exchange" and self.who != "holmes":
            prompt += ("遇到明确的取看、出示或带路请求，请按你的利害决定是否同意。愿意当场做时选择reply，"
                       "填同意为true，答话说出允许之意，再由现场完成动作。只谈物件或有所顾虑时仍可保留。"
                       "对方若问一件事紧密相连的两个条件，可以同时选两条相关的本人材料，别遗漏自己的限制条件。")
        if self.broker.unified and kind == "exchange":
            prompt += ("讨论如何查验时，先看本人已查验或目击的记录。刚商定去做的事情还没发生，"
                       "不得凭对方一句话就说出查验结果，旧的判断也要按新发现更新。")
            prompt += ("依据实际听众决定回答到什么程度。若谈话触及不愿公开的事，可以约对方单谈。"
                       "别把别人问的事当成已证实的事实，也不要让旁人的追问盖过当事人。"
                       "被点名时，哪怕认为对方猜错了，也尽量让他明白你的立场。"
                       "请求仅限本轮所列动作。还没决定是否允许时请勿在话里先答应。")
            prompt += ("请按问题找出最直接的个人记忆，答话需要的每个事实均要选入资料。"
                       "当问到具体原因、例外或后果时，优先回答这一点。无依据时可以承认不知，不能编一个细节搪塞。"
                       "旁听者若没有亲身经历或自己的利害，不替别人追问无关枝节。"
                       "有人向你询问一件物品的来历时，先核对你是否认识它。不能因它出现在你的屋里就说是你的，"
                       "也不能因为你是最后在场的人就编出一段经历。你可以礼貌地纠正问话人的预设。")
        if self.broker.unified and kind == "detective":
            prompt += ("问题只选要证实的一点。别替证人想出解释或提议一串物件，"
                       "尤其不要在问句里偷放没有见过的前提。刚才同一个人说话时，不重复全名称呼。"
                       "能用现成动作就直接选它。只有可选动作都办不到时才自拟。")
        raw = self.broker.call(self.who + "." + kind, prompt, packet,
                               accept=lambda x: str(x.get("选")) in choices)
        if raw is None:
            return fallback
        ids = raw.get("资料")
        allowed = [i for i in ids if isinstance(i, str) and i in self.personal] if isinstance(ids, list) else []
        return Decision(str(raw["选"]), short(raw.get("打算"), 66), short(raw.get("复议"), 55),
                        short(raw.get("依据"), 9), short(raw.get("原话"), 150), list(dict.fromkeys(allowed))[:4],
                        raw.get("态度") if raw.get("态度") in ("采信", "存疑", "不信") else "存疑",
                        short(raw.get("看法"), 64), short(raw.get("交往"), 32), raw.get("同意") is True,
                        short(raw.get("对象"), 20), short(raw.get("本幕目的"), 48),
                        short(raw.get("让步条件"), 48), short(raw.get("回应"), 8),
                        short(raw.get("念头"), 70) if self.broker.guided else "")

    def speak(self, scene, decision, question, default, *, revision="", listener=""):
        """A granted turn can express, qualify or withhold what was selected."""
        selected = {k: self.personal[k]["text"] for k in decision.tokens}
        packet = self.view(scene, question)
        # Disclose only the selected factual records to the phrasing step.
        for k in ("memory", "cover"):
            packet["本人"].pop(k)
        packet.update({"回应对象的话": question, "表达意图": decision.goal,
                       "策略": decision.verb, "选定的可说材料": selected,
                       "允许配合请求中的实物动作": decision.consent, "需改正": revision})
        if self.broker.interactive:
            packet["本轮回应"] = decision.response
            packet["披露范围"] = ("已选材料以外的具体事实不能从意图、计划或流传的小说中补齐。"
                              "只说一句能回答要害的已知细节。若拿不准，具体说哪里拿不准。"
                              "如有过反问，不在每个回答末尾继续向对方索要理由。")
            packet["写法"] = ("用词像这个人。先接对方最在意的半句，再让他听见一个会改变打算的细节，问句只问一件事。"
                           "避免列名单、套用开头、大段解释和无故反问。语言量随场合变化。自己未做的动作不得说成已做。"
                           "问题从对方刚才的原词出发，追一个与之直接相连的原因或反常处。不得借疑问句虚构现场物件。"
                           "没有材料时可只说明不清楚，不可补写人物交情、方位或没有发生某事。对方说的也可能有误。")
        if self.broker.paced:
            packet["语境"] = (
                "刚才对方猜的不能当作你的观察。只许当前已有材料，尤其不要编造过去时长、相貌、建筑结构或物件。"
                "没有新材料时可简短承认，或说明你顾虑的具体利害。别用长破折号照抄前半句。"
                "不主动复述人名，不把资料整理成清单。"
            )
            if decision.response in ("收束", "作答", "部分回答", "拒绝"):
                packet["语境"] += "把意思说完就停，这句话不附加反问。"
        if self.broker.verified:
            packet["分辨转述"] = ("拒答没有承认任何事。引述别人要能指出本人当时的原话。"
                               "别人转述的说法可能有误，不要随声附和。"
                               "受人所托还未查验时别编结果，想实际派人、写信或动身就让出话轮。")
        if self.broker.guided and len(selected) >= 2:
            packet["说话分寸"] = ("若问题问的是同一件事的两个条件，且选出的材料恰能回答，可以在一句话里"
                              "把二者交代明白。保持本人意愿和口吻，不补齐不知道的事。")
        if self.broker.reflective and selected:
            packet["贴合回忆"] = ("愿意答时，选一件亲历说完整。时间说清哪一段日子、每天从何时到何时，"
                               "动作说清谁在哪儿做了什么。涉及规矩讲清条件，别把假设说成已经发生。"
                               "没把握的地方仍可以保留。尽量用一句有本人脾气的短话。")
        if self.broker.unified:
            if listener and self.said_to.get(listener):
                packet["我此前对这位听者说过"] = self.said_to[listener][-4:]
                packet["前后相承"] = ("先前承认的事，勿在同一人面前无故改口。可以保持沉默或有理由地更正。"
                                      "不重复刚才的开头，不向新听众复述私下谈话。")
            packet["此刻"] = ("先回答对方最想知道的一点。只说你选定的细节和亲历，"
                              "不补编动机、颜色、数量、警卫布置或身体动作。叙述两件事时不要改变它们的先后。"
                              "不复述问题，不必每次都叫对方的名字。"
                              "没有依据就让对方知道你不清楚，拒绝可以很短。"
                              "若获准展示物品，只表达愿意配合，不预先描述未查验的东西。")
            if revision:
                packet["改写"] = ("上一版不能发表。针对需改正之处，舍弃无从核实的部分，只说你能确定的事。"
                                  "没有把握的数字和过去经历，不妨直言不清楚，别退回到几分钟前已说过的话。")
            if decision.consent:
                packet["回应动作"] = ("既已决定配合，直接表示允许或带路。此句不附加问题或条件。"
                                    "不要描述展示结果，由现场观察确定。")
            packet["查验边界"] = ("刚提出查验时，事情尚未发生。没有实际目击记录就不能说已经看见、听见或测出了什么。")
            # The writer works on a short exchange. Keep the exact wording
            # of this listener and the speaker's stake ahead of generic
            # stylistic instructions and the actor's remote history.
            heard = [o for o in self.obs if o.channel == "原话"]
            packet["话头"] = [(o.source, o.text) for o in heard[-4:]]
            packet["眼下的利害"] = self.intent.aim if self.intent and self.intent.location == self.loc else decision.goal
            packet["分寸"] = ("让身份从你计较什么、肯告诉谁、在哪儿住口显出来。按当时的利害说话，"
                             "别替别人总结推理。上一句问得很窄时几字也够。"
                             "遇到误解，先从你知道的那件事说起。没有新理由，不把短答扩成质问或教训。"
                             "少用破折号、排比和故作机智的反讽。神态以留空为宜，只有口气忽变时才写。")
        style = (
            "你刚获得发言机会。用有生活气息的中文写你此刻会说的一两句话，像柯南·道尔笔下的英国人。"
            "带着自己的目的开口，主动补充、质疑、辩解或讨个说法。能用一件具体经历带出态度就不列举资料。"
            "用措辞让人听出语气，神态通常留空。别写微微、语气里、似乎、像是、目光、点头摇头。"
            "抓住对方用词，有犹豫、隐瞒或回击都可以。若是主动开启交谈就主动提问或陈述。"
            "不要朗读档案、复述舞台说明或替别人说话。"
            "只用眼前情况和选定材料给出新事实。不知道的事不杜撰。拒绝时不假装已经交出东西。"
            "对方若张冠李戴，你可以纠正。切勿擅自认领别人的言行，或替物件添加新的来历。"
            "神态只写脸部和语气，不要提及物品或操作，交接物品与演示另由现场处理。"
            '返回 {"原话":"自然简练的直接引语，通常15至65字，不含说话人和引号","动作":"可省略的极短神态，不引入物品和新事实"}。')
        if self.broker.unified and decision.consent and decision.verb == "reply":
            # Consent is a speech act. The pending operation owns every
            # physical detail, including whether the object is retrievable.
            for key in ("写法", "语境", "说话分寸", "贴合回忆", "分寸"):
                packet.pop(key, None)
            style = (
                "你已自行决定答应眼前的请求。用这个人的口气向请求者说一句简短的准许、邀约或承诺。"
                "让人听清你愿意配合，几字也可以。只表达现在的意愿，勿讲物品在哪、怎么拿到、"
                "有什么印记、能查出什么。动作尚未发生。对方同时问及以往经历时，"
                "可带一句选定的亲历。不要附加条件或反问。"
                '返回 {"原话":"直接引语，不含说话人和引号","动作":""}。')
            if revision:
                style += "此前的细节都放弃。这一句只许表达许可，不陈述任何事实。"
        raw = self.broker.call(self.who + ".speak", style,
            packet, accept=lambda x: 0 < len(short(x.get("原话"), 155)) < 155)
        if raw is None:
            return default, ""
        return short(raw["原话"], 155).strip("“”\""), short(raw.get("动作"), 24).strip("，。")

    def letter(self, scene, recipient, d):
        packet = self.view(scene, d.goal)
        packet.update({"收件人": recipient, "目的": d.goal, "拟稿": d.quote})
        raw = self.broker.call(self.who + ".letter",
            "根据本人的经历，写一封能独立阅读的短信。用第一人称，说明一项具体情况或请求。"
            "如在答复来信，请回答来信关注的问题，无法核实就明说。所见和转述分清来源。"
            "不能照搬他人的第一人称话，不能使用尚未收到的消息，不假定收信人已经知道。"
            "不得增加时间、物件、数目、姓名等新事实。不要书信标题、称呼、署名或说话人标签。"
            '只返回 {"正文":"一至两句，25至70字"}。', packet,
            accept=lambda r: isinstance(r.get("正文"), str) and 4 <= len(r["正文"]) <= 140)
        return short(raw["正文"], 140) if raw else d.quote

    def check_speech(self, scene, question, quote, gesture, tokens, *, listener="", intent=None):
        """An independent call verifies direction, time, polarity and actual spoken fragments."""
        chosen = {k: self.personal[k]["text"] for k in tokens if k in self.personal}
        packet = {"身份": self.name, "在场": scene, "已知": self.card["background"],
                  "开场": self.opening, "亲历": self.retrieve(question),
                  "允许披露的命题": chosen, "他人刚说": question, "原话": quote, "神态": gesture}
        if self.broker.responsive:
            from grounding import duration_facts
            if derived := duration_facts(chosen.values()):
                packet["可核算的时长（仅用于复核，不独立计证）"] = derived
        if self.broker.reflective and chosen:
            packet["逐条核对"] = ("原话可以用自然语序、代词、口语改写材料。含义全同但次序不同的，"
                               "截取能涵盖整个意思的较长连续原话，必要时用整句。认真抄写原话，"
                               "不准抄材料。必须核对谁做了什么、否定、关键细节和时间范围，不漏掉第二条。")
        if self.broker.interactive:
            packet["核验要求"] = ("逐一核查客观断言和问句预设，特别是‘没有遇见过’‘从未往来’等绝对否定、"
                              "凭空多出的人际关系、场景物件、具体时日。没有记录不等于已知没有，不能用常识补证。"
                              "允许询问可能性、礼节性用语和不知道，允许转述已听到的话。证词必须由本人说出。")
        if self.broker.paced:
            packet["来源限制"] = ("新证词需有亲历、本人背景或允许披露的命题支撑。禁止将别人问题的预设当成自己的观察。"
                                "不能自称看到了刚被要求检查的东西。地理关系、色泽、数目、外貌和过去对话要逐项有据。"
                                "合理推测须明确留有不确定性，不能以已经查实的口气下结论。")
        attributed = self.broker.verified and attributes_claim(quote)
        if self.broker.unified:
            # A report of a conversation in one's prehistory can be backed
            # by a personal memory. A fresh admission still needs a live source.
            past_report = (not re.search("承认|答应|招认|坦白|刚才|方才", quote)
                           and any(re.search(r"对我说|告诉我|跟我说|向我讲", fact)
                                   and len(words(fact) & words(quote)) >= 4 for fact in chosen.values()))
            attributed = attributed and not past_report
            packet["目击记录"] = [r.text for r in self.ledger.entries if r.channel == "亲历"][-18:]
            packet["查验进度"] = ("仅仅说想做、同意做、叫别人做，都没有真的做。声称当场看到或听到检验结果，"
                                  "须有相应目击记录。对话中暗示的结果不能充当记录。")
            packet["对话记录（只能说明有人这样说，不能作为物证）"] = [
                r for r in packet["亲历"] if r["channel"] in ("低语", "原话")]
            if intent:
                packet["本轮表达意图（不能当作证据）"] = [intent.verb, intent.goal, intent.response]
            if listener and self.said_to.get(listener):
                packet["本人曾对同一听者说过"] = self.said_to[listener][-4:]
            packet["核对改口"] = ("检查后半句的否定是否和本人的已知经历、刚才的承认或表达意图相反。"
                                  "除非明确选择了已有的掩饰说法，或交代了更正原因，否则判越界。"
                                  "可以拒答。证词编号要逐个检查，不能把不同事实挂在同一个编号上。")
            packet["事实核验"] = ("逐句寻找依据。仅核准资料中实际含有的细节，"
                                  "引述旧事可用本人选定的回忆。选中一条真事不代表句子后半段也有依据。"
                                  "对时间、地点、物主、钱款用途、颜色、人数、行动是否执行逐项核实。"
                                  "确认一部分正确但其余为编造时，判为越界并在问题里指出多余部分。"
                                  "别人提出问题时举的例子不构成目击。对方提出请求，可同意、拒绝、提出条件。")
            packet["核对重点"] = ("先检查最不可信的一句，找不到来源就拒绝整段。"
                               "当别人只问他是否认识某物时，他若声称物主是自己、物品是自己损坏或使用的，"
                               "必须有明确的个人记忆。反问或推测里提到的事情不可当作承认。")
        if self.broker.verified:
            packet["亲历"] = [r for r in self.retrieve(question + " " + quote, 16)
                            if r["channel"] not in ("推测", "行动未执行", "收到信封")]
            packet["核对转述"] = ("只用亲历中实际听见的本人原话或已拆读的信核对谁对谁说了什么。"
                                "拒答或没有否认都不能算承认。本人重复过的猜测、旁人附和也不能证明证人承认。"
                                "许诺做事不等于已经完成，尤其注意守夜、派人和寄信。")
            if attributed:
                packet["附加返回字段"] = ("本句包含认定他人说过某话的表达。请在返回对象另加“转述依据”字段，"
                                      "填亲历中该人原话的r编号，并将其连续原文填入“原句”，不含引号。"
                                      "若不能直接支持，改判越界。")
        raw = self.broker.call(self.who + ".audit",
            "你是独立的证词核对员。只对本句逐项检查。允许合理的交际、拒答、情绪、主观评价和有依据的假设。"
            "若原话或神态凭空透露案件实情、擅自完成物理动作、改动关键事实、冒充他人，判为越界。"
            "特别核对否定、主体、人物之间的雇佣和亲属关系、物件来历、数值和时态。掩饰说法也可作为说过的证词。"
            "仅对原话确实表达的完整命题，返回原话中逐字连续的充分片段。只提一部分、疑问、猜想、反话不算。"
            '格式 {"越界":false,"问题":"","证词":[{"编号":"m1","片段":"逐字片段"}]}。无匹配就返回空数组。',
            packet, temp=0.05, accept=lambda x: isinstance(x.get("越界"), bool) and isinstance(x.get("证词"), list))
        if raw is None:
            # In the offline demo, only literal complete claims can be credited.
            return "", [(k, s) for k, s in chosen.items() if s in quote]
        if raw["越界"]:
            return short(raw.get("问题")) or "话中包含没有依据的事实", []
        if attributed and not supports_attribution(packet["亲历"], raw, self.name):
            return "找不到当事人明确承认的原话。只说自己看到的事实或请对方澄清。", []
        spans = verified_spans(quote, raw["证词"], chosen)
        if self.broker.reflective and chosen:
            # Copying a paraphrase (or changing its word order) can invalidate
            # an otherwise sound audit. A new reader selects from fixed quotes.
            failed = {row.get("编号") for row in raw["证词"] if isinstance(row, dict)
                      and isinstance(row.get("编号"), str)} - {k for k, _ in spans}
            if self.broker.schema >= 12:
                # Reordering is recoverable. An entirely absent quotation is not.
                failed &= {row.get("编号") for row in raw["证词"] if isinstance(row, dict)
                           and isinstance(row.get("编号"), str) and isinstance(row.get("片段"), str)
                           and len(words(row["片段"]) & words(quote)) >= 2}
            missing = {k: v for k, v in chosen.items() if k in failed}
            if missing:
                spans.extend(self.realign(quote, missing))
        if self.broker.unified:
            spans = asserted_spans(quote, spans)
        return "", spans

    def realign(self, quote, missing):
        if re.search("否认|绝非|并非|哪里|没说|不是说|或许|兴许|未必|可能|[？?]", quote):
            return []
        pieces = [p for p in re.split(r"(?<=[，。！？；])", quote) if p.strip()]
        candidates = {str(i): s for i, s in enumerate(dict.fromkeys(
            "".join(pieces[a:b]) for a in range(min(10, len(pieces)))
            for b in range(a+1, min(10, len(pieces), a+4)+1)))}
        review = self.broker.call(self.who + ".alignment",
            "独立复核一段证言。只选说话人对给定命题完整肯定、含义相同的最短连续候选编号。"
            "缺一项关键条件、主体、时段、地点或因果不同、否认、推测、反问、相似但不完整均不算。"
            "不根据提问者或常识补全。每条可选择不匹配。"
            '返回 {"匹配":[{"命题":"m编号","原话":"候选编号"}]}。没有匹配时返回空数组。',
            {"说话人": self.name, "证言": quote, "命题": missing, "候选": candidates},
            temp=0, limit=1200, accept=lambda r: isinstance(r.get("匹配"), list))
        if not review:
            return []
        rows = [{"编号": r["命题"], "片段": candidates.get(str(r.get("原话")), "")}
                for r in review["匹配"] if isinstance(r, dict) and isinstance(r.get("命题"), str)]
        return verified_spans(quote, rows, missing)


def asserted_spans(quote, spans):
    """A witness can ask 'you think I did it?' without admitting anything.

    Require an affirmative occurrence in one or more complete, non-interrogative
    clauses. Keep an independent statement even if followed by a question.
    """
    # An independently audited assertion may be followed by "您问这个做什么？"
    # after a comma. Split only a speaker's own rhetorical coda, never a
    # request for confirmation, reported accusation or hypothetical premise.
    tail = re.compile(r"[，,](?=(?:我哪敢|我又何必|您问这|你问这|您打听这|您又何必|您为何问|您怎么问)[^。！？?!；]*[？?])")
    guarded = re.compile(r"难道|莫非|凭什么|你说|您说|认定|听说|据说|假如|倘若|如果|要是|是否|未必|也许|可能|"
                         r"有人说|有人以为|你以为|您以为|您认为|你认为|假定|猜想|假设|不知")
    def boundary(match):
        prefix = re.split(r"[。！？?!；]", quote[:match.start()])[-1]
        return match[0] if guarded.search(prefix) else "。"

    clauses = tail.sub(boundary, quote)
    sentences = list(re.finditer(r"[^。！？?!；]+[。！？?!；]*", clauses))
    kept = []
    for token, span in spans:
        for hit in re.finditer(re.escape(span), quote):
            parts = [m.group() for m in sentences if m.start() < hit.end() and m.end() > hit.start()]
            if not parts or any(re.search(r"[？?]|^(?:难道|莫非|你凭什么|您凭什么)", s.strip()) for s in parts):
                continue
            if re.fullmatch(r"(?:是的?|正是|就是|确实|没错|当然|对)[，。！ ]*(?:这样|那只|这个|那件事)?[。！ ]*", span):
                continue
            kept.append((token, span))
            break
    return kept


def verified_spans(quote, cited, chosen):
    valid = {}
    for item in cited:
        if not isinstance(item, dict):
            continue
        key, span = item.get("编号"), item.get("片段")
        if not isinstance(key, str) or key not in chosen or not isinstance(span, str):
            continue
        if len(span.strip()) < 2 or span not in quote:
            continue
        offset = quote.index(span)
        if re.search(r"(否认|绝非|并非|哪里|没说|不是说)$", quote[:offset]):
            continue
        valid[key] = span
    return list(valid.items())
