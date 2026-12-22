"""Build a static, single-file reading room from the same anonymized scoring packets."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from experiments.judge import LABELS, RUBRICS
from .__main__ import current, verify_block
from .causal import public_line
from .common import CASES, FINAL, REPEATS, OUTPUT, ROOT, read, require
from .metrics import aggregate, INTERNAL
from .outcomes import audit
from .continuation import ARMS

TEMPLATE = Path(__file__).with_name("explorer.html")


def to_page(data):
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    safe = text.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    probes = TEMPLATE.with_name("probes.js").read_text(encoding="utf-8")
    return (
        TEMPLATE.read_text(encoding="utf-8").replace("/*PROBES*/", probes).replace("<!--DATA-->", safe)
    )


def explore(preview=False):
    reps = (1,) if preview else REPEATS
    cases = {c: current(c) for c in CASES}
    blocks = [read(OUTPUT / "blocks" / f"{case}{i}.json") for case in CASES for i in reps]
    windows = [verify_block(b, cases[b["case"]]) for b in blocks]
    stats = aggregate(blocks, windows)
    first = blocks[0]
    stats.update(
        runtime=FINAL,
        model=first["arms"]["final"]["model"],
        judge_model=first["reviews"][0]["model"],
        fingerprints={k: r["kernel"] for k, r in first["arms"].items()},
    )
    tails = {}
    if preview:
        stats["gates"] = audit(blocks, [])
    else:
        stats = read(OUTPUT / "summary.json")
        tails = {t["parent"]: t for t in read(OUTPUT / "continuations.json")}
    result = dict(
        stats=stats,
        reps=list(reps),
        preview=preview,
        books={},
        labels=LABELS,
        rubrics={k: v for track in RUBRICS.values() for k, v in track.items()},
    )
    if not preview:
        result["probes"] = {
            "memory": read(OUTPUT / "memory_test.json")["trials"],
            "causal": read(OUTPUT / "causal.json"),
            "travel": [r for r in read(OUTPUT / "travel.json")["trials"] if r["batch"] != "pilot"],
            "theatre": read(OUTPUT / "theatre.json"),
        }
        lookup = {(b["case"], b["arms"]["final"]["batch"]): b["arms"]["final"] for b in blocks}
        for item in result["probes"]["causal"]["operations"]:
            item["line"] = public_line(lookup[item["case"], item["batch"]], item)
    for c, data in cases.items():
        result["books"][c] = dict(
            title=data["title"].strip("《》"),
            intro=data["opening"],
            goals=read(OUTPUT.parents[1] / "data" / "outcomes" / (c + ".json")),
            tools={k: v["label"] for k, v in data["ingredients"]["tools"].items()},
            facts={k: v["text"] for k, v in data["ingredients"]["materials"].items()},
            locations={k: v["name"] for k, v in data["places"].items()},
            cast={k: v["card"]["name"] for k, v in data["actors"].items()},
            rounds={},
        )
    for b, packets in zip(blocks, windows):
        orders = {r["track"] + "." + ".".join(r["order"]): r["scores"] for r in b["reviews"]}
        trajectories = {}
        for a in INTERNAL:
            base = b["arms"][a]
            tail = tails.pop(f'{base["batch"]}/{a}/{b["case"]}', None) or {}
            receipts = tail.get("proof", base["proof"])
            require(a in ARMS or not tail, "unexpected continuation")
            trajectories[a] = dict(
                rows=base["rows"] + tail.get("rows", []),
                progress=base["progress"] + tail.get("progress", []),
                choices=receipts["choices"],
                steps=receipts["steps"],
                voices=receipts["voices"],
                main=base["units"],
            )
        result["books"][b["case"]]["rounds"][str(b["replicate"])] = dict(
            packets=packets, scores=orders, paths=trajectories
        )
    require(not tails, "unknown continuations")
    return to_page(result)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--preview", action="store_true", help="First replicate only, under runs/")
    p.add_argument("--verify", action="store_true")
    args = p.parse_args()
    out = (ROOT if args.preview else OUTPUT) / "index.html"
    code = explore(args.preview)
    if args.verify:
        require(out.read_text(encoding="utf8") == code, "stale explorer")
    else:
        out.write_text(code, encoding="utf8", newline="\n")
    print("Verified" if args.verify else "Built", out, len(code), "characters")


if __name__ == "__main__":
    main()
