"""Audit the same action with and without witness-led explanation. No generation."""

from __future__ import annotations

from experiments.study.common import digest, read, require
from experiments.study.native import make_game
from .coupled import CoupledGame
from .protocol import ROOT, opening


class DisplayOnly(CoupledGame):
    def explain_display(self, who, display):
        pass


def replay(cls, case, rep, steps):
    home = ROOT / "coupled" / f"{case}{rep}"
    tape = read(home / "tape.json")["calls"]
    game = make_game(cls, "coupled", opening(case), None, "replay")
    game.broker.tape = tape
    game.broker.output.update(tape)
    for _ in range(steps):
        game.step()
    return game


def effects(case, rep, doc):
    slots = [
        e for e in doc["audit"]["links"] if e["step"] <= doc["units"] and e["kind"] == "display_bid"
    ]
    if not slots:
        return None
    # Stop on the first eligible interaction. Later actions may depend on
    # the missing evidence and must not be fabricated by replay.
    step = slots[0]["step"]
    full = replay(CoupledGame, case, rep, step)
    off = replay(DisplayOnly, case, rep, step)
    require(full.stage == [r for r in doc["rows"] if r["step"] <= step], "replay divergence")
    before = next(e for e in full.events if e["kind"] == "display" and e["step"] == step)
    end = int(before["id"][1:])
    require(full.events[:end] == off.events[:end], "different prefix")
    require(full.objects == off.objects and full.clock() == off.clock(), "physical effects changed")
    require(full.known() >= off.known(), "unexpected evidence loss")
    extras = full.known() - off.known()
    require(
        all(full.book.materials[key]["mode"] == "memory" for key in extras), "unauthorized observation"
    )
    return dict(
        step=step,
        cue=before["id"],
        clock=full.clock(),
        before=digest(
            full.stage[
                : next(
                    i + 1
                    for i, r in enumerate(full.stage)
                    if r["text"] == before["text"] and r["step"] == step
                )
            ]
        ),
        extra_speech=len(full.stage) - len(off.stage),
        extra_testimony=sorted(extras),
        same_objects=full.objects == off.objects,
    )


def verify(result, doc):
    slots = [
        e for e in doc["audit"]["links"] if e["step"] <= doc["units"] and e["kind"] == "display_bid"
    ]
    if not slots:
        require(result is None, "no demonstration")
        return
    step = slots[0]["step"]
    require(result["step"] == step and result["same_objects"], "mismatched branch")
    require(
        result["extra_speech"]
        == sum(e["kind"] == "display_reply" and e["step"] == step for e in doc["audit"]["links"]),
        "wrong number of extra lines",
    )
    require(
        any(
            e["id"] == result["cue"] and e["kind"] == "display" and e["step"] == step
            for e in doc["audit"]["links"]
        ),
        "missing display",
    )
    require(set(result["extra_testimony"]) <= set(doc["audit"]["proof"]["known"]), "unknown record")
