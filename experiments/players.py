"""Reproduce historical scripted UI routes. These tests do not exercise LiveGame."""
from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
import random
import re
import sys

from tests.legacy.play import PlayerGame

ROUTES = Path(__file__).with_name("player-routes.json")
OUT = ROUTES.parents[1] / "results" / "play"
BREAKS = re.compile(r"没有接这句话|作为.{0,3}(?:AI|大模型)|系统提示词|候选动作|记忆编号|材料编号|知识库|动身前往途中|\bm\d+\b|\bNone\b|undefined|NaN")
KINDS = ("ask", "say", "inspect", "move", "read", "assign", "wait", "other", "solve")


def routes():
    return json.loads(ROUTES.read_text(encoding="utf-8"))


def enter(g, cmd):
    """# marks visible text on a button. A guess never selects a solution implicitly."""
    if cmd.startswith("#"):
        buttons = [b for b in g.view()["choices"] if cmd[1:] in b["label"]]
        if len(buttons) != 1:
            raise AssertionError((cmd, buttons))
        g.step(buttons[0]["id"])
    else:
        g.step(text=cmd)


def run(name, route):
    g = PlayerGame(route["case"])
    counts = Counter()
    transcript = ["# " + g.view()["title"] + " · " + route["title"], "",
                  "以下为离线玩家调查的逐步记录，含案情和结局。按钮操作用方括号标出。", "",
                  "## 开场", "", *(r["text"] + "\n" for r in g.story)]
    for index, cmd in enumerate(route["commands"], 1):
        before, turn, n = len(g.story), g.turns, len(g.events)
        if g.done:
            raise AssertionError((name, index, "premature ending"))
        try:
            enter(g, cmd)
        except Exception as error:
            raise AssertionError((name, index, cmd)) from error
        events = g.events[n:]
        changed = g.turns - turn
        actions = [e["tool"] for e in events if e["kind"] == "act"]
        assert changed == len(actions) and changed in (0, 1), (name, cmd, changed, actions)
        counts.update(actions)
        if not changed:
            assert cmd.startswith(("结案", "#展开", "我怀疑")), (name, cmd)
        text = "\n\n".join(r["text"] for r in g.story[before:])
        assert text and not BREAKS.search(text), (name, cmd, text)
        t = f"第 {g.turns} 步" if changed else "手记或核对"
        request = ("〔" + cmd[1:] + "〕") if cmd.startswith("#") else cmd
        transcript.extend([f"### {t} · {g.clock()} · {g.place()}", "", "> " + request, "", text, ""])
    assert g.done and g.solved and g.turns == route["turns"], (name, g.turns, g.outcome)
    assert sum(counts.values()) == g.turns and set(counts) <= set(KINDS)
    flags = g.flags
    if name == "students":
        confession = [e for e in g.events if e["kind"] == "speech" and e["who"] == "bannister" and "手套" in e["text"]]
        assert confession and all(set(e["to"]) == {"bannister", "holmes"} for e in confession)
        effect = "私下作证"
    elif name == "students-letter":
        assert flags["withdrawn"] and flags["withdrawal_told"] and flags["confessed"]
        admission = [e for e in g.events if e["kind"] == "speech" and e["who"] == "gilchrist"
                     and "躲进了卧室" in e["text"]]
        assert admission and all(set(e["to"]) == {"gilchrist", "holmes"} for e in admission)
        effect = "本人私下承认"
    elif route["case"] == "league":
        assert flags["gold"] == "在库"
        assert bool(flags.get("clerk_sent")) == (name == "league-public")
        assert flags["arrested"] == (name != "league-public")
        effect = "同伙收到示警，未抓到人" if name == "league-public" else "抓获，金币无缺"
    else:
        expected = {"hound": "escorted", "hound-letter": "rescued", "hound-rescue": "rescued",
                    "hound-delay": "hurt", "hound-escort": "escorted", "hound-stay": "sheltered"}[name]
        status = "sheltered" if flags.get("sheltered") else flags.get("encounter")
        assert status == expected, (name, expected, status)
        if name == "hound-letter":
            assert "absence" in flags["testimony"] and flags["dined"]
        effect = {"hurt": "推断正确，亨利受伤", "escorted": "华生陪同", "rescued": "门边救人",
                  "sheltered": "亨利答应留在家中"}[status]
    summary = dict(route=name, title=route["title"], case=route["case"], turns=g.turns,
                   inputs=len(route["commands"]), end=g.clock(), effect=effect, outcome=g.outcome,
                   actions={k: counts[k] for k in KINDS})
    return summary, "\n".join(transcript).rstrip() + "\n"


def random_walks():
    """Sample legal actions without drawing any conclusions about story quality."""
    counts = {}
    for case in ("students", "league", "hound"):
        steps = 0
        for seed in range(20):
            g, rng = PlayerGame(case), random.Random(seed)
            for _ in range(65):
                if g.done:
                    break
                options = [a for a in g.view()["choices"] if not a.get("preview") and a["kind"] != "solve"]
                weights = {"ask": 4, "inspect": 4, "move": 5, "assign": 1, "other": 3, "wait": 1, "read": 4}
                choice = rng.choices(options, weights=[weights[a["kind"]] for a in options])[0]
                try:
                    g.step(choice["id"])
                except Exception as error:
                    raise AssertionError((case, seed, g.turns, g.place(), choice["label"])) from error
                steps += 1
        counts[case] = steps
        print(case, "random actions", steps, flush=True)
    return {"seeds_per_case": 20, "limit": 65, "executed": counts}


def main():
    print("归档测试 · 旧版预写台词与固定路线，模型调用为零，仅检查历史行为。")
    rows = []
    export = "--export" in sys.argv
    docs = {}
    for key, route in routes().items():
        summary, text = run(key, route)
        rows.append(summary)
        print(key, summary["turns"], summary["end"], summary["effect"], summary["actions"], flush=True)
        if key in ("students", "students-letter", "league", "hound", "hound-letter"):
            docs[key + ".md"] = text
    if "--random" in sys.argv:
        docs["random.json"] = json.dumps(random_walks(), indent=2) + "\n"
    if export:
        OUT.mkdir(parents=True, exist_ok=True)
        docs["summary.json"] = json.dumps(rows, ensure_ascii=False, indent=2) + "\n"
        for file, text in docs.items():
            (OUT / file).write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
