"""An autonomous detective writes first. A separate reader may only index that text."""
from __future__ import annotations
import re

from agents import short
from direction import Action, novel_terms, resembles
from grounding import clock_equivalents, draft_issue
from inquiry import safe_thought


def admissible_notes(notes):
    return [dict(source=n["source"], text=n["text"], place=n["place"], kind=n["kind"])
            for n in notes if n["kind"] in {"证词", "回忆", "物证", "查验", "信件"}
            or n["kind"] == "推测" and n["source"] == "比对"]


def consider(game):
    """A time- or progress-based pause independent of which verdicts are enabled."""
    detective, step = game.detective, game.broker.tick
    inquiry = detective.inquiry
    remaining = game.deadline - game.tick
    interval = (3 if remaining <= 5 else 6)
    if game.broker.pursues and step >= 14:
        interval = 3 if inquiry.last_new >= inquiry.proposed else 5
    if game.broker.schema >= 12 and step >= 24 and inquiry.last_new == step - 1:
        # Re-assess on fresh evidence, even if a previous pause was recent.
        # Do not use the engine's eligibility predicate as the signal.
        interval = 1
    if step < 10 or step - inquiry.proposed < interval:
        return
    notes = admissible_notes(game.notes)
    if len(notes) < 4 or (step < 14 and len(notes) < 13):
        return
    inquiry.proposed = step
    packet = {"委托": game.data["brief"], "开场亲历": game.h.opening, "当前": game.scene(),
              "余时": remaining, "取证记录": {str(i): n for i, n in enumerate(notes)},
              "自己的足迹": game.h.route, "近期所做": detective.actions[-6:]}
    possible = []
    conversions = []
    if game.broker.unified:
        packet["陈述场合"] = ("在此地作判断，收件人若不在场就不必称呼。"
                              "不用寒暄，不能与别处的人隔空说话。若是守候后才作判断，交代下一步怎样核实。")
        packet["写进案卷的次序"] = ("先用一句话说清你建议谁去哪里做什么，再写两项互相印证的发现和一个有保留的判断。"
                                   "最多引用四条记录。优先能互相解释的异地实物和独立证词。挑最关键的，不要串讲全案。"
                                   "哪怕你有把握，也不能替嫌疑人编造每个动作。未知的过程只作为假设。"
                                   "暂不决断时陈述填空，复查只填一项问题的编号。")
        packet["决断标准"] = ("重读最初的委托，提出一项此刻可以采取的处置。"
                            "若独立见闻已能解释主要反常之处、指向具体的人或地点并支持行动，就可作决定。"
                            "采取防范、请某人解释物证无需先取得供认。证据相冲突或仍停留于猜测则继续调查。"
                            "陈述只用短句，证据严格按原话，推论用‘我疑心’之类的语气。"
                            "未亲见的经过不必复原，别因一个次要细节不明就搁置有依据的处置。")
    if game.broker.schema >= 12:
        conversions = clock_equivalents(game.h.ledger.entries)
        if conversions:
            packet["从证词原句换算出的钟点和时长"] = conversions
        packet["陈述分寸"] = ("用当事人能听明白的话解释证据，别报材料编号。区分亲见的痕迹和据此作出的假设，"
                         "推测须有保留，不补写进出路径或作案细节。数字沿用原话。待核问题的编号单独填复查字段。")
    if game.broker.reflective:
        if game.broker.unified:
            # Deliberate over the same personal opportunities that the actor
            # could pursue. No hidden availability or answer predicates.
            possible = detective.field.catalogue(inquiry, game.place(), game.h.ledger.entries, step)
        else:
            possible = inquiry.alternatives(game.place())
        packet["过去有机会核实的问题（情况会变）"] = {
            str(i): [q.place, q.text] for i, q in enumerate(possible)}
        packet["独立复查"] = ("不论作不作决断，另填“复查”字段，用上列问题编号选一项最能推翻自己猜想的检验。"
                          "优先补上客人所说与现场之间的空白，已有可靠证据就换方向。没有合适的可为空。"
                          "不能把问题当作已知事实，处置时交代一个具体的人或地点，不借用读过的小说知识。")
    raw = game.broker.call("holmes.reflect",
        "作为福尔摩斯暂停片刻。根据记录独立提出解释，要能说明开场的反常处、人物与手段，"
        "并考虑一种别的可能。只使用亲眼见到的证据和经核实的证词，任何熟悉的小说情节都不可借用。"
        "如果证据相互印证，愿意承担责任，就用简明的两三句话说明谁怎样做、解释痕迹并明确采取什么处置，"
        "有迫在眉睫的风险就说明须保护谁或守住哪里。尚不够时只想一件可以查清的具体疑点，不预告答案。"
        '返回 {"决断":true或false,"依据":["两条以上取证记录的编号"],"陈述":"能决断时的结案原话，130字内",'
        '"待核":"不能决断时只写一句疑问，不引入新事实或嫌疑指控"}。',
        packet, accept=lambda r: isinstance(r.get("决断"), bool), temp=0.38, limit=2100)
    if not raw:
        return
    check = str(raw.get("复查"))
    if game.broker.schema >= 12:
        found = re.match(r"^(?:选)?(?:问题)?(?:编号)?\s*(\d+)(?:$|[^\d])", check)
        check = found.group(1) if found else ""
    if game.broker.reflective and check in {str(i) for i in range(len(possible))}:
        q = possible[int(check)]
        inquiry.hypothesis_test = (q, step + 4)
        game.log("revisit", "holmes", q.text, {"holmes"}, recalled=q.key, place=q.place)
    ids = raw.get("依据")
    cited = list(dict.fromkeys(str(i) for i in ids if str(i) in packet["取证记录"])) if isinstance(ids, list) else []
    claim = short(raw.get("陈述"), 240 if game.broker.unified else 160)
    context = str([game.h.opening, notes]) + (str(conversions) if conversions else "")
    game.log("reflect", "holmes", "复核手记", {"holmes"}, decide=raw["决断"], citations=cited)
    if not raw["决断"]:
        gap = short(raw.get("待核"), 60)
        if safe_thought(game.case, gap, context):
            game.h.see(game.clock(), "本人", "推测", gap)
        return
    if len(cited) < 2 or not claim:
        return
    if game.broker.unified:
        # Let the actor retract an unsupported detail *before* the first
        # reader with access to disposition categories sees any text.
        checked = check_account(game.broker, game.case, claim, packet["开场亲历"], notes, conversions)
        if not checked:
            game.log("defer", "holmes", "陈述未通过事实复核。", {"holmes"})
            return
        if checked != claim:
            game.log("retract", "holmes", "更正原陈述，重新提交。", {"holmes"})
        claim = checked
    if draft_issue(game.case, claim, context):
        return
    index = classify(game, claim, cited, notes, conversions)
    if index and game.supported(game.outcomes[int(index)]):
        if game.broker.schema >= 13 and not game.broker.unified:
            original = claim
            claim = check_account(game.broker, game.case, claim, packet["开场亲历"], notes, conversions)
            # An edit can remove the person or action that justified this choice.
            if claim and claim != original and classify(game, claim, cited, notes, conversions) != index:
                claim = ""
        if claim:
            return Action("solve", index, "将核实过的线索连成一份解释", text=claim)
    game.log("defer", "holmes", "尚无相合的证据与处置。", {"holmes"})


