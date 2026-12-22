"""Reduce private traces to auditable, content-free event links for offline analysis."""

from __future__ import annotations

from contextlib import closing
import re

from experiments.study.__main__ import proof_check
from experiments.study.common import EW, digest, read, require, total
from experiments.study.publish import origin_proof, skin
from experiments.study.windows import enough
from model import ACTOR, db
from .generate import kernel
from .protocol import LEDGER, ROOT


def links(events):
    """Only structural information needed to count uptake, never withheld content."""
    out = []
    idx = {e["id"]: e for e in events}
    for e in events:
        kind = e["kind"]
        item = {k: e[k] for k in ("id", "step", "kind", "at", "who", "to")}
        if kind == "speech":
            require(
                e["who"] in e["to"] and (not e["target"] or e["target"] in e["to"]),
                "missing interlocutor",
            )
            item.update(
                target=e["target"],
                private=e["private"],
                purpose=e["purpose"],
                question=bool(e["target"] and re.search(r"[？?][’”」]?$", e["text"])),
                digest=digest(e["text"]),
            )
        elif kind == "response":
            item.update(question=e["question"], answer=e["answer"], via=e.get("selection", ""))
        elif kind == "nominate":
            require(e["cue"] in e["viewed"], "cue unavailable")
            for eid in e["viewed"]:
                data = idx[eid]
                require(
                    set(e["audience"]) <= set(data["to"])
                    and e["at"] == data["at"]
                    and data["step"] <= e["step"],
                    "hidden prompt",
                )
            item.update(nominee=e["text"], cue=e["cue"], audience=e["audience"])
        elif kind == "focus":
            item.update(followed=e["followed"])
        elif kind == "display_reply":
            item.update(cause=e["cause"], answer=e["answer"])
        elif kind == "act":
            require(e.get("controller") == "agent", "non-agent turn")
            item.update(tool=e["tool"])
        elif kind not in {
            "inspect",
            "arrive",
            "display",
            "object",
            "intend",
            "test",
            "withheld",
            "thought",
            "rewrite",
            "silence",
            "bid",
            "repeat_blocked",
            "display_bid",
            "question_deferred",
            "question_reframed",
        }:
            continue
        out.append(item)
    return out


def export(arm, case, rep):
    tag = f"{arm}/{case}{rep}"
    folder = ROOT / tag
    trace = read(folder / "trace.json")
    win = read(folder / "window.json")
    require(trace["complete"] and trace["rows"][: len(win["rows"])] == win["rows"], "incomplete")
    doc = dict(win, rows=skin(win["rows"]))
    if arm != "evolving":
        events = read(folder / "private.json")["events"]
        with closing(db(LEDGER)) as conn:
            proof = origin_proof(conn, folder, tag, arm)
        doc["audit"] = dict(
            usage=trace["usage"],
            progress=trace["progress"],
            units=trace["units"],
            arm=arm,
            proof=proof,
            strategy="react",
            links=links(events),
        )
        if trace["units"] > win["units"]:
            doc["tail"] = skin(trace["rows"][len(win["rows"]) :])
    return doc


