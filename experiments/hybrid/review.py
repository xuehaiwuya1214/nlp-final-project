"""Balanced comparisons from unchanged source transcripts. No judging without --online."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from itertools import permutations
import random
import time

from experiments.judge import JUDGE_SYSTEM, check_response
from experiments.study.common import (
    CASES,
    REPEATS,
    SCRIPT,
    UTTERANCES,
    count,
    digest,
    judge_info,
    read,
    require,
    roles,
    save,
)
from experiments.study.review import inputs, rubric, verify
from experiments.study.windows import reading, prefix, dialogue
from experiments.tempo.protocol import PUBLIC as ARCHIVE, opening
from model import BudgetError, ModelError, JUDGE, totals
from .generate import ARMS, LEDGER, ROOT, connect, identity

VIEWS = ("steps", "length", "turns", "volume")


def baseline(case, rep):
    return read(ARCHIVE / "blocks" / f"{case}{rep}.json")


def window(case, rep, horizon, prop, original):
    runs = {a: original["runs"][a] for a in ARMS[:-1]}
    runs["hybrid"] = prop
    data = opening(case)
    require(prop["kernel"] == identity(), "new kernel differs from the one tested")
    for arm, row in runs.items():
        require(
            row["input"] == digest(data)
            and row["arm"] == arm
            and row["thinking"] is True
            and row["case"] == case
            and row["replicate"] == rep,
            "unmatched generation",
        )
    rows = {a: run["rows"] + run.get("tail", []) for a, run in runs.items()}
    if horizon:
        for a, rr in rows.items():
            require(rr[-1]["step"] >= horizon, "missing complete step in " + a)
        rows = {a: [r for r in rr if r["step"] <= horizon] for a, rr in rows.items()}
    else:
        require(all(v["ready"] for v in runs.values()), "unfinished reading window")
        rows = {a: run["rows"] for a, run in runs.items()}
    scripts = {a: reading(rr) for a, rr in rows.items()}
    quotes = {a: dialogue(rr, roles(data), a) for a, rr in rows.items()}
    characters = min(SCRIPT, *(sum(map(count, r)) for r in scripts.values()))
    turns = min(UTTERANCES, *map(len, quotes.values()))
    volume = min(450, *(sum(map(count, r)) for r in quotes.values()))
    return {
        "steps": scripts,
        "length": {a: prefix(r, characters) for a, r in scripts.items()},
        "turns": {a: r[:turns] for a, r in quotes.items()},
        "volume": {a: prefix(r, volume) for a, r in quotes.items()},
    }


def tasks(case, rep, horizon, views, prop, original):
    materials = window(case, rep, horizon, prop, original)
    context = judge_info(opening(case))
    known = {v["input_sha256"]: v for v in original["reviews"].values()}
    for view in views:
        samples = materials[view]
        require(view != "steps" or horizon, "steps requires an action horizon")
        track = (
            "script" if view in ("steps", "length") else ("dialogue" if view == "turns" else "volume")
        )
        require(min(map(len, samples.values())) >= 2, "insufficient material for " + view)
        for order in permutations(ARMS, 2):
            _, pkg, meta = inputs(case, rep, context, samples, track, order)
            name = f"{case}{rep}/{view}{horizon}_{order[0]}_{order[1]}"
            old = known.get(meta["input_sha256"])
            if old and not all(old[k] == v for k, v in meta.items()):
                old = None
            yield name, pkg, meta, old


def score(caller, job):
    name, pkg, meta, old = job
    dest = ROOT / "reviews" / (name + ".json")
    if dest.is_file():
        return verify(read(dest), pkg, meta)
    if old is not None:
        row = dict(verify(old, pkg, meta), reused=True)
        save(dest, row)
        return row
    if caller is None:
        return None
    tag = "review/" + name + "/"
    previous = totals(LEDGER, tag)["calls"]
    for i in range(4):
        try:
            output = caller(
                JUDGE_SYSTEM,
                pkg,
                tag + str(previous + i),
                model=JUDGE,
                temp=0.1,
                thinking=False,
                limit=2600 + 800 * min(3, previous + i),
            )
            check_response(output, pkg, rubric(meta["track"]))
            break
        except BudgetError:
            raise
        except (ModelError, ValueError) as e:
            if i == 3 or str(e).startswith(("http_4", "size_limit")):
                raise
            time.sleep(0.8)
    row = verify(dict(meta, usage=totals(LEDGER, tag), scores=output, reused=False), pkg, meta)
    save(dest, row)
    return row


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cap", type=float, default=0)
    p.add_argument("--online", action="store_true")
    p.add_argument("--cases", nargs="+", choices=CASES, default=CASES)
    p.add_argument("--rep", nargs="+", type=int, choices=REPEATS, default=[1])
    p.add_argument("--views", nargs="+", choices=VIEWS, default=["steps", "turns"])
    p.add_argument("--horizon", type=int, required=True, choices=range(41))
    p.add_argument("--jobs", type=int, default=3, choices=range(1, 7))
    args = p.parse_args()
    jobs = []
    for rep in dict.fromkeys(args.rep):
        for case in dict.fromkeys(args.cases):
            doc = read(ROOT / f"{case}{rep}" / ("trace.json" if args.horizon else "window.json"))
            jobs.extend(
                tasks(case, rep, args.horizon, dict.fromkeys(args.views), doc, baseline(case, rep))
            )
    random.Random(61704).shuffle(jobs)
    caller = connect(args.cap) if args.online else None
    pending, done = [], 0
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        work = {pool.submit(score, caller, job): job for job in jobs}
        for f in as_completed(work):
            try:
                done += int(f.result() is not None)
            except BudgetError:
                pending.append(work[f])
            if done and done % 6 == 0:
                print(done, "/", len(jobs), flush=True)
    # Reservations from concurrent jobs may already have been released.
    for job in pending:
        try:
            done += int(score(caller, job) is not None)
        except BudgetError:
            break
    print("Complete reviews", done, "/", len(jobs), totals(LEDGER) if caller else "offline")
    if done != len(jobs):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
