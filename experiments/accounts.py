"""Isolated publication audit of three already-generated conclusions."""
from concurrent.futures import ThreadPoolExecutor
import argparse

from agents import Broker
from casebook import read_json
from engine import RECORDINGS, Game
from experiments.archive import require
from experiments.baker import save
from experiments.judge import fingerprint
from experiments.longform import OUT
from grounding import clock_equivalents
from model import Client
from reflection import admissible_notes, check_account, classify

SAMPLES = (("return1", "students", True), ("return2", "league", False), ("stage04", "league", False))


def audit(item, client=None, initial=False):
    name, case, branch = item
    tape = read_json(RECORDINGS / name / f"{case}.json")
    game = Game(case, recording=tape)
    step = tape["steps"]
    for _ in range(step-1):
        game.step()
    require(any(game.supported(goal) for goal in game.outcomes), "unavailable hypotheses")
    source = read_json(OUT / "last_action" / (name + "-" + case + ".json")) if branch else tape
    claim = source["calls"][f"{step}.holmes.reflect.1"]["陈述"]
    notes = admissible_notes(game.notes)
    times = clock_equivalents(game.h.ledger.entries)
    digest = fingerprint([game.h.opening, notes, times, claim])
    path = OUT / ("accounts" if initial else "revisions") / f"{name}-{case}.json"
    def reuse_first(prompt, data, tag, **kwargs):
        # Both revisions start from exactly the same identified objections.
        if ".review.account.1/" in tag:
            return read_json(OUT / "accounts" / path.name)["calls"][f"{step}.review.account.1"]
        return client(prompt, data, tag, **kwargs)
    b = Broker(reuse_first if client and not initial else client, f"account/{name}/{case}", True)
    b.tick = step
    if path.exists() or not client:
        old = read_json(path)
        b.tape = old["calls"]
    result = check_account(b, case, claim, game.h.opening, notes, times, initial=initial)
    record = dict(inputs=digest, original=claim, reviewed=result, calls=b.output if b.tape is None else b.tape)
    if b.tape is None:
        save(path, record)
    require(sum(b.counts.values()) == len(record["calls"]) and read_json(path) == record,
            "different publication decision")
    if not initial:
        k = f"{step}.review.account.1"
        require(record["calls"][k] == read_json(OUT / "accounts" / path.name)["calls"][k],
                "initial audit changed")
        if result:
            recheck = OUT / "dispositions" / path.name
            game.broker = reader = Broker(client, f"disposition/{name}/{case}", True)
            reader.tick = step
            reader.counts[f"{step}.review.intent"] = 1
            if recheck.exists() or not client:
                reader.tape = read_json(recheck)["calls"]
            cited = source["calls"][f"{step}.holmes.reflect.1"]["依据"]
            before = source["calls"][f"{step}.review.intent.1"]["匹配"]
            after = classify(game, result, cited, notes, times)
            decision = dict(inputs=fingerprint([digest, cited, result]), before=before,
                            after=after, retained=bool(after and after == str(before)),
                            calls=reader.tape if reader.tape is not None else reader.output)
            if reader.tape is None:
                save(recheck, decision)
            require(decision == read_json(recheck), "changed interpretation")
            if not decision["retained"]:
                result = ""
    print("initial" if initial else "revised", name, case, result or "暂缓提交", flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--online", action="store_true")
    p.add_argument("--cap", type=float, default=39.5)
    args = p.parse_args()
    client = Client(args.cap) if args.online else None
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(lambda item: audit(item, client, initial=True), SAMPLES))
        list(pool.map(lambda item: audit(item, client), SAMPLES))


if __name__ == "__main__":
    main()
