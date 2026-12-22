"""Export once from private tapes, then verify and rescore without API access."""

from __future__ import annotations

import argparse
from experiments.study.common import CASES, count, digest, read, require, save
from experiments.study.review import verify
from . import evidence, narrate, player, presentation, replay, upstream
from .metrics import grouped_effect, metrics, pair
from .protocol import BLOCKS, CAP, PUBLIC, ROOT, cost, opening
from .review import tasks

PILOT = ("scene", "relay", "final", "evolving")
MAIN = ("coupled", "final", "evolving")
TRACKS = ("script", "dialogue")


def expected(case, rep, runs, volume):
    yield from tasks(case, rep, "archive", (), ["script"])
    if rep == 1:
        yield from tasks(case, rep, "horizon", (), ["script"], runs=runs)
        data = {a: runs[a] for a in PILOT}
        yield from tasks(case, rep, "fresh", PILOT, TRACKS, runs=data)
    base = {a: runs[a] for a in MAIN}
    yield from tasks(case, rep, "fresh", MAIN, TRACKS, runs=base)
    if volume:
        yield from tasks(case, rep, "fresh", MAIN, ["volume"], runs=base)


def plan(case, rep, runs, volume):
    queue = {}
    for name, pkg, meta in expected(case, rep, runs, volume):
        if name in queue:
            require(queue[name][1] == meta, "different windows under same id")
        queue[name] = (pkg, meta)
    return queue


def casefile(case, rep, meta, history, volume, reader, symmetric):
    arms = set(MAIN) | (set(PILOT) if rep == 1 else set())
    runs = {a: evidence.export(a, case, rep) for a in sorted(arms)}
    reviews = {k: read(ROOT / "reviews" / (k + ".json")) for k in plan(case, rep, runs, volume)}
    item = narrate.export(case, rep, runs) if reader else None
    return dict(
        case=case,
        replicate=rep,
        runs=runs,
        reviews=reviews,
        reader=item,
        symmetric=presentation.export(case, rep, runs, item["sample"]) if symmetric else None,
        historical=history[case + str(rep)],
        upstream=meta[case + str(rep)],
        intervention=replay.effects(case, rep, runs["coupled"]),
    )


def export(volume, reader, symmetric):
    require(not symmetric or reader, "--symmetric also requires --reader")
    current, historical = (upstream.replay_all(BLOCKS, b) for b in (False, True))
    blocks = [casefile(c, i, current, historical, volume, reader, symmetric) for c, i in BLOCKS]
    manual = [player.play(c, None) for c in CASES]
    require(all(manual), "missing manual session")
    info = dict(volume=volume, reader=reader, symmetric=symmetric, manual=manual, usage=cost())
    result = summarize(blocks, info)
    for rec in blocks:
        save(PUBLIC / "blocks" / (rec["case"] + str(rec["replicate"]) + ".json"), rec)
    save(PUBLIC / "protocol.json", info)
    save(PUBLIC / "summary.json", result)


def select(blocks, arms, tracks, pilot=False):
    result = []
    for rec in blocks:
        if pilot and rec["replicate"] != 1:
            continue
        rows = [
            r
            for k, r in rec["reviews"].items()
            if k.startswith("fresh/") and set(r["order"]) <= set(arms) and r["track"] in tracks
        ]
        require(len(rows) == len(arms) * (len(arms) - 1) * len(tracks), "missing pair")
        result.append({**rec, "reviews": rows})
    return result


