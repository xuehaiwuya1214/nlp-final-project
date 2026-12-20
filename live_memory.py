"""Source-backed personal knowledge for new sessions only.

Corrections keep the original material IDs, so a corrected recollection cannot
create a second piece of evidence. New memories receive actor-local tokens.
The UI sees question metadata only, never the materials or a suggested answer.
"""
from casebook import DATA, read_json


def enrich(game):
    if not game.broker.unified:
        raise ValueError("补充记忆只用于实时新局。")
    if hasattr(game, "followups"):
        return
    book = game.book
    data = read_json(DATA / "live" / "memories.json")[game.case]
    touched = set()
    for who, context in data["background"].items():
        book.cast[who]["memory"] = [row["text"] for row in context]
        touched.add(who)
    for key, change in data["updates"].items():
        row = book.materials[key]
        if row["mode"] not in ("memory", "cover"):
            raise ValueError(f"Cannot change public evidence: {key}")
        row.update(change)
        touched.add(row["holder"])
    for key, row in data["additions"].items():
        who = row["holder"]
        if key in book.materials:
            raise ValueError(f"Duplicate memory: {key}")
        book.materials[key] = {"id": key.split(".", 1)[1], "mode": "memory", "origin": "source", **row}
        local = book.local[who]
        local[f"m{len(local)+1}"] = key
        touched.add(who)
    for who in touched:
        person = game.people[who]
        person.card = book.actor_view(who)
        person.personal = {r["token"]: r for mode in ("memory", "cover") for r in person.card[mode]}

    prompts = data["questions"]
    game.followups = {}
    for row in read_json(DATA / "live" / (game.case + ".scene.json"))["extras"]:
        if not row.get("who") or row["id"] not in prompts:
            continue
        item = prompts[row["id"]]
        game.followups["local." + row["id"]] = {
            "loc": row["loc"], "who": row["who"], "label": item.get("label", row["label"]),
            "aliases": row["aliases"], "requires": row.get("requires", []),
            "question": item["question"], "private": item.get("private", False),
        }
