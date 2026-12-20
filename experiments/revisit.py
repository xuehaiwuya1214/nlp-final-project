"""Continue all nine archived 26-action investigations, without editing a single old call."""
import argparse
from concurrent.futures import ThreadPoolExecutor

from casebook import CASES, read_json
from engine import Game, RECORDINGS
from experiments.archive import RESULTS, require
from experiments.baker import play, save
from experiments.judge import fingerprint
from experiments.longform import LIMIT, OUT, replay, script
from model import BASE, Client

SERIES = {"return1": ("trial10", "endurance_verified"),
          "return2": ("trial11", "endurance_verified2"),
          "return3": ("trial12", "endurance_verified3")}
SERIES.update({name.replace("return", "repeat"): value for name, value in list(SERIES.items())})


def prefix(name, case):
    short, tail = SERIES[name]
    head = read_json(RECORDINGS / short / f"{case}.json")
    end = read_json(RESULTS / tail / f"{case}.json")
    require(head["schema"] == 6 and end["steps"] == 26, "invalid prefix")
    calls = {**head["calls"], **end["extra"]}
    g = Game(case, recording=dict(case=case, schema=11, steps=27, transition=26, calls=calls))
    for _ in range(26):
        g.step()
    require(fingerprint(g.events) == end["event_sha256"] and not g.done, "prefix changed")
    require(not any(g.supported(goal) for goal in g.outcomes if goal["correct"]), "already solved")
    if name.startswith("repeat"):
        return dict(case=case, schema=6, strategy="react", steps=26, calls=calls)
    return dict(case=case, schema=11, strategy="react", steps=26, transition=26, calls=calls)


def run(name, case, client=None, export=False, preview=False):
    seed = prefix(name, case)
    root = BASE / "runs" / name / "baker" / case
    artifact = RECORDINGS / name / f"{case}.json"
    f = root / "tape.json" if client or export or preview else artifact
    if client and not f.exists():
        save(f, seed)
    previous = read_json(f)
    require(previous["case"] == case and previous["schema"] == seed["schema"]
            and previous.get("transition") == seed.get("transition"),
            "wrong experiment")
    require(all(previous["calls"].get(k) == v for k, v in seed["calls"].items()), "prefix edited")
    if client:
        return play(case, client, name, LIMIT, strategy="react",
                    kernel="verified" if name.startswith("repeat") else "field")
    if previous["steps"] <= 26 and preview:
        print(name, case, "pending")
        return
    game, row = replay(previous, truncated=preview)
    row["prefix"] = SERIES[name][1]
    row["decisions"] = [e["choice"] for e in game.events if e["kind"] == "commitment"]
    if not preview:
        doc = OUT / name / f"{case}.md"
        if export:
            trace = read_json(root / "trace.json")
            require(fingerprint(trace["events"]) == row["event_sha256"] and game.stage == trace["script"],
                    "offline mismatch")
            save(artifact, previous)
            doc.parent.mkdir(exist_ok=True, parents=True)
            doc.write_text(script(game), encoding="utf-8")
        require(script(game) == doc.read_text(encoding="utf-8"), "script mismatch")
    print(name, case, game.turns, row["milestones"]["26"]["coverage"], row["final"]["coverage"],
          row["first_eligible"], row["result"], row["decisions"])
    return row


def main():
    p = argparse.ArgumentParser(description=__doc__)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--online", action="store_true")
    mode.add_argument("--export", action="store_true")
    mode.add_argument("--preview", action="store_true")
    p.add_argument("--names", nargs="+", choices=SERIES, default=list(SERIES))
    p.add_argument("--cases", nargs="+", choices=CASES, default=list(CASES))
    p.add_argument("--cap", type=float, default=37)
    args = p.parse_args()
    jobs = [(name, case) for name in dict.fromkeys(args.names) for case in dict.fromkeys(args.cases)]
    if args.online:
        client = Client(args.cap)
        with ThreadPoolExecutor(max_workers=9) as pool:
            list(pool.map(lambda t: run(*t, client=client), jobs))
        return
    rows = {name + "-" + case: run(name, case, export=args.export, preview=args.preview)
            for name, case in jobs}
    if len(rows) == len(SERIES)*len(CASES) and not args.preview:
        path = OUT / "continuations.json"
        if args.export:
            save(path, rows)
        require(read_json(path) == rows, "different continuation results")


if __name__ == "__main__":
    main()
