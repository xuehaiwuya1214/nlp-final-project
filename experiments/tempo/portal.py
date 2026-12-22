"""Replay private, previously billed responses through the demo HTTP interface.

Run on the generation machine only, with PYTHONHASHSEED=0. This is a regression
check of delivery and control. It does not contact a provider or collect ratings.
"""

from __future__ import annotations

from collections import Counter
from http.client import HTTPConnection
import json
import os
import threading

from experiments.study.common import CASES, digest, read, require
from .coupled import CoupledGame
from .demo import SceneServer
from .protocol import ROOT, BLOCKS


class RecordedCalls:
    def __init__(self):
        self.requested = Counter()
        self.calls = {}

    def prepare(self, case, rep):
        folder = ROOT / "coupled" / f"{case}{rep}" if rep else ROOT / "manual" / case
        self.calls = read(folder / ("tape.json" if rep else "trace.json"))["calls"]
        self.requested.clear()
        return read(folder / "trace.json")

    def __call__(self, prompt, packet, tag, **opts):
        name = tag.rsplit("/", 2)[-2]
        require(name in self.calls, "request not present in tape")
        self.requested[name] += 1
        return self.calls[name]


def post(server, path, data):
    req = HTTPConnection("127.0.0.1", server.server_port, timeout=20)
    try:
        req.request(
            "POST",
            "/api/" + path,
            body=json.dumps(data, ensure_ascii=False).encode(),
            headers={"Content-Type": "application/json"},
        )
        res = req.getresponse()
        packet = json.loads(res.read())
        require(res.status == 200, f"{path} failed with HTTP {res.status}")
        return packet
    finally:
        req.close()


def one(server, tape, case, rep):
    trial = tape.prepare(case, rep)
    state = post(server, "start", {"case": case, "replay": False})
    game, _ = server.sessions[state["id"]]
    require(isinstance(game, CoupledGame) and not game.tape_end, "unexpected archive mode")
    steps = trial["units"] if rep else len(trial["steps"])
    for n in range(steps):
        act = {"action": "auto"} if rep else {"text": trial["steps"][n]["text"]}
        old = len(state["story"])
        state = post(server, "step", dict(id=state["id"], rev=state["rev"], **act))
        require(state["delegatedTurns"] == (n + 1 if rep else 0), "controller changed")
        require(
            not state["replay"] and not {"events", "stage", "broker", "people"}.intersection(state),
            "unexpected private state",
        )
        if not rep:
            require(state["story"][old:] == trial["steps"][n]["visible"], "player view changed")
        for e in game.events:
            if e["kind"] == "speech" and "holmes" not in e["to"]:
                require(
                    not any(
                        k["text"] == e["text"]
                        and k["turn"] == e["step"]
                        and k["speaker"] == game.name(e["who"])
                        for k in state["heardLines"]
                    ),
                    "offstage speech in foreground",
                )
    if rep:
        require(game.stage == trial["rows"], "autonomous transcript changed")
    else:
        require(digest(game.story) == trial["replay"], "manual transcript changed")
    require(set(tape.requested) == set(tape.calls), "request keys changed")
    return steps, len(tape.calls)


def main():
    require(os.getenv("PYTHONHASHSEED") == "0", "set PYTHONHASHSEED=0")
    tape = RecordedCalls()
    check = [(c, 0) for c in CASES] + list(BLOCKS)
    with SceneServer(0, ask=tape) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            stats = [one(server, tape, c, i) for c, i in check]
        finally:
            server.shutdown()
            thread.join(4)
    print(
        len(stats),
        "sessions,",
        sum(v[0] for v in stats),
        "actions,",
        sum(v[1] for v in stats),
        "recorded model outputs. No live inference.",
    )


if __name__ == "__main__":
    main()
