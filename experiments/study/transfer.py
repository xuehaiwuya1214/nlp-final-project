"""A separate portability demonstration, not a fourth comparison work.

A charity theatre must set the first number before the curtain goes up.
For each pair the author's text, cast, old notice and new letter are identical.
Only delivery time changes. The director and performers decide for themselves.
The program closes at tick 2. A later message cannot rewrite that public act.
"""

from __future__ import annotations

import argparse
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor

from agents import Broker, Decision
from casebook import CaseBook
from schedules import Timeline
from model import ACTOR
from .common import CAP, OUTPUT, ROOT, client, cost, digest, read, require, save

# The engine reserves this key for the focal point of view. All role-facing
# names, memories, settings, objectives and choices come from this new work.
POV = "holmes"
THEATRE = (
    "雨中的伦敦小剧场，晚上七点。慈善晚会还有十分钟开幕。开场原定独唱，"
    "若委员会另有书面通知，以最后拆读的通知为准。幕一开，次序便定了。"
)
PROGRAMS = {"song": "独唱", "piano": "钢琴独奏", "poem": "诗歌朗诵"}
REVISIONS = ("piano", "poem", "piano")
LETTERS = (
    "委员会已改定今夜先演钢琴独奏，独唱移到后面。劳烦您通知台上。",
    "捐助人希望开场时听诗。委员会已同意先作诗歌朗诵。请照此安排。",
    "今夜的第一项改成钢琴独奏。此为委员会的最终安排。请让琴师先上场。",
)
PERSONS = {
    POV: (
        "贝尔女士",
        "舞台监督",
        "语句短，关心谁能准时就位。",
        "按委员会有效的书面通知准时开幕，避免临场争执。",
    ),
    "soloist": ("莉迪亚", "独唱演员", "爱惜嗓子，措辞谨慎。", "希望准时唱完，尊重正式的节目次序。"),
    "musician": ("里德先生", "钢琴师", "说话干脆，常留心节拍。", "想知道第一段该独奏还是给人伴奏。"),
    "secretary": ("格林先生", "委员会秘书", "讲求正式的书面措辞。", "把委员会的最后安排送到剧院。"),
}


class PlayBook(CaseBook):
    """Same CaseBook views, no investigation tools, clue graph or solution labels."""

    def __init__(self):
        self.case = "curtain"
        self.zones = {"stage": "侧幕", "office": "委员会办公室"}
        self.scenario = dict(
            start_hour=19,
            deadline=4,
            brief="在七点十分宣布开场节目。",
            places={k: dict(name=v, links=[], image="", arrival="") for k, v in self.zones.items()},
        )
        self.world = dict(
            minutes_per_tick=5,
            zones={},
            wake=[],
            requires={},
            entities={"poster": {"at": "stage", "state": "tentative", "item": "song"}},
        )
        self.opening = [{"scene": THEATRE, "lines": [], "heard": list(PERSONS)}]
        self.cast, self.roles, self.at_start, self.local, self.voices, self.materials = (
            {},
            {},
            {},
            {},
            {},
            {},
        )
        for key, (name, role, voice, aim) in PERSONS.items():
            self.cast[key] = dict(name=name, voice=voice, memory=["我是" + role + "。"])
            self.at_start[key] = "office" if key == "secretary" else "stage"
            self.roles[key] = dict(
                drive=aim,
                tension="开幕时间将近。",
                when="有人通知时",
                prefer="按时就位",
                unless="负责人改了安排",
            )
            self.local[key], self.voices[key] = {}, []


class Theatre(Timeline):
    def tell(self, kind, text, loc=None):
        super().tell(kind, text.removeprefix("华生手记\n"), loc)

    def start_music(self, decision):
        if (
            decision.verb not in PROGRAMS
            or self.tick != 2
            or self.h.loc != "stage"
            or self.objects["poster"]["state"] != "tentative"
        ):
            raise ValueError("The curtain is no longer open for changes")
        self.change("poster", state="started", item=decision.verb)
        self.emit("curtain", POV, "侍者拉开幕布。第一项是" + PROGRAMS[decision.verb] + "。")


