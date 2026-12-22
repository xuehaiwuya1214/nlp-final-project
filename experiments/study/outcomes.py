"""Reconstruct terminal evidence gates from published materials and committed actions."""

from __future__ import annotations
from types import SimpleNamespace
from engine import NEEDED, Game
from .common import BASE, read, require


def inspect_end(proof, end, case):
    candidates = read(BASE / "data" / "outcomes" / f"{case}.json")
    known = set(proof["known"])
    actions = proof["steps"]
    require(len(known) == end["verified"] and len(actions) == end["step"], "different terminal evidence")
    inferred = {
        r["action"].removeprefix("deduce.")
        for r in actions
        if r["tool"] == "inspect" and r["action"].startswith("deduce.")
    }
    topics = {k.split(".")[0] for k in known | inferred}
    state = SimpleNamespace(known=lambda: known, topics=lambda: topics, flags=dict(inferences=inferred))
    paths = []
    for i, row in enumerate(candidates):
        if not row["correct"]:
            continue
        missing = []
        for t in row["requires"]:
            parts = NEEDED.get(t, set()) - known
            if parts:
                missing.extend(sorted(parts))
            elif t not in topics:
                missing.append(t + ".*")
            if t in ("scent", "likeness") and not any(k.startswith(t + ".") for k in inferred):
                missing.append("deduce." + t)
        require((not missing) == Game.supported(state, row), "terminal evidence mismatch")
        paths.append(dict(option=i, missing=missing))
    require(end["can_solve"] == any(not p["missing"] for p in paths), "wrong eligibility flag")
    choice = [int(a["action"]) for a in actions if a["tool"] == "solve"]
    require(len(choice) <= 1 and all(0 <= i < len(candidates) for i in choice), "invalid selection")
    require(
        not choice or end["concluded"] and Game.supported(state, candidates[choice[0]]),
        "unsupported verdict",
    )
    require(
        end["correct"] == bool(choice and candidates[choice[0]]["correct"]), "incorrect verdict score"
    )
    return dict(paths=paths, choice=choice[0] if choice else None)


def audit(blocks, tails):
    results = {}
    for b in blocks:
        for a, r in b["arms"].items():
            if "proof" not in r:
                continue
            key = f'{r["batch"]}/{a}/{r["case"]}'
            results[key] = dict(main=inspect_end(r["proof"], r["progress"][-1], r["case"]))
    for entry in tails:
        key = entry["parent"]
        results[key]["extra"] = inspect_end(entry["proof"], entry["progress"][-1], key.split("/")[-1])
    return results
