"""Build the three reading texts and paragraph locators from saved English editions.

Run with Python 3.10+ from any directory. No model calls. Network is only used
with --fetch-missing, which never replaces an existing Gutenberg source.
"""

import argparse
import hashlib
import json
import re
from pathlib import Path
from urllib.request import urlopen


HERE = Path(__file__).resolve().parent
BOOKS = [
    (108, "three-students", "S", "THE ADVENTURE OF THE THREE STUDENTS",
     "THE ADVENTURE OF THE GOLDEN PINCE-NEZ"),
    (1661, "red-headed-league", "R", "II. THE RED-HEADED LEAGUE",
     "III. A CASE OF IDENTITY"),
    (2852, "hound", "H", "Chapter 1.", "THE END"),
]


def unique_line(lines, heading):
    hits = [i for i, line in enumerate(lines) if line.strip() == heading]
    if len(hits) != 1:
        raise ValueError(f"Expected one {heading!r} heading, got {hits}")
    return hits[0]


def spans(lines, start, stop):
    cursor = start
    while cursor < stop:
        if not lines[cursor].strip():
            cursor += 1
            continue
        end = cursor + 1
        while end < stop and lines[end].strip():
            end += 1
        yield cursor, end, " ".join(" ".join(lines[cursor:end]).split())
        cursor = end


def build(number, name, prefix, first, after, fetch):
    path = HERE / "sources" / "gutenberg" / f"pg{number}.txt"
    url = f"https://www.gutenberg.org/cache/epub/{number}/pg{number}.txt"
    missing = not path.is_file()
    if missing and fetch:
        with urlopen(url, timeout=40) as response:
            raw = response.read()
    else:
        raw = path.read_bytes()
    source = raw.decode("utf-8-sig")
    if (f"[eBook #{number}]" not in source or "*** START OF THE PROJECT GUTENBERG" not in source
            or "*** END OF THE PROJECT GUTENBERG" not in source or "\ufffd" in source):
        raise ValueError(f"Unexpected edition or encoding in {path}")
    lines = source.splitlines()
    a, b = unique_line(lines, first), unique_line(lines, after)
    if prefix == "H":
        starts = [i for i in range(a, b) if re.fullmatch(r"Chapter \d+\.", lines[i].strip())]
        if [lines[i].strip() for i in starts] != [f"Chapter {n}." for n in range(1, 16)]:
            raise ValueError("Check chapter boundaries in the Hound")
    else:
        starts = [a]
    out, rows, sections = [], [], []
    for no, (i, j) in enumerate(zip(starts, starts[1:] + [b]), 1):
        head = 2 if prefix == "H" else 1
        key = f"H{no:02}" if prefix == "H" else prefix
        title = " ".join(s.strip() for s in lines[i:i+head])
        out.extend([title, ""])
        n0 = len(rows)
        for seq, (lo, hi, text) in enumerate(spans(lines, i+head, j), 1):
            rows.append(dict(id=f"{key}-{seq:03}", section=key, source_lines=[lo+1, hi],
                             reading_line=len(out)+1, text=text))
            out.extend([text, ""])
        if len(rows) - n0 < 10:
            raise ValueError(f"Unexpected short section {title}")
        sections.append(dict(key=key, title=title, first=rows[n0]["id"], last=rows[-1]["id"],
                             paragraph_count=len(rows)-n0))
    text = "\n".join(out)
    if not 5000 < len(text.split()) < 70000:
        raise ValueError(f"Check text boundaries for {name}")
    text_path = HERE / "texts" / f"{name}.txt"
    index_path = HERE / "index" / f"{name}.jsonl"
    if missing:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(raw)
    for output in (text_path, index_path):
        output.parent.mkdir(parents=True, exist_ok=True)
    text_path.write_bytes(text.encode("utf-8"))
    index_path.write_bytes("".join(json.dumps(row, ensure_ascii=False) + "\n"
                                   for row in rows).encode("utf-8"))
    return dict(case=name, pg_id=number, url=url, source=path.relative_to(HERE).as_posix(),
                source_sha256=hashlib.sha256(raw).hexdigest(),
                source_title=next(line[7:].strip() for line in lines if line.startswith("Title: ")),
                source_updated=next((line.split("updated: ", 1)[1] for line in lines
                                     if "Most recently updated: " in line), None),
                text=text_path.relative_to(HERE).as_posix(), index=index_path.relative_to(HERE).as_posix(),
                text_sha256=hashlib.sha256(text_path.read_bytes()).hexdigest(),
                paragraphs=len(rows), sections=sections)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fetch-missing", action="store_true")
    options = parser.parse_args()
    manifest = [build(*entry, options.fetch_missing) for entry in BOOKS]
    (HERE / "manifest.json").write_bytes(
        (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    for book in manifest:
        print(book["case"], book["paragraphs"], "paragraphs")
