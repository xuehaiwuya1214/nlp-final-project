"""Offline pacing checks over exactly the complete-record prefix used for script review."""
from __future__ import annotations

import argparse
from itertools import groupby
from statistics import mean

from casebook import CASES, read_json
from engine import Game, RECORDINGS
from experiments.compare import FROZEN
from experiments.judge import SCRIPT_BUDGET, clean, count, select_dialogue, select_script
from experiments.stability import SERIES, SCHEMA


class Reader(Game):
    """Record who acted elsewhere at the instant a line became visible.

    One main step can move Holmes across locations or cut between scenes.
    Looking at the step's final location would misclassify earlier events.
    """
    def __init__(self, *args, **kwargs):
        self.remote_by_row = {}
        super().__init__(*args, **kwargs)

    def stage_line(self, kind, text, loc):
        super().stage_line(kind, text, loc)
        if not self.events or not loc or loc == self.h.loc:
            return
        event = self.events[-1]
        # Only directly rendered, executed events qualify. An inserted scene
        # heading, an appointment, or a narrated intention has no such link.
        if (event["at"] != loc or event["step"] != self.broker.tick
                or event["text"] != text or "holmes" in event["to"]):
            return
        if event["kind"] == "leave":
            actors = event["travelers"]
        elif event["kind"] in {"send", "read"} or event.get("part") == "signal.raised_candle":
            actors = [event["who"]]
        else:
            return
        self.remote_by_row[len(self.stage)-1] = set(actors).intersection(self.people) - {"holmes"}


def measure(game):
    """Only the retained portion of the final main step contributes."""
    prefix = select_script(game.stage)
    visible = [(i, r) for i, r in enumerate(game.stage) if clean(r["text"])][:len(prefix)]
    steps = list(dict.fromkeys(r["step"] for _, r in visible))
    voices = {r["step"] for _, r in visible if select_dialogue([r], game.book, "baker")}
    gap = max((len(list(group)) for silent, group in groupby(steps, lambda s: s not in voices)
               if silent), default=0)
    actors = set().union(*(game.remote_by_row.get(i, ()) for i, _ in visible))
    # A speech bid or a counter-question inside an action never starts a new
    # investigation tool. Free speech has no topic-specific operation ID.
    actions = [e for e in game.events if e["kind"] == "act" and e["step"] in steps]
    if [e["step"] for e in actions] != steps:
        raise ValueError("Expected one main action per visible step")
    checks = [(e["at"], e["tool"], e["action"]) for e in actions if e["tool"] in {"ask", "inspect"}]
    return dict(chars=sum(map(count, prefix)), steps=len(steps), voiced=len(voices), gap=gap,
                share=gap / len(steps), checks=len(checks), repeats=len(checks) - len(set(checks)),
                away=len(actors))


def replay(run, case):
    tape = read_json(RECORDINGS / run / f"{case}.json")
    if tape["schema"] != SCHEMA[run] or tape["case"] != case or tape["strategy"] != "react":
        raise ValueError(f"{run}/{case}: wrong recording")
    game = Reader(case, strategy="react", recording=tape, playback=run)
    for _ in range(tape["steps"]):
        game.step()
    if (game.replaying or sum(game.broker.counts.values()) != len(tape["calls"])
            or sum(count(r["text"]) for r in game.stage) < SCRIPT_BUDGET):
        raise ValueError(f"{run}/{case}: incomplete replay")
    return measure(game)


def average(rows):
    # Average rates per trajectory; pooling the steps would favor short turns.
    return {k: mean(r[k] for r in rows) for k in rows[0]}


def show(group, case, n, r):
    print(f"{group:<9} {case:<9} {n:2} {r['chars']:6.1f} {r['steps']:6.2f} {r['voiced']:6.2f} "
          f"{r['gap']:5.2f} {r['share']:6.1%} {r['checks']:6.2f} {r['repeats']:7.2f} {r['away']:5.2f}")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--series", nargs="+", choices=tuple(SERIES), help="默认展示已录齐三案的各轮")
    parser.add_argument("--details", action="store_true", help="另列每份录制的原始计数")
    args = parser.parse_args(argv)
    print("只统计与剧本送评一致的完整记录前缀，约 1400 非空白字符。各轨迹等权。")
    print("group     case       n  chars  steps voiced   gap  share checks repeats  away")
    groups = {FROZEN: (FROZEN,), **{k: SERIES[k] for k in args.series or SERIES}}
    for group, runs in groups.items():
        cases = {case: [] for case in CASES}
        for run in runs:
            if run != FROZEN and not all((RECORDINGS / run / f"{case}.json").is_file() for case in CASES):
                print(f"{group}: 跳过缺少完整三案录制的 {run}")
                continue
            for case in CASES:
                row = replay(run, case)
                cases[case].append(row)
                if args.details and run != FROZEN:
                    show(run, case, 1, row)
        all_rows = [row for rows in cases.values() for row in rows]
        if all_rows:
            for case, rows in cases.items():
                show(group, case, len(rows), average(rows))
            show(group, "mean", len(all_rows), average(all_rows))
    print("steps 为有可见记录的主行动数，voiced 为含具名角色直接发言的步数，书信不计对白。")
    print("gap 为首尾在内最长连续无对白步数，share 为各轨迹 gap / steps 的均值。")
    print("checks 为主行动中的询问与查验次数，repeats 为同地点、同工具、同编号在首次之后的次数。")
    print("away 为在福尔摩斯所在地之外发信、拆信、动身或举烛的角色数，按人去重，含同行者。")


if __name__ == "__main__":
    main()
