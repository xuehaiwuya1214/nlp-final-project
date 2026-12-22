"""Verify and aggregate published results. No API, paid account or runs/ required."""

from __future__ import annotations

import argparse
import csv
from io import StringIO

from live import LiveGame
from model import ACTOR, JUDGE
from experiments.judge import LABELS
from . import access, audience, causal, continuation, inventory, metrics, outcomes, transfer, travel
from .common import (
    ARMS,
    CASES,
    REPEATS,
    FINAL,
    FINGERPRINT,
    LIVE,
    OUTPUT,
    digest,
    judge_info,
    read,
    require,
    save,
    snapshot,
    total,
)
from .generate import code_identity
from .publish import clips
from .review import inputs, materials, orders, verify
from .windows import enough


def current(case):
    def refuse(*a, **kw):
        raise AssertionError("unexpected API call")

    return snapshot(LiveGame(case, ask=refuse))


def proof_check(r, *, horizon=40):
    p, steps = r["proof"], r["progress"]
    seq = p["steps"]
    require(len(seq) == len(steps) == r["units"] <= horizon and len(steps) > 0, "bad horizon")
    require(r["units"] == horizon or steps[-1]["concluded"], "arbitrarily shortened trajectory")
    calls = set()
    used = set()
    rejected = set()
    for i, (row, progress) in enumerate(zip(seq, steps), start=1):
        require(row["step"] == progress["step"] == i, "non-consecutive action")
        require(not progress["concluded"] or i == len(seq), "post-termination action")
        keys = set(row["calls"])
        require(
            not keys.intersection(calls)
            and len(keys) == len(row["calls"])
            and all(k.startswith(f"{i}.") for k in keys),
            "bad request key",
        )
        calls.update(keys)
        for marker in row.get("withheld", []):
            ids = marker["attempts"] + [marker["event"]]
            require(
                len(ids) == len(set(ids)) == 3
                and not rejected.intersection(ids)
                and sum(k.startswith(f'{i}.{marker["actor"]}.speak.') for k in keys) >= 2,
                "missing withheld attempts",
            )
            rejected.update(ids)
        if "plan" in row:
            link = row["plan"]
            src = link["source"]
            n = int(src.split(".")[0])
            require(
                src in calls
                and src.startswith(f"{n}.holmes.intention.")
                and n <= i <= n + 8
                and link["action"] == row["action"],
                "missing intention",
            )
            require(
                any(d["goal"] == link["goal"] and d["step"] == n for d in p["choices"]),
                "action not linked to the recorded choice",
            )
        else:
            require(any(k.startswith(f"{i}.holmes.") for k in keys), "step without a controller")
        if "intention" in row:
            t = row["intention"]
            require(
                any(d["goal"] == t["goal"] and d["step"] == t["origin"] for d in p["choices"]),
                "unknown intention",
            )
            require(t["origin"] <= i <= t["origin"] + 8, "expired intention")
    require(p["calls"] == len(calls) <= p["requests"]["ok"] == r["usage"]["ok"], "request mismatch")
    for v in p["voices"]:
        key, actor = v["call"], v["actor"]
        require(
            key in calls
            and key not in used
            and actor != "holmes"
            and key.startswith(f'{v["step"]}.{actor}.{v["kind"]}.'),
            "unattributed line",
        )
        used.add(key)
        if v["private"]:
            require(actor in v["recipients"] and len(v["recipients"]) == 2, "bad audience")
    if r["arm"] != "prior":
        require(len(rejected) == 3 * p["counts"].get("withheld", 0), "withheld line count")
    if r["arm"] == "final":
        require(bool(p["voices"]), "missing cast")
        require(
            (r["strategy"] == "plan") == any(".holmes.plan." in k for k in calls), "planning mismatch"
        )


