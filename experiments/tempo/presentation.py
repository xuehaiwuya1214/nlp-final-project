"""A symmetric rendering control. No engine, deliberation, or hidden state access."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import random
import re

from experiments.study.common import digest, judge_info, read, require
from experiments.study.review import inputs, verify
from .narrate import CHECK, WRITER, render, rewrite, slots
from .protocol import ROOT, BLOCKS, client, opening
from .review import perform


def guarded(doc, sample):
    """Apply exactly the same filter to both sources, including rejected proposals."""
    original, _, available = slots(doc)
    require(sample["source"] == digest([WRITER, CHECK, original, available]), "rewritten input")
    require(sample["eligible"] == len(available), "different edit opportunities")
    edits = sample["edits"]
    render(doc, edits)
    bad = {
        k
        for k, out in edits.items()
        if "动身前往" in "".join(available[k])
        and re.search(r"抵达|来到|到了|已至|走到|进入|踏进|赶到|回到|迈进|步入|到达|跨进|抵了", out)
    }
    approved = {k: v for k, v in edits.items() if k not in bad}
    text = render(doc, approved, mark_cuts=True)
    return text, dict(
        accepted=len(approved),
        rejected=sorted(bad),
        cuts=len(text) - len(render(doc, approved)),
        sha256=digest(text),
    )


def tasks(case, rep, runs, previous, newer):
    # 'plain' and 'joint' are labels used by the evaluator only.
    texts = {
        "plain": guarded(runs["final"], previous)[0],
        "joint": guarded(runs["coupled"], newer)[0],
        "final": slots(runs["final"])[0],
    }
    context = judge_info(opening(case))
    for other in ("joint", "final"):
        for order in (("plain", other), (other, "plain")):
            name, pkg, meta = inputs(case, rep, context, texts, "script", order)
            yield "symmetric/" + name, pkg, meta


def export(case, rep, runs, newer):
    previous = read(ROOT / "binding_control" / f"{case}{rep}" / "reader.json")
    reviews = {
        k: read(ROOT / "reviews" / (k + ".json")) for k, *_ in tasks(case, rep, runs, previous, newer)
    }
    return dict(sample=previous, reviews=reviews)


def audit(case, rep, runs, obj, newer):
    previous = obj["sample"]
    jobs = list(tasks(case, rep, runs, previous, newer))
    require(set(obj["reviews"]) == {k for k, *_ in jobs}, "incomplete render control")
    stats = dict(
        case=case,
        replicate=rep,
        final=guarded(runs["final"], previous)[1],
        coupled=guarded(runs["coupled"], newer)[1],
    )
    return stats, [verify(obj["reviews"][k], pkg, meta) for k, pkg, meta in jobs]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--online", action="store_true")
    p.add_argument("--judge", action="store_true")
    args = p.parse_args()
    caller = client(args.online)
    jobs = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        initial = {(c, i): pool.submit(rewrite, caller, c, i, "final") for c, i in BLOCKS}
        for (case, rep), task in initial.items():
            older = task.result()
            if older is None:
                continue
            runs = {a: read(ROOT / a / f"{case}{rep}" / "window.json") for a in ("coupled", "final")}
            newer = rewrite(None, case, rep)
            print(
                case,
                rep,
                "accepted",
                guarded(runs["final"], older)[1]["accepted"],
                guarded(runs["coupled"], newer)[1]["accepted"],
                flush=True,
            )
            jobs.extend(tasks(case, rep, runs, older, newer))
        if args.judge:
            require(len(jobs) == 4 * len(BLOCKS), "missing outputs")
            random.Random(8281).shuffle(jobs)
            fs = [pool.submit(perform, caller, j) for j in jobs]
            print(sum(f.result() is not None for f in fs), "reviews")


if __name__ == "__main__":
    main()
