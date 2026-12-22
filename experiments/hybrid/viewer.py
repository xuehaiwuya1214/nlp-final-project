"""Readable, offline review packets. Bind each highlighted line to its own input."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from experiments.judge import RUBRICS
from experiments.study.common import read, require
from experiments.study.windows import reading
from experiments.tempo.protocol import opening
from .generate import PUBLIC, ARMS
from .__main__ import assemble
from .review import baseline


def timeline(case, rep, horizon):
    """Compare actually audible dialogue with the omniscient reading sample."""
    methods = baseline(case, rep)["runs"]
    methods["hybrid"] = read(PUBLIC / "blocks" / f"{case}{rep}.json")["hybrid"]
    stop = min((horizon or 8) + 2, *(methods[a]["audit"]["units"] for a in ARMS))
    result = {}
    for arm in ARMS:
        doc = methods[arm]
        audit = doc["audit"]
        rows = doc["rows"] + doc.get("tail", [])
        out = []
        for i, point in enumerate(audit["proof"]["steps"][:stop], 1):
            speech = [e for e in audit["links"] if e["step"] == i and e["kind"] == "speech"]
            heard = sum("holmes" in e["to"] for e in speech)
            incoming = sum("holmes" in e["to"] and e["who"] != "holmes" for e in speech)
            text = reading([r for r in rows if r["step"] == i])
            require(text and point["step"] == i, "missing story action")
            out.append(
                dict(
                    heard=heard,
                    incoming=incoming,
                    other=len(speech) - heard,
                    text=text,
                    tool=point["tool"],
                    calls=len(point["calls"]),
                    records=audit["progress"][i - 1]["verified"],
                )
            )
        result[arm] = out
    return result


def package():
    spec = read(PUBLIC / "protocol.json")
    blocks, result = assemble(spec)
    require(read(PUBLIC / "summary.json") == result, "changed summary")
    cases = []
    for b in blocks:
        record = dict(
            title=opening(b["case"])["title"],
            start=b["replicate"],
            key=b["case"],
            scenes={},
            stats=b["stats"],
            timeline=timeline(b["case"], b["replicate"], spec["horizon"]),
        )
        if "steps" in spec["views"]:
            for arm in ARMS:
                prefix = record["timeline"][arm][: spec["horizon"]]
                require(
                    [t for row in prefix for t in row["text"]] == b["texts"]["steps"][arm],
                    "timeline and judge saw different transcripts",
                )
                require(
                    sum(r["calls"] for r in prefix) == b["stats"][arm]["calls"]
                    and sum(r["heard"] + r["other"] for r in prefix) == b["stats"][arm]["spoken"],
                    "different event counts",
                )
        for view in spec["views"]:
            text = b["texts"][view]
            reviews = {a: [] for a in ARMS}
            for name, v in b["reviews"].items():
                if not name.split("/")[1].startswith(view):
                    continue
                for i, a in enumerate(v["order"]):
                    scores = v["scores"]["AB"[i]]
                    require(all(1 <= int(x[1]) <= len(text[a]) for x in scores.values()), "bad quote id")
                    reviews[a].append(dict(against=v["order"][1 - i], pos=i, scores=scores))
            require(all(len(reviews[a]) == 4 for a in ARMS), "missing swap")
            record["scenes"][view] = dict(text=text, judgments=reviews, measure=b["measures"][view])
        cases.append(record)
    return dict(
        arms=ARMS,
        cases=cases,
        views=spec["views"],
        n=result["reviews"],
        horizon=spec["horizon"],
        board={v: t["board"] for v, t in result["views"].items()},
        rubric={k: s for t in RUBRICS.values() for k, s in t.items()},
    )


def build(check=False):
    data = package()
    src = Path(__file__).with_name("reader.html").read_text(encoding="utf8")
    safe = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    output = src.replace("/*REVIEW_DATA*/", safe)
    dest = PUBLIC / "index.html"
    if check:
        require(dest.read_text(encoding="utf8") == output, "outdated viewer")
    else:
        dest.write_text(output, encoding="utf8", newline="\n")
    print(
        len(data["cases"]),
        "matched starts,",
        data["n"],
        "reviews,",
        len(output.encode("utf-8")),
        "bytes",
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check", action="store_true")
    build(p.parse_args().check)
