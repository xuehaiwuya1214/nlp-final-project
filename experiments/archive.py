"""Export a reproducible, credential-free experiment and verify it without network access."""
from __future__ import annotations

import argparse
import csv
import io
import itertools
from collections import Counter
from statistics import mean

from casebook import CASES, CaseBook, read_json
from engine import Game, RECORDINGS
from experiments.baker import save
from experiments.bookworld import PIN
from experiments.judge import (JUDGE_SYSTEM, METHODS, RUBRICS, check_response, count,
                               fingerprint, material, packet, select_script, select_dialogue, DIALOGUE_BUDGET)
from experiments.retrieval import REV
from experiments.probes import controls
from model import ACTOR, BASE, JUDGE

RESULTS = BASE / "results"
VERSIONS = {"trial01": "e4792e78725f5d85f366afed841b27a242f194d2",
            "trial02": "fa96e2f0a4d36d777633660fc0aab22b5b9f8d5a",
            "trial03": "fa96e2f0a4d36d777633660fc0aab22b5b9f8d5a"}


def reference(run, case):
    directory = RESULTS / "bookworld"
    if run == "trial03":
        directory = directory / run
    return directory / (case + ".json")


def recording(run, case):
    return RECORDINGS / run / (case + ".json")


def require(test, why):
    if not test:
        raise ValueError(why)


def events_summary(events, book):
    """Checks support and chronology in the trace, independent of narrative ratings."""
    actions, kinds, mails, observations = [], Counter(), {}, 0
    t = 0
    for i, row in enumerate(events, 1):
        k, who = row["kind"], row["who"]
        require(row["id"] == "E" + str(i) and t <= row["tick"], "invalid timeline")
        t = row["tick"]
        kinds[k] += 1
        if k == "act":
            actions.append(row["action"])
        if k == "speech":
            if row["private"]:
                require(set(row["to"]) == {who, row["target"]}, "whisper escaped")
            for token, span in row["spans"]:
                require(token in book.local[who] and bool(span) and span in row["text"], "bad span")
                observations += 1
        if k == "deliver":
            require(row["mail"] not in mails, "duplicate delivery")
            mails[row["mail"]] = who
        if k == "read":
            require(mails.get(row["mail"]) == who, "cannot read undelivered mail")
            mails[row["mail"]] = None
    return dict(turns=len(actions), events=len(events), actions=actions,
                longest_wait=max([len(list(items)) for act, items in itertools.groupby(actions)
                                  if act == "wait"] or [0]), waits=actions.count("wait"),
                speech=kinds["speech"], checked_spans=observations, decisions=kinds["decision"],
                attempted_open_unresolved=kinds["clarify"], sent=kinds["send"], delivered=kinds["deliver"],
                opened=kinds["read"], rewrites=kinds["rewrite"], withheld=kinds["withheld"],
                guards=kinds["guard"], new_opportunities=kinds["offer"], fieldwork=kinds["fieldwork"])


def read_pair(root, c):
    common, tracks = material(root, c)
    ours = read_json(root / "baker" / c / "trace.json")
    base = read_json(root / "bookworld" / c / "trace.json")
    reviews = {t: [read_json(root / "judge_direct" / c / f"{t}_{n}.json")
                   for n in range(2)] for t in RUBRICS}
    item = dict(case=c, version=VERSIONS.get(root.name, "local"), common=common,
                records=ours["script"], stats=events_summary(ours["events"], CaseBook(c)),
                usage=ours["usage"], reviews=reviews, samples=tracks)
    check_reviews(item)
    return item, base, ours["events"]


def export(run):
    root = BASE / "runs" / run
    for c in CASES:
        item, base, events = read_pair(root, c)
        source = reference(run, c)
        if source.exists():
            require(read_json(source) == base, "BookWorld sample changed")
        else:
            save(source, base)
        if run != "trial01":
            tape = read_json(root / "baker" / c / "tape.json")
            # The raw API response (including hidden thinking) is never retained.
            for answer in tape["calls"].values():
                require(not answer or not ({"reasoning_content", "messages", "api_key"} & answer.keys()),
                        "unexpected transport fields")
            save(recording(run, c), tape)
            item["event_sha256"] = fingerprint(events)
        save(RESULTS / run / (c + ".json"), item)


def check_tape(run, c, item):
    tape = read_json(recording(run, c))
    require(tape["case"] == c and tape["strategy"] == "react" and
            all(isinstance(value, dict) for value in tape["calls"].values()), "tape mismatch")
    g = Game(c, strategy=tape["strategy"], recording=tape, playback=run)
    for _ in range(tape["steps"]):
        g.step()
    require(not g.replaying and g.stage == item["records"], "script mismatch: " + c)
    require(events_summary(g.events, g.book) == item["stats"], "audit mismatch: " + c)
    require(fingerprint(g.events) == item["event_sha256"], "event mismatch: " + c)
    require(len(tape["calls"]) == sum(g.broker.counts.values()), "unused responses: " + c)


def check_reviews(item):
    for track in RUBRICS:
        reviews = item["reviews"][track]
        require(len(reviews) == 2, "need two orders")
        for rev, review in enumerate(reviews):
            order = METHODS[::-1] if rev else METHODS
            require(tuple(review["order"]) == order and review["case"] == item["case"] and
                    review["track"] == track, "bad arm mapping")
            pkg = packet(item["common"], item["samples"][track], track, order)
            require(fingerprint([JUDGE_SYSTEM, pkg]) == review["input_sha256"], "judge input changed")
            check_response(review["scores"], pkg, track)
            require(review["usage"]["models"] == [JUDGE] and review["thinking"] is False,
                    "judge configuration changed")


