"""Scenery can be examined; a check never mints a fact or opens a door."""

import json
import unittest
from dataclasses import replace

import affordances
from casebook import CASES, DATA
from engine import Game


class AffordanceTests(unittest.TestCase):
    def test_registry_matches_location_and_sources(self):
        indexes = {"students": "three-students", "league": "red-headed-league", "hound": "hound"}
        keys = set()
        for case in CASES:
            game = Game(case)
            path = DATA / "index" / (indexes[case] + ".jsonl")
            valid = {json.loads(line)["id"] for line in path.read_text(encoding="utf-8").splitlines()}
            for loc, sites in affordances.SITES[case].items():
                for site in sites:
                    self.assertIn(site["anchor"], game.places[loc]["arrival"])
                    self.assertLessEqual(set(site.get("held", ())), set(game.objects))
                    for check in site["checks"]:
                        self.assertTrue(check["refs"] and set(check["refs"]) <= valid)
                        self.assertLessEqual(set(check["requires"]), set(game.book.materials))
                        self.assertTrue(check["limit"])
                        self.assertNotIn(check["id"], keys)
                        keys.add(check["id"])
        self.assertEqual(len(keys), len(affordances.ALIASES))

    def test_newspaper_scan_does_not_prove_the_source(self):
        g = Game("hound")
        options = affordances.choices(g)
        scan = affordances.match("在报摊前逐张扫视社论栏", options)
        self.assertEqual(scan.key, "probe.newsstand")
        self.assertIsNone(affordances.match("问华生是否看过这份报纸", options))
        self.assertIsNone(affordances.match("翻看报纸然后买走", options))
        self.assertIsNone(affordances.match("翻看报纸", []))
        with self.assertRaises(ValueError):
            affordances.execute(g, replace(scan, label="确认警告信的出处"))
        self.assertNotIn("泰晤士报", str(options))
        before = list(g.people["watson"].obs)
        affordances.execute(g, scan)
        self.assertEqual(g.people["watson"].obs, before)
        self.assertFalse(g.known())
        self.assertNotIn("泰晤士报", str(g.notes))
        self.assertFalse(affordances.choices(g))
        with self.assertRaises(ValueError):
            affordances.execute(g, scan)
        g.examine(["article.editorial"])
        self.assertFalse(affordances.choices(g))
        g.examine(["article.joined_words"])
        (followup,) = affordances.choices(g)
        self.assertNotEqual(scan.key, followup.key)
        evidence = g.known()
        affordances.execute(g, followup)
        self.assertEqual(g.known(), evidence)
        self.assertIn("不能排除", g.notes[-1]["text"])
        self.assertEqual(g.events[-1]["to"], ["holmes"])
        self.assertTrue(g.events[-1]["adapted"])
        self.assertEqual(set(g.events[-1]["requires"]), evidence)
        self.assertFalse(affordances.choices(g))

    def test_stale_check_requires_physical_access_at_commit(self):
        g = Game("hound")
        (scan,) = affordances.choices(g)
        g.change("warning", at="watson")
        size = len(g.events)
        with self.assertRaises(ValueError):
            affordances.execute(g, scan)
        self.assertEqual(len(g.events), size)
        g.change("warning", at="holmes")
        g.move("holmes", "london", 1)
        self.assertFalse(affordances.choices(g))
        with self.assertRaises(ValueError):
            affordances.execute(g, scan)

    def test_interpreter_can_pick_a_local_check_but_not_its_result(self):
        def stub(prompt, packet, tag, **kwargs):
            self.assertNotIn("泰晤士报", str(packet))
            self.assertNotIn("不足为凭", str(packet))
            index = next(i for i, s in packet["可用操作"].items() if "报摊" in s)
            return {"操作": index, "原话": "亲眼看见有人在剪报。"}

        g = Game("hound", ask=stub, strict=True)
        options = affordances.choices(g)
        request = "走到摊头，逐份比较铅字"
        self.assertIsNone(affordances.match(request, options))
        picked = g.world_agent.interpret(request, g.scene(), options, {}, {}, {})
        self.assertEqual(picked, options[0])
        affordances.execute(g, picked)
        self.assertNotIn("亲眼看见", str(g.notes))
        self.assertFalse(g.known())

    def test_sightline_reconsidered_only_after_hearing_the_testimony(self):
        g = Game("students")
        (first,) = affordances.choices(g)
        self.assertNotIn("侧门", first.label)
        token = next(t for t, key in g.book.local["soames"].items() if key == "return.side_entrance")
        line = g.book.materials["return.side_entrance"]["text"]
        g.speak("soames", line, target="watson", private=True, spans=[(token, line)])
        self.assertEqual(affordances.choices(g), [first])
        affordances.execute(g, first)
        self.assertNotIn("侧门", g.notes[-1]["text"])
        g.speak("soames", line, target="holmes", private=True, spans=[(token, line)])
        (second,) = affordances.choices(g)
        affordances.execute(g, second)
        self.assertIn("侧门", g.notes[-1]["text"])
        self.assertEqual(g.known(), {"return.side_entrance"})
        self.assertEqual(g.events[-1]["refs"], ["S-041", "S-047", "S-048"])

    def test_bank_gate_cannot_grant_entry(self):
        g = Game("league")
        self.assertFalse(affordances.choices(g))
        for loc in ("square", "street", "bank"):
            g.move("holmes", loc, 1)
            g.advance(1)
        (gate,) = affordances.choices(g)
        self.assertIsNone(affordances.match("撬开铁门查看", [gate]))
        affordances.execute(g, gate)
        self.assertEqual(g.h.loc, "bank")
        self.assertFalse(g.known())
        self.assertNotIn("金库", g.events[-1]["text"])
        self.assertNotIn("地库", g.events[-1]["text"])
        self.assertFalse(any(e["kind"] == "mutate" for e in g.events))
