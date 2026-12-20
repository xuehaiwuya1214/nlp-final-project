"""Replay and compare the repeated, paired continuation experiment offline."""
import argparse
from collections import Counter
from itertools import groupby
import json
import re
from statistics import mean

from casebook import CASES, read_json
from engine import Game
from experiments import compare
from experiments.archive import RESULTS, load_trial, recording, require, events_summary
from experiments.baker import save
from experiments.judge import LABELS, fingerprint, count
from model import BASE

SERIES = {"scenes": ("trial04", "trial05", "trial06"),
          "tuned": ("trial07", "trial08", "trial09"),
          "verified": ("trial10", "trial11", "trial12")}
SCHEMA = {compare.FROZEN: 3, **dict.fromkeys(SERIES["scenes"], 4),
          **dict.fromkeys(SERIES["tuned"], 5), **dict.fromkeys(SERIES["verified"], 6)}
METRICS = ("dialogue", "RE", "VO", "NA", "PC", "script", "CF", "KB", "CA", "CR", "IS", "WQ")
TITLE = {**LABELS, "dialogue": "对白均分", "script": "剧本均分"}


def behavior(events):
    """Measure proximity only. A reply can be wrong or evasive."""
    kinds = Counter(e["kind"] for e in events)
    lines = [e for e in events if e["kind"] == "speech"]
    questions = [i for i, e in enumerate(lines) if e["target"] and re.search("[？?][’”」]?$", e["text"])]
    answered = 0
    for i in questions:
        if i + 1 == len(lines):
            continue
        q, a = lines[i:i+2]
        answered += (q["step"] == a["step"] and q["target"] == a["who"]
                     and q["at"] == a["at"] and q["who"] in a["to"])
    blocks = [len(list(group)) for _, group in groupby(lines, lambda e: (e["step"], e["at"]))]
    actions = [e for e in events if e["kind"] == "act"]
    reversals = sum(a["tool"] == b["tool"] == "move" and a["at"] == b["action"]
                    for a, b in zip(actions, actions[1:]))
    return dict(actions=len(actions), speech=len(lines), direct_questions=len(questions),
                immediate=answered, long_exchanges=sum(n >= 3 for n in blocks), longest=max(blocks, default=0),
                consecutive_reverse=reversals, wait=kinds["wait"], unresolved=kinds["clarify"],
                repairs=kinds["repair"], withheld=kinds["withheld"], probes=kinds["probe"],
                redirections=kinds["redirect"], reconsidered=kinds["reconsider"],
                repeated_blocked=kinds["repeat_blocked"], rewrites=kinds["rewrite"],
                private=sum(e["private"] for e in lines), evidence_spans=sum(len(e["spans"]) for e in lines))


def clock_minutes(stamp):
    h, m = map(int, stamp.split()[-1].split(":"))
    return 60*h + m + (2880 if stamp.startswith("第三日") else 1440 if stamp.startswith("翌日") else 0)


def replay(run, case, item, publish):
    current = run != compare.FROZEN
    path = recording(run, case)
    source = BASE / "runs" / run / "baker" / case / "tape.json"
    tape = read_json(source if publish and current else path)
    require(tape["case"] == case and tape["strategy"] == "react" and
            tape["schema"] == SCHEMA[run], "wrong tape")
    require(all(isinstance(d, dict) and not d.keys() & {"messages", "api_key", "reasoning_content"}
                for d in tape["calls"].values()), "unexpected transport fields or missing response")
    g = Game(case, strategy="react", recording=tape, playback=run)
    for step in range(tape["steps"]):
        if current:
            require(step < 26 and sum(count(s["text"]) for s in g.stage) < 1500, "past the sampling stop")
        g.step()
    require(not g.replaying and g.stage == item["records"], "replay diverged")
    require(g.done or g.turns == 26 or sum(count(s["text"]) for s in g.stage) >= 1500, "premature stop")
    require(events_summary(g.events, g.book) == item["stats"], "event counts mismatch")
    require(fingerprint(g.events) == item["event_sha256"], "event hash mismatch")
    require(sum(g.broker.counts.values()) == len(tape["calls"]), "unused model responses")
    times = [clock_minutes(e["time"]) for e in g.events]
    require(times == sorted(times), "clock went backwards")
    for e in g.events:
        if e["kind"] == "exchange_end":
            require(1 <= e["turns"] <= g.VOICE_LIMIT, "exchange too long")
        if e["kind"] == "probe":
            require(e["to"] == ["holmes"] and e["refs"] and e["limit"], "unscoped probe")
    if publish and current:
        if path.exists():
            require(read_json(path) == tape, "recording changed")
        else:
            save(path, tape)
    return {**behavior(g.events), "characters": sum(count(s["text"]) for s in g.stage),
            "calls": len(tape["calls"]), "retries": len(tape.get("failures", [])),
            "issues": g.problems, "event_sha256": item["event_sha256"]}


