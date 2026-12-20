"""Repair a draft before speaking. A repair has no authority to execute a tool."""
from __future__ import annotations

import re

from direction import Action, novel_terms


# A name match cannot distinguish "twelve applicants" from "twelve hours".
# Require a number and its unit together in the permitted evidence.
QUANTITY = re.compile(r"(?:[一二三四五六七八九十百千万两零〇\d]+|半)个?"
                      r"(?:钟头|小时|分钟|时辰|先令|便士|英镑|金镑|英尺|英寸|英里|码|镑|磅|岁|点半|点钟|点|周年|个月|礼拜|星期)")


def duration_facts(statements):
    """Derive only unambiguous, same-statement, whole-hour day shifts."""
    names = ("零", "一", "二", "三", "四", "五", "六", "七", "八", "九", "十", "十一", "十二")
    hours = {s: i for i, s in enumerate(names)}
    hours["两"] = 2
    values = set()
    for statement in statements:
        match = re.search(r"上午([一二两三四五六七八九十]{1,2})点(?:钟)?(?:到|上工|开始)[，、至 ]*"
                          r"下午([一二两三四五六七八九十]{1,2})点(?:钟)?(?:走|下工|结束)", statement)
        if not match:
            continue
        start, end = (hours.get(v, -1) for v in match.groups())
        duration = end + 12 - start
        if 1 <= start <= 11 and 1 <= end <= 11 and 1 <= duration <= 12:
            values.add("由上述起止时刻可算出历时" + names[duration] + "个小时。")
    return sorted(values)


def clock_equivalents(rows):
    """Whole-hour clock conversions supported by one audited statement.

    No calendar assumptions, concatenation of statements or inference from
    the case book. AM and PM must be explicit in the witness's own words.
    """
    numbers = {n: i for i, n in enumerate(("零", "一", "二", "三", "四", "五",
                                        "六", "七", "八", "九", "十", "十一", "十二"))}
    numbers["两"] = 2
    result = []
    for row in rows:
        if row.channel != "证词":
            continue
        # A bounded interval can end at punctuation without the word "走".
        # Keep the older dialogue audit unchanged for historical recordings.
        interval = re.sub(r"(下午[一二两三四五六七八九十]{1,2}点钟?)(?=[，。；、]|$)",
                          r"\1结束", row.text)
        values = duration_facts([interval])
        if not values:
            continue
        result.extend(values)
        for ampm, hour in re.findall(r"(上午|下午)([一二两三四五六七八九十]{1,2})点(?!半|[零一二两三四五六七八九十])",
                                     row.text):
            if 0 < numbers.get(hour, -1) < 12:
                result.append(str(numbers[hour] + (12 if ampm == "下午" else 0)) + "点")
    return list(dict.fromkeys(result))


def unsupported_quantity(quote, sources):
    def norm(value):
        return value.replace("个", "").replace("钟头", "小时").replace("点钟", "点")
    known = {norm(s) for s in QUANTITY.findall(sources)}
    return any(s != "一点" and norm(s) not in known for s in QUANTITY.findall(quote))


def fresh_line(actor, line):
    """Drop a recycled sentence only when a full independent answer remains."""
    earlier = {s for o in actor.obs[-14:] if o.source == actor.name and o.channel in {"原话", "低语"}
               for s in re.split(r"(?<=[。！？])", o.text) if len(s) >= 7}
    parts = [s for s in re.split(r"(?<=[。！？])", line) if s]
    if len(parts) > 1 and parts[-1] in earlier and parts[-1].endswith("？"):
        return "".join(parts[:-1])
    return line


def draft_issue(case, line, context):
    """Closed-world checks for common presuppositions, including questions."""
    if unsupported_quantity(line, context):
        return "没有能印证数值与对应单位的记录。不要猜数额、时长和距离。"
    if case == "students":
        # S-081 to S-083. The order by height is different from the room order.
        for name, wrong in (("麦克拉伦", "一二两"), ("拉斯", "一三"), ("吉尔克里斯特", "二两三")):
            wrong_room = rf"第?[{wrong}](?:间|层|楼)"
            if re.search(name + r"(?:他|的|在|住|住在|是|那|占|占了){0,4}" + wrong_room +
                         "|" + wrong_room + r"(?:住的|住|是|那个|的|叫){0,4}" + name, line):
                return "请核对住所次序，不能从身高次序推断房号。没有把握时不要说房号。"
    if case == "hound":
        # H11-068, H13-104. No marital status is injected as a new clue.
        if "莱昂斯" in line and "寡妇" in line:
            return "没有可核实的婚姻状况，不能据此称呼。"
    return ""


