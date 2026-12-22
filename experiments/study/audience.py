"""Retrospective audit of direct speech, independent of the model judges.

Reconstruct each role's local speech observations and the calls that retrieve
them. The comparison targets the routing layer, not the semantics of
paraphrases or prior knowledge in model weights.
"""

from __future__ import annotations
import argparse
from collections import Counter
from unittest.mock import patch

from agents import Character
from live import LiveGame
from .common import CASES, REPEATS, ROOT, OUTPUT, read, require, save, sample, digest
from .native import make_game


def read_views(case, rep):
    batch = f"series{rep}"
    folder = ROOT / batch / "final" / case
    tr = read(folder / "trace.json")
    tape = read(folder / "tape.json")
    require(tr["complete"] and tr["units"] == tape["steps"], "unfinished game")
    g = make_game(LiveGame, "final", sample(case), None, "audit")
    g.broker.tape = tape["calls"]
    g.broker.output.update(tape["calls"])
    visits = Counter()
    speakers = {}
    views = 0
    original = Character.view

    def audit(person, *args, **kwargs):
        nonlocal views
        packet = original(person, *args, **kwargs)
        views += 1
        for row in packet["个人记录"]:
            if row["channel"] not in ("低语", "原话"):
                continue
            key = row["id"]
            event, link = person.hearing[key]
            require(link and row.get("传递关系") == link, "no first-person relation")
            visits[event, person.who, key] += 1
        return packet

    with patch.object(Character, "view", audit):
        for _ in range(tape["steps"]):
            g.step()
    require(
        g.stage == tr["rows"] and sum(g.broker.counts.values()) == len(tape["calls"]), "different replay"
    )
    for e in g.events:
        if e["kind"] == "speech":
            speakers[e["id"]] = dict(
                event=e["id"],
                step=e["step"],
                speaker=e["who"],
                target=e["target"],
                private=e["private"],
                heard=e["to"],
                written=[],
                retrieved=[],
            )
    for who, p in g.people.items():
        for obs in p.obs:
            if obs.channel not in ("低语", "原话"):
                continue
            event, link = p.hearing[obs.id]
            rec = speakers[event]
            source = next(e for e in g.events if e["id"] == event)
            require(
                bool(link)
                and obs.text == source["text"]
                and obs.source == g.name(source["who"])
                and bool(rec["private"]) == (obs.channel == "低语"),
                "changed speech",
            )
            rec["written"].append(who)
            n = visits.pop((event, who, obs.id), 0)
            if n:
                rec["retrieved"].append([who, n])
    require(not visits, "stray retrieved line")
    return dict(
        case=case,
        batch=batch,
        trace=digest(tr["progress"]),
        views=views,
        cast=sorted(g.people),
        events=list(speakers.values()),
    )


def scores(logs):
    totals = Counter()
    for r in logs:
        cast = set(r["cast"])
        totals.update(runs=1, views=r["views"])
        for e in r["events"]:
            expected, stored = set(e["heard"]), set(e["written"])
            readers = dict(e["retrieved"])
            require(
                e["speaker"] in expected and expected <= cast and stored <= cast,
                "unknown speaker or audience",
            )
            require(
                not e["private"] or expected == {e["speaker"], e["target"]}, "wrong whisper recipients"
            )
            require(
                len(stored) == len(e["written"])
                and len(readers) == len(e["retrieved"])
                and readers.keys() <= stored
                and all(n > 0 for n in readers.values()),
                "duplicate receipt",
            )
            totals.update(
                lines=1,
                private=e["private"],
                offstage="holmes" not in expected,
                delivered=len(stored),
                excluded=len(cast - expected),
                missed=len(expected - stored),
                unexpected=len(stored - expected),
                retrievals=sum(readers.values()),
                events_retrieved=bool(readers),
                retrieved_outside=sum(n for who, n in readers.items() if who not in expected),
            )
    return dict(totals)


def validate(logs, blocks):
    lookup = {(r["case"], r["batch"]): r for r in logs}
    require(len(lookup) == len(logs) == len(blocks), "missing game")
    for b in blocks:
        stream = b["arms"]["final"]
        old = lookup[stream["case"], stream["batch"]]
        require(
            old["trace"] == digest(stream["progress"])
            and old["cast"] == sorted(sample_cast(stream["case"])),
            "wrong checkpoint",
        )
        require(stream["proof"]["counts"].get("speech", 0) == len(old["events"]), "wrong line count")
        expected = {
            e["event"]: (e["step"], e["speaker"], e["heard"], e["private"])
            for e in old["events"]
            if e["speaker"] != "holmes"
        }
        actual = {
            v["event"]: (v["step"], v["actor"], v["recipients"], v["private"])
            for v in stream["proof"]["voices"]
            if v["kind"] == "speak"
        }
        require(expected == actual, "different attribution")
    return scores(logs)


def sample_cast(case):
    # Reconstruct the starting cast from the public data, with no run cache.
    return LiveGame(case, ask=lambda *_a, **_k: None).people


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--trial", action="store_true")
    args = p.parse_args()
    reps = (1,) if args.trial else REPEATS
    logs = [read_views(c, rep) for c in CASES for rep in reps]
    blocks = [read(OUTPUT / "blocks" / f"{c}{rep}.json") for c in CASES for rep in reps]
    print(validate(logs, blocks))
    if not args.trial:
        save(OUTPUT / "audience.json", logs)
