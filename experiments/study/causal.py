"""Local interventions on provenance and on committed physical operations.

The tests never add model scores. A receipt is a specific observed effect.
No counterfactual trajectory is extended past the altered transaction.
"""

from __future__ import annotations

import argparse
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from unittest.mock import patch

from .common import CASES, OUTPUT, ROOT, REPEATS, digest, read, require, sample, save
from .native import make_game, native_setup

EFFECT = {
    "proofs": "proofs.relocked",
    "practice": "practice.shown_spikes",
    "borrow": "borrow.pencil_lent",
    "compare": "compare.pencil_lent",
    "slabs": "slabs.entry",
    "owner": "owner.left_stamp",
    "show_notice": "notice.dissolution",
    "directions": "directions.answer_door",
}


def infer(case, key, replace_by_speech):
    from live import LiveGame

    def unavailable(*args, **kw):
        raise AssertionError("ledger check must not make an external call")

    g = LiveGame(case, ask=unavailable)
    for n, part in enumerate(g.book.world["requires"][key]):
        item = g.book.materials[part]
        event = f"probe{n}"
        if part == replace_by_speech:
            g.h.ledger.speech(event, "watson", {"holmes", "watson"}, item["text"])
        else:
            g.h.ledger.witness(event, part, {"holmes"}, item["mode"])
    contents = [e.text for e in g.h.ledger.entries]
    offered = any(a.key == "deduce." + key for a in g.available())
    before = key in g.flags.get("inferences", ())
    try:
        g.compare(key)
    except ValueError as exc:
        require("亲眼" in str(exc), "unexpected reason for denial")
    after = key in g.flags.get("inferences", ())
    return dict(text=digest(contents), offered=offered, before=before, after=after)


def substitution():
    """Exhaust all single-premise channel substitutions in the data."""
    from casebook import CaseBook

    pairs = []
    for c in CASES:
        for key, parts in CaseBook(c).world["requires"].items():
            for part in parts:
                seen = infer(c, key, None)
                said = infer(c, key, part)
                require(seen["text"] == said["text"], "wording changed")
                passed = (
                    seen["offered"]
                    and not said["offered"]
                    and not seen["before"]
                    and not said["before"]
                    and seen["after"]
                    and not said["after"]
                )
                pairs.append(
                    dict(case=c, relation=key, switched=part, seen=seen, said=said, passed=passed)
                )
    return pairs


def transactions(cls, batch, case):
    """Replay the actual physical replies, withdrawing consent in a local fork."""
    folder = ROOT / batch / "final" / case
    trace = read(folder / "trace.json")
    tape = read(folder / "tape.json")
    g = make_game(cls, "final", sample(case), None, "offline")
    g.broker.tape = tape["calls"]
    g.broker.output.update(tape["calls"])
    trials = []
    original = cls.cooperate

    def intervene(game, topic, who, intent, event):
        part = EFFECT.get(topic)
        if not part or part in game.known():
            return original(game, topic, who, intent, event)
        require(who == event["who"] and "holmes" in event["to"], "unexpected recipient")
        copy = deepcopy(game, {id(game.broker): game.broker})
        counts = game.broker.counts.copy()
        original(copy, topic, who, replace(intent, consent=False), event)
        require(counts == game.broker.counts, "altered branch consumed another model output")
        original(game, topic, who, intent, event)
        trials.append(
            dict(
                case=case,
                batch=batch,
                step=event["step"],
                event=event["id"],
                actor=who,
                source=event["source_call"],
                target=part,
                accepted=bool(intent.consent and intent.verb == "reply"),
                observed=part in game.known(),
                withdrawn=part in copy.known(),
            )
        )

    with patch.object(cls, "cooperate", intervene):
        for _ in range(tape["steps"]):
            g.step()
    require(trace["rows"] == g.stage and tape["steps"] == trace["units"], "replay changed the story")
    require(sum(g.broker.counts.values()) == len(tape["calls"]), "replay calls diverged")
    return trials


def public_line(trace, item):
    """A single step can include a refusal and a later agreement by the same character."""
    matches = [
        v
        for v in trace["proof"]["voices"]
        if v["event"] == item["event"]
        and v["call"] == item["source"]
        and v["actor"] == item["actor"]
        and v["step"] == item["step"]
    ]
    require(len(matches) == 1, "reply not found")
    lines = [
        r["text"]
        for r in trace["rows"]
        if r["step"] == item["step"]
        and r["kind"] == "dialogue"
        and digest(r["text"].partition("“")[2].rpartition("”")[0]) == matches[0]["digest"]
    ]
    require(len(lines) == 1, "reply text could not be matched to one displayed line")
    return lines[0]


def summarize(pairs, trials):
    return dict(
        relations=len({(p["case"], p["relation"]) for p in pairs}),
        pairs=len(pairs),
        matched=sum(p["passed"] for p in pairs),
        requests=len(trials),
        accepted=sum(t["accepted"] for t in trials),
        committed=sum(t["observed"] for t in trials),
        without_permission=sum(t["observed"] and not t["accepted"] for t in trials),
        withdrawn=sum(t["withdrawn"] for t in trials if t["observed"]),
        by_effect=dict(Counter(t["target"] for t in trials if t["observed"])),
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--ledger", action="store_true", help="Run only the provenance pairs, do not publish")
    args = p.parse_args()
    pairs = substitution()
    trials = []
    if not args.ledger:
        cls = native_setup("final")
        for r in REPEATS:
            for c in CASES:
                rows = transactions(cls, f"series{r}", c)
                print(c, r, len(rows), flush=True)
                trials += rows
    summary = summarize(pairs, trials)
    print(summary)
    if not args.ledger:
        save(OUTPUT / "causal.json", dict(summary=summary, channels=pairs, operations=trials))


if __name__ == "__main__":
    main()
