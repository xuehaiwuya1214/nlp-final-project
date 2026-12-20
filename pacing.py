"""Small, local decisions on when to stop talking and check something.

Only uses the detective's own actions, heard lines, known places and legal
options. No role profiles, unvisited locations or solution predicates.
"""
import re

from direction import resembles


def repeated(actor, line):
    # Match whole short instructions even if a new draft adds a polite prelude.
    def clauses(text):
        return [s for s in re.split(r"[。！？?!]+", text) if len(s) >= 10]
    for o in reversed(actor.obs[-14:]):
        if o.channel not in ("原话", "低语") or o.source != actor.name:
            continue
        if resembles(o.text, line) >= 0.65:
            return True
        if any(resembles(a, b) >= 0.82 for a in clauses(o.text) for b in clauses(line)):
            return True
    return False


def exhausted(text):
    return bool(re.search(r"记不(?:清|真|住)|记不得|想不起|没(?:留意|看清|看见过)|说不(?:清|准)|"
                          r"说不上|一无所知|我不(?:知道|晓得)|改日再|回头再|走远再|不便说|到此为止", text))


def alternatives(game, options, state, pending):
    """Avoid letting a generic speech option swallow a local investigation."""
    if pending:
        return options
    statements = [e for e in game.events if e["kind"] == "speech" and
                  "holmes" in e["to"] and e["at"] == game.h.loc and e["step"] == game.broker.tick - 1]
    fresh = [a for a in options if a.kind == "inspect" and a.key in game.book.tools]
    interviews = [a for a in options if a.kind == "ask" and not game.attempts[a.key]]
    recent = state.actions[-2:]
    ways = [a for a in options if a.kind == "move"]
    practical = [a for a in options if a.kind in ("inspect", "move", "solve", "read", "assign")]
    if game.broker.unified and ways and len(state.actions) >= 5:
        # A prolonged interview should invite a cross-check. Preserve all
        # direct requests and physical observations, but defer incidental
        # detail and general conversation until the next visit.
        focused = [a for a in options if a.kind in ("move", "read", "solve")
                   or a.kind in ("ask", "inspect") and a.key in game.book.tools and not game.attempts[a.key]]
        if focused:
            return focused
    if recent and recent[-1] in {"say", "ask"} and any(
            exhausted(e["text"]) for e in statements if e["who"] != "holmes") and practical:
        return practical
    if len(statements) >= 4 and fresh:
        # A long interview earns a chance to check a physical detail. A
        # different witness is still useful, as are urgent messages and exits.
        speakers = {e["who"] for e in statements}
        return practical + [a for a in interviews if a.target not in speakers]
    if recent == ["inspect", "inspect"] and interviews:
        return [a for a in options if a.kind in ("read", "solve", "ask", "move")]
    if fresh or interviews:
        # Free speech is still possible through the open-action path.
        return [a for a in options if a.kind != "say" and
                (not a.key.startswith("probe.") or not fresh)]
    if statements and ways and recent[-1:] == ["say"]:
        return practical
    if not statements and len(recent) == 2 and recent == ["inspect", "inspect"]:
        return [a for a in options if a.kind != "wait"] or options
    return options


def needs_verification(action):
    """High-risk presuppositions or invented field observations in a planned line."""
    return (action.kind == "say" or action.kind == "ask" and bool(re.search(
        r"我(?:看|瞧|听|发现|知道|注意|亲眼)|你(?:看|瞧)|您(?:方才|刚才|说过)|刚才说|"
        r"看来|证明|显然|一定|必定|肯定|共用|相通|隔壁|挖|藏着|出口|颜色|痕迹|沾着", action.text)))


def open_slot(state, pending):
    """After two conversations or one stalled attempt, use a concrete capability."""
    if pending:
        return True
    recent = state.actions[-2:]
    return not (state.stalled or (len(recent) == 2 and all(k in {"say", "ask"} for k in recent)))