def run_check(run, case_data, batch, arm, seed, strategy="react"):
    require(
        run["case"] == case_data["case"]
        and run["batch"] == batch
        and run["seed"] == seed
        and run["arm"] == arm
        and run["model"] == ACTOR
        and run["thinking"] is True,
        "wrong setup",
    )
    require(run["kernel"] == code_identity(arm), "kernel mismatch")
    require(run["input"] == digest(case_data), "different opening")
    rows = run["rows"]
    window = run["window"]
    n = window["n"]
    require(0 < n <= len(rows) and 0 < window["units"] <= run["units"], "bad window")
    require(run["characters"] == total(rows) and window["characters"] == total(rows[:n]), "bad length")
    require(window["ready"] == enough(rows[:n], case_data, arm), "bad stop marker")
    require(window["ready"] or n == len(rows), "premature cutoff")
    if arm in metrics.INTERNAL:
        require(run["strategy"] == strategy, "wrong controller")
        proof_check(run)
        require(
            all(row["step"] <= window["units"] for row in rows[:n])
            and all(row["step"] > window["units"] for row in rows[n:]),
            "split native step",
        )
    elif arm == "bookworld":
        require(run["units"] <= 6, "too many rounds")
    else:
        require(run["units"] <= 60, "too many interactions")
    for u in (run["usage"], window["usage"]):
        require(
            u["models"] == [ACTOR]
            and 0 < u["ok"] <= u["calls"]
            and 0 < u["thinking"] <= u["output"]
            and u["input"] > 0,
            "bad model usage",
        )
    require(window["usage"]["ok"] <= run["usage"]["ok"], "bad meter")


def verify_block(item, data):
    c, rep = item["case"], item["replicate"]
    require(c == data["case"] and rep in REPEATS and set(item["arms"]) == set(ARMS), "missing system")
    for a in ARMS:
        run_check(item["arms"][a], data, "series" + str(rep), a, 18 + rep)
    context = judge_info(data)
    samples = materials(data, clips(item["arms"]))
    scores = {(row["track"], tuple(row["order"])): row for row in item["reviews"]}
    expect = {(track, pos) for track in samples for pos in orders(track)}
    require(len(scores) == len(item["reviews"]) and set(scores) == expect, "missing/duplicate review")
    for (track, pos), row in scores.items():
        _, packet, meta = inputs(c, rep, context, samples[track], track, pos)
        verify(row, packet, meta)
    return samples


def memory_scores(test):
    result = read(OUTPUT / ("memory_test.json" if test else "memory.json"))
    items = {r["id"]: r for r in result["trials"]}
    require(len(items) == len(result["trials"]) == 144, "bad probe count")
    for spec in access.examples(test):
        for condition in access.CONDITIONS:
            row = items[access.trial_id(spec, condition)]
            require(
                row["model"] == ACTOR and row["usage"]["ok"] > 0 and row["usage"]["models"] == [ACTOR],
                "bad probe meter",
            )
            access.trial(spec, condition, published=row)
    require(result["summary"] == access.summarize(result["trials"]), "memory mismatch")
    return result["summary"]


def mechanisms(blocks):
    lookup = {(b["case"], "series" + str(b["replicate"])): b["arms"] for b in blocks}
    routes = read(OUTPUT / "travel.json")
    refs = {(r["case"], r["batch"]) for r in routes["trials"]}
    requested = set(lookup)
    if any(batch == "pilot" for _, batch in refs):
        requested.update((c, "pilot") for c in CASES)
    require(
        routes["runtime"] == LIVE and len(routes["trials"]) == len(refs) and refs == requested,
        "bad replay",
    )
    require(routes["summary"] == travel.summarize(routes["trials"]), "bad route aggregate")
    for row in routes["trials"]:
        if row["batch"] == "pilot":
            continue
        trace = lookup[row["case"], row["batch"]]["live"]
        actions = {x["step"]: x["action"] for x in trace["proof"]["steps"]}
        require(digest(actions) == row["actions"], "different replay")
        for item in row["choices"]:
            require(item["actual"] == actions[item["step"]] and item["route"], "different action")
            require(
                item["old_short"] == item["new_short"]
                and item["old_full"] == item["fixed"]
                and (item["old_short"] == item["first"]) == item["offered"],
                "different executor",
            )
    test = read(OUTPUT / "causal.json")
    require(test["channels"] == causal.substitution(), "ledger changed")
    for item in test["operations"]:
        trace = lookup[item["case"], item["batch"]]["final"]
        causal.public_line(trace, item)
    require(
        test["summary"] == causal.summarize(test["channels"], test["operations"]),
        "bad operation summary",
    )
    return dict(
        memory=memory_scores(True),
        development=memory_scores(False),
        travel=routes["summary"],
        causal=test["summary"],
    )


