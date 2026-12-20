"""Independent verification of paragraph spans, hashes and character visibility."""
from hashlib import sha256
from collections import Counter
import json
import re
from casebook import DATA, CASES, CaseBook, Ledger, read_json

EDITION = {
    "students": ("three-students", 108, "S", "THE ADVENTURE OF THE GOLDEN PINCE-NEZ"),
    "league": ("red-headed-league", 1661, "R", "III. A CASE OF IDENTITY"),
    "hound": ("hound", 2852, "H", "THE END"),
}
def check(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def check_book(case, book):
    name, number, prefix, stop_title = EDITION[case]
    files = {"source": f"sources/gutenberg/pg{number}.txt", "text": f"texts/{name}.txt",
             "index": f"index/{name}.jsonl"}
    check(book["pg_id"] == number and all(book[k] == v for k, v in files.items()),
          f"{case} manifest identity")
    hashes = {k + "_sha256": digest(DATA / v) for k, v in files.items()}
    for k in ("source_sha256", "text_sha256"):
        check(hashes[k] == book[k], f"{case} {k} differs from manifest")
    raw = (DATA / files["source"]).read_text(encoding="utf-8-sig")
    lines = [line.strip() for line in raw.splitlines()]
    check(f"[eBook #{number}]" in raw and "\ufffd" not in raw, f"{case} edition")
    reading = (DATA / files["text"]).read_text(encoding="utf-8").split("\n")
    rows = [json.loads(line) for line in (DATA / files["index"]).read_text(
        encoding="utf-8").splitlines()]
    sections = book["sections"]
    long_form = prefix == "H"
    check(len(sections) == (15 if long_form else 1), f"{case} chapter count")
    headings = ([f"Chapter {n}." for n in range(1, 16)] if long_form
                else [sections[0]["title"]]) + [stop_title]
    check(all(lines.count(h) == 1 for h in headings), f"{case} ambiguous boundary")
    bounds = [lines.index(h) for h in headings]
    ids = set()
    pos = 0
    for n, section in enumerate(sections):
        key = f"H{n+1:02}" if long_form else prefix
        lo, end = bounds[n:n+2]
        head = 2 if long_form else 1
        title = " ".join(lines[lo:lo+head])
        check(reading[pos:pos+2] == [title, ""], f"{key} reading heading")
        pos += 2
        lo += head
        seq = 0
        while lo < end:
            if not lines[lo]:
                lo += 1
                continue
            hi = lo + 1
            while hi < end and lines[hi]:
                hi += 1
            seq += 1
            pid = f"{key}-{seq:03}"
            text = " ".join(" ".join(lines[lo:hi]).split())
            expected = dict(id=pid, section=key, source_lines=[lo+1, hi],
                            reading_line=pos+1, text=text)
            check(len(rows) > len(ids) and rows[len(ids)] == expected,
                  f"{pid} index mismatch at source lines {lo+1}-{hi}, reading line {pos+1}")
            check(reading[pos:pos+2] == [text, ""], f"{pid} reading line {pos+1}")
            ids.add(pid)
            pos += 2
            lo = hi
        check(section == dict(key=key, title=title, first=f"{key}-001",
                              last=f"{key}-{seq:03}", paragraph_count=seq) and seq,
              f"{key} incorrect manifest boundaries")
    check(len(ids) == len(rows) == book["paragraphs"] and pos == len(reading),
          f"{case} missing or extra passages")
    return ids, dict(book=name, sections=len(sections), paragraphs=len(ids), **hashes)


def audit(case, manifest):
    book = CaseBook(case)
    raw = read_json(DATA / "v2" / (case + ".json"))
    base = read_json(DATA / "cases" / (case + ".json"))
    ids, _ = check_book(case, manifest[EDITION[case][0]])
    index = DATA / manifest[EDITION[case][0]]["index"]
    texts = {p["id"]: p["text"] for p in map(json.loads, index.read_text(encoding="utf-8").splitlines())}
    cited = set()

    def refs(row):
        values = row["refs"]
        check(values and len(set(values)) == len(values) and set(values) <= ids, f"{case} bad refs {values}")
        cited.update(values)

    check(raw["case"] == case and raw["cut"].strip(), case)
    check(book.roles.keys() == base["cast"].keys(), case + " missing role")
    check(book.voices.keys() == book.roles.keys(), case + " missing voices")
    styles = Counter()
    for actor, samples in book.voices.items():
        check(bool(samples), actor + " no style evidence")
        for s in samples:
            check(s["kind"] in {"speech", "indirect", "narration"}, actor)
            check(10 <= len(s["span"]) <= 95 and s["span"] in texts[s["ref"]], actor + " quote")
            check(s["use"].strip() and s["style"].strip(), actor)
            cited.add(s["ref"])
            styles[s["kind"]] += 1
    check(set(raw["clues"]) == {row["id"] for row in base["clues"]}, case + " missing clue")
    check(all(raw["clues"].values()), case + " empty material")
    check(book.at_start.keys() == book.roles.keys(), case + " unknown position override")
    for actor, card in book.roles.items():
        refs(card)
        check(set(card) == {"drive", "tension", "when", "prefer", "unless", "refs"}, actor)
        check(all(card[k].strip() for k in card if k != "refs"), actor)
        view = book.actor_view(actor)
        check(view["style_cues"] and all(set(c) == {"use","style"} for c in view["style_cues"]), actor)
        check(not ({"refs","solutions","past","cut","entities","clues","requires"} & set(view)), actor)
        for mode in ("memory", "cover"):
            expected = {k for k, r in book.materials.items() if r["holder"] == actor and r["mode"] == mode}
            actual = {book.local[actor][r["token"]] for r in view[mode]}
            check(expected == actual and len(actual) == len(view[mode]), f"{actor} {mode} scope")
            for item in view[mode]:
                row = book.materials[book.local[actor][item["token"]]]
                check(item["text"] == row["text"] and item["cue"] == row["gate"], actor)
        view["background"].clear()
        check(book.actor_view(actor)["background"], actor + " mutable view")

    counts, origins = Counter(), Counter()
    for key, row in book.materials.items():
        refs(row)
        check(set(row) == {"id", "text", "origin", "mode", "holder", "gate", "refs"}, key)
        check(re.fullmatch("[a-z][a-z0-9_]*", row["id"]) and row["gate"].strip() and row["text"].strip(), key)
        mode, owner = row["mode"], row["holder"]
        check(mode in {"memory", "cover", "observe", "event", "infer"}, key)
        check(owner in book.roles if mode in {"memory", "cover"} else owner == "", key)
        check(row["origin"] in {"source", "adapted"}, key)
        counts[mode] += 1
        origins[row["origin"]] += 1

    w = book.world
    check(w["minutes_per_tick"] > 0, case)
    for r in w["past"]:
        refs(r)
    for zone, r in w["zones"].items():
        check(zone not in base["places"] and r["parent"] in base["places"], zone)
        refs(r)
    for obj, r in w["entities"].items():
        refs(r)
        check(r["at"] in book.zones or r["at"] in book.cast, obj)
        check(r["origin"] in {"source", "adapted"} and r["state"], obj)
    for r in w["travel"]:
        check(r["b"] in base["places"][r["a"]]["links"] and r["ticks"] > 0, case)
    for r in w["wake"]:
        refs(r)
        check(r["actor"] in book.roles and 0 < r["tick"] < base["deadline"] and r["task"], case)
    check(set(w["requires"]) == {k for k, r in book.materials.items() if r["mode"] == "infer"}, case)
    for conclusion, needs in w["requires"].items():
        check(needs and len(set(needs)) == len(needs), conclusion)
        # Leave out each prerequisite in turn, even if other actors observed it.
        for missing in needs:
            ledger = Ledger(book, "holmes")
            for i, fact in enumerate(needs):
                who = "watson" if fact == missing else "holmes"
                ledger.witness(str(i), fact, {who}, book.materials[fact]["mode"])
            check(not ledger.can_compare(conclusion), "premature " + conclusion)
            ledger.witness("late", missing, {"holmes"}, book.materials[missing]["mode"])
            check(ledger.can_compare(conclusion), "missing " + conclusion)

    print(case, f"{len(book.roles)} roles | {len(raw['clues'])} clues | {sum(counts.values())} parts",
          dict(counts), dict(origins), f"| {len(cited)} distinct source paragraphs | voice", dict(styles))
    check(2 <= len(book.opening) <= 3, case + " opening count")
    for beat in book.opening:
        refs(beat)
        check(set(beat["heard"]) <= set(book.roles), case + " opening witness")
        for who, line in beat["lines"]:
            check(who in beat["heard"] and line, case + " opening speaker")
    for loc, checks in book.fieldwork.items():
        check(loc in book.zones, "unknown fieldwork site")
        for row in checks:
            refs(row)
            check(row["aliases"] and row["description"] and row["object"], "empty local check")
            check(set(row.get("requires", ())) <= set(book.materials), "unknown fieldwork prerequisite")
    for location, place in base["places"].items():
        for other in place["links"]:
            check(location in base["places"][other]["links"], case + " broken exit")
    for task in book.tools.values():
        check("text" not in task and "short" not in task, "script in tool")
        check(task["loc"] in book.zones and set(task["requires"]) <= set(book.tools), task["id"])
    for goal in read_json(DATA / "outcomes" / (case + ".json")):
        check(set(goal["requires"]) <= set(book.tools), case + " broken outcome")
    return book


if __name__ == "__main__":
    manifest = {row["case"]: row for row in read_json(DATA / "manifest.json")}
    for case in CASES:
        audit(case, manifest)
