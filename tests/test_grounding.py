"""Regression cases for keeping a response without granting its discarded request."""

from dataclasses import replace
import unittest

from direction import Action, novel_terms
from engine import Game, open_replay
from grounding import grounded_clauses, repair_action


class Repair(unittest.TestCase):
    def test_bank_counterquestion_in_trial03(self):
        g = open_replay("league", "trial03")
        for _ in range(13):
            g.step()
        draft = g.broker.tape["14.holmes.detective.1"]["原话"]
        g.broker.tape = None
        action = next(a for a in g.available() if a.key == "weekend")
        self.assertIn("金库", novel_terms(draft, g.h.grounded(g.scene())))
        events = len(g.events)
        repaired = repair_action(g, replace(action, text=draft))
        self.assertEqual(repaired.text, draft.split("。")[0] + "。")
        self.assertIn("受一位委托人委托", repaired.text)
        self.assertFalse(novel_terms(repaired.text, g.h.grounded(g.scene())))
        self.assertEqual((repaired.kind, repaired.target), ("say", "merryweather"))
        self.assertEqual(events, len(g.events))

    def test_keep_negation_and_never_join_across_gap(self):
        self.assertEqual(
            grounded_clauses("我并未见过他。金库我也没去。可有人见过他？", ""), "我并未见过他。"
        )
        self.assertEqual(grounded_clauses("我叫福尔摩斯，金库在哪儿？", ""), "我叫福尔摩斯。")
        self.assertEqual(grounded_clauses("如果您同意，请带我们看金库。", ""), "")
        self.assertEqual(grounded_clauses("金库有问题。所以要封锁。", ""), "")
        self.assertEqual(grounded_clauses("金库我见过。", "您看过金库了吗？"), "金库我见过。")

    def test_repair_keeps_audience_but_grants_no_tool(self):
        g = Game("league")
        draft = "我是福尔摩斯。请带我到金库。"
        a = Action("ask", "slabs", draft, "wilson", draft, True)
        repaired = repair_action(g, a)
        self.assertEqual((repaired.kind, repaired.key), ("say", "say"))
        self.assertTrue(repaired.private)
        self.assertNotIn("金库", str(repaired))
        g.execute(repaired)
        speech = next(e for e in g.events if e["kind"] == "speech")
        self.assertEqual(set(speech["to"]), {"holmes", "wilson"})
        self.assertNotIn("vault", g.h.route)
        self.assertFalse(any(e["kind"] == "mutate" for e in g.events))
        for other in (
            replace(a, kind="assign"),
            replace(a, kind="solve"),
            replace(a, target=""),
            replace(a, target="merryweather"),
        ):
            self.assertIsNone(repair_action(g, other))

    def test_fresh_line_is_rechecked_before_use(self):
        a = Action("say", "say", "金库在哪里？", "wilson", "金库在哪里？")
        for draft, invalid, expected in [
            ("金库的门呢？", False, False),
            ("", False, False),
            ("我亲眼看到了。", True, False),
            ("我叫福尔摩斯。", False, True),
        ]:
            calls = []

            def client(prompt, packet, tag, **kw):
                calls.append(tag)
                if ".repair." in tag:
                    self.assertNotIn("金库", str(packet))
                    self.assertEqual(packet["对方上次说"], "请问您是哪位？")
                    return {"原话": draft}
                self.assertIn(".audit.", tag)
                self.assertEqual(packet["原话"], draft)
                return {"越界": invalid, "问题": "凭空作证" if invalid else "", "证词": []}

            with self.subTest(draft=draft):
                g = Game("league", ask=client, strict=True)
                g.speak("wilson", "请问您是哪位？", target="holmes")
                result = repair_action(g, a)
                self.assertEqual(result is not None, expected)
                self.assertEqual(len(calls), 2 if draft and "金库" not in draft else 1)
                if expected:
                    self.assertEqual(result.text, draft)
