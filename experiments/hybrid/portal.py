"""Replay real model outputs through the hybrid HTTP controller, without network inference."""

from __future__ import annotations

import json
import os
import threading
from collections import Counter
from experiments.study.common import CASES, read, require
from experiments.tempo.portal import post
from .demo import HybridServer
from .game import HybridGame
from .generate import ROOT, identity


class LocalResponses:
    def __init__(self):
        self.seen = Counter()
        self.calls = {}

    def __call__(self, prompt, packet, tag, **opts):
        key = tag.split("/")[-2]
        require(key in self.calls, "unexpected request")
        self.seen[key] += 1
        return self.calls[key]


def replay(server, tape, case, rep):
    folder = ROOT / f"{case}{rep}"
    trace = read(folder / "trace.json")
    require(trace["complete"] and trace["kernel"] == identity(), "mismatched tape")
    tape.seen.clear()
    tape.calls = read(folder / "tape.json")["calls"]
    view = post(server, "start", {"case": case, "replay": False})
    game = server.sessions[view["id"]][0]
    require(isinstance(game, HybridGame) and not game.tape_end, "wrong server")
    for step in range(1, trace["units"] + 1):
        view = post(server, "step", {"action": "auto", "id": view["id"], "rev": view["rev"]})
        require(view["delegatedTurns"] == step and not view["replay"], "wrong controller")
        require(not {"events", "people", "stage", "broker"}.intersection(view), "private state exposed")
        for e in game.events:
            if e["kind"] == "speech" and "holmes" not in e["to"]:
                require(
                    not any(
                        row["turn"] == e["step"]
                        and row["text"] == e["text"]
                        and row["speaker"] == game.name(e["who"])
                        for row in view["heardLines"]
                    ),
                    "offstage speech exposed",
                )
    require(set(tape.seen) == set(tape.calls) and game.stage == trace["rows"], "replay drift")
    events = json.loads(json.dumps(game.events, default=sorted))
    require(events == read(folder / "private.json")["events"], "event drift")
    return trace["units"], len(tape.calls)


def main():
    require(os.getenv("PYTHONHASHSEED") == "0", "set PYTHONHASHSEED=0")
    tape = LocalResponses()
    with HybridServer(0, ask=tape) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            sessions = [
                replay(server, tape, case, rep)
                for rep in range(1, 4)
                for case in CASES
                if (ROOT / f"{case}{rep}" / "trace.json").is_file()
            ]
        finally:
            server.shutdown()
            thread.join(4)
    require(sessions, "no private tapes")
    print(
        len(sessions),
        "sessions",
        sum(x for x, _ in sessions),
        "steps",
        sum(x for _, x in sessions),
        "recorded calls. No provider requests.",
    )


if __name__ == "__main__":
    main()
