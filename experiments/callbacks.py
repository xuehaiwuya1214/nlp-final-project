"""Position-swapped evaluations on equal histories. The judge sees only Holmes's view."""
import argparse
from concurrent.futures import ThreadPoolExecutor

from casebook import CASES, read_json
from engine import RECORDINGS, Game
from experiments.archive import require
from experiments.baker import save
from experiments.judge import clean, fingerprint
from experiments.longform import OUT, replay, review, statistics_for
from experiments.revisit import SERIES
from model import Client


def materials(left, right, case):
    arms = (left, right)
    games = {}
    for arm in arms:
        tape = read_json(RECORDINGS / arm / f"{case}.json")
        g = Game(case, recording=tape)
        for _ in range(26):
            g.step()
        base = fingerprint([g.story, g.events, g.notes])
        if not games:
            digest = base
            common = {"委托": g.data["brief"], "开场": g.book.cold_start(),
                      "同一局的共同经历（只供核对，不打分）": [s["text"] for s in g.story[3:]]}
        require(base == digest and not g.done, "continuations did not share the identical history")
        n = len(g.story)
        while g.replaying:
            g.step()
        tail = [s["place"] + " " + s["time"] + " " + clean(s["text"])
                for s in g.story[n:] if s["kind"] != "hint"]
        require(tail, "empty continuation")
        games[arm] = {str(i): line for i, line in enumerate(tail, 1)}
    return common, games


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--judge", action="store_true", help="use paid calls to supply missing reviews")
    p.add_argument("--cap", type=float, default=39.5)
    args = p.parse_args()
    traces = read_json(OUT / "continuations.json")
    rows = {arm: {c: traces[arm + "-" + c] for c in CASES} for arm in SERIES}
    tasks = []
    for j in range(1, 4):
        pair = ("repeat" + str(j), "return" + str(j))
        for c in CASES:
            common, samples = materials(*pair, c)
            tasks.extend((f"tail{j}", c, rev, samples, common, pair) for rev in (False, True))
    client = Client(args.cap) if args.judge else None
    with ThreadPoolExecutor(max_workers=4) as pool:
        reviews = list(pool.map(lambda t: review(*t[:5], client=client, arms=t[5]), tasks))
    summary = {name: statistics_for([a for a in SERIES if a.startswith(name)], rows, reviews)
               for name in ("repeat", "return")}
    dest = OUT / "matched.json"
    if args.judge:
        save(dest, summary)
    require(read_json(dest) == summary, "different ratings")
    print(summary)


if __name__ == "__main__":
    main()
