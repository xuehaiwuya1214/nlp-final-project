"""Run only autonomous detectives. Raw author traces stay under runs/."""
from __future__ import annotations

import argparse
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from engine import CASES, KERNELS, Game, ROOT
from model import Client, totals


def save(path, value):
    path = Path(path)
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = path.with_suffix(".partial")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2,
                              default=lambda item: sorted(item) if isinstance(item, set) else str(item)) + "\n",
                   encoding="utf-8")
    tmp.replace(path)


def play(case, client, run, steps, strategy="react", chars=0, kernel=None):
    tag = f"{run}/baker/{case}"
    directory = ROOT / "runs" / tag
    g = Game(case, ask=client, tag=tag, strategy=strategy, strict=True, kernel=kernel or "current")
    tape = directory / "tape.json"
    begin = time.monotonic()
    if tape.exists():
        previous = json.loads(tape.read_text(encoding="utf-8"))
        if kernel is not None and previous["schema"] != KERNELS[kernel]:
            raise ValueError("已有存档使用不同的交互策略，请换用新的运行名。")
        if previous["strategy"] != strategy or previous["case"] != case or previous["schema"] not in KERNELS.values():
            raise ValueError("用不同的运行名开始新实验。")
        g.broker.schema = previous["schema"]
        if "transition" in previous:
            if previous["schema"] != 11 or not 0 < previous["transition"] <= previous["steps"]:
                raise ValueError("续演起点不合法。")
            g.transition = previous["transition"]
            g.broker.schema = 6
        g.broker.tape = previous["calls"]
        g.broker.output.update(previous["calls"])
        g.broker.failures.extend(previous.get("failures", []))
        for _ in range(previous["steps"]):
            g.step()
        g.broker.tape = None
    n = sum(len(re.sub(r"\s", "", x["text"])) for x in g.stage)
    while not g.done and g.rev < steps and (not chars or n < chars):
        start = len(g.story)
        g.step()
        n = sum(len(re.sub(r"\s", "", x["text"])) for x in g.stage)
        trace = dict(case=case, steps=g.rev, strategy=strategy, schema=g.broker.schema,
                     calls=g.broker.output, failures=g.broker.failures)
        if g.transition:
            trace["transition"] = g.transition
        save(tape, trace)
        save(directory / "trace.json", dict(story=g.story, script=g.stage, events=g.events, notes=g.notes, flags=g.flags,
             completed_steps=g.rev, outcome=g.outcome, issues=g.problems, failures=g.broker.failures, chars=n,
             elapsed=round(time.monotonic()-begin, 2), usage=totals(client.path, tag + "/") if client else {}))
        print(case, f"{g.rev}/{steps}", g.clock(), " ".join(s["text"] for s in g.story[start:])[:360], flush=True)
    return g.rev


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", choices=CASES, nargs="+", default=list(CASES))
    parser.add_argument("--run", default="pilot")
    parser.add_argument("--steps", type=int, default=12)
    parser.add_argument("--chars", type=int, default=0, help="stop after a complete turn reaching this many visible characters")
    parser.add_argument("--strategy", choices=["react", "plan"], default="react")
    parser.add_argument("--kernel", choices=KERNELS, help="默认 current，续跑时沿用原存档的版本")
    parser.add_argument("--online", action="store_true")
    parser.add_argument("--cap", type=float, default=10)
    args = parser.parse_args()
    if not args.run.isidentifier() or not 1 <= args.steps <= 40:
        parser.error("use a short run name and 1-40 steps")
    caller = Client(args.cap) if args.online else None
    name = args.run if caller else "offline_" + args.run
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(lambda c: play(c, caller, name, args.steps, args.strategy, args.chars, args.kernel),
                      dict.fromkeys(args.cases)))
    if caller:
        print(totals(caller.path, name + "/baker/"))
