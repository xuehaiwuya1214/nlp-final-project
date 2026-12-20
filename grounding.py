"""Repair a draft before speaking. A repair has no authority to execute a tool."""
from __future__ import annotations

import re

from direction import Action, novel_terms


# A name match cannot distinguish "twelve applicants" from "twelve hours".
# Require a number and its unit together in the permitted evidence.
QUANTITY = re.compile(r"(?:[一二三四五六七八九十百千万两零〇\d]+|半)个?"
                      r"(?:钟头|小时|分钟|时辰|先令|便士|英镑|金镑|英尺|英寸|英里|码|镑|磅|岁|点半|点钟|点|周年|个月|礼拜|星期)")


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
    if draft_issue(game.case, line, context):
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
    if not line or novel_terms(line, context) or draft_issue(game.case, line, context):
        return None
    reason, _ = game.h.check_speech(scene, last, line, "", list(game.h.personal))
    if reason:
        return None
    return Action("say", "say", "向" + addressee + "发言", target, line, action.private)