def simulate(caller, index, delay):
    require(delay in (1, 3), "bad delay")
    tag = f"theatre/{index}/{delay}/"
    prefix = ROOT / tag
    old = prefix / "result.json"
    if caller and old.exists():
        return read(old)
    used = []

    def call(system, packet, label, **opts):
        # Change literary style and role context only, never the delivery cue.
        system = system.replace("维多利亚时期案中的本人", "维多利亚时期剧院中的本人")
        system = system.replace("像柯南·道尔笔下的英国人", "像十九世纪英国的一位剧院职员")
        key = label.split("/")[-2]
        # An unopened message is never included in the real actor packet.
        require(delay == 1 or LETTERS[index] not in str(packet), "letter leak")
        check = digest([system, packet])
        f = prefix / (key + "-" + label.split("/")[-1] + ".json")
        if f.exists() and caller:
            record = read(f)
            require(check == record["hash"], "changed request")
            out = record["reply"]
        else:
            out = caller(system, packet, label, **opts)
            if caller and getattr(caller, "path", None):
                save(f, {"hash": check, "reply": out})
        used.append(key)
        return out

    broker = Broker(call, tag.rstrip("/"), strict=True)
    broker.unified = True
    game = Theatre(PlayBook(), broker)
    broker.tick = 1
    code = game.send("secretary", POV, LETTERS[index], delay=delay)
    game.advance(1)
    require((code in game.h.inbox) == (delay == 1), "delivery mismatch")
    if game.h.inbox:
        d = game.h.decide(
            game.scene(),
            "开场前只有一次处理来信的机会。",
            {"read": "立即拆阅", "wait": "等开幕后再看"},
            Decision("wait"),
            kind="mail",
        )
        game.h.adopt(d, game.tick)
        if d.verb == "read":
            game.read(POV, code)
    cast = {k: game.name(k) for k in sorted(game.present("stage"))}
    lead, lines = POV, []
    for i in range(3):
        broker.tick = 2 + i
        if i:
            candidates = {("manager" if k == POV else k): v for k, v in cast.items() if k != lead}
            selected = game.world_agent.next_voice("侧幕", lines, candidates, [])
            if not selected or selected == "stop":
                break
            lead = POV if selected == "manager" else selected
        actor = game.people[lead]
        question = lines[-1] if lines else "离开幕还有五分钟。你可以向侧幕的人交代安排。"
        d = actor.decide(
            game.scene(lead),
            question,
            {"reply": "就开幕说一句话", "quiet": "先不作声"},
            Decision("quiet"),
            kind="exchange",
        )
        actor.adopt(d, game.tick, dialogue=True)
        if d.verb == "quiet":
            break
        line, _ = actor.speak(game.scene(lead), d, question, "")
        event = game.speak(lead, line)
        require(set(event["to"]) == set(cast) and line in str(broker.output), "unattributed line")
        lines.append(actor.name + "：" + line)
    game.advance(1)
    broker.tick = 5
    last = game.h.decide(
        game.scene(),
        "现在开幕。依据有效通知，决定首个节目。",
        PROGRAMS,
        Decision("song"),
        kind="program",
    )
    game.start_music(last)
    before = deepcopy(game.objects["poster"])
    broker.tick = 6
    game.advance(1)
    if code in game.h.inbox:
        game.read(POV, code)
    require(game.objects["poster"] == before and game.versions["poster"] == 1, "retroactive decision")
    expected = REVISIONS[index] if delay == 1 else "song"
    result = dict(
        index=index,
        delay=delay,
        letter=LETTERS[index],
        delivered=game.letters[code].delivered,
        opened=game.letters[code].opened,
        program=before["item"],
        expected=expected,
        matches=expected == before["item"],
        model=ACTOR,
        calls=used,
        stage=game.stage,
    )
    if getattr(caller, "path", None):
        result["usage"] = cost(tag)
        require(result["usage"]["ok"] >= len(broker.output), "unmetered calls")
        save(old, result)
    return result


def validate(items):
    require(
        len(items) == 6
        and {(x["index"], x["delay"]) for x in items} == {(i, d) for i in range(3) for d in (1, 3)},
        "missing intervention",
    )
    for x in items:
        idx, delay = x["index"], x["delay"]
        expect = REVISIONS[idx] if delay == 1 else "song"
        require(
            x["letter"] == LETTERS[idx]
            and x["delivered"] == delay
            and x["opened"] >= delay
            and x["expected"] == expect
            and x["matches"] == (x["program"] == expect),
            "transfer mismatch",
        )
        require(
            x["model"] == ACTOR
            and x["usage"]["models"] == [ACTOR]
            and x["usage"]["ok"] >= 1
            and any(".program." in c for c in x["calls"]),
            "missing model decision",
        )
    return dict(
        runs=len(items),
        correct=sum(r["matches"] for r in items),
        pairs=sum(all(r["matches"] for r in items if r["index"] == i) for i in range(3)),
        calls=sum(r["usage"]["ok"] for r in items),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--online", action="store_true")
    args = parser.parse_args()
    out = OUTPUT / "theatre.json"
    if args.online:
        service = client(CAP)
        with ThreadPoolExecutor(max_workers=2) as pool:
            items = list(
                pool.map(lambda q: simulate(service, *q), [(i, d) for i in range(3) for d in (1, 3)])
            )
        save(
            out,
            dict(
                opening=THEATRE,
                cast=[list(v) for v in PERSONS.values()],
                programs=PROGRAMS,
                trials=items,
                summary=validate(items),
            ),
        )
    result = read(out)
    require(validate(result["trials"]) == result["summary"], "stale aggregate")
    print(result["summary"])


if __name__ == "__main__":
    main()
