"""Case reader and evidence boundary.

Only the actor_view result is prompt material. The ledger consumes events already
admitted by the engine, never raw LLM output, client input or generated narration.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
CASES = ("students", "league", "hound")


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key {key}")
        result[key] = value
    return result


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique_keys)


class CaseBook:
    """Author-side index. No ending, answer key or scripted reply in the actor API."""

    def __init__(self, case: str):
        if case not in CASES:
            raise ValueError("unknown case")
        base = read_json(DATA / "cases" / (case + ".json"))
        extra = read_json(DATA / "v2" / (case + ".json"))
        self.case = case
        self.scenario = base
        self.opening = read_json(DATA / "openings.json")[case]
        self.fieldwork = read_json(DATA / "fieldwork.json")[case]
        self.tools = {c["id"]: c for c in base["clues"]}
        self.roles = extra["roles"]
        self.voices = read_json(DATA / "v2/voices" / (case + ".json"))
        self.world = read_json(DATA / "v2/worlds.json")[case]
        self.cast = base["cast"]
        self.zones = {k: p["name"] for k, p in base["places"].items()}
        self.zones.update({k: z["name"] for k, z in self.world["zones"].items()})
        self.at_start = {k: r["loc"] for k, r in self.cast.items()}
        self.at_start.update(self.world["positions"])
        self.materials = {}
        # Local identifiers cannot reveal the size or ordering of another person's memory.
        self.local = {actor: {} for actor in self.cast}
        for clue, rows in extra["clues"].items():
            for row in rows:
                key = clue + "." + row["id"]
                if key in self.materials:
                    raise ValueError(f"duplicate material {key}")
                self.materials[key] = row
                if row["mode"] in {"memory", "cover"}:
                    local = self.local[row["holder"]]
                    local[f"m{len(local)+1}"] = key
                elif row["holder"]:
                    raise ValueError(f"non-private material assigned to an actor: {key}")

    def cold_start(self, actor=None):
        """Public prologue, or exactly the pieces the given character witnessed."""
        beats = []
        for r in self.opening:
            if actor and actor not in r["heard"]:
                continue
            lines = [self.cast[k]["name"] + "：“" + line + "”" for k, line in r["lines"]]
            beats.append("\n".join([r["scene"], *lines, *([r["cut"]] if "cut" in r else [])]))
        return beats

    def parts(self, topic, *modes):
        return [k for k, r in self.materials.items() if k.startswith(topic + ".")
                and (not modes or r["mode"] in modes)]

    def style_cues(self, actor: str, *, narration=False):
        """Keep source quotes and future event context out of generation prompts."""
        return [{"use": r["use"], "style": r["style"]} for r in self.voices[actor]
                if (r["kind"] == "narration") == narration]

    def actor_view(self, actor: str):
        """Initial private context. All containers are new, never references to the archive."""
        card, role = self.cast[actor], self.roles[actor]
        view = {"name": card["name"], "place": self.zones[self.at_start[actor]],
                "voice": card["voice"], "style_cues": self.style_cues(actor),
                "background": list(card["memory"]),
                "policy": {k: role[k] for k in ("drive", "tension", "when", "prefer", "unless")},
                "memory": [], "cover": []}
        for token, key in self.local[actor].items():
            row = self.materials[key]
            view[row["mode"]].append({"token": token, "text": row["text"], "cue": row["gate"]})
        return view


@dataclass(frozen=True)
class Entry:
    """Internal links support audit. Only source, channel and text go to the observer."""
    event: str
    channel: str
    source: str
    text: str
    material: str | None = None


class Ledger:
    """Interface between perception and evidence.

    Each instance belongs to one observer. The engine has already resolved
    physical preconditions, visibility and (for speech) semantic verification.
    """

    def __init__(self, book: CaseBook, actor: str):
        if actor not in book.cast:
            raise ValueError("unknown observer")
        self.book, self.actor = book, actor
        self.entries: list[Entry] = []

    def visible(self):
        return [{"source": e.source, "channel": e.channel, "text": e.text} for e in self.entries]

    def speech(self, event: str, speaker: str, heard: set[str], quote: str,
               verified: tuple[tuple[str, str], ...] = ()):
        """verified contains (speaker-local token, independently checked verbatim span).

        An unverified utterance stays a quotation. No inference from topic or keyword.
        """
        if self.actor not in heard or not quote.strip():
            return
        attribution = self.book.cast[speaker]["name"]
        additions = []
        for token, span in verified:
            key = self.book.local[speaker].get(token)
            if key is None or not span.strip() or span not in quote:
                raise ValueError("unknown speaker reference or unspoken span")
            additions.append(Entry(event, "证词", attribution, span, key))
        self.entries.append(Entry(event, "原话", attribution, quote))
        self.entries.extend(additions)

    def witness(self, event: str, key: str, witnesses: set[str], mode: str):
        """A matching event or an inspection must have happened in this run."""
        if self.actor not in witnesses:
            return
        row = self.book.materials[key]
        if mode not in {"event", "observe"} or row["mode"] != mode:
            raise ValueError("not a matching observation")
        self.entries.append(Entry(event, "亲历", "现场", row["text"], key))

    def can_compare(self, key: str):
        """Minimum firsthand prerequisites, not an automatically awarded deduction."""
        recorded = {e.material for e in self.entries if e.channel == "亲历"}
        return set(self.book.world["requires"][key]) <= recorded
