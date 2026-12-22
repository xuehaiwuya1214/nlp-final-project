"""Publish reader-facing records, validated request IDs and anonymous reviews.

Private model responses, full prompts, internal deliberations, transaction
IDs and credentials stay outside the checkout. No network access is needed.
"""

from __future__ import annotations

import argparse
from collections import Counter
from contextlib import closing

from experiments.live_audit import plan_sources, utterances, verify_usage
from model import ACTOR, db
from .common import (
    ARMS,
    CASES,
    LEDGER,
    OUTPUT,
    ROOT,
    REPEATS,
    digest,
    judge_info,
    read,
    require,
    sample,
    save,
)
from .generate import code_identity
from .review import inputs, materials, orders, verify

NATIVE = ("prior", "live", "final")


def skin(rows):
    # Upstream systems supply different fields. These fields are sufficient
    # to regenerate exactly the same script and speaker samples.
    public = {"actor", "kind", "place", "round", "step", "speech", "text", "time", "to"}
    return [{k: v for k, v in row.items() if k in public} for row in rows]


def withheld_lines(events):
    """Expose why there may be no spoken line, without exposing rejected drafts."""
    by_step = {}
    for i, e in enumerate(events):
        if e["kind"] != "withheld":
            continue
        rewrites = events[max(0, i - 2) : i]
        require(
            len(rewrites) == 2
            and all(
                v["step"] == e["step"] and v["who"] == e["who"] and v["kind"] == "rewrite"
                for v in rewrites
            ),
            "unknown withholding reason",
        )
        by_step.setdefault(e["step"], []).append(
            dict(actor=e["who"], event=e["id"], attempts=[v["id"] for v in rewrites])
        )
    return by_step


def origin_proof(db, src, tag, arm, *, first_part=None):
    tape = read(src / "tape.json")
    private = read(src / "private.json")
    calls, events = tape["calls"], private["events"]
    if first_part is None:
        status = verify_usage(dict(tag=tag, calls=calls), db)
    else:
        old = {k: v for k, v in calls.items() if int(k.split(".")[0]) <= 40}
        new = {k: v for k, v in calls.items() if k not in old}
        require(old and new and len(old) + len(new) == len(calls), "missing continuation")
        status = dict(
            Counter(verify_usage(dict(tag=first_part, calls=old), db))
            + Counter(verify_usage(dict(tag=tag, calls=new), db))
        )
    by_id = {e["id"]: e for e in events}
    acted = [e for e in events if e["kind"] == "act"]
    require(tape["steps"] == len(acted), "no receipt for a step")
    proofs = []
    if arm != "prior":
        # Verify attributed lines against the actor-specific provider response
        # here. Do not distribute the content of an unopened envelope.
        for row in utterances(dict(events=events, calls=calls)):
            event = by_id[row["event"]]
            proofs.append(
                {
                    **{k: v for k, v in row.items() if k != "text"},
                    "step": event["step"],
                    "digest": digest(row["text"]),
                    "recipients": event["to"],
                }
            )
    plans = plan_sources(events, calls, allow_unlabelled=arm == "prior")
    withheld = withheld_lines(events) if arm != "prior" else {}
    receipts = []
    for a in acted:
        n = a["step"]
        require(
            a.get("controller") == "agent" or arm == "prior" and "controller" not in a, "not autonomous"
        )
        proof = dict(
            step=n,
            event=a["id"],
            at=a["at"],
            time=a["time"],
            tool=a["tool"],
            action=a["action"],
            calls=[k for k in calls if k.startswith(str(n) + ".")],
        )
        if n in plans:
            proof["plan"] = plans[n]
        if n in withheld:
            proof["withheld"] = withheld[n]
        origin = [e for e in events if e["kind"] == "intention_step" and e["step"] == n]
        if origin:
            require(len(origin) == 1 and origin[0]["execution"] == a["id"], "invalid intention receipt")
            e = origin[0]
            proof["intention"] = dict(
                goal=e["goal"],
                origin=e["origin"],
                result=e["text"],
                new_information=e["new_information"],
            )
        receipts.append(proof)
    # Count commitments even when they fail on arrival. No backstage
    # proposal text, possible endings or internal hypothesis are released.
    decisions = [{"step": e["step"], "goal": e["choice"]} for e in events if e["kind"] == "commitment"]
    return dict(
        steps=receipts,
        choices=decisions,
        voices=proofs,
        issues=private["issues"],
        counts=dict(Counter(e["kind"] for e in events)),
        requests=status,
        calls=len(calls),
        known=private["known"],
    )


