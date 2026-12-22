"""Paired, offline replay of travel decisions in the immediate predecessor.

Keep the archived state, chosen question and first hop fixed. Change only
the list of exits seen by the execution module. Do not simulate a later
future from the alternative first hop or count it as a solved task.
"""

from __future__ import annotations

import argparse
import copy
from types import SimpleNamespace
from unittest.mock import patch

from .common import BASE, CASES, LIVE, OUTPUT, REPEATS, ROOT, digest, read, require, sample, save
from .native import make_game, native_setup


def replay(cls, batch, case):
    from commitment import FieldPlan
    from itinerary import Itinerary

    if batch == "pilot":
        ref = read(BASE / "runs" / "fieldtest" / "d34bd17e" / (case + ".json"))
        calls, events = ref["calls"], ref["events"]
        n = len(ref["turns"])
        source = None
    else:
        folder = ROOT / batch / "live" / case
        source = read(folder / "trace.json")
        require(source["complete"] and source["kernel"] == LIVE, "wrong runtime")
        calls = read(folder / "tape.json")["calls"]
        events = read(folder / "private.json")["events"]
        n = source["units"]
    g = make_game(cls, "live", sample(case), None, "offline")
    g.broker.tape = calls
    g.broker.output.update(calls)
    detect, choose, attempt = cls.detect, FieldPlan.select, FieldPlan.attempt
    rows = []
    full, pruned = [], []

    def observe_full(game, options):
        full[:] = [a for a in options if a.kind != "solve"]
        return detect(game, options)

    def observe_shortlist(plan, detective, scene, options, brief, remaining, step):
        pruned[:] = options
        return attempt(plan, detective, scene, options, brief, remaining, step)

    def observe_goal(plan, detective, scene, brief, remaining, step):
        choose(plan, detective, scene, brief, remaining, step)
        if not plan.active:
            return
        q = plan.active.question
        start = scene["地点"]
        route = detective.inquiry.walk(start, q.place)
        if q.place == start:
            return
        require(route, "unreachable goal in original")
        expected = next((a.key for a in full if a.kind == "move" and a.label == "去" + route[0]), "")
        require(expected, "first hop illegal, count separately")

        # There is no model, answer key, global map or actor to query here.
        def replay_hop(options, *, original):
            agent = SimpleNamespace(inquiry=copy.copy(detective.inquiry))
            if original:
                # Use the unpatched historical executor. The intention has
                # already been selected, so this call cannot choose a new one.
                pick = attempt(copy.deepcopy(plan), agent, scene, tuple(options), brief, remaining, step)
            else:
                new = Itinerary()
                new.active = copy.deepcopy(plan.active)
                new.started = step
                pick = new.attempt(agent, scene, tuple(options), brief, remaining, step)
            return pick.key if pick else ""

        old_short = replay_hop(pruned, original=True)
        old_full = replay_hop(full, original=True)
        new_short = replay_hop(pruned, original=False)
        new_full = replay_hop(full, original=False)
        require((old_short, old_full) == (new_short, new_full), "change beyond exit filtering")
        rows.append(
            dict(
                step=step,
                start=start,
                destination=q.place,
                intention=q.key,
                route=list(route),
                first=expected,
                offered=any(a.key == expected and a.kind == "move" for a in pruned),
                old_short=old_short,
                old_full=old_full,
                new_short=new_short,
                fixed=new_full,
            )
        )

    with (
        patch.object(cls, "detect", observe_full),
        patch.object(FieldPlan, "select", observe_goal),
        patch.object(FieldPlan, "attempt", observe_shortlist),
    ):
        for _ in range(n):
            g.step()
    require(len(calls) == sum(g.broker.counts.values()), "call divergence")
    if source:
        require(g.stage == source["rows"], "stage divergence")

    def actions(events):
        return {e["step"]: e["action"] for e in events if e["kind"] == "act"}

    factual = actions(events)
    require(actions(g.events) == factual and len(factual) == n, "replay divergence")
    for row in rows:
        row.update(actual=factual[row["step"]])
    return dict(batch=batch, case=case, steps=n, calls=len(calls), actions=digest(factual), choices=rows)


def summarize(rows):
    result = {}
    for pilot in (False, True):
        scenarios = [r for r in rows if (r["batch"] == "pilot") == pilot]
        items = [item for r in scenarios for item in r["choices"]]
        result["development" if pilot else "evaluation"] = {
            "runs": len(scenarios),
            "steps": sum(r["steps"] for r in scenarios),
            "choices": len(items),
            "blocked": sum(not v["offered"] for v in items),
            "before": sum(v["actual"] == v["first"] for v in items),
            "after": sum(v["fixed"] == v["first"] for v in items),
        }
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--trial", action="store_true", help="Preview first replicate without publishing")
    args = p.parse_args()
    cls = native_setup("live")
    rows = []
    available = [(BASE / "runs" / "fieldtest" / "d34bd17e" / (c + ".json")).exists() for c in CASES]
    require(not any(available) or all(available), "incomplete optional pilot")
    pilot = ["pilot"] if all(available) else []
    for batch in pilot + [f"series{i}" for i in ((1,) if args.trial else REPEATS)]:
        for c in CASES:
            row = replay(cls, batch, c)
            rows.append(row)
            print(batch, c, len(row["choices"]), "matched actions", row["steps"], flush=True)
    summary = summarize(rows)
    print(summary)
    if not args.trial:
        save(OUTPUT / "travel.json", dict(runtime=LIVE, summary=summary, trials=rows))


if __name__ == "__main__":
    main()
