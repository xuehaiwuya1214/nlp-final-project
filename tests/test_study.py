"""Reproduction checks for the new study. No network or personal cache."""

import unittest
from copy import deepcopy

from experiments.judge import RUBRICS
from experiments.study import causal, metrics
from experiments.study.common import ARMS, CASES, count, digest
from experiments.study.publish import withheld_lines
from experiments.study.review import inputs, materials, orders, rubric, verify
from experiments.study.windows import block, dialogue, prefix
from model import JUDGE


def make_review(track, order, base=3):
    # Account for a position effect in a synthetic fixture.
    row = dict(track=track, order=list(order), scores={})
    for i, (side, name) in enumerate(zip("AB", order)):
        score = base + (name == "final") - i
        row["scores"][side] = {k: [score, 1, "固定测试值"] for k in RUBRICS[rubric(track)]}
    return row


class ReviewDesign(unittest.TestCase):
    def test_consent_matches_one_of_two_replies_even_within_one_step(self):
        voice = dict(actor="a", event="E10", step=4, call="4.a.speak.2", digest=digest("拿去吧。"))
        trace = dict(
            proof={"voices": [voice]},
            rows=[
                dict(kind="dialogue", step=4, text="某人：“你拿来做什么？”"),
                dict(kind="dialogue", step=4, text="某人：“拿去吧。”"),
            ],
        )
        item = dict(step=4, source=voice["call"], actor="a", event="E10")
        self.assertEqual(causal.public_line(trace, item), "某人：“拿去吧。”")
        trace["rows"][-1]["text"] = "某人：“不能拿。”"
        with self.assertRaises(ValueError):
            causal.public_line(trace, item)

    def test_withheld_lines_are_not_voluntary_silence_and_do_not_reveal_drafts(self):
        events = [
            dict(step=8, who="a", id="E" + str(i), kind=k, text="隐藏草稿")
            for i, k in enumerate(["rewrite", "rewrite", "withheld", "response", "silence"])
        ]
        self.assertEqual(
            withheld_lines(events), {8: [dict(actor="a", event="E2", attempts=["E0", "E1"])]}
        )
        self.assertEqual(withheld_lines(events[-2:]), {})
        events[0]["who"] = "b"
        with self.assertRaises(ValueError):
            withheld_lines(events)

    def test_location_changes_are_within_the_judged_dialogue_only(self):
        expected = ["甲：“过来。”", "乙：“稍等。”", "甲：“来了。”"]
        rows = [
            dict(kind="action", place="院", text=expected[0], step=1),
            dict(kind="environment", place="街", text="街上传来响声。", step=1),
            dict(kind="dialogue", place="院", text=expected[1], step=1),
            dict(kind="action", place="厅", text=expected[2], step=5),
            dict(kind="dialogue", place="街", text="乙：“好。”", step=7),
        ]
        names = {"a": "甲", "b": "乙"}
        self.assertEqual(
            metrics.adjacent_lines(rows, names, "final", expected),
            dict(pairs=2, switches=1, distinct=2, last_step=5, sites=["院", "院", "厅"]),
        )
        with self.assertRaises(ValueError):
            metrics.adjacent_lines(rows, names, "final", expected[::-1])

    def test_positions_are_balanced_before_comparison(self):
        for track in metrics.TRACKS:
            rows = [make_review(track, o) for o in orders(track)]
            result = metrics.summarize_block(rows, track)
            self.assertAlmostEqual(result["position"]["mean"], 1)
            for opponent in ARMS[:-1]:
                d = result["direct"][opponent]
                self.assertAlmostEqual(d["delta"]["mean"], 1)
                self.assertAlmostEqual(d["ours_first"]["mean"], 2)
                self.assertAlmostEqual(d["ours_second"]["mean"], 0)
            if track == "volume":
                self.assertFalse(result["board"])
            else:
                self.assertEqual(result["board"]["final"]["mean"], 3.5)
            with self.assertRaises(ValueError):
                metrics.summarize_block(rows[:-1], track)
            with self.assertRaises(ValueError):
                metrics.summarize_block(rows + [rows[-1]], track)

    def test_macro_averaging_remains_by_novel_with_a_missing_track(self):
        items = []
        for c in CASES:
            for n in (1, 2, 3):
                rows = (
                    []
                    if c == "hound" and n > 1
                    else [
                        make_review("dialogue", order, 4 if c == "hound" else 2)
                        for order in orders("dialogue")
                    ]
                )
                items.append(dict(case=c, replicate=n, reviews=rows))
        stats = metrics.pool(items)["dialogue"]
        self.assertEqual(stats["blocks"], 7)
        self.assertEqual(stats["missing"], ["hound2", "hound3"])
        self.assertAlmostEqual(stats["board"]["final"]["mean"], (2.5 + 2.5 + 4.5) / 3)
        self.assertEqual(stats["direct"]["prior"]["signs"]["mean"]["positive"], 7)

    def test_packet_hash_order_scores_and_evidence_reference(self):
        case = {"案名": "材料"}
        samples = {"final": ["甲的记录"], "live": ["乙的记录"]}
        pos = ("live", "final")
        name, packet, meta = inputs("hound", 1, case, samples, "volume", pos)
        self.assertEqual(packet["A"]["1"], "乙的记录")
        self.assertNotIn("final", str(packet))
        self.assertNotEqual(
            meta["input_sha256"],
            inputs("hound", 1, case, samples, "volume", pos[::-1])[2]["input_sha256"],
        )
        value = {
            **meta,
            **make_review("volume", pos),
            "usage": {"ok": 1, "models": [JUDGE], "output": 5},
        }
        verify(value, packet, meta)
        for field, bad in ((0, 6), (0, True), (1, 2), (2, "")):
            wrong = deepcopy(value)
            wrong["scores"]["B"]["VO"][field] = bad
            with self.assertRaises(ValueError):
                verify(wrong, packet, meta)


