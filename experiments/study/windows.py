"""Predefined text windows, independent of method scores and endings."""

from __future__ import annotations

import re
from .common import ARMS, SCRIPT, TARGET, UTTERANCES, count, roles, require


def clean(s):
    s = re.sub(r"【.*?】|\[.*?\]", "", s, flags=re.S)
    s = re.sub(r"\s+", " ", s).strip().replace("「", "“").replace("」", "”").replace(": ", "：")
    return s


def reading(rows):
    return [clean(row["text"]) for row in rows if clean(row["text"])]


def dialogue(rows, names, arm):
    out = []
    for row in rows:
        kind = row["kind"]
        text = clean(row["text"])
        name = ""
        if arm == "evolving":
            if kind != "interaction" or not row.get("speech"):
                continue
            name = row["actor"]
            if not all(t in names.values() for t in name.split("、")):
                continue
            line = clean(row["speech"])
        else:
            if arm == "bookworld":
                if kind not in {"plan", "single", "multi", "npc"}:
                    continue
                name = names.get(row.get("actor"), "") if kind != "npc" else ""
            elif kind not in {"action", "dialogue", "temp_speech"} or "：“" not in text:
                continue
            if not name:
                # 斯台普顿小姐 and 斯台普顿 are distinct speakers.
                name = max((n for n in names.values() if text.startswith(n)), key=len, default="")
            line = " ".join(p.strip() for p in re.findall(r"“([^”]+)”", text) if p.strip())
        if name and line:
            out.append(name + "：“" + line + "”")
    return out


def prefix(lines, n=SCRIPT):
    lengths, size = [], 0
    for text in lines:
        size += count(text)
        lengths.append(size)
    if not lengths:
        return []
    end = min(range(len(lines)), key=lambda i: abs(n - lengths[i]))
    return lines[: end + 1]


def enough(rows, data, arm):
    return (
        sum(map(count, reading(rows))) >= TARGET and len(dialogue(rows, roles(data), arm)) >= UTTERANCES
    )


def block(data, traces):
    """Same amount of material per novel and replicate, independent of opponent."""
    require(set(traces) == set(ARMS), "incomplete comparison block")
    scripts = {a: reading(t["rows"]) for a, t in traces.items()}
    lines = {a: dialogue(t["rows"], roles(data), a) for a, t in traces.items()}
    chars = min(SCRIPT, *(sum(map(count, v)) for v in scripts.values()))
    turns = min(UTTERANCES, *map(len, lines.values()))
    result = {}
    if chars >= 600:
        result["script"] = {a: prefix(s, chars) for a, s in scripts.items()}
    if turns >= 2:
        result["dialogue"] = {a: s[:turns] for a, s in lines.items()}
    return result
