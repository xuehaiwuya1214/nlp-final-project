"""Continue a private fieldtest at the three checkpoints used in live trials.

The source must be an actual local session, including its provider responses.
Restore and verify the prefix offline before optionally enabling paid turns.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import re

from engine import ROOT
from experiments.fieldtest import write
from live import LiveGame
from model import Client, MAX_CAP

CHECKPOINTS = {"students": 16, "league": 19, "hound": 38}
RETEST = (
    "私下问吉尔克里斯特：运动场的黑泥同我在卧室帘子后找到的一样。您肯不肯把下午的事讲清楚？",
    "私下问吉尔克里斯特：我想知道，听见脚步声时，你把鞋子拿到了什么地方？",
)


def restore(data, prefix):
    def no_requests(*args, **kw):
        raise RuntimeError("Restoring a prefix cannot call a provider")

    game = LiveGame(data["case"], ask=no_requests, tag="handoff")
    broker = game.broker
    broker.tape = {k: v for k, v in data["calls"].items() if int(k.split(".")[0]) <= prefix}
    broker.output.update(broker.tape)
    for row in data["turns"]:
        if game.turns == prefix:
            break
        command = row["input"]
        if command.startswith("@"):
            choices = [o["id"] for o in game.view()["choices"] if command[1:] in o["label"]]
            if len(choices) != 1:
                raise ValueError("Button changed during restoration")
            game.step(choices[0])
        else:
            game.step(row["action"], row["text"])
        if game.story != data["view"]["story"][:row["stop"]]:
            raise ValueError(f"{game.case} differs at step {game.turns}")
    if game.turns != prefix or len(broker.tape) != sum(broker.counts.values()) or game.done:
        raise ValueError("Incomplete or incompatible prefix")
    broker.tape = None
    return game


def continue_case(game, client, path, *, retest=False):
    broker = game.broker
    broker.client = client
    previous = set(broker.output)
    result = dict(case=game.case, tag=broker.tag, prefix=game.turns, steps=[])
    for i in range(3 if retest else 8):
        start, event = len(game.story), len(game.events)
        if not retest:
            game.step("auto")
        elif i < len(RETEST):
            game.step("", RETEST[i])
        else:
            choice = next(j for j, a in enumerate(game.available()) if a.kind == "solve" and "解释钉鞋" in a.label)
            game.step(game.mask(choice))
        result["steps"].append(dict(n=game.turns, outcome=game.outcome, events=game.events[event:],
                                    visible=[row["text"] for row in game.story[start:]]))
        write(path, dict(result, calls={k: v for k, v in broker.output.items() if k not in previous},
                         failures=broker.failures))
        print(path.stem, game.turns, game.outcome, len(broker.output) - len(previous), flush=True)
        if game.done:
            break


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True)
    parser.add_argument("--run")
    parser.add_argument("--online", action="store_true", help="Allow paid calls after restoring all cases")
    parser.add_argument("--cap", type=float, default=MAX_CAP)
    args = parser.parse_args()
    if not re.fullmatch("[a-zA-Z0-9_-]+", args.source) or (args.online and not re.fullmatch(
            "[a-zA-Z0-9_-]+", args.run or "")):
        parser.error("Use short local run names. --online requires a new --run.")
    base = ROOT / "runs" / "fieldtest"
    games = {}
    for name, prefix in {**CHECKPOINTS, "students-retest": CHECKPOINTS["students"]}.items():
        case = name.split("-")[0]
        source = json.loads((base / args.source / (case + ".json")).read_text(encoding="utf8"))
        if source["case"] != case or source["view"]["replay"] or not source["view"]["online"]:
            raise ValueError("Expected the corresponding live fieldtest case")
        games[name] = restore(source, prefix)
        print(name, prefix, "restored")
    if args.online:
        folder = base / args.run
        folder.mkdir(exist_ok=False)
        client = Client(args.cap, thinking="live")
        with ThreadPoolExecutor(max_workers=4) as pool:
            jobs = [pool.submit(continue_case, game, client, folder / (name + ".json"),
                                retest=name.endswith("-retest")) for name, game in games.items()]
            for job in jobs:
                job.result()


if __name__ == "__main__":
    main()
