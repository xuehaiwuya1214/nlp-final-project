"""Publish or verify the three-version comparison. Default operation is offline."""

from __future__ import annotations

import argparse
from collections import Counter
from contextlib import closing
from itertools import combinations

from experiments.study.common import CASES, REPEATS, count, digest, read, require, save, total
from experiments.study.publish import origin_proof, skin
from experiments.study.__main__ import proof_check
from experiments.study.review import verify
from experiments.study.windows import enough
from experiments.tempo.evidence import links, counts, check
from experiments.tempo.metrics import league, pair
from experiments.tempo.protocol import opening
from model import ACTOR, db, totals
from .generate import ARMS, ROOT, PUBLIC, LEDGER, identity
from .review import VIEWS, baseline, tasks, window


def export_run(case, rep):
    home = ROOT / (case + str(rep))
    tag = f"hybrid/{case}{rep}"
    full = read(home / "trace.json")
    require(full.get("complete"), "still running")
    source = read(home / "window.json") if (home / "window.json").is_file() else full
    require(full["rows"][: len(source["rows"])] == source["rows"], "changed generation prefix")
    with closing(db(LEDGER)) as conn:
        proof = origin_proof(conn, home, tag, "hybrid")
    events = read(home / "private.json")["events"]
    proof["follow_up"] = [
        {k: e[k] for k in ("kind", "step", "source", "confirmed", "option") if k in e}
        for e in events
        if e["kind"] in {"follow_plan", "follow_result"}
    ]
    return dict(
        source,
        rows=skin(source["rows"]),
        tail=skin(full["rows"][len(source["rows"]) :]),
        audit=dict(
            arm="hybrid",
            units=full["units"],
            progress=full["progress"],
            usage=full["usage"],
            strategy="react",
            links=links(events),
            proof=proof,
        ),
    )


def validate(doc, case, rep, data):
    require(
        doc["model"] == ACTOR
        and doc["kernel"] == identity()
        and doc["arm"] == "hybrid"
        and doc["input"] == digest(data)
        and doc["thinking"] is True
        and doc["replicate"] == rep
        and doc["case"] == case,
        "wrong model or kernel",
    )
    audit = doc["audit"]
    require(
        audit["arm"] == doc["arm"]
        and audit["strategy"] == "react"
        and audit["usage"]["models"] == [ACTOR]
        and audit["usage"]["thinking"] > 0,
        "missing model usage",
    )
    require(
        total(doc["rows"]) == doc["characters"]
        and len(doc["progress"]) == doc["units"]
        and enough(doc["rows"], data, "hybrid") == doc["ready"]
        and (doc["ready"] or doc.get("complete")),
        "bad reading window",
    )
    proof_check(audit, horizon=audit["units"])
    proof = audit["proof"]
    rows = doc["rows"] + doc["tail"]
    require(set(r["step"] for r in rows) == set(range(1, audit["units"] + 1)), "missing story step")
    require(doc["progress"] == audit["progress"][: doc["units"]], "progress mismatch")
    require(
        all(r["step"] <= doc["units"] for r in doc["rows"])
        and all(r["step"] > doc["units"] for r in doc["tail"]),
        "invalid split",
    )
    indexed = {e["id"]: e for e in audit["links"]}
    require(len(indexed) == len(audit["links"]), "duplicate event")
    voices = {v["event"]: v for v in proof["voices"]}
    require(
        len(voices) == len(proof["voices"])
        and set(voices)
        == {key for key, e in indexed.items() if e["kind"] == "speech" and e["who"] != "holmes"},
        "incomplete speech attribution",
    )
    for eid, event in indexed.items():
        if event["kind"] == "speech" and event["private"]:
            require(set(event["to"]) == {event["who"], event["target"]}, "unintended listener")
        if event["kind"] == "speech" and event["who"] != "holmes":
            v = voices[eid]
            require(
                v["digest"] == event["digest"]
                and v["recipients"] == event["to"]
                and v["actor"] == event["who"],
                "speech mismatch",
            )
        if event["kind"] == "nominate":
            cue = indexed[event["cue"]]
            require(
                event["nominee"] in {"stop", *event["audience"]}
                and set(event["audience"]) <= set(cue["to"])
                and event["at"] == cue["at"]
                and event["step"] == cue["step"],
                "cue not jointly available",
            )
        if event["kind"] == "response" and event["answer"]:
            q, a = indexed[event["question"]], indexed[event["answer"]]
            require(
                q["kind"] == a["kind"] == "speech"
                and q["at"] == a["at"]
                and a["who"] in q["to"]
                and a["who"] == event["who"],
                "unheard question",
            )
        if event["kind"] == "display_reply":
            item, a = indexed[event["cause"]], indexed[event["answer"]]
            require(
                item["kind"] == "display"
                and a["kind"] == "speech"
                and item["who"] == a["who"] == event["who"]
                and item["at"] == a["at"]
                and item["step"] == a["step"]
                and int(item["id"][1:]) < int(a["id"][1:]),
                "invalid display",
            )
    for e in proof["follow_up"]:
        origin = indexed[e["source"]]
        require(
            origin["who"] == "holmes"
            and origin["kind"] == "speech"
            and e["step"] == origin["step"] + int(e["kind"] == "follow_result"),
            "invalid proposal",
        )


