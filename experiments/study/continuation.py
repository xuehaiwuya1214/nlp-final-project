"""Supplementary 40 to 60 decision sensitivity check for the two LiveGame versions.

All main files stay read only. Exact replay with a fail-closed client precedes
every continuation. New provider requests carry a different billing prefix.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

from model import ACTOR, db
from .common import (
    CASES,
    ROOT,
    OUTPUT,
    LEDGER,
    REPEATS,
    CAP,
    client,
    digest,
    read,
    require,
    sample,
    save,
    total,
)
from .generate import code_identity, execute
from .native import native_run, native_setup

ARMS = ("live", "final")
LIMIT = 60


def name(arm, case, rep):
    return f"series{rep}/{arm}/{case}", f"extra{rep}/{arm}/{case}"


def initial(arm, case, rep):
    src, dst = name(arm, case, rep)
    raw = read(ROOT / src / "trace.json")
    require(
        raw["complete"]
        and raw["model"] == ACTOR
        and raw["arm"] == arm
        and raw["case"] == case
        and raw["seed"] == rep + 18
        and raw["thinking"] is True
        and raw["input"] == digest(sample(case))
        and raw["kernel"] == code_identity(arm)
        and raw.get("strategy", "react") == "react",
        "bad input",
    )
    require(raw["units"] == 40 or raw["progress"][-1]["concluded"], "short run")
    return src, dst, raw


def check_prefix(raw, first):
    require(
        raw["rows"][: len(first["rows"])] == first["rows"]
        and raw["progress"][: first["units"]] == first["progress"],
        "changed storyline",
    )


def dry_replay(cls, arm, case, rep):
    src, dst, raw = initial(arm, case, rep)
    if raw["progress"][-1]["concluded"]:
        print(src, "retained terminal state", flush=True)
        return False

    def refuse(*args, **kwargs):
        raise AssertionError("New call in prefix replay")

    checkpoint = []

    def record(rows, **other):
        check_prefix(dict(rows=rows, **other), raw)
        require(len(rows) == len(raw["rows"]) and other["units"] == 40, "wrong prefix length")
        checkpoint.append(True)
        return True

    require(read(ROOT / src / "tape.json")["steps"] == 40, "need a full checkpoint")
    native_run(cls, arm, sample(case), refuse, ROOT / src, dst, record, 40, False)
    require(checkpoint == [True], "could not reconstruct prefix")
    print(src, "exact replay", flush=True)
    return True


def continue_story(cls, arm, case, rep, caller):
    if not dry_replay(cls, arm, case, rep) or not caller:
        return
    src, dst, first = initial(arm, case, rep)
    parent = read(ROOT / src / "tape.json")
    path = ROOT / dst / "tape.json"
    if not path.exists():
        save(path, parent)
    else:
        copy = read(path)
        require(
            copy["steps"] >= 40 and all(copy["calls"].get(k) == v for k, v in parent["calls"].items()),
            "resume checkpoint diverged",
        )
    execute(arm, cls, case, caller, f"extra{rep}", rep + 18, LIMIT, True, 3)
    check_prefix(read(ROOT / dst / "trace.json"), first)


def release(arm, case, rep, ledger):
    from .publish import origin_proof, skin

    src, dst, first = initial(arm, case, rep)
    if first["progress"][-1]["concluded"]:
        return None
    work = ROOT / dst
    t = read(work / "trace.json")
    require(
        t["complete"]
        and t["batch"] == f"extra{rep}"
        and all(
            t[k] == first[k] for k in ("input", "kernel", "case", "arm", "model", "thinking", "seed")
        ),
        "different protocol",
    )
    check_prefix(t, first)
    before = read(ROOT / src / "tape.json")["calls"]
    after = read(work / "tape.json")["calls"]
    require(
        before == {k: v for k, v in after.items() if int(k.split(".")[0]) <= 40}, "different response"
    )
    proof = origin_proof(ledger, work, dst, arm, first_part=src)
    return dict(
        parent=src,
        prefix=digest([skin(first["rows"]), first["progress"]]),
        rows=skin(t["rows"][len(first["rows"]) :]),
        progress=t["progress"][40:],
        proof=proof,
        extra=t["usage"],
    )


def extend(base, tail, validate):
    require(
        tail["prefix"] == digest([base["rows"], base["progress"]])
        and base["units"] == 40
        and not base["progress"][-1]["concluded"],
        "different prefix",
    )
    proof = tail["proof"]
    for key in ["steps", "voices", "choices"]:
        require([row for row in proof[key] if row["step"] <= 40] == base["proof"][key], f"changed {key}")
    n = len(tail["progress"]) + 40
    require(40 < n <= LIMIT and all(40 < r["step"] <= n for r in tail["rows"]), "bad extension")
    usage = tail["extra"]
    require(usage["models"] == [ACTOR] and usage["thinking"] > 0 and usage["ok"] > 0, "bad meter")
    r = {
        **base,
        "units": n,
        "progress": base["progress"] + tail["progress"],
        "proof": proof,
        "rows": base["rows"] + tail["rows"],
        "characters": base["characters"] + total(tail["rows"]),
        "usage": {"ok": base["usage"]["ok"] + usage["ok"]},
    }
    validate(r, horizon=LIMIT)
    return r


def summarize(blocks, tails, validate):
    from .metrics import completion, usage

    tails_by_name = {x["parent"]: x for x in tails}
    extended = {a: [] for a in ARMS}
    for b in blocks:
        for arm in ARMS:
            base = b["arms"][arm]
            parent = f'{base["batch"]}/{arm}/{base["case"]}'
            if not base["progress"][-1]["concluded"]:
                base = extend(base, tails_by_name.pop(parent), validate)
            extended[arm].append(base)
    require(not tails_by_name and len(tails) == len({x["parent"] for x in tails}), "extra run")
    return dict(
        horizon=LIMIT,
        runs=len(tails),
        usage=usage([t["extra"] for t in tails]),
        long={a: completion(rows) for a, rows in extended.items()},
    )


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--arm", choices=ARMS)
    ap.add_argument("--series", choices=REPEATS, nargs="+", type=int, default=REPEATS)
    ap.add_argument("--online", action="store_true")
    ap.add_argument("--publish", action="store_true")
    ap.add_argument("--cap", type=float, default=CAP)
    args = ap.parse_args()
    if args.publish:
        require(tuple(args.series) == REPEATS and not args.arm and not args.online, "publish both arms")
        with closing(db(LEDGER)) as ledger:
            rows = [r for a in ARMS for i in REPEATS for c in CASES if (r := release(a, c, i, ledger))]
        print(len(rows), "extensions")
        save(OUTPUT / "continuations.json", rows)
        return
    if not args.arm:
        ap.error("--arm required")
    cls = native_setup(args.arm)
    caller = client(args.cap) if args.online else None
    with ThreadPoolExecutor(max_workers=3) as pool:
        for rep in args.series:
            work = [pool.submit(continue_story, cls, args.arm, c, rep, caller) for c in CASES]
            for job in work:
                job.result()


if __name__ == "__main__":
    main()
