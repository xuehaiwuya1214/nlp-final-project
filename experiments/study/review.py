"""Blind all-pairs, reversed-order review. Default mode has no model calls."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from itertools import combinations
import random
import time

from experiments.judge import JUDGE_SYSTEM, packet, check_response
from model import BudgetError, JUDGE, ModelError
from .common import (
    ARMS,
    CAP,
    CASES,
    REPEATS,
    ROOT,
    client,
    cost,
    digest,
    judge_info,
    read,
    require,
    roles,
    sample,
    save,
    count,
)
from .windows import block, dialogue, prefix

CONTROL = "final"


def windows_for(case, replicate):
    case_data = sample(case)
    all_traces = {}
    for a in ARMS:
        folder = ROOT / f"series{replicate}" / a / case
        window = read(folder / "window.json")
        require(
            window["input"] == digest(case_data)
            and window["thinking"] is True
            and window["case"] == case
            and window["arm"] == a
            and window["batch"] == f"series{replicate}",
            "input mismatch",
        )
        require(window["ready"] or window.get("complete"), "unfinished early stop")
        trace = read(folder / "trace.json")
        require(window["rows"] == trace["rows"][: len(window["rows"])], "invalid prefix")
        require(trace["kernel"] == window["kernel"], "mixed kernels")
        all_traces[a] = window
    return case_data, all_traces


def materials(data, traces):
    main = block(data, traces)
    # Secondary check only. Fix speech volume instead of number of turns.
    # Do not split an utterance, search for a favorable scene or change scores.
    if "dialogue" in main:
        quotes = {a: dialogue(t["rows"], roles(data), a) for a, t in traces.items()}
        target = min(450, *(sum(map(count, q)) for q in quotes.values()))
        candidate = {a: prefix(q, target) for a, q in quotes.items()}
        if min(map(len, candidate.values())) >= 2:
            main["volume"] = candidate
    return main


def rubric(track):
    return "dialogue" if track == "volume" else track


def orders(track):
    for left, right in combinations(ARMS, 2):
        if track == "volume" and CONTROL not in (left, right):
            continue
        yield (left, right)
        yield (right, left)


def inputs(case, replicate, context, texts, track, order):
    name = f"{case}{replicate}/{track}_{order[0]}_{order[1]}"
    pkg = packet(context, texts, rubric(track), order)
    require(not any(a in pkg for a in ARMS), "arm leaked")
    meta = dict(
        case=case,
        replicate=replicate,
        track=track,
        order=list(order),
        input_sha256=digest([JUDGE_SYSTEM, pkg]),
        model=JUDGE,
    )
    return name, pkg, meta


def verify(row, pkg, meta):
    require(all(row[k] == v for k, v in meta.items()), "changed review input")
    check_response(row["scores"], pkg, rubric(row["track"]))
    require(row["usage"]["ok"] >= 1 and row["usage"]["output"] > 0, "no model usage")
    require(row["usage"]["models"] == [JUDGE], "unexpected judge model")
    return row


def perform(caller, task):
    name, pkg, meta = task
    file = ROOT / "reviews" / (name + ".json")
    tag = "reviews/" + name + "/"
    if file.exists():
        return verify(read(file), pkg, meta)
    if caller is None:
        raise FileNotFoundError(name)
    # A failed task may be resumed in another process. Its earlier attempts
    # still count toward both the usage meter and the reported retry count.
    previous = cost(tag)["calls"]
    failures = ["no valid record before resume"] * previous
    for trial in range(4):
        try:
            response = caller(
                JUDGE_SYSTEM,
                pkg,
                tag + str(previous + trial),
                temp=0.1,
                model=JUDGE,
                thinking=False,
                limit=2600 + 800 * min(3, previous + trial),
            )
            check_response(response, pkg, rubric(meta["track"]))
            break
        except BudgetError:
            raise
        except (ValueError, ModelError) as exc:
            failures.append(str(exc)[:64])
            if trial >= 3 or str(exc).startswith(("size_limit", "http_4")):
                raise
            time.sleep(0.8)
    row = dict(meta, scores=response, usage=cost(tag), retried=failures)
    verify(row, pkg, meta)
    save(file, row)
    return row


def jobs(case, replicate, include):
    data, traces = windows_for(case, replicate)
    common = judge_info(data)
    tasks = []
    for track, texts in materials(data, traces).items():
        if track not in include:
            continue
        print(
            case,
            replicate,
            track,
            " ".join(a + "=" + str(len(s)) + "/" + str(sum(map(count, s))) for a, s in texts.items()),
            flush=True,
        )
        tasks.extend(inputs(case, replicate, common, texts, track, order) for order in orders(track))
    return tasks


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cases", choices=CASES, nargs="+", default=CASES)
    p.add_argument("--replicates", type=int, choices=REPEATS, nargs="+", default=REPEATS)
    p.add_argument(
        "--tracks", choices=("script", "dialogue", "volume"), nargs="+", default=["script", "dialogue"]
    )
    p.add_argument("--online", action="store_true")
    p.add_argument("--workers", type=int, default=5)
    p.add_argument("--cap", type=float, default=CAP)
    args = p.parse_args()
    require(1 <= args.workers <= 8, "invalid concurrency")
    caller = client(args.cap) if args.online else None
    tasks = []
    for case in dict.fromkeys(args.cases):
        for replicate in dict.fromkeys(args.replicates):
            tasks.extend(jobs(case, replicate, args.tracks))
    random.Random(209).shuffle(tasks)
    print(len(tasks), "review calls incl. previous valid results", flush=True)
    if not caller:
        return
    failures = []
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(perform, caller, task): task[0] for task in tasks}
        for i, future in enumerate(as_completed(futures), 1):
            try:
                future.result()
            except BudgetError:
                for job in futures:
                    job.cancel()
                raise
            except Exception as exc:
                failures.append((futures[future], str(exc)[:80]))
            if i % 10 == 0 or i == len(tasks):
                print(i, "of", len(tasks), "errors", len(failures), flush=True)
    print(cost("reviews/"))
    if failures:
        raise SystemExit(str(failures))


if __name__ == "__main__":
    main()