def leading_question_issue(actor, question, line):
    """A proposed alternative does not give a witness a new memory."""
    if "还是" not in question or not re.search(r"[？?]", question):
        return ""
    options = re.findall(r"(?:是|还是)([^，。？！、?！]{5,28}?)(?=，?还是|[，。？！?])", question)
    if not options:
        return ""
    # Exclude the latest question and all other reported speech. A direct
    # recollection, including one from before the prologue, is admissible.
    independent = " ".join([*actor.opening, *actor.card["background"],
                            *(r["text"] for r in actor.personal.values()),
                            *(e.text for e in actor.ledger.entries if e.channel == "亲历")])
    for clause in re.findall(r"[^。！？?!；]+[。！？?!；]*", line):
        if re.search(r"不清楚|说不准|不敢|不能确定|没看清|记不|您说|你说|若是|[？?]", clause):
            continue
        for option in options:
            if option in clause and option not in independent:
                return "对方给出的选择并非你的亲历。只说自己记得的部分，不确定时不必二选一。"
    return ""


def trace_issue(case, actor, line):
    """Check claims about changed objects against this observer's own evidence.

    Questions and proposals can refer to an untested outcome. Describing a
    new sound as an observation, for example, needs an actual measurement.
    """
    seen = {e.material for e in actor.ledger.entries if e.channel == "亲历"}
    # R-036/063 distinguish the assistant and the man at the League.
    # R-151 places the bank on the block only after a walk around it.
    if case == "league":
        if re.search(r"(?:伙计|店员|学徒)(?:叫|是|名叫|姓|那位|名唤|的)?(?:邓肯·?)?罗斯|"
                     r"罗斯(?:先生)?(?:是|就是|这个|那位)?(?:您|你|我)?(?:家|当铺|店里)?的?(?:伙计|店员|学徒)", line):
            return "两位不同人物的身份混在了一起。只问在这件事上担任相应职务的人，不要猜他的姓名。"
        if re.search(r"银行|分行|金库|地库|银库", line):
            sources = actor.grounded({"足迹": actor.route})
            if not re.search(r"银行|分行|金库|地库|银库", sources):
                return "这里尚未获知这处场所。说出亲眼见过的地点就够了，不能预告相邻建筑。"
    # H03-007 records an approximate distance. Never replace it with
    # physical contact or imply that the prints were beside the body.
    if case == "hound" and actor.who == "mortimer" and re.search(
            r"(?:尸身|尸体|遗体).{0,5}(?:极近|很近|紧挨|紧靠|脚边|旁边)|紧挨着?(?:尸身|尸体|遗体)", line):
        return "距离与本人记录不合。照亲历的约数说，拿不准就保留，别改成近在咫尺。"
    # The embedded claim in "apart from X, what other ...?" survives a
    # question mark. Check it against personal evidence, ignoring a new
    # leading question or the actor's own supposition.
    if "除了" in line:
        independent = str([actor.card["background"], actor.opening,
                           [r["text"] for r in actor.personal.values()],
                           [e.text for e in actor.ledger.entries if e.material]])
        for match in re.finditer(r"除了([^，。？！、,?]{2,10}?)(?:以?外)?[，,]", line):
            premise = match[1]
            if (not re.search(r"^[我您你他她这那]|以往|眼下|今天|刚才", premise) and
                    premise not in independent and not any(premise[i:i + 2] in independent
                                                          for i in range(len(premise) - 1))):
                return "问题里预设了一项没有独立根据的事情。直接询问对方亲见的情形，不要沿用这个前提。"
    for sentence in re.findall(r"[^。！？?!；]+[。！？?!；]*", line):
        if re.search(r"[？?]|若是|若有|若真|假如|倘若|如果|是否|或许|可能|不知|据说|您说|你说", sentence):
            continue
        if case == "league" and re.search(r"声音|回声|回响|声响|敲起来|敲上去|听起来", sentence):
            if (re.search("空洞|空响|空荡|发空|空心|空落|空鼓|空旷", sentence)
                    and "slabs.hollow_sound" not in seen):
                return "并未亲耳听到这种空响。对方提出的查验还没实施，不能先报告结果。"
            if re.search(r"左移|右移|往左|往右|比方才|比左边|比右边|换了.{0,5}位置", sentence):
                return "没有先后移动位置并查验的记录，不可报告声音的变化。"
        if case == "hound" and "scent.right_stamp" in seen and re.search(
                r"(?:丢失|失踪|旧黑|那只|右脚).{0,6}(?:靴|鞋).{0,10}(?:仍|依然|至今|还).{0,4}(?:不明|不知|没找|未找|不见)", sentence):
            return "核对你自己最近找到的那只靴子，区别原来的失踪和如今的发现。"
    return ""