def classify(game, claim, cited, notes, conversions):
    # This non-acting reader sees neither correctness nor unlock requirements.
    # The result and labels are never returned to the actor or put into memory.
    choices = {str(i): v["label"] for i, v in enumerate(game.outcomes)}
    read = game.broker.call("review.intent",
        "根据侦探已经写完的陈述做严格语义分类。仅在所指的人或地点、关键手段、实际处置方向"
        "与一项候选实质相同且记录能支持陈述时返回该编号，允许措辞和行动细节不同。"
        "只提出怀疑、处置指向不明、推理牵强、没有相符项或捏造新物证一概填空。"
        "不能补全他没有说的细节，不要评价小说的标准答案。"
        '返回 {"匹配":"编号或空字符串","有依据":true或false}。',
        {"已经写成的陈述": claim, "引据": [notes[int(i)] for i in cited],
         "案卷": notes, "意图类别": choices,
         **({"证词的等值时长": conversions} if conversions else {})},
        accept=lambda r: str(r.get("匹配", "")) in {*choices, ""}, temp=0.0, limit=1600)
    index = str(read.get("匹配", "")) if read else ""
    return index if index in choices and read.get("有依据") is True else ""


def check_account(broker, case, claim, opening, notes, conversions, *, initial=False):
    """Review the detailed account separately from classifying the action.

    No answer label is included. A repair can retract details but cannot
    change the proposed disposition, add evidence or create a new witness.
    """
    source = {"开场": opening, "可核对材料": notes, "时间换算": conversions}
    text = claim
    for attempt in range(2):
        if not initial and attempt:
            source["核验标准"] = ("查明三件事。陈述里的实据是否能在笔记找到，提出的解释有没有合理依据，"
                              "建议是否仍对准前述人物或地点。只将捏造或矛盾的细节写进存疑片段。"
                              "明确标为猜测的合理解释不要求目击整个过程，提议采取的预防措施也无须已实施。"
                              "若修订后没有具体问题且保留原处置，填可用为true、存疑片段为空数组。")
        result = broker.call("review.account",
            "逐句检查这份结案陈述。只把给出的材料作为依据。区分观察、他人证词、合理推断与补写。"
            "辨认出某人也不代表知道其进出路线、工具归属和动作顺序。可供通行不等于有人经过，"
            "物件相似不等于物主已定。逐项找与比对结果相冲突或缺乏支持的细节。"
            "允许用多条独立材料提出有保留的解释、风险预测和防范建议。"
            "若为修订，还要检查是否偷换了原陈述中的对象、地点或处置意图。"
            '返回 {"可用":true或false,"存疑片段":["直接摘自待审陈述的原话"],"保留原处置":true或false}。',
            {**source, "待审陈述": text, "修订前": claim if attempt else ""},
            temp=0, limit=1800, accept=lambda r: isinstance(r.get("可用"), bool)
            and isinstance(r.get("存疑片段"), list))
        if not result:
            return ""
        flags = [s for s in result["存疑片段"] if isinstance(s, str) and s.strip() and s in text]
        # The window can be opened. A physical movement needs independent support.
        for clause in re.split("[，。；]", text):
            if re.search("翻窗|攀窗|窗.{0,5}(攀入|翻入|爬入|钻入|潜入)", clause) and not any(
                    re.search("翻窗|攀窗|窗.{0,5}(攀入|翻入|爬入|钻入|潜入)", n["text"])
                    for n in notes if n["kind"] == "证词"):
                flags.append(clause)
        if result["可用"] and not flags and not result["存疑片段"] and (
                not attempt or result.get("保留原处置") is True):
            return text
        if attempt or not flags:
            return ""
        extra = {} if initial else {"写法": (
            "原话被质疑时，只从可核对材料原文挑两个短细节，不添加任何程度词、频率或数值。"
            "第二句用‘我怀疑’或‘恐怕’引出风险假设，给出与之前相同的预防或核对建议。"
            "不要把建议写成事实。省略全部进出路线、时间推算、工具归属。不写材料编号和小标题。"
            "允许疑犯有别的解释。措辞像在同委托人交谈。")}
        if broker.unified:
            extra["修改次序"] = ("先保留原决定要核查的人、地点和行动。原先若断言某人有罪，"
                               "可以改成请同一人解释疑点。只引用与此有关的两件确切事实。"
                               "不要另起一个调查方向，无法支持就暂缓。")
        revised = broker.call("holmes.revise",
            "你是福尔摩斯。撤回有疑问的细节，尤其不要编出完整作案经过。保持原来的处置和对象，"
            "对委托人用两句话说清两条独立观察和一个可检验的解释。用推测语气，"
            "承认不知道的部分。不报编号。若没有把握，可以暂不结案。"
            '返回 {"陈述":"保留原处置的简短修订，120字内，或空字符串"}。',
            {**source, "先前的说法": claim, "缺乏充分根据的原句": list(dict.fromkeys(flags)), **extra},
            temp=0.25, accept=lambda r: isinstance(r.get("陈述"), str))
        text = short(revised.get("陈述"), 160) if revised else ""
        if (not text or draft_issue(case, text, str(source)) or novel_terms(text, str(source) + claim)
                or not initial and re.search("暂不结案|暂缓提交|无法下结论|不能定案|证据不足以", text)):
            return ""
    return ""


