"""Generate or resume one study arm. Each archive runs in its own interpreter."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import time

from model import ACTOR, BASE, ModelError
from .common import (
    ARMS,
    CASES,
    PRIOR,
    LIVE,
    BW,
    EW,
    ROOT,
    CAP,
    checked_name,
    client,
    cost,
    digest,
    read,
    require,
    sample,
    save,
    total,
)
from .windows import enough


def code_identity(arm):
    if arm == "final":
        return digest({x.name: x.read_text(encoding="utf8") for x in sorted(BASE.glob("*.py"))})
    return {"prior": PRIOR, "live": LIVE, "bookworld": BW, "evolving": EW}[arm]


def load_arm(arm, source=None, online=False):
    if arm in ("prior", "live", "final"):
        from .native import native_setup

        return native_setup(arm)
    from .external import bw_setup, ew_setup

    if arm == "bookworld":
        return bw_setup(source or BASE / "runs" / "BookWorld", online)
    return ew_setup(source or BASE / "runs" / "EvolvingWorld")


def execute(arm, up, case, caller, batch, seed, steps, long_run, tries, strategy="react"):
    data = sample(case)
    tag = f"{batch}/{arm}/{case}"
    folder = ROOT / tag
    trace = folder / "trace.json"
    base = dict(
        case=case,
        arm=arm,
        batch=batch,
        seed=seed,
        kernel=code_identity(arm),
        model=ACTOR,
        input=digest(data),
        thinking=caller.thinking if caller else True,
    )
    if strategy == "plan":
        base["strategy"] = strategy
    if trace.exists() and caller:
        existing = read(trace)
        require(existing.get("strategy", "react") == strategy, "controller changed")
        require({k: existing[k] for k in base} == base, "refuse to mix protocols")
        if existing.get("complete") and not (
            long_run and existing["units"] < steps and not existing["progress"][-1]["concluded"]
        ):
            print(tag, "already generated")
            return
    t0 = time.monotonic()
    history = []
    if (folder / "errors.json").is_file():
        history = read(folder / "errors.json")

    def record(rows, **stats):
        ready = enough(rows, data, arm)
        entry = dict(
            base,
            rows=rows,
            characters=total(rows),
            ready=ready,
            elapsed=round(time.monotonic() - t0, 1),
            **stats,
        )
        first = folder / "window.json"
        if ready and not first.is_file():
            save(first, dict(entry, usage=cost(tag + "/")))
        save(trace, entry)
        print(tag, stats["units"], entry["characters"], flush=True)
        return ready

    for attempt in range(tries):
        try:
            if arm in ("prior", "live", "final"):
                from .native import native_run

                native_run(up, arm, data, caller, folder, tag, record, steps, long_run, strategy)
            elif arm == "bookworld":
                from .external import bookworld_run

                bookworld_run(up, data, caller, folder, tag, seed, record)
            else:
                from .external import evolving_run

                evolving_run(up, data, caller, folder, tag, seed, record)
            if caller:
                entry = read(trace)
                entry.update(complete=True, usage=cost(tag + "/"), recoveries=len(history))
                save(trace, entry)
                first = folder / "window.json"
                if not first.is_file():
                    save(first, entry)
                window = read(first)
                require(
                    window["rows"] == entry["rows"][: len(window["rows"])], "window diverged from trace"
                )
                print(
                    tag,
                    "completed",
                    entry["units"],
                    entry["characters"],
                    entry["usage"]["estimated_cny"],
                    flush=True,
                )
            else:
                print(tag, "offline initialization passed", flush=True)
            return
        except (KeyError, IndexError, TypeError, ValueError, ModelError) as exc:
            if caller:
                history.append({"type": type(exc).__name__, "reason": str(exc)[:150]})
                save(folder / "errors.json", history)
            if (
                not caller
                or attempt + 1 >= tries
                or str(exc).startswith(
                    ("budget", "size_limit", "http_401", "http_403", "http_400_data_inspection_failed")
                )
            ):
                raise
            time.sleep(1.5)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--arm", required=True, choices=ARMS)
    p.add_argument("--source", type=Path)
    p.add_argument("--batch", default="setup")
    p.add_argument("--cases", nargs="+", choices=CASES, default=list(CASES))
    p.add_argument("--seed", type=int, default=19)
    p.add_argument("--steps", type=int, default=40)
    p.add_argument(
        "--long", action="store_true", help="Continue native trajectories beyond the scoring window"
    )
    p.add_argument(
        "--live-policy", action="store_true", help="Use the demo's hybrid thinking policy for diagnosis"
    )
    p.add_argument(
        "--plan", action="store_true", help="Supplementary planning controller, separate from series1-3"
    )
    p.add_argument("--online", action="store_true")
    p.add_argument("--cap", type=float, default=CAP)
    p.add_argument("--repeat", type=int, default=1, help="Consecutive runs under distinct batch IDs")
    p.add_argument("--jobs", type=int, default=3)
    args = p.parse_args()
    checked_name(args.batch)
    if args.plan and (args.arm != "final" or args.batch != "planning" or args.repeat != 1):
        p.error("Use --arm final --batch planning --plan for the supplementary runs")
    if not args.plan and args.batch == "planning":
        p.error("The planning batch requires --plan")
    if args.arm in ("evolving", "bookworld") and (args.long or args.live_policy):
        p.error("Only native arms support long runs and the hybrid runtime")
    if not (1 <= args.jobs <= 3 and 1 <= args.steps <= 60 and 1 <= args.repeat <= 5):
        p.error("invalid run bounds")
    caller = client(args.cap, thinking="live" if args.live_policy else True) if args.online else None
    up = load_arm(args.arm, args.source, args.online)
    external = args.arm in ("bookworld", "evolving")
    jobs = 1 if external else args.jobs
    # Each external simulator uses Python's global RNG. Do not interleave
    # their calls. Simultaneous arms are separate OS processes.
    failures = []
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        for i in range(args.repeat):
            batch = args.batch + (str(i + 1) if args.repeat > 1 else "")
            futures = {
                c: pool.submit(
                    execute,
                    args.arm,
                    up,
                    c,
                    caller,
                    batch,
                    args.seed + i,
                    args.steps,
                    args.long,
                    3 if caller else 1,
                    "plan" if args.plan else "react",
                )
                for c in dict.fromkeys(args.cases)
            }
            for c, future in futures.items():
                try:
                    future.result()
                except Exception as exc:
                    import traceback

                    traceback.print_exc()
                    failures.append((batch, c, type(exc).__name__))
    if caller:
        print(cost())
    if failures:
        raise SystemExit(str(failures))


if __name__ == "__main__":
    main()
