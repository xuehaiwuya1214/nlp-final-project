"""Descriptive statistics at the novel × independent start level.

The independent unit is not an individual judge response. The sensitivity
track contains only direct pairs and has no all-method leaderboard.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from itertools import combinations
from statistics import fmean

from experiments.judge import RUBRICS
from .common import ARMS, CASES, count, require
from .review import CONTROL, rubric
from .windows import dialogue

TRACKS = ("script", "dialogue", "volume")
INTERNAL = ("prior", "live", "final")


def avg(values):
    return fmean(values)


def mean_table(rows):
    require(bool(rows) and all(set(r) == set(rows[0]) for r in rows), "inconsistent dimensions")
    return {k: avg(r[k] for r in rows) for k in rows[0]}


def contrast(a, b):
    return {k: a[k] - b[k] for k in a}


def score_vector(row, side):
    scores = {k: row["scores"][side][k][0] for k in RUBRICS[rubric(row["track"])]}
    scores["mean"] = avg(scores.values())
    return scores


def summarize_block(reviews, track):
    """Average both positions, then opponents. Keep each direct pair."""
    rows = [row for row in reviews if row["track"] == track]
    if not rows:
        return None
    all_scores = defaultdict(list)
    direct = {}
    locations = []
    by_pair = {tuple(r["order"]): r for r in rows}
    expected = 8 if track == "volume" else 20
    require(len(by_pair) == len(rows) == expected, "incomplete or duplicate reviews")
    for a, b in combinations(ARMS, 2):
        if track == "volume" and CONTROL not in (a, b):
            continue
        first, second = by_pair[a, b], by_pair[b, a]
        aa, ab = score_vector(first, "A"), score_vector(second, "B")
        ba, bb = score_vector(second, "A"), score_vector(first, "B")
        left = mean_table([aa, ab])
        right = mean_table([ba, bb])
        all_scores[a].append(left)
        all_scores[b].append(right)
        locations.extend([contrast(aa, ab), contrast(ba, bb)])
        if CONTROL in (a, b):
            if CONTROL == b:
                a, b, aa, ab, ba, bb, left, right = b, a, ba, bb, aa, ab, right, left
            direct[b] = {
                "ours": left,
                "other": right,
                "delta": contrast(left, right),
                "ours_first": contrast(aa, bb),
                "ours_second": contrast(ab, ba),
            }
    board = {a: mean_table(all_scores[a]) for a in ARMS} if track != "volume" else {}
    return dict(board=board, direct=direct, position=mean_table(locations))


def sign_table(rows):
    return {
        "positive": sum(x > 1e-8 for x in rows),
        "equal": sum(abs(x) <= 1e-8 for x in rows),
        "negative": sum(x < -1e-8 for x in rows),
    }


def pool(blocks):
    """Nested means give novels equal weight even with missing windows."""
    traces = {}
    for track in TRACKS:
        scored = [(b["case"], b["replicate"], summarize_block(b["reviews"], track)) for b in blocks]
        valid = [(c, r, s) for c, r, s in scored if s]
        if not valid:
            continue

        def combine(f, subset=None):
            items = valid if subset is None else subset
            grouped = defaultdict(list)
            for case, _, scores in items:
                grouped[case].append(f(scores))
            return mean_table([mean_table(values) for values in grouped.values()])

        board = {}
        if track != "volume":
            for a in ARMS:
                board[a] = combine(lambda x: x["board"][a])
        direct = {}
        for b in (a for a in ARMS if a != CONTROL):
            item = {
                k: combine(lambda x: x["direct"][b][k])
                for k in ("ours", "other", "delta", "ours_first", "ours_second")
            }
            differences = [s["direct"][b]["delta"] for _, _, s in valid]
            item["signs"] = {k: sign_table([d[k] for d in differences]) for k in item["delta"]}
            item["case_delta"] = {
                c: combine(lambda x: x["direct"][b]["delta"], [v for v in valid if v[0] == c])
                for c in CASES
                if any(v[0] == c for v in valid)
            }
            direct[b] = item
        by_case = {}
        for c in CASES:
            subset = [v for v in valid if v[0] == c]
            if subset and board:
                by_case[c] = {a: combine(lambda x: x["board"][a], subset) for a in ARMS}
        traces[track] = dict(
            board=board,
            by_case=by_case,
            direct=direct,
            position=combine(lambda x: x["position"]),
            blocks=len(valid),
            missing=[c + str(r) for c, r, s in scored if not s],
            observed={c + str(r): s["board"] for c, r, s in valid if s["board"]},
        )
    return traces


def usage(rows):
    return {
        k: sum(row[k] for row in rows)
        for k in ("calls", "ok", "input", "output", "thinking", "estimated_cny")
    }


def timing(items):
    """Window cost includes all world/memory/verification calls before locking."""
    return dict(
        window=usage([r["window"]["usage"] for r in items]),
        full=usage([r["usage"] for r in items]),
        runs=len(items),
        recoveries=sum(r["recoveries"] for r in items),
    )


def long_row(run):
    steps = run["progress"]
    proof = run["proof"]
    last = steps[-1]
    eligible = next((p["step"] for p in steps if p["can_solve"]), None)
    submitted = [x["step"] for x in proof["steps"] if x["tool"] == "solve"]
    require((not last["correct"] or eligible and submitted) and len(submitted) <= 1, "invalid success")
    new = 0
    largest = dry = 0
    for p in steps:
        dry = 0 if p["verified"] > new else dry + 1
        largest, new = max(largest, dry), p["verified"]
    return dict(
        case=run["case"],
        batch=run["batch"],
        n=run["units"],
        reached=eligible,
        submitted=submitted[0] if submitted else None,
        correct=last["correct"],
        outcome=last["outcome"],
        verified=last["verified"],
        sites=len(set(s["at"] for s in proof["steps"])),
        longest_gap=largest,
        moves=sum(s["tool"] == "move" for s in proof["steps"]),
        recovered=len(proof["issues"]),
    )


def completion(items):
    rows = [long_row(r) for r in items]

    def numbers(subset):
        return {
            "n": len(subset),
            "steps": sum(r["n"] for r in subset),
            "reached": sum(r["reached"] is not None for r in subset),
            "submitted": sum(bool(r["submitted"]) for r in subset),
            "correct": sum(r["correct"] for r in subset),
            "verified": avg(r["verified"] for r in subset),
            "gap": avg(r["longest_gap"] for r in subset),
            "sites": avg(r["sites"] for r in subset),
        }

    return dict(
        total=numbers(rows),
        by_case={c: numbers([r for r in rows if r["case"] == c]) for c in CASES},
        trajectories=rows,
    )


def agency(items):
    counts = Counter()
    world = Counter()
    authors = set()
    for r in items:
        p = r["proof"]
        counts.update(
            dict(
                responses=p["calls"],
                steps=len(p["steps"]),
                rejected_lines=p["counts"].get("withheld", 0),
            )
        )
        for voice in p["voices"]:
            counts[voice["kind"]] += 1
            counts["private"] += voice["private"]
            counts["excerpt"] += voice["excerpt"]
            authors.add((r["case"], voice["actor"]))
        for step in p["steps"]:
            world.update(k.split(".")[2] for k in step["calls"] if ".world." in k)
            if "plan" in step:
                counts["from_intention"] += 1
            if not any(".holmes." in k for k in step["calls"]):
                counts["carried"] += 1
            counts["plans"] += sum(".holmes.plan." in k for k in step["calls"])
        accepted = [x for x in p["choices"] if x["goal"] != "skip"]
        counts["chosen"] += len(accepted)
        if r["arm"] == "final":
            for q in accepted:
                links = [
                    x["intention"]
                    for x in p["steps"]
                    if x.get("intention", {}).get("origin") == q["step"]
                ]
                require(all(x["goal"] == q["goal"] for x in links), "reassigned goal")
                if links:
                    counts["began"] += 1
                    counts["multi"] += len(links) > 1
                    result = links[-1]["result"]
                    counts[result] += 1
                    if result == "attempted" and links[-1]["new_information"]:
                        counts["with_new"] += 1
                    if result in ("visited", "attempted"):
                        counts["reached"] += 1
                        counts["multi_reached"] += len(links) > 1
    return dict(counts, authors=len(authors), world=dict(world))


def adjacent_lines(rows, names, arm, expected):
    """Post-hoc check of *the actual dialogue sample*, ignoring intervening narration."""
    items = [
        (quote, row["place"], row["step"]) for row in rows for quote in dialogue([row], names, arm)
    ][: len(expected)]
    require([text for text, _, _ in items] == expected and len(items) >= 2, "dialogue prefix mismatch")
    sites = [place for _, place, _ in items]
    require(all(sites), "missing scene label")
    speakers = [text.split("：", 1)[0] for text, _, _ in items]
    return dict(
        pairs=len(items) - 1,
        switches=sum(a != b for a, b in zip(sites, sites[1:])),
        distinct=len(set(speakers)),
        last_step=items[-1][2],
        sites=sites,
    )


def transitions(blocks, windows, data):
    """Site annotations are comparable only across versions of our simulator."""
    from .common import roles

    result = {}
    for a in INTERNAL:
        rows = {}
        for b, w in zip(blocks, windows, strict=True):
            if "dialogue" not in w:
                continue
            trace = b["arms"][a]
            rows[b["case"] + str(b["replicate"])] = adjacent_lines(
                trace["rows"][: trace["window"]["n"]], roles(data[b["case"]]), a, w["dialogue"][a]
            )
        result[a] = dict(
            by_block=rows,
            pairs=sum(r["pairs"] for r in rows.values()),
            switches=sum(r["switches"] for r in rows.values()),
            speakers=avg(r["distinct"] for r in rows.values()),
            last_step=avg(r["last_step"] for r in rows.values()),
        )
    return result


def aggregate(blocks, windows):
    items = {a: [block["arms"][a] for block in blocks] for a in ARMS}
    reviews = [r for b in blocks for r in b["reviews"]]
    result = {
        "scores": pool(blocks),
        "long": {a: completion(items[a]) for a in INTERNAL},
        "agency": {a: agency(items[a]) for a in ("live", "final")},
        "generation": {a: timing(rows) for a, rows in items.items()},
        "judge": dict(
            usage=usage([r["usage"] for r in reviews]),
            reviews=len(reviews),
            by_track=dict(Counter(r["track"] for r in reviews)),
            retries=sum(r["retries"] for r in reviews),
        ),
        "lengths": {},
    }
    for track in result["scores"]:
        lengths = {}
        for a in ARMS:
            parts = [window[track][a] for window in windows if track in window]
            chars = [sum(map(count, lines)) for lines in parts]
            lengths[a] = dict(
                n=len(chars),
                minimum=min(chars),
                maximum=max(chars),
                mean=avg(chars),
                records=avg(len(s) for s in parts),
            )
        result["lengths"][track] = lengths
    return result