def publish_thought(game, a):
    """A rejected/ignored question never becomes dialogue, a fact or a witness memory."""
    current = game.detective.inquiry.current
    if not current:
        return
    q, suggestion, fresh = current
    followed = (a.kind, a.key) == (suggestion.kind, suggestion.key)
    game.log("attention", "holmes", q.text, {"holmes"}, source=q.source, offered=q.key,
             method=suggestion.key, followed=followed, fresh=fresh, route=list(q.way))
    d = game.detective.last_choice
    if not (fresh and followed and d and d.thought):
        return
    text = d.thought.strip("“”")
    sources = [game.h.opening, admissible_notes(game.notes), game.scene(), a.label]
    if not safe_thought(game.case, text, str(sources)) or resembles(text, a.text) > 0.55:
        return
    check = game.broker.call("review.question",
        "审查内心疑问是否完全立足于所给见闻。允许开放的疑问，拒绝暗示具体答案、人物罪责、"
        "未见的物证、未获知的地理关系、凭空增加的前提、重复即将说的话或给出行动指令。"
        '只返回 {"可用":true或false}。',
        {"见闻和眼前能做的事": sources, "疑问": text, "接下来打算说": a.text},
        temp=0.0, limit=1024, accept=lambda r: isinstance(r.get("可用"), bool))
    if check and check["可用"]:
        game.log("thought", "holmes", text, {"holmes"}, source=q.source)
        if game.broker.responsive:
            n = sum(e["kind"] == "thought" for e in game.events)
            intro = ("一个念头忽然闪过福尔摩斯的脑海。", "福尔摩斯暗忖，", "福尔摩斯转念一想，")
            game.tell("scene", intro[(n-1) % len(intro)] + text)
        else:
            game.tell("scene", "福尔摩斯心念一动。" + text)