def experiment(rep, case, horizon, views, export):
    old = baseline(case, rep)
    path = PUBLIC / "blocks" / f"{case}{rep}.json"
    if export:
        prop = export_run(case, rep)
        recorded = {}
    else:
        block = read(path)
        prop, recorded = block["hybrid"], block["reviews"]
    data = opening(case)
    validate(prop, case, rep, data)
    runs = {a: old["runs"][a] for a in ARMS[:-1]}
    for arm, rec in runs.items():
        check(rec, arm, case, rep, data)
    runs["hybrid"] = prop
    if horizon:
        stop = horizon
    else:
        stop = min(row["units"] for row in runs.values())
    material = window(case, rep, horizon, prop, old)
    results = {}
    for name, pkg, meta, existing in tasks(case, rep, horizon, views, prop, old):
        v = read(ROOT / "reviews" / (name + ".json")) if export else recorded[name]
        if v["reused"]:
            require(
                existing is not None and v == dict(existing, reused=True), "not the original judgment"
            )
        results[name] = verify(v, pkg, meta)
    if export:
        save(path, dict(hybrid=prop, reviews=results))
    else:
        require(set(recorded) == set(results), "unaccounted comparison")
    stats = {a: counts(runs[a], stop) for a in ARMS}
    by_view = {
        view: dict(
            lines={a: len(v) for a, v in material[view].items()},
            chars={a: sum(map(count, v)) for a, v in material[view].items()},
        )
        for view in views
    }
    return dict(case=case, replicate=rep, stats=stats, texts=material, measures=by_view, reviews=results)


def summarize(blocks, info):
    result = dict(
        samples=len(blocks),
        kernel=identity(),
        horizon=info["horizon"],
        views={},
        behavior={},
        trials=[],
        reviews=0,
        reused=0,
    )
    for b in blocks:
        result["trials"].append({k: b[k] for k in ("case", "replicate", "stats", "measures")})
    for a in ARMS:
        collect = Counter()
        for b in blocks:
            collect.update(b["stats"][a])
        result["behavior"][a] = dict(collect)
    for view in info["views"]:
        rows = [
            v for b in blocks for name, v in b["reviews"].items() if name.split("/")[1].startswith(view)
        ]
        require(len(rows) == len(blocks) * 6, "missing scores")
        track = rows[0]["track"]
        result["reviews"] += len(rows)
        result["reused"] += sum(r["reused"] for r in rows)
        result["views"][view] = dict(
            board=league(rows, ARMS, track),
            pairs={a + "-" + b: pair(rows, a, b, track) for a, b in combinations(reversed(ARMS), 2)},
        )
    return result


def assemble(info, export=False):
    require(
        info["arms"] == list(ARMS)
        and info["views"]
        and len(set(info["views"])) == len(info["views"])
        and set(info["views"]) <= set(VIEWS)
        and 1 <= info["repetitions"] <= 3
        and 0 <= info["horizon"] <= 40,
        "wrong protocol",
    )
    blocks = [
        experiment(rep, case, info["horizon"], info["views"], export)
        for rep in range(1, info["repetitions"] + 1)
        for case in CASES
    ]
    result = summarize(blocks, info)
    return blocks, result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--export", action="store_true")
    p.add_argument("--views", nargs="+", choices=VIEWS, default=["steps", "turns"])
    p.add_argument("--horizon", type=int, choices=range(41), default=8)
    p.add_argument("--repetitions", type=int, choices=REPEATS, default=1)
    args = p.parse_args()
    spec, out = PUBLIC / "protocol.json", PUBLIC / "summary.json"
    if args.export:
        info = dict(
            arms=list(ARMS),
            horizon=args.horizon,
            views=args.views,
            repetitions=args.repetitions,
            usage=totals(LEDGER),
        )
    else:
        info = read(spec)
    blocks, summary = assemble(info, args.export)
    if args.export:
        save(spec, info)
        save(out, summary)
    else:
        require(read(out) == summary, "published summary changed")
    print(summary["samples"], "matched starts,", summary["reviews"], "anonymous reviews")
    for view, content in summary["views"].items():
        for a, points in content["board"].items():
            print(view, a, " ".join(f"{k}={v:.3f}" for k, v in points.items()))


if __name__ == "__main__":
    main()