def check(doc, arm, case, rep, data):
    version = EW if arm == "evolving" else kernel(arm)[1]
    require(
        doc["kernel"] == version
        and doc["case"] == case
        and doc["replicate"] == rep
        and doc["arm"] == arm
        and doc["input"] == digest(data),
        "unmatched trial",
    )
    require(
        doc["model"] == ACTOR
        and doc["thinking"] is True
        and doc["usage"]["models"] == [ACTOR]
        and 0 < doc["usage"]["ok"] <= doc["usage"]["calls"]
        and doc["usage"]["thinking"] > 0,
        "bad caller",
    )
    rows = doc["rows"]
    require(total(rows) == doc["characters"] and enough(rows, data, arm) == doc["ready"], "bad window")
    require(doc["ready"] or doc.get("complete"), "insufficient material")
    if arm == "evolving":
        require(not enough(rows[:-1], data, arm) and doc["seed"] == 8019 + rep, "bad EW stop")
        return
    stop = doc["units"]
    before = [e for e in rows if e["step"] < stop]
    require(
        not enough(before, data, arm) and all(e["step"] <= stop for e in rows), "bad action boundary"
    )
    audit = doc["audit"]
    require(doc["progress"] == audit["progress"][:stop] and len(doc["progress"]) == stop, "bad marker")
    require(all(r["step"] > stop for r in doc.get("tail", [])), "bad continuation")
    proof_check(audit, horizon=audit["units"])
    idx = {e["id"]: e for e in audit["links"]}
    require(len(idx) == len(audit["links"]), "duplicate event")
    voices = {v["event"]: v for v in audit["proof"]["voices"]}
    for e in audit["links"]:
        if e["kind"] == "nominate":
            cue = idx[e["cue"]]
            require(
                set(e["audience"]) <= set(cue["to"])
                and e["at"] == cue["at"]
                and e["step"] == cue["step"]
                and e["nominee"] in {"stop", *e["audience"]},
                "bad nomination",
            )
        if e["kind"] == "speech":
            if e["who"] != "holmes":
                require(
                    voices[e["id"]]["digest"] == e["digest"]
                    and voices[e["id"]]["recipients"] == e["to"],
                    "bad attribution",
                )
            if e["private"]:
                require(set(e["to"]) == {e["who"], e["target"]}, "bad private audience")
        if e["kind"] == "display_reply":
            shown, voice = idx[e["cause"]], idx[e["answer"]]
            require(
                shown["kind"] == "display"
                and voice["kind"] == "speech"
                and shown["who"] == voice["who"] == e["who"]
                and shown["at"] == voice["at"]
                and shown["step"] == voice["step"] == e["step"]
                and int(shown["id"][1:]) < int(voice["id"][1:]),
                "invalid demonstration",
            )
        if e["kind"] == "response" and e["answer"]:
            first, second = idx[e["question"]], idx[e["answer"]]
            require(
                first["kind"] == second["kind"] == "speech"
                and first["at"] == second["at"]
                and second["who"] in first["to"]
                and second["who"] == e["who"],
                "invalid reply",
            )
    return doc


def counts(doc, steps=None):
    """Native actions are not commensurate with EW actor turns."""
    audit = doc["audit"]
    stop = steps or doc["units"]
    require(0 < stop <= audit["units"], "invalid horizon")
    ev = [e for e in audit["links"] if e["step"] <= stop]
    idx = {e["id"]: e for e in ev}
    speech = [e for e in ev if e["kind"] == "speech"]
    shared = [e for e in ev if e["kind"] == "inspect" and e["who"] == "holmes" and len(e["to"]) >= 2]

    def reacts(source):
        return any(
            int(s["id"][1:]) > int(source["id"][1:])
            and s["step"] == source["step"]
            and s["at"] == source["at"]
            and "holmes" in s["to"]
            and s["who"] in source["to"]
            and s["who"] != "holmes"
            for s in speech
        )

    addressed = {e["id"] for e in speech if e["question"]}
    answered = {
        e["question"]
        for e in ev
        if e["kind"] == "response" and e["answer"] and idx[e["question"]]["target"] == e["who"]
    }
    max_silent, recent = 0, 0
    for n in range(1, stop + 1):
        if any(e["step"] == n and "holmes" in e["to"] for e in speech):
            recent = 0
        else:
            recent += 1
        max_silent = max(max_silent, recent)
    return dict(
        steps=stop,
        records=audit["progress"][stop - 1]["verified"],
        spoken=len(speech),
        npc=sum(s["who"] != "holmes" for s in speech),
        initiatives=sum(
            s["who"] != "holmes" and s["purpose"] in ("initiative", "offer") for s in speech
        ),
        shared=len(shared),
        uptake=sum(reacts(e) for e in shared),
        questions=len(addressed),
        answered=len(addressed & answered),
        max_silent=max_silent,
        withheld=sum(e["kind"] == "withheld" for e in ev),
        moves=sum(e["kind"] == "act" and e["tool"] == "move" for e in ev),
        nominated=sum(e["kind"] == "nominate" and e["nominee"] != "stop" for e in ev),
        exposure=sum(e["kind"] == "focus" for e in ev),
        adopted=sum(e["kind"] == "focus" and e["followed"] for e in ev),
        calls=sum(len(r["calls"]) for r in audit["proof"]["steps"][:stop]),
    )
