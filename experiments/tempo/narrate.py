"""A reader-only treatment. It cannot write to a game, agent, or the main results."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import re

from experiments.study.common import count, digest, judge_info, read, require, save
from experiments.study.review import inputs, verify
from experiments.study.windows import clean, prefix, reading
from model import BudgetError, ModelError
from .protocol import ROOT, BLOCKS, client, cost, opening
from .review import perform

WRITER = (
    "你给一部中文小说整理公开的现场记录。每项是一次已经确定的动作及其后果，按原编号各写一小段自然白描。"
    "行文中让观察者的动作和物件的变化相接，查验结果有主语，过渡用已有地点和物件。"
    "必须保留该项每个事实、人物、方向、时态、数字、否定和不确定性。不得从别项借事实。"
    "不添加物件、目的、神态、因果、推理、对话、心理、出场或未记录的事件，不改变先后。"
    "要出发时不能说抵达，可能不能改成肯定。不要文艺腔、套话、剧透和章节标题。"
    "每段字数尽量贴近原文。将重复主语改为顺承句，尽量把机械的出发通知换成有动作的叙述。"
    "例如输入一项是 12 对应 [路易把纸翻到背面。,纸背有两行小字。]，可写成"
    ' {"段落":{"12":"路易翻过这张纸，背面有两行小字。"}}。'
    "按此 JSON 格式作答，段落中依次列出输入的所有编号，值为改写完成的单段文字。"
)
CHECK = (
    "逐项把改写与原来的全部记录作严格双向核对，只根据本项。"
    "改写须完整保留动作、结果和次序，不能增添未经记载的细节、空间联系、动机或确定性。"
    "若有省略、与原文相反、站位变动、暗示答案或把出发写成抵达，均拒绝。"
    '输出 {"通过":["所有无问题的编号"]}，没有就给空数组。'
)


def slots(run):
    rows = run["rows"]
    texts = prefix(reading(rows))
    require(texts == reading(rows[: len(texts)]), "non-visible row inside prefix")
    groups = []
    for i, (row, text) in enumerate(zip(rows, texts)):
        # Named lines, quotations in documents, letters and remote exchanges
        # remain byte-for-byte fixed. No cross-location or cross-step edits.
        may = row["kind"] in ("action", "scene") and not re.search(r'[“”"「」]|\d\d:\d\d', text)
        key = (row["step"], row["place"]) if may else None
        if key and groups and groups[-1][0] == key:
            groups[-1][1].append(text)
        else:
            groups.append((key, [text]))
    editable = {
        str(i): src
        for i, (key, src) in enumerate(groups)
        if key and (len(src) > 1 or "动身前往" in src[0])
    }
    return texts, groups, editable


def eligible(src, out):
    if not isinstance(out, str) or not out or re.search(r'[“”"「」\[\]【】\n：:]', out):
        return False
    text = "".join(src)
    if not 0.72 * count(text) <= count(out) <= 1.25 * count(text) + 3:
        return False
    # Numbers, watch readings and printed initials are protected.
    p = r"[0-9A-Za-z]+|[零〇一二三四五六七八九十百千万两]+(?:英寸|英尺|码|时|点|年|月|日|分|镑|次|张|条|个)"
    return sorted(re.findall(p, text)) == sorted(re.findall(p, out)) and out.endswith(("。", "！", "？"))


def render(doc, edits, *, mark_cuts=False):
    texts, groups, allowed = slots(doc)
    require(set(edits) <= set(allowed), "touched a fixed passage")
    result = []
    cursor = 0
    for n, (_, source) in enumerate(groups):
        i = str(n)
        row = doc["rows"][cursor]
        if mark_cuts and cursor:
            prev = doc["rows"][cursor - 1]
            place = row["place"]
            # Only label a discontinuity unmarked by the prose. A timestamp
            # describes the respective thread, not the arrival of a person.
            if (
                place
                and prev["place"] != place
                and place not in source[0][:24]
                and not ("动身前往" + place) in prev["text"]
            ):
                result.append(f'{place}，{row["time"]}。')
        cursor += len(source)
        if i in edits:
            require(eligible(source, edits[i]), "invalid caption")
            result.append(edits[i])
        else:
            result.extend(source)
    require([t for t in texts if "“" in t] == [t for t in result if "“" in t], "changed a quotation")
    ratio = sum(map(count, result)) / sum(map(count, texts))
    require(0.9 <= ratio <= 1.1, "excessive change in total length")
    return result


def rewrite(caller, case, rep, arm="coupled"):
    require(arm in {"coupled", "final"}, "unsupported narrator source")
    tag = ("binding/" if arm == "coupled" else "binding_control/") + f"{case}{rep}"
    out = ROOT / tag / "reader.json"
    raw = read(ROOT / arm / f"{case}{rep}" / "window.json")
    texts, _, edit = slots(raw)
    seal = digest([WRITER, CHECK, texts, edit])
    if out.exists():
        sample = read(out)
        require(sample["source"] == seal, "changed source")
        render(raw, sample["edits"])
        return sample
    if not caller:
        return
    draft = {}
    accepted = {}
    if edit:
        try:
            reply = caller(WRITER, edit, tag + "/writer", temp=0.4, limit=2900)
            save(out.with_name("proposal.json"), reply)
            draft = reply.get("段落", reply)
            if not isinstance(draft, dict):
                draft = {}
            proposed = {
                k: clean(s)
                for k, s in draft.items()
                if k in edit and eligible(edit[k], s) and s != "".join(edit[k])
            }
            if proposed:
                data = {k: {"原记录": edit[k], "改写": v} for k, v in proposed.items()}
                checked = caller(CHECK, data, tag + "/compare", temp=0.05, limit=1450)
                save(out.with_name("check.json"), checked)
                if isinstance(checked.get("通过"), list):
                    accepted = {k: v for k, v in proposed.items() if k in set(map(str, checked["通过"]))}
        except BudgetError:
            raise
        except ModelError as err:
            if str(err) not in {"length", "invalid_json", "invalid_object", "empty"}:
                raise
            # Predefined identity operation for a missing or malformed proposal.
    try:
        render(raw, accepted)
    except ValueError:
        accepted = {}
    sample = dict(source=seal, edits=accepted, eligible=len(edit), usage=cost(tag + "/"))
    save(out, sample)
    return sample


def tasks(case, rep, sample, runs):
    raw = runs["coupled"]
    original, _, editable = slots(raw)
    require(sample["source"] == digest([WRITER, CHECK, original, editable]), "wrong transcript")
    require(sample["eligible"] == len(editable), "candidate count")
    revised = render(raw, sample["edits"], mark_cuts=True)
    context = judge_info(opening(case))
    for other in ("coupled", "final", "evolving"):
        texts = {"narrated": revised, other: prefix(reading(runs[other]["rows"]))}
        for order in (("narrated", other), (other, "narrated")):
            name, pkg, meta = inputs(case, rep, context, texts, "script", order)
            yield ("reader/" + name, pkg, meta)


def export(case, rep, runs):
    sample = read(ROOT / "binding" / f"{case}{rep}" / "reader.json")
    reviews = {k: read(ROOT / "reviews" / (k + ".json")) for k, *_ in tasks(case, rep, sample, runs)}
    return dict(sample=sample, reviews=reviews)


def verify_reader(case, rep, item, runs):
    expected = list(tasks(case, rep, item["sample"], runs))
    require(set(item["reviews"]) == {k for k, *_ in expected}, "incomplete comparison")
    return [verify(item["reviews"][k], pkg, meta) for k, pkg, meta in expected]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--online", action="store_true")
    p.add_argument("--judge", action="store_true")
    p.add_argument("--ready", action="store_true", help="process every available full window")
    args = p.parse_args()
    caller = client(args.online)
    cases = [
        (c, i)
        for c, i in BLOCKS
        if not args.ready or (ROOT / "coupled" / f"{c}{i}" / "window.json").exists()
    ]
    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs = {(c, i): pool.submit(rewrite, caller, c, i) for c, i in cases}
        judgments = []
        for (c, i), task in jobs.items():
            result = task.result()
            if result:
                print(c, i, len(result["edits"]), "/", result["eligible"], flush=True)
                if args.judge:
                    runs = {
                        a: read(ROOT / a / f"{c}{i}" / "window.json")
                        for a in ("final", "evolving", "coupled")
                    }
                    judgments.extend(
                        pool.submit(perform, caller, obj) for obj in tasks(c, i, result, runs)
                    )
        print(sum(j.result() is not None for j in judgments), "reviews")


if __name__ == "__main__":
    main()
