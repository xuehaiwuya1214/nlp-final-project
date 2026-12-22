"""Cancel one observed nomination at a time. Stop before the next model input.

Only --export needs the local response tapes. The public audit uses no API.
"""

from __future__ import annotations

import argparse
import json
import os
from unittest.mock import patch

from experiments.study.common import CASES, read, require, save
from experiments.tempo.evidence import links
from .generate import HybridGame, ROOT, PUBLIC, identity
from .portal import LocalResponses


class Boundary(Exception):
    """Stop both branches just after the voluntary interaction."""


def replay(case, rep, event, cancel):
    folder = ROOT / f"{case}{rep}"
    step = event["step"]
    tape = LocalResponses()
    tape.calls = read(folder / "tape.json")["calls"]
    game = HybridGame(case, ask=tape, strict=True, tag=f"hybrid/{case}{rep}")
    for _ in range(step - 1):
        game.step()
    original = game.world_agent.turn
    prefix, out = {}, {}

    def nominate(*args, **kwargs):
        if not kwargs.get("reaction"):
            return original(*args, **kwargs)
        require(not prefix, "second nomination")
        prefix.update(
            events=json.loads(json.dumps(game.events, default=sorted)),
            calls=dict(tape.seen),
            args=args,
            kwargs=kwargs,
            records=sorted(game.known()),
            time=game.clock(),
        )
        return None if cancel else original(*args, **kwargs)

    def stop(*args, **kwargs):
        require(prefix, "no world decision at this step")
        suffix = game.events[len(prefix["events"]) :]
        require(suffix[0]["kind"] == "nominate" and suffix[0]["id"] == event["id"], "wrong intervention")
        if cancel:
            require(
                dict(tape.seen) == prefix["calls"]
                and len(suffix) == 1
                and sorted(game.known()) == prefix["records"]
                and game.clock() == prefix["time"],
                "reused a future action or changed an observation",
            )
        out.update(
            clock=game.clock(),
            records=len(game.known()),
            voices=[r["id"] for r in suffix if r["kind"] == "speech"],
            requests=sum(tape.seen.values()) - sum(prefix["calls"].values()),
        )
        if not cancel:
            archived = read(folder / "private.json")["events"]
            require(
                json.loads(json.dumps(game.events, default=sorted)) == archived[: len(game.events)],
                "factual replay drift",
            )
        raise Boundary

    with patch.object(game.world_agent, "turn", nominate), patch.object(game.director, "observe", stop):
        try:
            game.step()
        except Boundary:
            pass
    require(out, "missed boundary")
    return prefix, out


def evidence(case, rep, event):
    lhs, keep = replay(case, rep, event, False)
    rhs, stop = replay(case, rep, event, True)
    require(lhs == rhs, "different history at intervention")
    return dict(
        case=case,
        replicate=rep,
        event=event["id"],
        step=event["step"],
        prior_links=len(links(lhs["events"])),
        keep=keep,
        stop=stop,
    )


def audit(export=False):
    info = read(PUBLIC / "protocol.json")
    dest = PUBLIC / "probes.json"
    if export:
        require(os.getenv("PYTHONHASHSEED") == "0", "set PYTHONHASHSEED=0")
    previous = [] if export else read(dest)
    results = []
    for rep in range(1, info["repetitions"] + 1):
        for case in CASES:
            doc = read(PUBLIC / "blocks" / f"{case}{rep}.json")["hybrid"]
            require(doc["kernel"] == identity(), "kernel drift")
            audit = doc["audit"]
            for pos, event in enumerate(audit["links"]):
                step = event["step"]
                if (
                    event["kind"] != "nominate"
                    or event["nominee"] == "stop"
                    or info["horizon"]
                    and step > info["horizon"]
                ):
                    continue
                if export:
                    item = evidence(case, rep, event)
                else:
                    require(len(previous) > len(results), "missing probe")
                    item = previous[len(results)]
                require(
                    (item["case"], item["replicate"], item["step"], item["event"], item["prior_links"])
                    == (case, rep, step, event["id"], pos),
                    "probe not aligned",
                )
                on, off = item["keep"], item["stop"]
                voices = [
                    e["id"]
                    for e in audit["links"][pos + 1 :]
                    if e["step"] == step and e["kind"] == "speech"
                ]
                require(
                    on["voices"] == voices
                    and on["records"] == audit["progress"][step - 1]["verified"]
                    and 0 < on["requests"] <= len(audit["proof"]["steps"][step - 1]["calls"]),
                    "missing observed response",
                )
                require(
                    not off["voices"] and off["requests"] == 0 and 0 <= off["records"] <= on["records"],
                    "invalid control",
                )
                results.append(item)
    if export:
        save(dest, results)
    else:
        require(previous == results, "extra probes")
    return results


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--export", action="store_true")
    for r in audit(p.parse_args().export):
        print(
            r["case"],
            r["step"],
            r["event"],
            "utterances",
            len(r["keep"]["voices"]),
            "additional records",
            r["keep"]["records"] - r["stop"]["records"],
        )
