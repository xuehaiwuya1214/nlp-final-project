"""Run autonomous Holmes through the live game or reproduce an archived experiment."""

from __future__ import annotations

import argparse
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from engine import CASES, KERNELS, Game, ROOT
from live import LiveGame
from model import Client, MAX_CAP, totals

LIVE = "live"


def save(path, value):
    path = Path(path)
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = path.with_suffix(".partial")
    tmp.write_text(
        json.dumps(
            value,
            ensure_ascii=False,
            indent=2,
            default=lambda item: sorted(item) if isinstance(item, set) else str(item),
        )
        + "\n",
        encoding="utf-8",
    )
    tmp.replace(path)


def saved_kernel(tape):
    # LiveGame shares the base Game schema. Old tapes have no explicit marker.
    if tape.get("kernel") == LIVE:
        if tape["schema"] != KERNELS["current"] or "transition" in tape:
            raise ValueError("实时存档版本不兼容，请换用新的运行名。")
        return LIVE
    for name, schema in KERNELS.items():
        if tape["schema"] == schema and tape.get("kernel", name) == name:
            return name
    raise ValueError("无法识别已有存档的版本。")


def select_kernel(requested, online, saved):
    versions = set(saved)
    if requested is not None:
        versions.add(requested)
    if len(versions) > 1:
        raise ValueError("已有存档使用不同的交互策略，请换用新的运行名。")
    kernel = next(iter(versions), LIVE if online else "current")
    if kernel == LIVE and not online:
        raise ValueError("实时内核需要 --online。")
    return kernel


def play(case, client, run, steps, strategy="react", chars=0, kernel=None):
    tag = f"{run}/baker/{case}"
    directory = ROOT / "runs" / tag
    tape = directory / "tape.json"
    previous = json.loads(tape.read_text(encoding="utf-8")) if tape.exists() else None
    kernel = select_kernel(
        kernel, client is not None, [saved_kernel(previous)] if previous is not None else []
    )
    if kernel == LIVE:
        g = LiveGame(case, ask=client, tag=tag, strategy=strategy, strict=True)
    else:
        g = Game(case, ask=client, tag=tag, strategy=strategy, strict=True, kernel=kernel)
    begin = time.monotonic()
    if previous is not None:
        if previous["strategy"] != strategy or previous["case"] != case:
            raise ValueError("用不同的运行名开始新实验。")
        g.broker.schema = previous["schema"]
        if "transition" in previous:
            if previous["schema"] != 11 or not 0 < previous["transition"] <= previous["steps"]:
                raise ValueError("续演起点不合法。")
            g.transition = previous["transition"]
            g.broker.schema = 6
        g.broker.tape = previous["calls"]
        # LiveGame checks each speech/letter against the role's own response
        # during replay as well as during generation.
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
        trace = dict(
            case=case,
            steps=g.rev,
            strategy=strategy,
            schema=g.broker.schema,
            calls=g.broker.output,
            failures=g.broker.failures,
        )
        if kernel == LIVE:
            trace["kernel"] = LIVE
        if g.transition:
            trace["transition"] = g.transition
        save(tape, trace)
        # Count the run prefix, including every session id if generation resumed.
        save(
            directory / "trace.json",
            dict(
                story=g.story,
                script=g.stage,
                events=g.events,
                notes=g.notes,
                flags=g.flags,
                completed_steps=g.rev,
                outcome=g.outcome,
                issues=g.problems,
                failures=g.broker.failures,
                chars=n,
                elapsed=round(time.monotonic() - begin, 2),
                usage=totals(client.path, tag + "/") if client else {},
                **({"kernel": LIVE} if kernel == LIVE else {}),
            ),
        )
        print(
            case,
            f"{g.rev}/{steps}",
            g.clock(),
            " ".join(s["text"] for s in g.story[start:])[:360],
            flush=True,
        )
    return g.rev


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", choices=CASES, nargs="+", default=list(CASES))
    parser.add_argument("--run", default="pilot")
    parser.add_argument("--steps", type=int, default=12)
    parser.add_argument(
        "--chars",
        type=int,
        default=0,
        help="stop after a complete turn reaching this many visible characters",
    )
    parser.add_argument("--strategy", choices=["react", "plan"], default="react")
    parser.add_argument(
        "--kernel",
        choices=(LIVE, *KERNELS),
        help="在线新局默认 live，与网页共用 LiveGame。current、verified 等用于历史 Game 实验。续跑默认沿用存档。",
    )
    parser.add_argument("--online", action="store_true", help="调用模型。省略时只进行旧版规则演练。")
    parser.add_argument("--cap", type=float, default=MAX_CAP, help="本项目本地账本的累计人民币预算")
    args = parser.parse_args(argv)
    if not args.run.isidentifier() or not 1 <= args.steps <= 40:
        parser.error("use a short run name and 1-40 steps")
    name = args.run if args.online else "offline_" + args.run
    # A previously interrupted multi-case experiment may have saved only one
    # case. Use its kernel for the whole batch, including unstarted cases.
    saved = (
        saved_kernel(json.loads(path.read_text(encoding="utf-8")))
        for path in (ROOT / "runs" / name / "baker").glob("*/tape.json")
    )
    try:
        kernel = select_kernel(args.kernel, args.online, saved)
    except ValueError as error:
        parser.error(str(error))
    if args.online:
        print("实时自主调查 · LiveGame" if kernel == LIVE else f"历史版本实验 · Game {kernel}")
        caller = Client(args.cap, thinking="live" if kernel == LIVE else True)
    else:
        print(f"历史规则演练 · Game {kernel} · 不调用模型")
        caller = None
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(
            pool.map(
                lambda c: play(c, caller, name, args.steps, args.strategy, args.chars, kernel),
                dict.fromkeys(args.cases),
            )
        )
    if caller:
        print(totals(caller.path, name + "/baker/"))


if __name__ == "__main__":
    main()
