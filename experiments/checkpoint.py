"""Final checks on frozen actions, without rewriting the primary comparisons."""
import argparse
from concurrent.futures import ThreadPoolExecutor

from agents import KERNELS
from casebook import CASES, read_json
from engine import Game, RECORDINGS
from experiments.archive import require
from experiments.baker import save
from experiments.judge import fingerprint
from experiments.longform import OUT, replay, script, SCHEMA
from grounding import clock_equivalents, draft_issue
from model import BASE, Client
from reflection import admissible_notes

FIELD = ("return1", "return2", "return3")


def source(name, case, raw):
    root = BASE / "runs" / name / "baker" / case
    return read_json(root / "tape.json" if raw else RECORDINGS / name / f"{case}.json")


def clock_audit(raw=False):
    """Replay the identical claim against the notes available *at that step*."""
    result = dict(claims=0, blocked_before=0, blocked_after=0, changes=[])
    for name in (*SCHEMA, "stage06", *FIELD):
        for case in CASES:
            tape = source(name, case, raw)
            game = Game(case, recording=tape)
            for step in range(1, tape["steps"]+1):
                proposal = tape["calls"].get(f"{step}.holmes.reflect.1")
                if proposal and proposal.get("决断") is True:
                    claim = proposal.get("陈述", "")
                    if not isinstance(claim, str):
                        claim = ""
                    notes = admissible_notes(game.notes)
                    context = str([game.h.opening, notes])
                    conversions = clock_equivalents(game.h.ledger.entries)
                    before = draft_issue(case, claim, context)
                    after = draft_issue(case, claim, context + str(conversions))
                    result["claims"] += 1
                    result["blocked_before"] += bool(before)
                    result["blocked_after"] += bool(after)
                    if before and not after:
                        result["changes"].append(dict(run=name, case=case, step=step,
                            conversions=conversions, statement=fingerprint(claim)))
                game.step()
    return result


def probe(tape, *, export):
    require(tape["schema"] == 11 and (tape["steps"] <= 26), "unexpected test")
    g, row = replay(tape, truncated=True)
    require(g.done or g.turns == 26, "incomplete cold start")
    c = tape["case"]
    doc = OUT / "stage06" / (c+".md")
    if export:
        directory = BASE / "runs" / "stage06" / "baker" / c
        require(fingerprint(read_json(directory / "trace.json")["events"]) == row["event_sha256"], "trace mismatch")
        save(RECORDINGS / "stage06" / (c+".json"), tape)
        doc.parent.mkdir(exist_ok=True, parents=True)
        doc.write_text(script(g), encoding="utf-8")
    require(doc.read_text(encoding="utf-8") == script(g), "cold-start text changed")
    return row


def one_step(name, case, client=None):
    """Branch only at the last action of a 40-step run; all nine are accounted for."""
    tape = source(name, case, bool(client))
    control, row = replay(tape)
    dest = OUT / "last_action" / f"{name}-{case}.json"
    if row["steps"] < 40:
        require(control.done, "original run was not finished")
        return dict(skipped=True, result=row["result"], step=row["steps"])
    g = Game(case, recording=tape)
    for _ in range(39):
        g.step()
    require(not g.done and g.broker.schema == 11, "wrong prefix")
    digest = fingerprint([g.events, g.notes, g.story])
    g.replaying = False
    g.broker.schema = KERNELS["closing"]
    g.broker.strict = True
    g.broker.tag = f"closing/{name}/{case}"
    length = len(g.story)
    n = sum(g.broker.counts.values())
    if client and not dest.exists():
        g.broker.tape = None
        g.broker.client = client
        g.step()
        item = dict(schema=g.broker.schema, before=digest, calls=g.broker.output, script=g.story[length:],
                    after=fingerprint(g.events), result=g.outcome)
        save(dest, item)
    else:
        item = read_json(dest)
        require(item["schema"] == g.broker.schema and item["before"] == digest, "bad checkpoint")
        g.broker.tape = item["calls"]
        g.step()
    require(g.turns == 40 and sum(g.broker.counts.values()) - n == len(item["calls"]), "bad last action")
    require(fingerprint(g.events) == item["after"] and item["script"] == g.story[length:] and
            item["result"] == g.outcome, "last action diverged")
    print(name, case, g.outcome or "调查中", flush=True)
    return dict(skipped=False, original=row["result"], correct=g.solved,
                result=g.outcome or "调查中", checked="40.holmes.reflect.1" in item["calls"])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--online", action="store_true")
    p.add_argument("--export", action="store_true")
    p.add_argument("--cap", type=float, default=39.5)
    args = p.parse_args()
    client = Client(args.cap) if args.online else None
    jobs = [(name, case) for name in FIELD for case in CASES]
    with ThreadPoolExecutor(max_workers=5) as pool:
        checks = list(pool.map(lambda t: one_step(*t, client=client), jobs))
    if client:
        return
    audit = clock_audit(args.export)
    fresh = {c: probe(source("stage06", c, args.export), export=args.export) for c in CASES}
    data = dict(clock=audit, cold=fresh, last_action=dict(zip(("-".join(t) for t in jobs), checks)))
    dest = OUT / "checks.json"
    if args.export:
        save(dest, data)
    require(read_json(dest) == data, "audit changed")
    print(audit)


if __name__ == "__main__":
    main()