def summarize(blocks, info):
    require([(r["case"], r["replicate"]) for r in blocks] == list(BLOCKS), "unexpected blocks")
    require(0 < info["usage"]["estimated_cny"] + info["usage"]["reserved_cny"] <= CAP, "bad ledger")
    require([s["case"] for s in info["manual"]] == list(CASES), "manual coverage")
    for trial in info["manual"]:
        require(
            trial["input"] == player.INPUTS[trial["case"]] == [s["text"] for s in trial["steps"]]
            and trial["requests"]
            and not any(".holmes." in k for k in trial["requests"]),
            "automated human",
        )
    historical, revised, edits, continuation, horizon = [], [], [], [], []
    paired, paired_edits = [], []
    for rec in blocks:
        case, rep = rec["case"], rec["replicate"]
        data = opening(case)
        runs = rec["runs"]
        require(set(runs) == (set(MAIN) | (set(PILOT) if rep == 1 else set())), "unexpected arms")
        for arm, doc in runs.items():
            evidence.check(doc, arm, case, rep, data)
        upstream.verify(rec["historical"], upstream.archived(case, rep))
        upstream.verify(rec["upstream"], runs["evolving"])
        replay.verify(rec["intervention"], runs["coupled"])
        if rep == 1:
            continuation.append(
                dict(
                    case=case,
                    **{
                        a: dict(evidence.counts(runs[a], 18), **runs[a]["audit"]["progress"][17])
                        for a in ("final", "coupled")
                    },
                )
            )
        if info["reader"]:
            item = rec["reader"]
            revised.extend(narrate.verify_reader(case, rep, item, runs))
            raw, sample = runs["coupled"], item["sample"]
            original = narrate.slots(raw)[0]
            final = narrate.render(raw, sample["edits"], mark_cuts=True)
            edits.append(
                dict(
                    case=case,
                    replicate=rep,
                    eligible=sample["eligible"],
                    changed=len(sample["edits"]),
                    old=sum(map(count, original)),
                    new=sum(map(count, final)),
                    cuts=len(final) - len(narrate.render(raw, sample["edits"])),
                )
            )
        else:
            require(rec["reader"] is None, "undeclared secondary comparison")
        if info.get("symmetric"):
            stats, extra = presentation.audit(case, rep, runs, rec["symmetric"], rec["reader"]["sample"])
            paired_edits.append(stats)
            paired.extend(extra)
        else:
            require(rec.get("symmetric") is None, "undeclared render control")
        required = plan(case, rep, runs, info["volume"])
        require(set(required) == set(rec["reviews"]), "unbalanced judgments")
        for k, (pkg, meta) in required.items():
            row = verify(rec["reviews"][k], pkg, meta)
            if k.startswith("archive/"):
                historical.append(row)
            elif k.startswith("horizon/"):
                horizon.append(row)
    include = (*TRACKS, "volume") if info["volume"] else TRACKS
    main_block = select(blocks, MAIN, include)
    held_out = [r for r in main_block if r["replicate"] != 1]
    result = dict(
        pilot=metrics(select(blocks, PILOT, TRACKS, True), PILOT),
        main=metrics(main_block, MAIN, include),
        held_out=metrics(held_out, MAIN, include),
        archive=grouped_effect(historical),
        continuation=continuation,
        horizon=pair(horizon, "coupled", "final", "script"),
        replays={k: upstream.display_stats([b[k] for b in blocks]) for k in ("historical", "upstream")},
        reviews=sum(len(b["reviews"]) for b in blocks) + len(revised) + len(paired),
        blocks_sha256=digest(blocks),
    )
    if revised:
        result["reader"] = dict(
            edits=edits,
            comparisons=len(revised),
            pairs={a: pair(revised, "narrated", a, "script") for a in MAIN},
        )
    if paired:
        result["symmetric"] = dict(
            edits=paired_edits,
            comparisons=len(paired),
            contrast=pair(paired, "joint", "plain", "script"),
            control=pair(paired, "plain", "final", "script"),
        )
    return result


def load():
    blocks = [read(PUBLIC / "blocks" / f"{c}{rep}.json") for c, rep in BLOCKS]
    info = read(PUBLIC / "protocol.json")
    result = summarize(blocks, info)
    require(result == read(PUBLIC / "summary.json"), "summary changed")
    return blocks, info, result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--export", action="store_true", help="needs private caches and the upstream repository"
    )
    p.add_argument(
        "--volume", action="store_true", help="export a secondary matched-volume dialogue check"
    )
    p.add_argument("--reader", action="store_true", help="export the reader-only narration control")
    p.add_argument(
        "--symmetric", action="store_true", help="render both native arms with the same policy"
    )
    args = p.parse_args()
    if args.export:
        export(args.volume, args.reader, args.symmetric)
    _, info, result = load()
    print("Verified", result["reviews"], "anonymous comparisons")
    for part in ("pilot", "main", "held_out"):
        print(part)
        section = result[part]
        for arm, scores in section["script"]["board"].items():
            dialog = section["dialogue"]["board"][arm]["mean"]
            print(
                f'  {arm:10} PC {scores["PC"]:.3f}  script {scores["mean"]:.3f}  dialogue {dialog:.3f}'
            )
    print("Estimated CNY", info["usage"]["estimated_cny"])


if __name__ == "__main__":
    main()
