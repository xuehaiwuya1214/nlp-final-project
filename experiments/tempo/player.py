"""A separate, human-controlled Holmes smoke test, excluded from the autonomous study."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

from experiments.live_audit import utterances, verify_usage
from experiments.study.common import CASES, digest, read, require, save
from model import db, ModelError
from .coupled import CoupledGame
from .generate import kernel
from .protocol import ROOT, LEDGER, client, cost

# Manually supplied messages by the tester, never used as candidate outputs.
INPUTS = {
    "students": [
        "苏姆斯先生，劳您取出校样，请照您回来时看到的位置摆一摆。",
        "您回来时，门上插着的是谁的钥匙？",
    ],
    "league": ["威尔逊先生，您每天去抄书时，铺子交给谁照看？", "翻过那张硬纸板，看看上面写了什么。"],
    "hound": ["取出亨利收到的剪字信，查看信封和正文。", "乘火车去巴斯克维尔庄园。"],
}


def play(case, caller):
    folder = ROOT / "manual" / case
    tag = "manual/" + case
    game = CoupledGame(case, ask=caller or (lambda *args: None), tag=tag)
    trace = folder / "trace.json"
    if trace.is_file():
        doc = read(trace)
        require(doc["input"] == INPUTS[case] and doc["kernel"] == kernel("coupled")[1], "changed test")
        game.broker.output.update(doc["calls"])
        game.broker.tape = doc["calls"]
    elif not caller:
        return
    steps = []
    for text in INPUTS[case]:
        before = len(game.events)
        old = len(game.story)
        game.step(text=text)
        added = game.events[before:]
        acts = [e for e in added if e["kind"] == "act"]
        require(len(acts) == 1 and acts[0]["controller"] == "player", "no player action")
        steps.append(
            dict(
                text=text,
                action=acts[0]["action"],
                visible=game.story[old:],
                remote=sum(e["kind"] == "speech" and "holmes" not in e["to"] for e in added),
            )
        )
        for e in added:
            if e["kind"] == "speech" and "holmes" not in e["to"]:
                require(all(e["text"] not in r["text"] for r in game.story), "offstage leakage")
    calls = game.broker.output
    require(calls and not any(".holmes." in k for k in calls), "automated player")
    with closing(db(LEDGER)) as conn:
        verify_usage(dict(tag=tag, calls=calls), conn)
    voices = list(utterances(dict(events=game.events, calls=calls)))
    doc = dict(
        case=case,
        input=INPUTS[case],
        kernel=kernel("coupled")[1],
        calls=calls,
        steps=steps,
        voices=len(voices),
        usage=cost(tag + "/"),
        replay=digest(game.story),
    )
    if not trace.is_file():
        save(trace, doc)
    else:
        require(read(trace) == doc, "manual replay divergence")
    print(case, [s["action"] for s in steps], len(voices), "role calls verified", flush=True)
    return {k: v for k, v in doc.items() if k != "calls"} | {"requests": sorted(calls)}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--online", action="store_true")
    p.add_argument("--cases", choices=CASES, nargs="+", default=CASES)
    args = p.parse_args()
    caller = client(args.online)
    if caller:
        caller.thinking = "live"
    with ThreadPoolExecutor(max_workers=3) as pool:
        fs = [pool.submit(play, c, caller) for c in dict.fromkeys(args.cases)]
        for future in fs:
            future.result()