def live_issue(case, who, line, sources):
    """Some contradictions are easy to detect even if a fluent draft fools an audit."""
    if re.search(r"作为.{0,5}(?:模型|人工智能|AI)|系统提示|知识库|候选动作|材料编号|任务目标|记忆编号|\b[mr]\d+\b", line, re.I):
        return "只用本人的口吻答话。"
    for q in re.findall(r"[两二三四五六七八九十百千\d]+(?:名|个|位|组|把|支)(?:守卫|警员|伙计|巡警|警察|卫兵|枪|手下)", line):
        if q not in sources:
            return "没有依据说明具体人数或武器。不要猜测安排。"
    if case == "students":
        if who == "gilchrist" and re.search(
                r"(?:未曾|从未|没(?:有)?|绝无|不曾)[^。！？，?]{0,5}(?:进|入|去|躲|藏|踏)[^。！？，?]{0,6}(?:卧室|里间)(?![^。！]{0,10}[？?])", line):
            return "这句否定与本人经历相反。不愿说明可以保留，别无故否认本人已知的去向。"
        if who == "soames" and re.search("赴茶.{0,6}前.{0,15}坐|四点半.{0,16}坐|两条.{0,4}散在桌", line):
            return "不要把赴茶前与求助前混为一谈。逐项核对位置，只叙述你确定的那一项。"
        if re.search(r"红土|红泥|黄泥|黄土", line) and not re.search(r"红土|红泥|黄泥|黄土", sources):
            return "没有依据描述土的颜色，留待现场查验。"
    if case == "hound" and who == "henry" and re.search(
            r"(?:丢了|失踪|遗失|被偷|失窃)[^。！？?]{0,10}(?:靴|鞋)(?![^。！？?]{0,12}(?:另|剩))[^。！？?]{0,14}(?:留|带|在手|拿出)|脚伸进.{0,6}(?:看|瞧)", line):
        return "区分缺失和仍持有的物件，不要想象检查过程。"
    return ""


def grounded_clauses(line: str, context: str) -> str:
    """Return an intact, contiguous part of a draft that passes the name gate.

    Do not erase a name inside a proposition or splice the two sides of a
    deletion. The caller must still check meaning, gestures and evidence spans
    against the returned string, never against the original draft.
    """
    if not novel_terms(line, context):
        return line
    kept = []
    for sentence in re.split(r"(?<=[。！？?!])", line.strip()):
        if not sentence:
            continue
        if novel_terms(sentence, context):
            if kept:
                break
            # A self-introduction may be joined to a question by a comma.
            # Keep the assertion only when the speaker actually identified
            # someone. A conditional, vocative or request is not an answer.
            first = re.split(r"[，,；;]|——", sentence, maxsplit=1)[0]
            if (first != sentence and re.fullmatch(r"(?:我(?:们)?(?:是|姓|叫)|这位是)[一-鿿·]{1,18}", first)
                    and not novel_terms(first, context)):
                return first + "。"
            continue
        if not kept and re.match(r"(?:所以|否则|因此|于是|才会|那么|不然|为此|因而)", sentence):
            continue
        kept.append(sentence)
    candidate = "".join(kept).strip()
    if novel_terms(candidate, context) or candidate.count("“") != candidate.count("”"):
        return ""
    return candidate


def repair_action(game, action: Action) -> Action | None:
    """Salvage a grounded response or try one fresh utterance, never an action.

    A free-form label can contain the rejected draft itself. Only Holmes's own
    observations and the current scene ground a correction. The original tool,
    including any implicit physical request, must be selected again explicitly.
    """
    if action.kind not in ("ask", "say") or not action.text.strip():
        return None
    target = action.target
    if (action.private and not target) or (target and target not in game.present(game.h.loc) - {"holmes"}):
        return None
    scene = game.scene()
    context = game.h.grounded(scene)
    addressee = game.name(target) if target else "在场的人"
    last = next((o.text for o in reversed(game.h.obs)
                 if o.channel in ("原话", "低语") and o.source == addressee), "")
    line = grounded_clauses(action.text, context)
    if draft_issue(game.case, line, context) or game.broker.unified and trace_issue(game.case, game.h, line):
        line = ""
    if not line and game.broker.live:
        # Do not prompt with the unsupported draft, its label, or private
        # hypotheses that might smuggle its presuppositions back in.
        packet = {"身份": game.h.name, "眼下": scene, "对方": addressee, "对方上次说": last,
                  "开场": game.h.opening,
                  "亲闻": [r for r in game.h.retrieve(last) if r["channel"] not in ("推测", "推断")]}
        raw = game.broker.call("holmes.repair",
            "你是福尔摩斯。刚才的想法缺乏根据，尚未说出口。只依据亲闻，回应对方或问一句具体的澄清问题。"
            "不虚构事实，不替人行动，不要求实物操作，不提交结论。无话可说时留空。"
            '返回 {"原话":"一句直接引语，80字内，不含人名标签和引号"}。', packet,
            temp=0.3, accept=lambda r: isinstance(r.get("原话"), str))
        line = raw["原话"].strip().strip("“”\"") if raw else ""
        if len(line) > 80:
            return None
    if (not line or novel_terms(line, context) or draft_issue(game.case, line, context)
            or game.broker.unified and trace_issue(game.case, game.h, line)):
        return None
    reason, _ = game.h.check_speech(scene, last, line, "", list(game.h.personal))
    if reason:
        return None
    return Action("say", "say", "向" + addressee + "发言", target, line, action.private)
