"""Blind, paired comparisons against both frozen trial03 trajectories.

The two matches are scored independently. In particular, a short dialogue in
the old engine must not truncate the new engine's match against BookWorld.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor

from casebook import CASES, CaseBook, read_json
from experiments.archive import (RESULTS, VERSIONS, events_summary, load_trial, points,
                                 reference, require, scores_csv)
from experiments.baker import save
from experiments.judge import (DIALOGUE_BUDGET, JUDGE_SYSTEM, LABELS, RUBRICS, SCRIPT_BUDGET,
                               check_response, count, fingerprint, packet, select_dialogue, select_script)
from model import ACTOR, BASE, JUDGE, BudgetError, Client, ModelError, totals

FROZEN = "trial03"
OPPONENTS = ("previous", "bookworld")
NAMES = {"previous": "旧版", "bookworld": "BookWorld Free"}


def trajectory(root, case, common):
    trace = read_json(root / "baker" / case / "trace.json")
    opening = [r["text"].removeprefix("华生手记\n") for r in trace["story"][:3]]
    require(opening == common["开场"], "Cold start changed")
    events = trace["events"]
    return dict(case=case, records=trace["script"], stats=events_summary(events, CaseBook(case)),
                usage=trace["usage"], event_sha256=fingerprint(events))


def paired_samples(case, records, previous, bookworld):
    book = CaseBook(case)
    require(sum(count(r["text"]) for r in records) >= SCRIPT_BUDGET, "Insufficient new material")
    sources = dict(new=records, previous=previous, bookworld=bookworld)
    scripts = {m: select_script(rows) for m, rows in sources.items()}
    voices = {m: select_dialogue(rows, book, m) for m, rows in sources.items()}
    pairs = {}
    for opponent in OPPONENTS:
        order = ("new", opponent)
        n = min(DIALOGUE_BUDGET, *(len(voices[k]) for k in order))
        require(n >= 2, "Too few spoken turns for " + case + " vs " + opponent)
        pairs[opponent] = {"script": {k: scripts[k] for k in order},
                           "dialogue": {k: voices[k][:n] for k in order}}
    return pairs, {m: len(v) for m, v in voices.items()}


def prepare(case, current, frozen):
    require(current["case"] == case and current["usage"]["models"] == [ACTOR], "wrong generator or case")
    baseline = read_json(reference(FROZEN, case))
    samples, lengths = paired_samples(case, current["records"], frozen["records"], baseline["records"])
    return {**current, "common": frozen["common"], "speech_counts": lengths, "pairs": {
        name: {"samples": data, "reviews": {t: [] for t in RUBRICS}} for name, data in samples.items()}}


def review(root, client, item, opponent, track, reverse, *, archived=None):
    """Reuse only the identical labelled input, order, judge and rubric."""
    case = item["case"]
    order = ["new", opponent][::-1] if reverse else ["new", opponent]
    pkg = packet(item["common"], item["pairs"][opponent]["samples"][track], track, order)
    meta = dict(case=case, track=track, order=order, input_sha256=fingerprint([JUDGE_SYSTEM, pkg]),
                thinking=False)
    tag = f"{root.name}/compare/{opponent}/{case}/{track}/{int(reverse)}"
    out = root / "compare" / opponent / case / f"{track}_{int(reverse)}.json"
    if archived is not None or out.is_file():
        row = archived if archived is not None else read_json(out)
        require(all(row[k] == v for k, v in meta.items()), "Stale cached review: " + tag)
        require(row["usage"]["models"] == [JUDGE], "Judge changed")
        check_response(row["scores"], pkg, track)
        return row
    require(client is not None, "Missing judgement: " + tag)
    for retry in range(3):
        try:
            scores = client(JUDGE_SYSTEM, pkg, f"{tag}/{retry}", temp=0.1, model=JUDGE,
                            thinking=False, limit=2600 + retry * 800)
            check_response(scores, pkg, track)
            break
        except BudgetError:
            raise
        except (ValueError, ModelError) as err:
            if retry == 2 or str(err).startswith(("http_401", "http_403", "size_limit")):
                raise
            print("retry", tag, str(err), flush=True)
    row = dict(**meta, scores=scores, usage=totals(client.path, tag + "/"))
    require(row["usage"]["models"] == [JUDGE], "Judge changed")
    save(out, row)
    print("judged", tag, flush=True)
    return row


def collect(root, cases, frozen, *, online=False, cap=10, archived=None, preview=False):
    items, tasks = {}, []
    for case in cases:
        published = read_json(archived / f"{case}.json") if archived else None
        source = ({k: published[k] for k in ("case", "records", "stats", "usage", "event_sha256")}
                  if archived else trajectory(root, case, frozen[case]["common"]))
        item = items[case] = prepare(case, source, frozen[case])
        print(case, "direct speech", item["speech_counts"], flush=True)
        for opponent, pair in item["pairs"].items():
            n = len(pair["samples"]["dialogue"]["new"])
            print("  vs", opponent, "matched turns per side", n, flush=True)
            for track in RUBRICS:
                for rev in (0, 1):
                    cached = published["pairs"][opponent]["reviews"][track][rev] if archived else None
                    require(not archived or isinstance(cached, dict), "Missing archived judgment")
                    tasks.append((case, opponent, track, rev, cached))
    if preview:
        return items
    caller = Client(cap) if online else None

    def run(t):
        case, opponent, track, rev, cached = t
        return review(root, caller, items[case], opponent, track, rev, archived=cached)

    # map preserves task order. Each successful request is atomically saved even
    # when an unrelated request fails, so the same command resumes safely.
    with ThreadPoolExecutor(max_workers=3) as pool:
        for (case, opp, track, rev, _), result in zip(tasks, pool.map(run, tasks)):
            items[case]["pairs"][opp]["reviews"][track].append(result)
    if archived:
        for c, item in items.items():
            require(item == read_json(archived / f"{c}.json"), "Archive changed: " + c)
    if caller:
        print(totals(caller.path, root.name + "/compare/"))
    return items


def summary(data, methods):
    def scores(case=None, rev=None):
        def per(m, t, key=None):
            return round(points(data, t, m, key=key, case=case, rev=rev), 6)
        return {m: {**{t: per(m, t) for t in RUBRICS},
                    **{k: per(m, t, k) for t in RUBRICS for k in RUBRICS[t]}} for m in methods}

    turns = {c: len(data[c]["samples"]["dialogue"][methods[0]]) for c in CASES}
    return {"matched_turns": turns, "overall": scores(), "cases": {c: scores(case=c) for c in CASES},
            "by_order": [scores(rev=i) for i in range(2)],
            "dialogue_turn_weighted": {m: round(sum(turns[c] * points(data, "dialogue", m, case=c)
                                                    for c in CASES) / sum(turns.values()), 6) for m in methods}}


def describe(run, results, items):
    labels = {"script": "剧本均分", **RUBRICS["script"], "dialogue": "对白均分", **RUBRICS["dialogue"]}
    lines = ["# 三案双序盲评", "",
             f"本轮重新生成三案续写。对照组使用 [旧版](../{FROZEN}/) 与 [BookWorld Free](../bookworld/{FROZEN}/) "
             "的冻结轨迹。两组分别匿名换序评阅，表中 Δ 为新版减去同组对手的分差。"
             "同一份新版文本在不同配对中的分数可能不同。", "",
             f"生成模型为 `{ACTOR}`，评委为 `{JUDGE}`。沿用[原评分量表](../../experiments/judge.py)，"
             "每项满分 5 分。剧本取最接近 1,400 字的完整记录前缀，"
             "对白按每组双方完整轨迹中较少的发言数配齐，最多各取前 8 条。"
             "先在案内平均两种顺序与相应维度，再等权平均三案。每案只有一条新版轨迹。", "",
             "## 三案均分", "",
             "| 维度 | 新版 | 旧版 | Δ | 新版 | BookWorld | Δ |",
             "|---|---:|---:|---:|---:|---:|---:|"]
    for key in labels:
        row = [LABELS.get(key, labels[key])]
        for opp in OPPONENTS:
            a = results[opp]["overall"]
            row.extend([f"{a['new'][key]:.2f}", f"{a[opp][key]:.2f}", f"{a['new'][key]-a[opp][key]:+.2f}"])
        lines.append("| " + " | ".join(row) + " |")
    lines += ["", "## 分案结果", "", "每格按新版 / 对照顺序排列。对白条数为单方送评数量。", "",
              "| 案件 | 对照 | 剧本 | 节奏 | 知识边界 | 因果 | 对白条数 | 对白均分 | 回应质量 |",
              "|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for c in CASES:
        item = items[c]
        for opp in OPPONENTS:
            pair = results[opp]["cases"][c]
            row = [f"[{item['common']['案名']}]({c}.json)", NAMES[opp]]
            for key in ("script", "PC", "KB", "CA", "dialogue", "RE"):
                if key == "dialogue":
                    row.append(str(results[opp]["matched_turns"][c]))
                row.append(f"{pair['new'][key]:.2f} / {pair[opp][key]:.2f}")
            lines.append("| " + " | ".join(row) + " |")
    lines += ["", "[原始分数与评语](scores.csv) · [汇总与历史参照](summary.json)", "",
              f"在仓库根目录执行 `python -B -X utf8 -m experiments.compare --run {run} --check` "
              "可离线检查送评片段、24 次评阅的输入指纹、240 条评分及汇总。", ""]
    return "\n".join(lines)


def report(run, items, frozen):
    matches = {opp: {c: items[c]["pairs"][opp] for c in CASES} for opp in OPPONENTS}
    results = {opp: summary(data, ("new", opp)) for opp, data in matches.items()}
    stats = {"run": run, "frozen": FROZEN, "pairs": results,
             "historical": summary(frozen, ("baker", "bookworld"))}
    table = scores_csv({f"{run}_vs_{opp}": data for opp, data in matches.items()})
    return stats, table, describe(run, results, items)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run", default="trial04")
    p.add_argument("--cases", choices=CASES, nargs="+", default=list(CASES))
    p.add_argument("--cap", type=float, default=10)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--online", action="store_true", help="score missing judgments under runs/")
    mode.add_argument("--export", action="store_true", help="publish a complete run under results/")
    mode.add_argument("--check", action="store_true", help="verify only the published files offline")
    args = p.parse_args()
    if not args.run.isidentifier() or args.run.lower() in (*VERSIONS, "bookworld"):
        p.error("use a new run name")
    if (args.check or args.export) and set(args.cases) != set(CASES):
        p.error("all cases are required for export and verification")
    root, destination = BASE / "runs" / args.run, RESULTS / args.run
    frozen = load_trial(FROZEN, check_replay=False)
    items = collect(root, dict.fromkeys(args.cases), frozen, online=args.online, cap=args.cap,
                    archived=destination if args.check else None,
                    preview=not (args.check or args.online or args.export))
    if not (args.check or args.export):
        return
    stats, table, doc = report(args.run, items, frozen)
    if args.export:
        for case, item in items.items():
            save(destination / f"{case}.json", item)
        save(destination / "summary.json", stats)
        (destination / "scores.csv").write_bytes(table)
        (destination / "README.md").write_bytes(doc.encode("utf-8"))
    require(read_json(destination / "summary.json") == stats, "stale summary")
    require((destination / "scores.csv").read_bytes() == table, "stale CSV")
    print(doc)


if __name__ == "__main__":
    main()