def rounded(value):
    if isinstance(value, dict):
        return {k: rounded(v) for k, v in value.items()}
    if isinstance(value, list):
        return [rounded(v) for v in value]
    return round(value, 7) if isinstance(value, float) else value


def score_csv(blocks, windows):
    buf = StringIO(newline="")
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(
        [
            "case",
            "replicate",
            "track",
            "position",
            "arm",
            "opponent",
            "dimension",
            "label",
            "score",
            "line",
            "quote",
            "reason",
        ]
    )

    def clean(s):
        value = s.replace("\n", " ")
        return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value

    for b, window in zip(blocks, windows):
        for r in b["reviews"]:
            track, order = r["track"], r["order"]
            for i, side in enumerate("AB"):
                for code, (score, n, reason) in r["scores"][side].items():
                    text = window[track][order[i]][int(n) - 1]
                    writer.writerow(
                        [
                            b["case"],
                            b["replicate"],
                            track,
                            side,
                            order[i],
                            order[1 - i],
                            code,
                            LABELS[code],
                            score,
                            n,
                            clean(text),
                            clean(reason),
                        ]
                    )
    return buf.getvalue()


def calculate():
    require(code_identity("final") == FINGERPRINT, "use the archived runtime for this evaluation")
    blocks, windows = [], []
    data = {c: current(c) for c in CASES}
    for c in CASES:
        for i in REPEATS:
            b = read(OUTPUT / "blocks" / f"{c}{i}.json")
            require(b["case"] == c and b["replicate"] == i, "wrong block")
            windows.append(verify_block(b, data[c]))
            blocks.append(b)
    summary = metrics.aggregate(blocks, windows)
    summary["transitions"] = metrics.transitions(blocks, windows, data)
    summary["inventory"], materials_csv = inventory.summarize(data)
    summary["audience"] = audience.validate(read(OUTPUT / "audience.json"), blocks)
    tails = read(OUTPUT / "continuations.json")
    summary["continuation"] = continuation.summarize(blocks, tails, proof_check)
    summary["gates"] = outcomes.audit(blocks, tails)
    summary.update(mechanisms(blocks))
    theatre = read(OUTPUT / "theatre.json")
    require(
        transfer.validate(theatre["trials"]) == theatre["summary"]
        and theatre["opening"] == transfer.THEATRE,
        "transfer mismatch",
    )
    summary.update(theatre=theatre["summary"])
    planner = read(OUTPUT / "planning.json")
    require([r["case"] for r in planner] == list(CASES), "wrong supplemental cases")
    for r in planner:
        run_check(r, data[r["case"]], "planning", "final", 19, "plan")
    summary.update(
        runtime=FINAL,
        fingerprints={a: code_identity(a) for a in ARMS},
        model=ACTOR,
        judge_model=JUDGE,
        inputs={c: digest(v) for c, v in data.items()},
        planning=dict(
            long=metrics.completion(planner),
            agency=metrics.agency(planner),
            generation=metrics.timing(planner),
        ),
    )
    return rounded(summary), score_csv(blocks, windows), materials_csv


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--write", action="store_true", help="Write the derived files after all validations")
    args = p.parse_args()
    summary, scores, materials_csv = calculate()
    materials_path = OUTPUT / "materials.csv"
    target, csv_path = OUTPUT / "summary.json", OUTPUT / "scores.csv"
    if args.write:
        save(target, summary)
        csv_path.write_text(scores, encoding="utf-8-sig", newline="\n")
        materials_path.write_text(materials_csv, encoding="utf-8-sig", newline="\n")
    require(materials_path.read_text(encoding="utf-8-sig") == materials_csv, "stale material map")
    require(
        read(target) == summary and csv_path.read_text(encoding="utf-8-sig") == scores, "stale summary"
    )
    print(
        len(CASES) * len(REPEATS) * len(ARMS),
        "primary runs,",
        summary["judge"]["reviews"],
        "anonymous reviews,",
        len(scores.splitlines()) - 1,
        "dimension scores",
    )
    for a in ARMS:
        print(a, {t: round(summary["scores"][t]["board"][a]["mean"], 3) for t in ("script", "dialogue")})
    for a in metrics.INTERNAL:
        print(a, summary["long"][a]["total"])
    print(
        "Validated the published inputs, archives, attribution links, scores, interventions and summaries."
    )


if __name__ == "__main__":
    main()
