"""An independent budget, fixed inputs and no writes to the submission study."""
from __future__ import annotations

import os

from experiments.study.common import (BASE, CASES, FINGERPRINT, OUTPUT, REPEATS, digest, read,
                                      require, snapshot)
from experiments.study.generate import code_identity
from live import LiveGame
from model import Client, totals

ROOT = BASE / "runs" / "tempo"
PUBLIC = BASE / "results" / "tempo"
LEDGER = ROOT / "usage.sqlite"
CAP = 14.15
BLOCKS = tuple((c, i) for i in REPEATS for c in CASES)


def client(online):
    if not online:
        return None
    require(os.getenv("PYTHONHASHSEED") == "0", "set PYTHONHASHSEED=0")
    return Client(CAP, path=LEDGER, thinking=True)


def cost(tag=""):
    return totals(LEDGER, tag)


def old(case, rep):
    return read(OUTPUT / "blocks" / f"{case}{rep}.json")


def opening(case):
    require(case in CASES, "unknown opening")
    require(code_identity("final") == FINGERPRINT, "root kernel changed")
    data = snapshot(LiveGame(case, ask=lambda *a, **kw: None))
    require(digest(data) == old(case, 1)["arms"]["final"]["input"], "unmatched opening")
    return data