def load_trial(run, check_replay=True):
    combined = {}
    for c in CASES:
        item = read_json(RESULTS / run / (c + ".json"))
        source = read_json(reference(run, c))
        book = CaseBook(c)
        require(item["version"] == VERSIONS[run] and source["revision"] == PIN and source["bge"] == REV,
                "version mismatch")
        require(item["case"] == source["case"] == c, "case mismatch")
        require(item["common"]["开场"] == source["opening"] == book.cold_start(), "cold start changed")
        require(source["mode"] == "free" and item["usage"]["models"] == source["usage"]["models"] == [ACTOR],
                "generator changed")
        dialogues = {}
        for method, raw in zip(METHODS, (item["records"], source["records"])):
            require(sum(count(r["text"]) for r in raw) >= 1400, "short generation")
            require(select_script(raw) == item["samples"]["script"][method], "selected prefix changed")
            dialogues[method] = select_dialogue(raw, book, method)
        n = min(DIALOGUE_BUDGET, *map(len, dialogues.values()))
        require(n >= 2 and all(item["samples"]["dialogue"][m] == dialogues[m][:n] for m in METHODS),
                "unmatched speech")
        check_reviews(item)
        if run != "trial01" and check_replay:
            check_tape(run, c, item)
        combined[c] = item
    return combined


def points(data, track, method, key=None, case=None, rev=None):
    selected = [case] if case else CASES
    xs = []
    for c in selected:
        for pos, row in enumerate(data[c]["reviews"][track]):
            if rev is not None and pos != rev:
                continue
            arm = "AB"[row["order"].index(method)]
            xs.extend(v[0] for k, v in row["scores"][arm].items() if key is None or k == key)
    return mean(xs)


def metrics(data):
    result = {}
    for track, rubrics in RUBRICS.items():
        pair = lambda **opts: [round(points(data, track, m, **opts), 6) for m in METHODS]
        verdicts = []
        for c in CASES:
            for i in range(2):
                a, b = pair(case=c, rev=i)
                verdicts.append((a > b) - (a < b))
        result[track] = dict(overall=pair(), cases={c: pair(case=c) for c in CASES},
                             dimensions={k: pair(key=k) for k in rubrics},
                             win_tie_loss=[verdicts.count(x) for x in (1, 0, -1)],
                             changed_on_swap=sum(a != b for a, b in zip(verdicts[::2], verdicts[1::2])))
        result[track]["by_order"] = [pair(rev=i) for i in range(2)]
        if track == "dialogue":
            # Post-hoc sensitivity check only. The primary estimand is the
            # equal-case mean even if one scene has little spoken dialogue.
            turns = {c: len(row["samples"][track][METHODS[0]]) for c, row in data.items()}
            result[track]["turns"] = turns
            result[track]["by_spoken_turn_count"] = [
                round(sum(turns[c] * points(data, track, m, case=c) for c in CASES) / sum(turns.values()), 6)
                for m in METHODS]
    return result


def scores_csv(groups):
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["run", "case", "track", "order", "arm", "method", "dimension", "score",
                     "record_id", "reason", "record_text"])
    for run, data in groups.items():
        for case, row in data.items():
            for track, reviews in row["reviews"].items():
                for i, review in enumerate(reviews):
                    for arm, method in zip("AB", review["order"]):
                        for key in RUBRICS[track]:
                            v, ref, why = review["scores"][arm][key]
                            record = row["samples"][track][method][int(ref)-1]
                            writer.writerow([run, case, track, i+1, arm, method, key, v, ref, why, record])
    return out.getvalue().encode("utf-8-sig")


def verify(write=False):
    datasets = {run: load_trial(run) for run in VERSIONS}
    report = {run: metrics(data) for run, data in datasets.items()}
    for run, values in report.items():
        for track, group in values.items():
            print(run, track, group["overall"], group["cases"], "W/T/L", group["win_tie_loss"])
    table = scores_csv(datasets)
    if write:
        save(RESULTS / "summary.json", report)
        (RESULTS / "scores.csv").write_bytes(table)
    require(read_json(RESULTS / "summary.json") == report, "outdated summary")
    require((RESULTS / "scores.csv").read_bytes() == table, "outdated scores")
    tested = controls()
    require(read_json(RESULTS / "controls.json") == tested and all(x["passed"] for x in tested), "control mismatch")
    print(len(tested), "controlled checks, 6 replays, 36 judge inputs and 360 scores verified.")
    return datasets, report


def summarize(run):
    """Read a user's completed experiment without changing the published samples."""
    if not run.isidentifier():
        raise ValueError("invalid run name")
    root = BASE / "runs" / run
    data = {c: read_pair(root, c)[0] for c in CASES}
    report = metrics(data)
    for track, group in report.items():
        print(track, dict(zip(METHODS, group["overall"])))
    save(root / "summary.json", report)
    (root / "scores.csv").write_bytes(scores_csv({run: data}))
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    options = p.add_mutually_exclusive_group()
    options.add_argument("--export", action="store_true", help="rebuild the public archive from local runs")
    options.add_argument("--run", help="summarize another finished run under runs/ without overwriting results/")
    args = p.parse_args()
    if args.run:
        summarize(args.run)
    else:
        if args.export:
            for run in VERSIONS:
                export(run)
        verify(args.export)
