"""Write a portable, script-only reader from the 354 verified review packets."""

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path

from experiments.judge import LABELS, RUBRICS
from experiments.study.common import digest, require
from . import narrate, presentation
from .__main__ import load, plan
from .protocol import PUBLIC

ORDER = ["coupled", "joint", "narrated", "plain", "scene", "relay", "grouped", "final", "evolving"]


def group(key, row):
    if key.startswith("fresh/"):
        return ("pilot_" if set(row["order"]) & {"relay", "scene"} else "") + row["track"]
    return key.split("/")[0]


def package(blocks, info, summary):
    require(info["volume"] and info["reader"] and info["symmetric"], "incomplete report")
    data, texts, ids = {}, [], {}
    sizes = Counter()

    def store(lines):
        key = digest(lines)
        if key not in ids:
            ids[key] = len(texts)
            texts.append(lines)
        return ids[key]

    for rec in blocks:
        case, rep = rec["case"], rec["replicate"]
        key = case + str(rep)
        runs = rec["runs"]
        jobs = plan(case, rep, runs, True)
        responses = dict(rec["reviews"])
        sample = rec["reader"]["sample"]
        for name, tasks in [
            ("reader", narrate.tasks(case, rep, sample, runs)),
            ("symmetric", presentation.tasks(case, rep, runs, rec["symmetric"]["sample"], sample)),
        ]:
            jobs.update({k: (p, m) for k, p, m in tasks})
            responses.update(rec[name]["reviews"])
        require(set(jobs) == set(responses), "dropped review")
        views = {}
        for name, (pkg, meta) in jobs.items():
            row = responses[name]
            mode = group(name, row)
            sizes[mode] += 1
            arms = sorted(row["order"], key=ORDER.index)
            trial = views.setdefault(mode, {}).setdefault(
                "-".join(arms), {"arms": arms, "lines": {}, "ratings": {}}
            )
            values = {}
            for side, arm in zip(("A", "B"), row["order"]):
                material = list(pkg[side].values())
                ix = store(material)
                require(trial["lines"].setdefault(arm, ix) == ix, "different text after swap")
                values[arm] = row["scores"][side]
                require(all(1 <= t[1] <= len(material) for t in values[arm].values()), "bad citation")
            trial["ratings"][row["order"][0]] = values
        for view in views.values():
            for trial in view.values():
                require(set(trial["ratings"]) == set(trial["arms"]), "missing review")
        trigger = rec["intervention"]
        proof = runs["coupled"]["audit"]["proof"]["steps"]
        data[key] = {
            "modes": views,
            "opening": pkg["开场"],
            "intervention": trigger,
            "receipt": proof[trigger["step"] - 1] if trigger else None,
        }
    require(sum(sizes.values()) == summary["reviews"] == 354, "unbalanced sample")
    require(
        sizes
        == dict(
            script=54,
            dialogue=54,
            volume=54,
            pilot_script=30,
            pilot_dialogue=30,
            archive=36,
            horizon=6,
            reader=54,
            symmetric=36,
        ),
        "wrong attribution",
    )
    return dict(
        data=data,
        texts=texts,
        labels=LABELS,
        details={k: v for d in RUBRICS.values() for k, v in d.items()},
        sizes=dict(sizes),
        n=summary["reviews"],
    )


def build(check=False):
    view = package(*load())
    file = PUBLIC / "index.html"
    template = Path(__file__).with_name("reader.html").read_text(encoding="utf8")
    safe = json.dumps(view, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    out = template.replace("/*__DATA__*/", safe)
    if check:
        require(file.read_text(encoding="utf8") == out, "stale reader")
    else:
        file.write_text(out, encoding="utf8", newline="\n")
    print(view["n"], "reviews", len(view["texts"]), "unique windows", len(out.encode("utf8")), "bytes")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check", action="store_true")
    build(p.parse_args().check)