class WindowDesign(unittest.TestCase):
    def test_no_mid_record_truncation(self):
        lines = ["甲乙", "丙 丁戊", "己庚辛壬"]
        self.assertEqual(prefix(lines, 4), lines[:2])
        self.assertEqual(prefix(lines, 7), lines[:2])
        self.assertEqual(count(lines[1]), 3)

    def test_siblings_are_different_and_narration_is_excluded(self):
        names = {"stapleton": "斯台普顿", "beryl": "斯台普顿小姐"}
        rows = [
            dict(text="斯台普顿小姐：“我从这边来。”", kind="dialogue"),
            dict(text="手记上写着，“我也听见了。”", kind="scene"),
        ]
        self.assertEqual(dialogue(rows, names, "final"), ["斯台普顿小姐：“我从这边来。”"])
        other = [{"actor": "beryl", "text": "斯台普顿小姐: 「好。」「走吧！」", "kind": "single"}]
        self.assertEqual(dialogue(other, names, "bookworld"), ["斯台普顿小姐：“好。 走吧！”"])

    def test_same_turns_shortest_case_and_missing(self):
        data = {"actors": {"a": {"card": {"name": "甲"}}}}
        traces = {}
        for arm in ARMS:
            line = "门" * 80
            kind = {"evolving": "interaction", "bookworld": "plan"}.get(arm, "dialogue")
            actor = "a" if arm == "bookworld" else "甲"
            row = {"text": "甲：“" + line + "”", "speech": line, "actor": actor, "kind": kind}
            traces[arm] = {"rows": [row] * (5 if arm == "final" else 10)}
        result = materials(data, traces)
        self.assertNotIn("script", result)
        self.assertEqual({len(s) for s in result["dialogue"].values()}, {5})
        self.assertIn("volume", result)
        traces["live"]["rows"] = traces["live"]["rows"][:1]
        self.assertFalse(block(data, traces))

    def test_sufficient_material_alone_is_not_a_verdict(self):
        run = dict(
            case="hound",
            batch="series1",
            units=1,
            progress=[
                dict(step=1, can_solve=True, concluded=False, correct=False, verified=25, outcome="")
            ],
            proof={"steps": [dict(tool="inspect", at="moor")], "issues": []},
        )
        result = metrics.long_row(run)
        self.assertEqual(result["reached"], 1)
        self.assertIsNone(result["submitted"])
        self.assertFalse(result["correct"])


class InterventionDesign(unittest.TestCase):
    def test_exhaustive_single_source_intervention(self):
        pairs = causal.substitution()
        self.assertEqual(len(pairs), 24)
        self.assertEqual(len({(x["case"], x["relation"]) for x in pairs}), 12)
        self.assertTrue(all(p["passed"] and p["seen"]["text"] == p["said"]["text"] for p in pairs))