def export_run(db, case, batch, arm, *, planned=False):
    tag = f"{batch}/{arm}/{case}"
    folder = ROOT / tag
    tr = read(folder / "trace.json")
    window = read(folder / "window.json")
    for k in ("case", "arm", "batch", "kernel", "input", "model", "thinking", "seed"):
        require(tr[k] == window[k], "inconsistent trace and window")
    require(tr["kernel"] == code_identity(arm), "kernel changed")
    require(tr["complete"] and tr["input"] == digest(sample(case)), "unfinished / changed facts")
    require(tr["rows"][: len(window["rows"])] == window["rows"], "bad early stop")
    require((tr.get("strategy", "react") == "plan") == planned, "controller variant mismatch")
    result = {
        k: tr[k]
        for k in (
            "case",
            "arm",
            "batch",
            "kernel",
            "model",
            "input",
            "thinking",
            "seed",
            "characters",
            "units",
            "usage",
            "recoveries",
        )
    }
    result["rows"] = skin(tr["rows"])
    result["window"] = dict(
        n=len(window["rows"]),
        units=window["units"],
        usage=window["usage"],
        ready=window["ready"],
        characters=window["characters"],
    )
    if arm in NATIVE:
        result.update(
            progress=tr["progress"],
            proof=origin_proof(db, folder, tag, arm),
            strategy=tr.get("strategy", "react"),
        )
    return result


def clips(runlist):
    return {arm: dict(rows=r["rows"][: r["window"]["n"]]) for arm, r in runlist.items()}


def export_block(db, case, replicate, *, with_reviews=True):
    data = sample(case)
    items = {a: export_run(db, case, f"series{replicate}", a) for a in ARMS}
    common = judge_info(data)
    tasks = materials(data, clips(items))
    reviews = []
    if with_reviews:
        for track, samples in tasks.items():
            for order in orders(track):
                name, pkg, meta = inputs(case, replicate, common, samples, track, order)
                row = verify(read(ROOT / "reviews" / (name + ".json")), pkg, meta)
                require(row["usage"]["calls"] == len(row["retried"]) + 1, "unaccounted retries")
                reviews.append(
                    {
                        **meta,
                        "usage": row["usage"],
                        "scores": row["scores"],
                        "retries": len(row["retried"]),
                    }
                )
    return dict(case=case, replicate=replicate, arms=items, reviews=reviews)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--series", type=int, nargs="+", choices=REPEATS, default=REPEATS)
    p.add_argument("--plans", action="store_true", help="Also publish the supplementary planning runs")
    p.add_argument(
        "--validate-runs", action="store_true", help="Check available traces without publishing"
    )
    args = p.parse_args()
    with closing(db(LEDGER)) as ledger:
        for r in args.series:
            for c in CASES:
                if args.validate_runs:
                    for a in ARMS:
                        path = ROOT / f"series{r}" / a / c / "trace.json"
                        if path.is_file() and read(path).get("complete"):
                            item = export_run(ledger, c, f"series{r}", a)
                            print(r, c, a, item["units"], len(item.get("proof", {}).get("voices", [])))
                    continue
                block = export_block(ledger, c, r)
                save(OUTPUT / "blocks" / f"{c}{r}.json", block)
                print(c, r, len(block["reviews"]), "reviews")
        if args.plans and not args.validate_runs:
            plan = [export_run(ledger, c, "planning", "final", planned=True) for c in CASES]
            save(OUTPUT / "planning.json", plan)


if __name__ == "__main__":
    main()
