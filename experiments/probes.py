"""Controlled interventions exercise the live kernel with fixed offline policies."""
from __future__ import annotations

from agents import Bid, Floor
from engine import Game, ROOT
from experiments.baker import save


def select(g, key):
    choices = g.available()
    index = next(i for i, item in enumerate(choices) if item.key == key)
    g.step(g.mask(index))


def controls():
    pairs = []

    def record(rq, title, observation, expected):
        pairs.append(dict(question=rq, test=title, observed=observation, expected=expected,
                          passed=observation == expected))

    # Change the private finding, then disclose it. Public paths and time are held constant.
    views = []
    for check in ("mud", "casement"):
        g = Game("students")
        for name in ("bedroom", check, "study", "court"):
            select(g, name)
        witness = g.people["bannister"]
        views.append(witness.view(g.scene("bannister"), "卧室"))
    record("RQ1", "改变卧室内的私下查验，院中仆人的视图是否相同", views[0] == views[1], True)
    g.speak("holmes", "我刚在里间试过窗扇。", target="bannister")
    record("RQ1", "公开告知后仆人的视图是否变化", witness.view(g.scene("bannister"), "卧室") != views[1], True)
    record("RQ1", "提问或告知后是否自动得到手套证词", "gloves.hide_gloves" in g.known(), False)
    g = Game("league")
    g.speak("wilson", "我一连八周，十点到两点。", spans=[("m1", "八周，十点到两点")])
    record("RQ1", "只说工时，入卷材料有哪些", sorted(g.known()), ["hours.shift"])
    # Identical path. Only the words or the set of listeners vary.
    for label, text, heard, active in [
        ("公开示警", "我说，今晚守正门。", True, True),
        ("同义改写", "我说，警员会在门外把守。", True, True),
        ("否定", "我说，今晚正门没人守。", True, False),
        ("只告诉华生", "低声说，华生，今晚守正门。", False, False)
    ]:
        g = Game("league")
        select(g, "square")
        select(g, "shop")
        g.step("", text)
        e = next(e for e in g.events if e["kind"] == "speech")
        g.advance(22)
        record("RQ1", label + "时店员是否听见", "clerk" in e["to"], heard)
        record("RQ2", label + "后的寄信、拆信、暂缓与黄金状态",
               [bool(g.letters), any(m.opened is not None for m in g.letters.values()),
                g.flags["risk"] == "暂缓", g.flags["gold"]],
               [active, active, active, "在库" if active else "失窃"])
    g = Game("students")
    select(g, "close")
    select(g, "seal")
    select(g, "bedroom")
    g.door("open", "soames")
    record("RQ2", "离开后门缝纸条落地，侦探是否同步知情",
           [g.objects["paper"]["state"], "掉了下来" in str(g.h.obs)], ["fallen", False])
    select(g, "study")
    select(g, "check")
    record("RQ2", "复查只确认标记受扰", "看不出是谁" in str(g.h.obs), True)
    g = Game("league")
    g.send("clerk", "ross", "正门有人守。", delay=23)
    g.advance(25)
    record("RQ2", "过晚送达的示警能否撤销已经发生的入库", g.flags["risk"], "到场")
    g = Game("hound")
    lid = g.send("watson", "holmes", "窗前有一支蓝色的蜡烛。")
    g.advance(2)
    record("RQ3", "信已送达，拆阅前能否看见正文", [lid in g.h.inbox, "蓝色" in str(g.view())], [True, False])
    select(g, lid)
    record("RQ3", "拆信后获得转述，是否同时拥有亲历证据", ["蓝色" in str(g.h.obs), "signal" in g.topics()],
           [True, False])
    g = Game("hound")
    g.move("holmes", "hall", 3)
    g.advance(2)
    record("RQ3", "长途旅行中能否听见出发地或终点交谈",
           ["holmes" in g.present(p) for p in ("station", "hall")], [False, False])
    g.advance(1)
    record("RQ3", "三格后抵达庄园", g.h.loc, "hall")
    f = Floor()
    f.ask("clerk", 2, "q")
    f.submit(f.unanswered["q"])
    f.submit(Bid("watson", "warn", "holmes", 2, 3))
    present = {"holmes", "clerk", "watson"}
    urgent = f.pick(present, 2, urgent={"watson"})
    second = f.pick(present, 3)
    record("RQ3", "紧急打断后恢复原问题", [urgent.who, second.who, second.question],
           ["watson", "clerk", "q"])
    return pairs


if __name__ == "__main__":
    rows = controls()
    save(ROOT / "results" / "controls.json", rows)
    for row in rows:
        print(row["question"], "OK" if row["passed"] else "FAIL", row["test"], row["observed"])
    if not all(row["passed"] for row in rows):
        raise SystemExit(1)
