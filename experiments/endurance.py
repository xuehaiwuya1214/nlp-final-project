"""Continue frozen trajectories without changing the prefix used by the judge."""
import argparse
from concurrent.futures import ThreadPoolExecutor

from casebook import CASES, read_json
from engine import Game
from experiments.archive import RESULTS, recording, require
from experiments.baker import play, save
from experiments.judge import fingerprint
from experiments.stability import behavior, clock_minutes
from model import BASE, Client, totals

SERIES = {"scenes": ("trial04", "endurance"), "tuned": ("trial07", "endurance_tuned"),
          "verified": ("trial10", "endurance_verified"),
          "verified2": ("trial11", "endurance_verified2"),
          "verified3": ("trial12", "endurance_verified3")}
STEPS = 26


def run(case, client, series):
    origin, run_name = SERIES[series]
    root = BASE / "runs"
    original = root / origin / "baker" / case
    path = root / run_name / "baker" / case / "tape.json"
    source = read_json(original / "tape.json")
    trace = read_json(original / "trace.json")
    require((trace["chars"] >= 1500 or trace["outcome"] or source["steps"] == STEPS)
            and trace["completed_steps"] == source["steps"], "unfinished source")
    if not path.is_file():
        save(path, source)
    saved = read_json(path)
    require(all(saved["calls"].get(k) == v for k, v in source["calls"].items()), "wrong checkpoint")
    if not trace["outcome"] and source["steps"] < STEPS:
        play(case, client, run_name, STEPS, strategy="react")


def replay(case, publish, series):
    origin, run_name = SERIES[series]
    short = read_json(recording(origin, case))
    root = BASE / "runs" / run_name / "baker" / case
    path = RESULTS / run_name / f"{case}.json"
    item = {} if publish else read_json(path)
    if publish:
        extended = read_json(root / "tape.json")
        require(all(extended["calls"].get(k) == v for k, v in short["calls"].items()), "prefix mismatch")
        extra = {k: v for k, v in extended["calls"].items() if k not in short["calls"]}
        require(all(isinstance(r, dict) and not r.keys() & {"messages", "api_key", "reasoning_content"}
                    for r in extra.values()), "unexpected output")
        item = dict(steps=extended["steps"], extra=extra)
    require(not (set(short["calls"]) & set(item["extra"])), "continuation cannot replace a call")
    tape = dict(short, steps=item["steps"], calls={**short["calls"], **item["extra"]})
    g = Game(case, recording=tape, playback=origin)
    start = None
    # These diagnostics read answer labels only after steps have been committed.
    # No signal is passed to the detective or to the generation client.
    available = {"correct": [], "incorrect": []}
    for i in range(tape["steps"]):
        g.step()
        for correct, label in ((True, "correct"), (False, "incorrect")):
            if any(g.supported(goal) for goal in g.outcomes if goal["correct"] == correct):
                available[label].append(i + 1)
        if i + 1 == short["steps"]:
            require(fingerprint(g.events) == read_json(RESULTS / origin / f"{case}.json")["event_sha256"],
                    "changed formal sample")
            start = len(g.events), len(g.stage), set(g.known())
    require(start and (g.done or g.turns == STEPS) and g.turns <= STEPS, "early stop")
    require(sum(g.broker.counts.values()) == len(tape["calls"]), "unused response")
    times = [clock_minutes(e["time"]) for e in g.events]
    require(times == sorted(times), "clock")
    for e in g.events:
        if e["kind"] == "exchange_end":
            require(e["turns"] <= g.VOICE_LIMIT, "runaway exchange")
        if e["kind"] == "speech" and e["private"]:
            require(set(e["to"]) == {e["who"], e["target"]}, "private speech escaped")
    result = dict(steps=g.turns, extra=item["extra"], event_sha256=fingerprint(g.events),
                  scored_steps=short["steps"], tail=g.stage[start[1]:], outcome=g.outcome,
                  actions=[e["action"] for e in g.events[start[0]:] if e["kind"] == "act"],
                  behavior=behavior(g.events[start[0]:]))
    if series.startswith("verified"):
        result.update(eligible_after=available, acquired=sorted(g.known() - start[2]),
                      minutes=clock_minutes(g.clock()), outcome_correct=g.solved)
    if publish:
        if (root / "trace.json").exists():
            trace = read_json(root / "trace.json")
            require(trace["script"] == g.stage and fingerprint(trace["events"]) == result["event_sha256"],
                    "continuation diverged")
        save(path, result)
    require(read_json(path) == result, "invalid extension")
    print(case, result["scored_steps"], result["steps"], g.outcome or "尚未结案",
          result["actions"], result["behavior"])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--online", action="store_true")
    group.add_argument("--check", action="store_true")
    group.add_argument("--export", action="store_true")
    parser.add_argument("--cap", type=float, default=12)
    parser.add_argument("--cases", choices=CASES, nargs="+", default=list(CASES))
    parser.add_argument("--series", choices=SERIES, default="scenes")
    args = parser.parse_args()
    if args.online:
        client = Client(args.cap)
        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(lambda c: run(c, client, args.series), dict.fromkeys(args.cases)))
        print(totals(client.path, SERIES[args.series][1] + "/baker/"))
    else:
        for case in args.cases:
            replay(case, args.export, args.series)


if __name__ == "__main__":
    main()
