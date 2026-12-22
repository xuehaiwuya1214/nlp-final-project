"""Audit the expanded live snapshots against the public paragraph index."""

from collections import Counter
import csv
import json
from io import StringIO

from .common import BASE, CASES, require

BOOKS = {"students": "three-students", "league": "red-headed-league", "hound": "hound"}
MODES = dict(memory="个人记忆", cover="掩饰说辞", event="事件", observe="现场细节", infer="比对推断")
ORIGINS = dict(source="原著提炼", adapted="改编补充")


def summarize(cases):
    buf = StringIO(newline="")
    writer = csv.writer(buf, lineterminator="\n")
    writer.writerow(
        [
            "作品",
            "材料编号",
            "模式",
            "持有人",
            "文字",
            "条件",
            "来源",
            "取材段号",
            "正文文件",
            "原文行号",
        ]
    )
    result = {}
    for c in CASES:
        path = BASE / "data" / "index" / (BOOKS[c] + ".jsonl")
        lines = [json.loads(v) for v in path.read_text(encoding="utf8").splitlines()]
        paragraphs = {v["id"]: v for v in lines}
        require(len(paragraphs) == len(lines), "duplicate paragraph")
        d = cases[c]
        book = d["ingredients"]
        materials = book["materials"]
        actors = d["actors"]
        seen = set()
        for key, row in sorted(materials.items()):
            refs = row["refs"]
            require(refs and set(refs) <= paragraphs.keys(), "unresolved source")
            seen.update(refs)
            private = row["mode"] in ("memory", "cover")
            require(bool(row["holder"]) == private, "missing or unexpected holder")
            who = actors[row["holder"]]["card"]["name"] if private else ""
            writer.writerow(
                [
                    d["title"],
                    key,
                    MODES[row["mode"]],
                    who,
                    row["text"],
                    row.get("gate", ""),
                    ORIGINS[row["origin"]],
                    " ".join(refs),
                    BOOKS[c] + ".txt",
                    " ".join(str(paragraphs[r]["reading_line"]) for r in refs),
                ]
            )
        result[c] = dict(
            paragraphs=len(paragraphs),
            referenced=len(seen),
            roles=len(actors),
            locations=len(d["places"]),
            topics=len(book["tools"]),
            materials=len(materials),
            origins=dict(Counter(m["origin"] for m in materials.values())),
            modes=dict(Counter(m["mode"] for m in materials.values())),
        )
    return result, buf.getvalue()
