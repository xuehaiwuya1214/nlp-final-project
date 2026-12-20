"""Read-only checks on visible scenery. No generated prose is committed as evidence.

The interpreter and detective receive the same short labels. Narrative results
remain server-side. A stronger comparison can replace an earlier check once the
observer has its prerequisites, but revisiting a place alone adds nothing.
"""
from __future__ import annotations

import re

from casebook import DATA, read_json
from direction import Action


SITES = read_json(DATA / "affordances.json")
ALIASES = {
    "probe." + check["id"]: site["aliases"]
    for places in SITES.values() for sites in places.values() for site in sites for check in site["checks"]
}


def _available(game):
    loc = game.h.loc
    if game.done or "holmes" not in game.present(loc):
        return
    seen = game.known()
    used = {e["probe"] for e in game.events if e["kind"] == "probe"}
    for site in SITES[game.case].get(loc, ()):
        if site["anchor"] not in game.places[loc]["arrival"]:
            continue
        if any(game.objects[key]["at"] != "holmes" for key in site.get("held", ())):
            continue
        # Most specific first. Never fall back to an obsolete, weaker comparison.
        for check in site["checks"]:
            if set(check["requires"]) <= seen:
                key = "probe." + check["id"]
                if key not in used:
                    yield Action("inspect", key, check["label"]), site, check
                break


def choices(game):
    return [action for action, _, _ in _available(game)]


def match(text, options):
    """Fast path for an unambiguous look. Leave dialogue and compound intents to the interpreter."""
    if (not re.search(r"翻|查|看|察|瞧|望|比|核|对照|辨|扫|审|读|打量|张望|窥|端详", text)
            or re.search(r"问|说|请|告诉|低声|悄悄|[？?]|然后|接着|打开|闯|砸|撬|偷|买|带走|结案", text)):
        return None
    hits = [a for a in options if a.kind == "inspect" and
            any(term in text for term in ALIASES.get(a.key, ()))]
    return hits[0] if len(hits) == 1 else None


def execute(game, action):
    """Revalidate before any effects, including action narration. Record the limit separately."""
    for current, site, check in _available(game):
        if current != action:
            continue
        game.emit("inspect", "holmes", "福尔摩斯" + current.label + "。", style="action")
        result = check["observation"] + check["limit"]
        game.emit("probe", "现场", result, {"holmes"}, channel="查验",
                  probe=current.key, anchor=site["anchor"], refs=list(check["refs"]),
                  adapted=check["adapted"], requires=list(check["requires"]), limit=check["limit"])
        game.note("查验", result, site["anchor"])
        return
    raise ValueError("这项查验已做过，或现场条件已经改变。")