def aggregate(rows, opponent):
    out = {}
    for k in METRICS:
        new = [r["new"][k] for r in rows]
        old = [r[opponent][k] for r in rows]
        signs = [round(a-b, 5) for a, b in zip(new, old)]
        out[k] = dict(new=round(mean(new), 6), control=round(mean(old), 6),
                      diff=round(mean(new)-mean(old), 6), low=min(new), high=max(new),
                      WTL=[sum(s > 0 for s in signs), signs.count(0), sum(s < 0 for s in signs)])
    return out


def group_scores(pairs, opponent, series="scenes"):
    """Each per-case result already averages the two positions."""
    runs = {name: pairs[name][opponent] for name in SERIES[series]}
    overall = aggregate([r["cases"][c] for r in runs.values() for c in CASES], opponent)
    by_case = {c: aggregate([r["cases"][c] for r in runs.values()], opponent) for c in CASES}
    return dict(overall=overall, by_case=by_case, runs=runs,
                by_order=[aggregate([r["by_order"][i] for r in runs.values()], opponent) for i in (0, 1)],
                weighted_dialogue={m: round(mean(r["dialogue_turn_weighted"][m] for r in runs.values()), 6)
                                   for m in ("new", opponent)})


def transcript(item, run):
    row = [f"# {item['common']['案名']}　{run}", "", "以下按发生顺序保留自动演化的全部可见记录。三段共同开场另列，评委只评续写。", "",
           "## 共同开场", "", *[p.replace("\n", "\n\n") + "\n" for p in item["common"]["开场"]], "## 自主演化", ""]
    last = None
    for event in item["records"]:
        anchor = (event["step"], event["place"])
        if anchor != last:
            row.extend([f"### 第 {event['step']} 步　{event['place']}　{event['time']}", ""])
            last = anchor
        row.extend([event["text"], ""])
    return "\n".join(row)


def verified(write=False, series="scenes"):
    frozen = load_trial(compare.FROZEN, check_replay=False)
    stats = {compare.FROZEN: {c: replay(compare.FROZEN, c, frozen[c], False) for c in CASES}}
    paired, texts = {}, {}
    for run in SERIES[series]:
        folder = RESULTS / run
        items = compare.collect(BASE / "runs" / run, CASES, frozen, archived=folder)
        result, table, doc = compare.report(run, items, frozen)
        require(result == read_json(folder / "summary.json"), "summary changed")
        require(table == (folder / "scores.csv").read_bytes(), "scores changed")
        require(doc == (folder / "README.md").read_text(encoding="utf8"), "trial report changed")
        paired[run] = result["pairs"]
        stats[run] = {c: replay(run, c, items[c], write) for c in CASES}
        for c, item in items.items():
            texts[run+"-"+c+".md"] = transcript(item, run)
    pooled = {op: group_scores(paired, op, series) for op in compare.OPPONENTS}
    return {"statistics": stats, "comparisons": pooled}, texts


