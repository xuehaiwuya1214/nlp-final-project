"""Replay the authors' simulator against the private cache, without any HTTP client."""

from __future__ import annotations

from collections import Counter
import logging
import random

from experiments.study.common import BASE, EW, ROOT as ARCHIVE, digest, read, require
from experiments.study.external import EWChat, EnoughMaterial, ew_rows, ew_setup, ew_snapshot
from experiments.study.windows import enough
from .protocol import ROOT, old, opening


def archived(case, rep):
    source = old(case, rep)["arms"]["evolving"]
    return dict(
        rows=source["rows"][: source["window"]["n"]],
        seed=source["seed"],
        kernel=source["kernel"],
        input=source["input"],
    )


def upstream_replay(up, case, rep, historical):
    data = opening(case)
    if historical:
        folder = ARCHIVE / f"series{rep}" / "evolving" / case
        doc = archived(case, rep)
    else:
        folder = ROOT / "evolving" / f"{case}{rep}"
        doc = read(folder / "window.json")
    require(doc["kernel"] == EW and doc["input"] == digest(data), "EW mismatch")
    random.seed(doc["seed"])
    chat = EWChat(None, "offline", folder)
    sim = up.StorySimulator(
        chat, chat, up.SimulationConfig(max_scenes=5, max_turns_per_scene=12, max_tokens=3072)
    )
    counter = Counter()
    original = sim.call_model

    def count_task(name, *args, **kwargs):
        counter[name] += 1
        return original(name, *args, **kwargs)

    def capture(result, _):
        rows = ew_rows(result)
        if enough(rows, data, "evolving"):
            require(rows == doc["rows"], "reconstructed EW sample differs")
            audit.update(metadata(doc, result["scenes"]))
            raise EnoughMaterial

    audit = {}
    sim.call_model = count_task
    try:
        result, _ = sim.run_snapshot(ew_snapshot(data), on_progress=capture)
    except EnoughMaterial:
        pass
    else:
        require(result["stop_reason"] != "error" and ew_rows(result) == doc["rows"], "failed EW replay")
        audit.update(metadata(doc, result["scenes"]))
    return dict(**audit, calls=chat.n, tasks=dict(counter))


def metadata(doc, scenes):
    rows = doc["rows"]
    plan = []
    for scene in scenes:
        lines = scene["interactions"]
        updates = scene["world_updates"]
        require(len(lines) == len(updates), "missing state update")
        plan.append(
            dict(
                turns=len(lines),
                cast=len(scene["involved_characters"]),
                changes=sum(bool(w["update_global"] or w["update_location"]) for w in updates),
                reflections=len(scene["character_reflections"]),
            )
        )
    return dict(scenes=plan, public_digest=digest(rows), seed=doc["seed"])


def verify(meta, doc):
    require(
        meta["seed"] == doc["seed"] and meta["public_digest"] == digest(doc["rows"]), "unmatched sample"
    )
    scenes = meta["scenes"]
    require(len(scenes) == max(r["round"] for r in doc["rows"]), "different scene count")
    require(
        len(scenes) <= 5 and all(0 <= s["changes"] <= s["turns"] <= 12 for s in scenes),
        "bad scene length",
    )
    require(sum(s["turns"] for s in scenes) == meta["tasks"]["world_update"], "missed a turn")
    require(sum(meta["tasks"].values()) <= meta["calls"], "impossible request count")


def display_stats(runs):
    seq = [x for run in runs for x in run["scenes"]]
    return dict(
        trials=len(runs),
        single_scene=sum(len(run["scenes"]) == 1 for run in runs),
        hit_cap=sum(s["turns"] == 12 for s in seq),
        turns=sum(s["turns"] for s in seq),
        updates=sum(s["changes"] for s in seq),
        reflections=sum(s["reflections"] for s in seq),
    )


def replay_all(blocks, historical):
    up = ew_setup(BASE / "runs" / "EvolvingWorld")
    original = logging.root.manager.disable
    logging.disable(logging.WARNING)
    try:
        return {c + str(i): upstream_replay(up, c, i, historical) for c, i in blocks}
    finally:
        logging.disable(original)
