"""Build and verify a standalone, offline evidence reader for all paired judgements."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from experiments.archive import RESULTS, verify
from experiments.judge import LABELS, RUBRICS


def render(datasets, report):
    trials = {}
    for run, rows in datasets.items():
        cases = {}
        for c, row in rows.items():
            cases[c] = dict(name=row["common"]["案名"], intro=row["common"]["开场"],
                            samples=row["samples"], reviews={k: [dict(order=x["order"], scores=x["scores"])
                            for x in vals] for k, vals in row["reviews"].items()})
        trials[run] = dict(cases=cases, summary=report[run])
    obj = dict(runs=trials, rubrics=RUBRICS, labels=LABELS)
    data = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    template = Path(__file__).with_name("report.html").read_text(encoding="utf-8")
    if template.count("__DATA__") != 1:
        raise ValueError("Expected exactly one data block")
    return template.replace("__DATA__", data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="check that the committed file is current")
    opts = parser.parse_args()
    target = RESULTS / "index.html"
    source = render(*verify())
    if opts.check:
        if not target.is_file() or target.read_text(encoding="utf-8") != source:
            raise ValueError("Rebuild results/index.html with python -m experiments.reader")
    else:
        target.write_bytes(source.encode("utf-8"))
    print("Offline evidence reader OK")
