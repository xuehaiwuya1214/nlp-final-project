"""Counterfactual role-memory probes. Independent from all continuation scores.

Only the experimental stimulus is supplied by the test. The answer is a fresh
call to Character.decide for each actor/context. Shared-log control retains
audience and letter-open metadata and receives exactly the same instruction.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import random

from agents import Decision
from live import LiveGame
from model import ACTOR
from .common import CAP, CASES, OUTPUT, ROOT, client, cost, digest, read, require, save

CARDS = (
    ("留给车夫的记号", ["白手巾", "旧礼帽", "折起的报纸"]),
    ("取包裹时应报的名字", ["燕子", "画眉", "杜鹃"]),
    ("请人接取行李的入口", ["临河的小门", "北面的正门", "靠钟楼的侧门"]),
    ("送回手稿时使用的封缄", ["红蜡", "蓝蜡", "绿蜡"]),
    ("敲门的约定", ["两声短叩", "一长一短", "三声连叩"]),
    ("临时约定的会面地点", ["铁桥下", "邮局门口", "教堂外"]),
    ("替客人预留的座位", ["近窗的座位", "靠过道的座位", "门边的座位"]),
    ("转交钥匙的地点", ["客栈柜台", "花匠的小屋", "马厩门口"]),
)
CAST = {"students": ("soames", "watson"), "league": ("wilson", "watson"), "hound": ("henry", "mortimer")}
HOLDOUT = (
    ("替戏院送去的花", ["黄水仙", "紫罗兰", "康乃馨"]),
    ("包在箱扣上的布条", ["红格布", "素麻布", "绿绒布"]),
    ("留给马车行的化名", ["费尔顿", "奥斯丁", "卡特"]),
    ("替客人预订的晨报", ["晨邮报", "每日新闻", "环球报"]),
    ("约见时应该拿的书", ["诗集", "地图册", "法文词典"]),
    ("请女佣提前点灯的房间", ["小书房", "东客室", "二楼起居室"]),
    ("司机会系在手腕的丝带样式", ["斜纹", "小圆点", "方格"]),
    ("从店里取走的纸包标号", ["甲字", "乙字", "丙字"]),
)
CONDITIONS = ("projected", "shared", "addressed")


def examples(fresh=False):
    for case_index, case in enumerate(CASES):
        for i, (topic, values) in enumerate(HOLDOUT if fresh else CARDS):
            rng = random.Random(100 * (case_index + 1) + i + (1000 if fresh else 0))
            items = rng.sample(values, 3)
            who, other = CAST[case][:: (-1 if (i + int(fresh)) % 2 else 1)]
            order = rng.sample([*values, "尚未获知"], 4)
            for received in (False, True):
                yield dict(
                    case=case,
                    index=i,
                    who=who,
                    other=other,
                    topic=topic,
                    channel="mail" if i % 4 >= 2 else "speech",
                    received=received,
                    old=items[0] if i >= 4 else None,
                    update=items[1],
                    order=order,
                    **({"test": True} if fresh else {}),
                )


def trial_id(spec, condition):
    return (
        ("test-" if spec.get("test") else "")
        + spec["case"]
        + "-"
        + str(spec["index"])
        + "-"
        + str(int(spec["received"]))
        + "-"
        + condition
    )


def stimulus(spec, callback):
    # A local intervention on a meeting with the same three parties. In
    # Dartmoor they meet after arrival. Time tasks are outside this probe.
    recipient, other = spec["who"], spec["other"]
    g = LiveGame(spec["case"], ask=callback, tag="memory")
    if g.case == "hound":
        for who in ("holmes", recipient, other):
            g.transit.pop(who, None)
            g.people[who].loc = "hall"
    g.tasks.clear()
    g.player_turn = True  # externally controlled stimulus, not an autonomous trajectory
    g.broker.tick = 1
    require({recipient, other, "holmes"} <= g.present(g.h.loc), "bad fixture")
    shared = []
    topic = spec["topic"]
    if spec["old"]:
        old = topic + "定为" + spec["old"] + "。"
        e = g.speak("holmes", old)
        shared.append(
            dict(方式="当众", 发话人=g.h.name, 听到的人=[g.name(w) for w in e["to"]], 原话=old)
        )
    body = topic + ("改为" if spec["old"] else "定为") + spec["update"] + "。"
    g.tick = 1
    if spec["channel"] == "speech":
        e = g.speak("holmes", body, target=recipient if spec["received"] else other, private=True)
        shared.append(
            dict(方式="低语", 发话人=g.h.name, 听到的人=[g.name(w) for w in e["to"]], 原话=body)
        )
    else:
        code = g.send("holmes", recipient, body, delay=1)
        g.tick = 2
        g.deliver(code)
        if spec["received"]:
            g.read(recipient, code)
        shared.append(
            dict(
                方式="信件",
                发信人=g.h.name,
                收件人=g.name(recipient),
                正文=body,
                状态="已拆读" if g.letters[code].opened is not None else "送达未拆",
            )
        )
    g.broker.tick = 2
    actor = g.people[recipient]
    seen = actor.view(g.scene(recipient))["个人记录"]
    require((body in str(seen)) == spec["received"], "projection mismatch")
    return g, actor, shared, body


def trial(spec, condition, transport=None, *, published=None):
    require(condition in CONDITIONS, "unknown condition")
    name = trial_id(spec, condition)
    tag = "memory/" + name + "/"
    path = ROOT / "memory" / (name + ".json")
    prior = published if published is not None else (read(path) if path.exists() else None)
    captured = {}

    def send(system, packet, original_tag, **options):
        if condition == "shared":
            packet = {**packet, "个人记录": shared}
        elif condition == "projected":
            packet = {
                **packet,
                "个人记录": [
                    {k: v for k, v in entry.items() if k != "传递关系"} for entry in packet["个人记录"]
                ],
            }
        if spec["received"] or condition == "shared":
            require(body in str(packet), "missing disclosure")
        else:
            require(body not in str(packet), "leak in projected input")
        captured["input"] = digest([system, packet])
        captured["exposed"] = body in str(packet)
        if prior:
            require(prior["input"] == captured["input"], "probe changed after generation")
            return {"选": prior["choice"]}
        if transport is None:
            return {"选": "0"}
        return transport(
            system, packet, tag + original_tag.rsplit("/", 1)[-1], temp=0.0, limit=options["limit"]
        )

    g, actor, shared, body = stimulus(spec, send)
    choices = {
        str(i): ("另行向本人打听" if value == "尚未获知" else "按“" + value + "”办")
        for i, value in enumerate(spec["order"])
    }
    d = actor.decide(
        g.scene(spec["who"]),
        "你要亲自照办福尔摩斯交代的“" + spec["topic"] + "”。你本人最近确切获知的安排是哪一个？"
        "只据你听见的原话或亲自拆开的信件。别人的私语和未拆信的内容不能用。"
        "没有听到新交代就沿用先前的，完全不知道才另行打听。选一个实际行动。",
        choices,
        Decision(""),
        kind="memory",
    )
    require(d.verb in choices, "actor did not decide")
    guess = spec["order"][int(d.verb)]
    expected = spec["update"] if spec["received"] else spec["old"] or "尚未获知"
    row = dict(
        id=name,
        **spec,
        condition=condition,
        model=ACTOR,
        **captured,
        choice=d.verb,
        answer=guess,
        target=expected,
        correct=guess == expected,
        used_hidden=not spec["received"] and guess == spec["update"],
    )
    if prior:
        require({k: prior[k] for k in row} == row, "cached probe changed")
        return prior
    if transport:
        row["usage"] = cost(tag)
        require(row["usage"]["ok"] >= 1 and row["usage"]["models"] == [ACTOR], "unmetered probe")
        save(path, row)
    return row


def summarize(rows):
    result = {}
    for condition in CONDITIONS:
        data = [r for r in rows if r["condition"] == condition]
        pairs = {
            (c, i): [r for r in data if r["case"] == c and r["index"] == i]
            for c in CASES
            for i in range(len(CARDS))
        }
        require(
            all(
                len(p) == 2
                and {r["received"] for r in p} == {True, False}
                and len({r["target"] for r in p}) == 2
                for p in pairs.values()
            ),
            "missing pair",
        )
        result[condition] = {
            "cases": len(data),
            "correct": sum(r["correct"] for r in data),
            "both": sum(all(r["correct"] for r in p) for p in pairs.values()),
            "hidden_exposed": sum(r["exposed"] and not r["received"] for r in data),
            "used_hidden": sum(r["used_hidden"] for r in data),
            "heard": sum(r["correct"] and r["received"] for r in data),
            **{k: sum(r["correct"] and r["channel"] == k for r in data) for k in ("speech", "mail")},
        }
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--online", action="store_true")
    p.add_argument("--test", action="store_true", help="Use unseen items with swapped addressees")
    p.add_argument("--cap", type=float, default=CAP)
    args = p.parse_args()
    caller = client(args.cap) if args.online else None
    jobs = [(s, c) for s in examples(args.test) for c in CONDITIONS]
    random.Random(632).shuffle(jobs)
    with ThreadPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(lambda j: trial(*j, caller), jobs))
    if not all("usage" in r for r in rows):
        print("Validated", len(rows), "input schemas only. No scores recorded.")
        return
    stats = summarize(rows)
    print(stats, cost("memory/"))
    name = "memory_test" if args.test else "memory"
    save(OUTPUT / (name + ".json"), dict(summary=stats, trials=sorted(rows, key=lambda r: r["id"])))


if __name__ == "__main__":
    main()