def tables(summary, series="scenes"):
    runs = SERIES[series]
    heading = ["# 三案自主续写的重复评测", ""]
    if series == "tuned":
        heading = ["# 第二版微调后的三案重复评测", "",
                   "本页汇总第二版微调后的三轮新样本。我们沿用[上一批评测](../scenes/README.md)"
                   "的取样规则、量表和两个冻结对照，两批样本分别统计。", ""]
    if series == "verified":
        heading = ["# 第三版三案重复评测", "",
                   "在[第二版](../tuned/README.md)的基础上，我们增加了转述来源核对和异地查证，"
                   "保留原有取样规则、量表和两个冻结对照。以下结果仅统计新生成的第三批。", ""]
    lines = [*heading,
             "我们让福尔摩斯与其他角色共同自主行动，做了三轮独立生成。每轮覆盖《三个学生》《红发会》《巴斯克维尔的猎犬》。"
             "九条新轨迹分别与第三轮冻结的旧版和 BookWorld Free 轨迹配对。每项满分 5 分，每组由 DeepSeek 换序评两次。"
             "三案和三轮均等权。每个对照复用同一批文本，因此这里主要考察新版对生成波动的敏感度。", "",
             "[评测协议](../../experiments/scene-protocol.md) · [逐次汇总与轨迹统计](summary.json) · "
             + " · ".join(f"[第 {i} 次完整评分](../{run}/README.md)" for i, run in enumerate(runs, 1)),
             "", "## 同组均分和分差", "",
             "两列新版来自同一批续写。配对对象不同，评委给同一段文本的分数可能有变化。"
             "《猎犬》旧版只有两句对白，对旧版的配对只能取两句，另一组独立配齐。"
             "胜平负按每个案件、每次生成的双序均值计算，共九对。", "",
             "| 维度 | 新版 | 旧版 | 分差 | 胜/平/负 | 新版 | BookWorld | 分差 | 胜/平/负 |",
             "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    pooled = summary["comparisons"]
    for k in METRICS:
        row = [TITLE[k]]
        for op in compare.OPPONENTS:
            s = pooled[op]["overall"][k]
            row.extend([f"{s['new']:.2f}", f"{s['control']:.2f}", f"{s['diff']:+.2f}", "/".join(map(str, s["WTL"]))])
        lines.append("| " + " | ".join(row) + " |")
    lines += ["", "### 对白样本长度的影响", "",
              "主表让每案占相同权重。下表改用每组实际送评的单侧发言数作为案内比较权重，先在每轮按发言数加权，再对三轮等权平均。"
              "每列条数依次对应《三个学生》《红发会》《猎犬》。", "",
              "| 对照 | 第一轮 | 第二轮 | 第三轮 | 新版加权 | 对照加权 |",
              "|---|---|---|---|---:|---:|"]
    for op, group in pooled.items():
        n = ["/".join(str(group["runs"][r]["matched_turns"][c]) for c in CASES) for r in runs]
        w = group["weighted_dialogue"]
        lines.append("| " + " | ".join([compare.NAMES[op], *n, f"{w['new']:.2f}", f"{w[op]:.2f}"]) + " |")
    lines += ["", "## 每次生成的差异", "", "每格为新版减对照的同组分差。", "",
              "| 轮次 | 对照 | 对白 | 回应 | 节奏 | 知识边界 | 因果 | 剧本 |",
              "|---|---|---:|---:|---:|---:|---:|---:|"]
    keys = ("dialogue", "RE", "PC", "KB", "CA", "script")
    for run in runs:
        for op in compare.OPPONENTS:
            sc = pooled[op]["runs"][run]["overall"]
            lines.append("| " + " | ".join([run, compare.NAMES[op]] +
                         [f"{sc['new'][k]-sc[op][k]:+.2f}" for k in keys]) + " |")
    lines += ["", "## 分案均分", "", "每格依次为新版和对照。", "",
              "| 案件 | 对照 | 对白 | 回应 | 节奏 | 知识边界 | 因果 | 剧本 |",
              "|---|---|---:|---:|---:|---:|---:|---:|"]
    titles = dict(students="三个学生", league="红发会", hound="猎犬")
    for c in CASES:
        for op in compare.OPPONENTS:
            sc = pooled[op]["by_case"][c]
            lines.append("| " + " | ".join([titles[c], compare.NAMES[op]] +
                         [f"{sc[k]['new']:.2f} / {sc[k]['control']:.2f}" for k in keys]) + " |")
    lines += ["", "## 九份完整剧本与行为检查", "",
              "点击新版案名可以读完整剧本。接话统计以指定对象且句尾带问号的发言为分母，分子是下一句由对方在同一主行动、同地说出且提问者听到的次数。"
              "这项计数也会计入反问，跨行动接话不计。统计三句以上的交流时只看同一步、同地点的具名发言，忽略其间非发言记录。"
              "折返指相邻两次主行动直接往返原地点。表中统计覆盖完整轨迹。", "",
              "| 运行 | 案件 | 字符 | 主行动 | 发言 | 同步接话 | 三句以上 | 最长 | 折返 | 开放动作未落实 | 核验未通过而保留意见 |",
              "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for run, stats in summary["statistics"].items():
        for c in CASES:
            a = stats[c]
            name = titles[c] if run not in runs else f"[{titles[c]}]({run}-{c}.md)"
            lines.append("| " + " | ".join(map(str, [run, name, a["characters"], a["actions"], a["speech"],
                          f"{a['immediate']}/{a['direct_questions']}", a["long_exchanges"], a["longest"],
                          a["consecutive_reverse"], a["unresolved"], a["withheld"]])) + " |")
    option = "" if series == "scenes" else " --series " + series
    lines += ["", f"在仓库根目录执行 `python -B -X utf8 -m experiments.stability{option} --check` 可以离线重放、核对事件指纹和评分、重新计算表格。", ""]
    return "\n".join(lines)


def archive(series, publish=False):
    output = RESULTS / series
    result, scripts = verified(write=publish, series=series)
    files = {**scripts, "README.md": tables(result, series),
             "summary.json": json.dumps(result, ensure_ascii=False, indent=2) + "\n"}
    if publish:
        output.mkdir(parents=True, exist_ok=True)
        for name, text in files.items():
            (output / name).write_bytes(text.encode("utf8"))
    for name, text in files.items():
        require((output / name).read_text(encoding="utf8") == text, "changed " + name)
    return result, files["README.md"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--series", choices=SERIES, default="scenes")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--export", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    _, doc = archive(args.series, args.export)
    print("Verified 12 engine trajectories, 72 blind judgments and 720 scores.")
    print(doc)


if __name__ == "__main__":
    main()
