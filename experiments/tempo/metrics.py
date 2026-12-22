"""The unit of analysis is a case/start, not a single side of a judgment."""

from __future__ import annotations

from collections import Counter
from itertools import combinations
from statistics import mean

from experiments.judge import RUBRICS
from experiments.study.common import CASES, count, require, roles
from experiments.study.review import rubric
from experiments.study.windows import dialogue
from .evidence import counts
from .protocol import opening
from .review import tracks as windows


def avg(values):
    return round(mean(values), 6)


def tally(diffs):
    return [sum(v > 0 for v in diffs), sum(v == 0 for v in diffs), sum(v < 0 for v in diffs)]


def points(row, name, key):
    which = "AB"[row["order"].index(name)]
    vals = row["scores"][which]
    if key == "mean":
        return mean(v[0] for v in vals.values())
    return vals[key][0]


def pair(rows, left, right, track):
    chosen = [r for r in rows if r["track"] == track and set(r["order"]) == {left, right}]
    starts = sorted(set((r["case"], r["replicate"]) for r in chosen))
    require(chosen and len(chosen) == 2 * len(starts), "incomplete pair")
    result = {}
    for key in (*RUBRICS[rubric(track)], "mean"):
        diffs = []
        for c, rep in starts:
            slot = [r for r in chosen if r["case"] == c and r["replicate"] == rep]
            require(len(slot) == 2 and {r["order"][0] for r in slot} == {left, right}, "order imbalance")
            diffs.append(mean(points(r, left, key) - points(r, right, key) for r in slot))
        pos = {
            a: avg(points(r, left, key) - points(r, right, key) for r in chosen if r["order"][0] == a)
            for a in (left, right)
        }
        per_case = {
            c: avg(d for d, item in zip(diffs, starts) if item[0] == c)
            for c in CASES
            if any(k[0] == c for k in starts)
        }
        result[key] = dict(
            left=avg(points(r, left, key) for r in chosen),
            right=avg(points(r, right, key) for r in chosen),
            delta=avg(diffs),
            wtl=tally(diffs),
            by_case=per_case,
            first=pos[left],
            second=pos[right],
        )
    return result


def league(rows, arms, track):
    board = {}
    track_rows = [r for r in rows if r["track"] == track]
    for arm in arms:
        subset = [r for r in track_rows if arm in r["order"]]
        require(subset and len(subset) * len(arms) == 2 * len(track_rows), "unbalanced board")
        board[arm] = {
            k: avg(points(r, arm, k) for r in subset) for k in (*RUBRICS[rubric(track)], "mean")
        }
    return board


def grouped_effect(rows):
    out = {}
    for a in ("final", "grouped"):
        out[a] = pair(rows, a, "evolving", "script")["PC"]
    out["change"] = round(out["grouped"]["left"] - out["final"]["left"], 6)
    out["gap_change"] = round(out["grouped"]["delta"] - out["final"]["delta"], 6)
    return out


def profile(items, arms):
    """Use spoken characters and the same complete-record windows as the judge.

    Record counts are specific to the respective serializer. Comparisons of
    completed questions and public actions are restricted to the two native arms.
    """
    stats = {a: [] for a in arms}
    for rec in items:
        runs = {a: rec["runs"][a] for a in arms}
        data = opening(rec["case"])
        material = windows(data, runs)
        for a in arms:
            doc = runs[a]
            play, turns, equal = (material[t][a] for t in ("script", "dialogue", "volume"))
            speech = dialogue(doc["rows"][: len(play)], roles(data), a)
            stats[a].append(
                dict(
                    script_chars=sum(map(count, play)),
                    lines=len(speech),
                    script_speakers=len({s.split("：", 1)[0] for s in speech}),
                    dialogue_chars=sum(map(count, turns)),
                    volume_chars=sum(map(count, equal)),
                    volume_lines=len(equal),
                    calls=doc["usage"]["calls"],
                    cny=doc["usage"]["estimated_cny"],
                )
            )
    return {a: {k: avg(i[k] for i in samples) for k in samples[0]} for a, samples in stats.items()}


def metrics(items, arms, tracks=("script", "dialogue")):
    result = dict(profile=profile(items, arms))
    reviews = [r for item in items for r in item["reviews"]]
    for track in tracks:
        result[track] = dict(
            board=league(reviews, arms, track),
            pairs={a + "-" + b: pair(reviews, a, b, track) for a, b in combinations(arms, 2)},
        )
    native = [a for a in arms if a != "evolving"]
    for span in ("matched", "window"):
        sums = {a: Counter() for a in native}
        progress = []
        for item in items:
            runs = item["runs"]
            stop = min(runs[a]["units"] for a in native)
            stats = {a: counts(runs[a], stop if span == "matched" else None) for a in native}
            for a in native:
                sums[a].update(stats[a])
            progress.append(dict(case=item["case"], replicate=item["replicate"], stats=stats))
        result[span] = dict(totals={k: dict(v) for k, v in sums.items()}, trials=progress)
    return result
