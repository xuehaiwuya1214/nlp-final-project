"""Replay the public handoff to Watson at the bank in trial12, step 14."""
from __future__ import annotations

import argparse
from copy import deepcopy

from casebook import read_json
from engine import Game, RECORDINGS, ROOT
from experiments.baker import save
from experiments.judge import fingerprint
from model import ACTOR, Client


SOURCE = RECORDINGS / "trial12" / "league.json"
RESULT = ROOT / "results" / "address_check.json"
OMITTED = "14.holmes.exchange.2"
FIRST = "14.watson.exchange.1"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def public_call(key, data):
    """Retain only replay inputs, excluding motives, beliefs and transport fields."""
    fields = {
        "exchange": ("选", "资料", "同意", "回应"),
        "speak": ("原话", "动作"),
        "audit": ("越界", "问题", "证词", "转述依据", "原句"),
    }[key.split(".")[-2]]
    answer = {k: data[k] for k in fields if k in data}
    if isinstance(answer.get("证词"), list):
        answer["证词"] = [{k: row[k] for k in ("编号", "片段") if k in row}
                        for row in answer["证词"] if isinstance(row, dict)]
    return answer


def baseline():
    tape = read_json(SOURCE)
    require((tape["schema"], tape["steps"], tape["strategy"]) == (6, 14, "react")
            and list(tape["calls"])[-1] == OMITTED, "trial12 录制版本或分支点不符")
    old = Game("league", recording=tape, playback="trial12")
    for _ in range(14):
        old.step()
    require(sum(old.broker.counts.values()) == len(tape["calls"]) and not old.replaying,
            "原版录制未完整回放")
    question = old.events[125]
    require(question["id"] == "E126" and question["who"] == "merryweather"
            and question["target"] == "holmes" and "华生医生，您肯说一句吗" in question["text"]
            and "watson" in question["to"] and not question["private"]
            and any(e.get("question") == "E126" and e["who"] == "holmes" and e["text"] == "沉默"
                    for e in old.events if e["kind"] == "response"), "原始点名场景不符")
    return old, {k: v for k, v in tape["calls"].items() if k != OMITTED}


def compare(old, prefix, *, client=None, calls=None):
    remaining = dict(prefix)
    started = False

    def callback(system, packet, tag, **options):
        nonlocal started
        key = tag.split("/")[-2]
        if not started:
            if key in remaining:
                return deepcopy(remaining.pop(key))
            # Fail before spending anything if the fork drifted to another turn.
            require(not remaining and key == FIRST, f"录制分支点出现异常调用 {key}")
            require(game.events[:125] == old.events[:125], "E1 至 E125 的事件发生变化")
            require(game.events[125] == dict(old.events[125], target="watson"),
                    "E126 应仅将接话人改为华生")
            require(packet.get("当面希望你配合的动作") == "无", "入库请求转给了华生")
            started = True
        if client is not None:
            return client(system, packet, tag, **options)
        require(calls is not None and key in calls, f"缺少新增录制 {key}")
        return deepcopy(calls[key])

    game = Game("league", ask=callback, tag="address_check/league", strict=True, kernel="unguided")
    require(game.broker.schema == 7, "请使用第 7 版内核复测")
    for _ in range(14):
        game.step()
    require(started and game.rev == 14, "未执行到华生接话")
    suffix = {k: public_call(k, v) for k, v in game.broker.output.items() if k not in prefix}
    replies = [e for e in game.events[126:] if e["kind"] == "response" and e["question"] == "E126"]
    require(len(replies) == 1 and replies[0]["who"] == "watson" and replies[0]["selection"] == "点名",
            "华生没有获得点名后的回答权")
    answer = next((e for e in game.events[126:] if e["kind"] in ("speech", "silence")), None)
    require(answer and answer["who"] == "watson" and not answer.get("private"), "接话人不符")
    if answer["kind"] == "silence":
        require(suffix[FIRST]["选"] == "quiet" and not replies[0]["answer"], "非自主沉默")
    else:
        require(replies[0]["answer"] == answer["id"], "接话事件未关联到 E126")
    require(game.h.loc == "bank" and not any(e.get("part", "").startswith("slabs.") for e in game.events)
            and game.requests.get("E121") == (old.events[120], "slabs")
            and "E121" in game.floor.unanswered and game.floor.unanswered["E121"].who == "merryweather",
            "入库申请必须仍待董事长本人决定")
    return dict(run="trial12", case="league", steps=14, source_schema=6, schema=7, model=ACTOR,
                reused=len(prefix), omitted=OMITTED, identical_through="E125",
                question=dict(id="E126", text=old.events[125]["text"], before="holmes", after="watson"),
                answer={k: answer[k] for k in ("id", "who", "kind", "text")},
                pending=dict(id="E121", action="slabs", owner="merryweather", location=game.h.loc),
                event_sha256=fingerprint(game.events), calls=suffix)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--online", action="store_true", help="只生成点名后的新回应")
    mode.add_argument("--check", action="store_true", help="离线复核新增录制")
    parser.add_argument("--cap", type=float, default=18)
    args = parser.parse_args(argv)
    if args.check and not RESULT.is_file():
        parser.error("缺少 results/address_check.json，无法离线复核")
    old, prefix = baseline()
    if args.online:
        result = compare(old, prefix, client=Client(args.cap))
    else:
        result = read_json(RESULT)
    require(compare(old, prefix, calls=result["calls"]) == result, "新增录制无法复现相同结果")
    if args.online:
        save(RESULT, result)
    print(f"复用 {result['reused']} 条，新增 {len(result['calls'])} 条。E1–E125 相同。")
    print("E126 原话一致，点名由福尔摩斯改为华生。", result["answer"]["text"])
    print("E121 入库请求仍待梅里韦瑟答复。离线核对通过。")


if __name__ == "__main__":
    main()
