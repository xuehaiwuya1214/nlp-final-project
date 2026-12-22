"""Position-balanced comparisons with a segmentation control."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from itertools import combinations
import random
import re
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
from experiments.study.windows import dialogue, prefix, reading
from model import BudgetError, JUDGE, ModelError
from .protocol import ROOT, client, cost, old, opening


def reblock(rows, lines):
    """Reassign record numbers only. All original text including punctuation is preserved."""
    require(reading(rows[: len(lines)]) == lines, "changed script")
    blocks, last = [], None
    for row, text in zip(rows, lines):
        # A public action and its perceptual result share the same paragraph.
        key = (row["step"], row["place"])
        if last == key:
            blocks[-1] += text
        else:
            blocks.append(text)
        last = key
    require("".join(blocks) == "".join(lines), "content changed")
    return blocks


def archive(case, rep):
    historical = old(case, rep)
    scripts, rows = {}, {}
    for a in ("final", "evolving"):
        trace = historical["arms"][a]
        rows[a] = trace["rows"][: trace["window"]["n"]]
        scripts[a] = prefix(reading(rows[a]))
    # Both anchored comparisons are re-judged in the same shuffled batch.
    scripts["grouped"] = reblock(rows["final"], scripts["final"])
    return scripts


def tracks(data, runs):
    names = roles(data)
    scripts, words = {}, {}
    for a, run in runs.items():
        rows = run["rows"]
        require(run["input"] == digest(data) and run["thinking"] is True, "opening mismatch")
        require(run["ready"] or run.get("complete"), "unfinished trial")
        scripts[a] = reading(rows)
        words[a] = dialogue(rows, names, a)
    size = min(SCRIPT, *(sum(map(count, ss)) for ss in scripts.values()))
    lines = min(UTTERANCES, *map(len, words.values()))
    vol = min(450, *(sum(map(count, ss)) for ss in words.values()))
    require(size >= 600 and lines >= 2, "short sample")
    return dict(
        script={a: prefix(s, size) for a, s in scripts.items()},
        dialogue={a: s[:lines] for a, s in words.items()},
        volume={a: prefix(s, vol) for a, s in words.items()},
    )


def tasks(case, rep, mode, arms, include, *, runs=None, anchor=None):
    data = opening(case)
    common = judge_info(data)
    if mode == "horizon":
        require(rep == 1 and list(include) == ["script"], "18 actions are available for start 1 only")
        scripts = {}
        for a in ("final", "coupled"):
            if runs is None:
                doc = read(ROOT / a / f"{case}{rep}" / "trace.json")
            else:
                doc = runs[a]
            rows = [row for row in doc["rows"] + doc.get("tail", []) if row["step"] <= 18]
            require(doc["input"] == digest(data) and rows[-1]["step"] == 18, "missing 18-step stream")
            scripts[a] = reading(rows)
        materials = {"script": scripts}
        pairs = [("coupled", "final")]
    elif mode == "archive":
        materials = {"script": archive(case, rep)}
        pairs = [("final", "evolving"), ("grouped", "evolving")]
    else:
        if runs is None:
            runs = {a: read(ROOT / a / f"{case}{rep}" / "window.json") for a in arms}
        materials = tracks(data, runs)
        pairs = [(a, b) for a, b in combinations(arms, 2) if not anchor or anchor in (a, b)]
    for track, samples in materials.items():
        if track in include:
            for pair in pairs:
                for order in (pair, pair[::-1]):
                    job = inputs(case, rep, common, samples, track, order)
                    name, pkg, meta = job
                    if mode == "archive" and "grouped" not in order:
                        previous = next(
                            r
                            for r in old(case, rep)["reviews"]
                            if r["track"] == track and r["order"] == list(order)
                        )
                        require(meta["input_sha256"] == previous["input_sha256"], "changed old window")
                    yield (mode + "/" + name, pkg, meta)


def perform(caller, task):
    name, pkg, meta = task
    path = ROOT / "reviews" / (name + ".json")
    tag = "judge/" + name + "/"
    if path.is_file():
        return verify(read(path), pkg, meta)
    if caller is None:
        return None
    attempts = cost(tag)["calls"]
    for i in range(4):
        try:
            limit = 2600 + 800 * min(3, attempts + i)
            if attempts >= 2 and rubric(meta["track"]) == "dialogue":
                # Very long malformed replies have been observed in this
                # 6-scalar task. Bound spending on repeated invalid JSON.
                limit = 1550
            result = caller(
                JUDGE_SYSTEM,
                pkg,
                tag + str(attempts + i),
                model=JUDGE,
                temp=0.1,
                thinking=False,
                limit=limit,
            )
            check_response(result, pkg, rubric(meta["track"]))
            break
        except BudgetError:
            raise
        except (ModelError, ValueError) as exc:
            if i == 3 or str(exc).startswith(("http_4", "size_limit")):
                raise
            time.sleep(0.8)
    row = verify(dict(meta, usage=cost(tag), scores=result), pkg, meta)
    save(path, row)
    return row


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode", choices=("archive", "fresh", "horizon"))
    p.add_argument("--arms", nargs="+", default=["final", "evolving"])
    p.add_argument("--anchor")
    p.add_argument(
        "--tracks",
        choices=["script", "dialogue", "volume"],
        nargs="+",
        default=["script", "dialogue", "volume"],
    )
    p.add_argument("--cases", choices=CASES, nargs="+", default=CASES)
    p.add_argument("--rep", choices=REPEATS, type=int, nargs="+", default=REPEATS)
    p.add_argument("--online", action="store_true")
    p.add_argument("--jobs", type=int, choices=range(1, 5), default=4)
    args = p.parse_args()
    require(all(re.fullmatch("[a-z][a-z0-9]*", a) for a in args.arms), "invalid arm")
    require(len(set(args.arms)) == len(args.arms) >= 2, "duplicate arms")
    jobs = [
        task
        for rep in dict.fromkeys(args.rep)
        for case in dict.fromkeys(args.cases)
        for task in tasks(case, rep, args.mode, args.arms, args.tracks, anchor=args.anchor)
    ]
    require(jobs and len({j[0] for j in jobs}) == len(jobs), "invalid review plan")
    random.Random(5810).shuffle(jobs)
    caller = client(args.online)
    done = 0
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        for f in as_completed(pool.submit(perform, caller, job) for job in jobs):
            done += int(f.result() is not None)
    print(done, "/", len(jobs), cost() if caller else "offline")


if __name__ == "__main__":
    main()
