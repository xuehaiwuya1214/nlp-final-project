"""Generate and resume autonomous Hybrid runs for matched comparisons."""

from __future__ import annotations

import argparse
import getpass
import os
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import time
import warnings

from experiments.study.common import BASE, CASES, REPEATS, digest, read, require, save, total
from experiments.study.native import native_run
from experiments.study.windows import enough
from experiments.tempo.generate import kernel
from experiments.tempo.protocol import opening
from model import ACTOR, Client, BudgetError, ModelError, totals
from .game import HybridGame

ROOT = BASE / "runs" / "hybrid"
PUBLIC = BASE / "results" / "hybrid"
LEDGER = ROOT / "usage.sqlite"
ARMS = ("final", "coupled", "hybrid")


def identity():
    return digest([kernel("coupled")[1], Path(__file__).with_name("game.py").read_text(encoding="utf8")])


def connect(cap):
    require(os.getenv("PYTHONHASHSEED") == "0", "set PYTHONHASHSEED=0 before starting")
    require(cap > 0, "set an explicit cumulative cap for this experiment")
    api = os.getenv("DASHSCOPE_API_KEY", "").strip()
    if not api:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            api = getpass.getpass("Bailian key (hidden): ").strip()
    require(api, "missing credential")
    return Client(cap, key=api, thinking=True, path=LEDGER)


def generate(case, rep, client, steps, extend=False):
    data = opening(case)
    folder = ROOT / f"{case}{rep}"
    tag = f"hybrid/{case}{rep}"
    info = dict(
        case=case,
        replicate=rep,
        arm="hybrid",
        input=digest(data),
        kernel=identity(),
        model=ACTOR,
        thinking=True,
        seed=None,
    )
    path, window = folder / "trace.json", folder / "window.json"
    if (folder / "protocol.json").is_file():
        require(read(folder / "protocol.json") == info, "kernel or data changed, use a fresh directory")
    else:
        save(folder / "protocol.json", info)
    if (
        path.is_file()
        and read(path).get("complete")
        and (read(path)["units"] >= steps or window.exists() and not extend)
    ):
        return

    def store(rows, **stats):
        ready = enough(rows, data, "hybrid")
        doc = dict(**info, rows=rows, ready=ready, characters=total(rows), **stats)
        save(path, doc)
        if ready and not window.is_file():
            save(window, dict(doc, usage=totals(LEDGER, tag + "/")))
        print(tag, stats["units"], doc["characters"], "window" if ready else "", flush=True)
        return ready

    for retry in range(3):
        try:
            native_run(HybridGame, "hybrid", data, client, folder, tag, store, steps, extend)
            break
        except BudgetError:
            raise
        except ModelError as exc:
            if retry == 2 or str(exc).startswith(("http_4", "size_limit")):
                raise
            time.sleep(2)
    save(path, dict(read(path), complete=True, usage=totals(LEDGER, tag + "/")))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cap", type=float, required=True)
    parser.add_argument("--cases", nargs="+", choices=CASES, default=CASES)
    parser.add_argument("--rep", nargs="+", type=int, choices=REPEATS, default=REPEATS)
    parser.add_argument("--steps", type=int, choices=range(1, 41), default=40)
    parser.add_argument("--extend", action="store_true")
    parser.add_argument("--jobs", type=int, choices=range(1, 10), default=3)
    args = parser.parse_args()
    client = connect(args.cap)
    blocks = [(case, rep) for rep in dict.fromkeys(args.rep) for case in dict.fromkeys(args.cases)]
    with ThreadPoolExecutor(max_workers=args.jobs) as ex:
        futures = {
            ex.submit(generate, case, rep, client, args.steps, args.extend): (case, rep)
            for case, rep in blocks
        }
        bad = []
        for task in as_completed(futures):
            try:
                task.result()
            except ModelError as exc:
                print(futures[task], str(exc), flush=True)
                bad.append(futures[task])
    print(totals(LEDGER), flush=True)
    if bad:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
