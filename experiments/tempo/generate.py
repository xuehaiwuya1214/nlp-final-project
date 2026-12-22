"""Independent cold starts. The checkpoint and replay format is the original one."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
import time

from experiments.study.common import CASES, EW, FINGERPRINT, digest, read, require, save, total
from experiments.study.external import evolving_run
from experiments.study.generate import load_arm
from experiments.study.native import native_run
from experiments.study.windows import enough
from live import LiveGame
from model import ACTOR, BudgetError, ModelError
from .protocol import ROOT, client, cost, opening


def kernel(arm):
    if arm == "final":
        return LiveGame, FINGERPRINT
    if arm == "evolving":
        return load_arm(arm), EW
    from .policy import policies

    if arm == "coupled":
        from .coupled import CoupledGame

        return CoupledGame, digest(
            [FINGERPRINT, arm]
            + [
                Path(__file__).with_name(f).read_text(encoding="utf8")
                for f in ("policy.py", "scene.py", "coupled.py")
            ]
        )
    if arm == "scene":
        from .scene import FocusGame

        return FocusGame, digest(
            [FINGERPRINT, arm]
            + [Path(__file__).with_name(f).read_text(encoding="utf8") for f in ("policy.py", "scene.py")]
        )
    cls = policies[arm]
    return cls, digest(
        [FINGERPRINT, arm, Path(__file__).with_name("policy.py").read_text(encoding="utf8")]
    )


def run(arm, cls, version, case, rep, caller, steps, extend):
    data = opening(case)
    seed = 8019 + rep
    tag = f"{arm}/{case}{rep}"
    home = ROOT / tag
    base = dict(
        case=case,
        replicate=rep,
        arm=arm,
        input=digest(data),
        model=ACTOR,
        thinking=True,
        kernel=version,
        seed=seed if arm == "evolving" else None,
    )
    info = home / "protocol.json"
    trace = home / "trace.json"
    window = home / "window.json"
    if caller is not None:
        if info.exists():
            require(read(info) == base, "different protocol, create a new arm")
        else:
            save(info, base)
        if window.exists() and not extend:
            print(tag, "complete", flush=True)
            return
        if trace.exists() and extend and read(trace)["units"] >= steps:
            return

    def record(rows, **stats):
        ready = enough(rows, data, arm)
        doc = dict(base, rows=rows, ready=ready, characters=total(rows), **stats)
        save(trace, doc)
        if ready and not window.is_file():
            save(window, dict(doc, usage=cost(tag + "/")))
        if stats["units"] % 4 == 0 or ready and not extend:
            print(tag, stats["units"], doc["characters"], flush=True)
        return ready

    for attempt in range(3):
        try:
            if arm == "evolving":
                evolving_run(cls, data, caller, home, tag, seed, record)
            else:
                native_run(cls, arm, data, caller, home, tag, record, steps, extend)
            if caller is not None:
                doc = read(trace)
                doc.update(usage=cost(tag + "/"), complete=True)
                save(trace, doc)
                if not window.is_file():
                    save(window, doc)
            break
        except BudgetError:
            raise
        except ModelError as e:
            if attempt == 2 or str(e).startswith(("http_401", "http_403", "size_limit")):
                raise
            print(tag, "retry", str(e), flush=True)
            time.sleep(3)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("arm")
    p.add_argument("--cases", choices=CASES, nargs="+", default=CASES)
    p.add_argument("--rep", choices=range(1, 4), nargs="+", type=int, default=[1, 2, 3])
    p.add_argument("--jobs", default=3, type=int, choices=[1, 2, 3, 4, 5, 6])
    p.add_argument("--steps", type=int, default=40)
    p.add_argument("--extend", action="store_true")
    p.add_argument("--online", action="store_true")
    a = p.parse_args()
    require(1 <= a.steps <= 60 and not (a.extend and a.arm == "evolving"), "invalid extension")
    cls, version = kernel(a.arm)
    caller = client(a.online)
    tasks = [(c, i) for i in dict.fromkeys(a.rep) for c in dict.fromkeys(a.cases)]
    # The original EW scheduler uses a process-global RNG.
    with ThreadPoolExecutor(max_workers=1 if a.arm == "evolving" else a.jobs) as pool:
        fs = [pool.submit(run, a.arm, cls, version, c, i, caller, a.steps, a.extend) for c, i in tasks]
        for f in as_completed(fs):
            f.result()
    print(a.arm, len(tasks), cost() if caller else "offline")


if __name__ == "__main__":
    main()
