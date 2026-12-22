"""Local contract tests. The injected model below makes no paid requests."""

import json
import unittest

from agents import Character
from casebook import DATA, CaseBook
from live import LiveGame


class WitnessClient:
    """Select specific personal memories or decline to speak. No game access."""

    def __init__(self):
        self.tokens = []
        self.audit = True
        self.calls = []

    def __call__(self, instruction, packet, tag, **kwargs):
        _, who, task, _ = tag.split("/")[-2].split(".")
        self.calls.append((who, task))
        if task == "initiative":
            return {"选": "quiet"}
        if task == "dispatch":
            return {"选": "defer" if "defer" in packet["可选"] else "wait"}
        if task == "floor":
            return {"下一个": "stop"}
        if task == "exchange":
            return {"选": "reply" if self.tokens else "quiet", "资料": self.tokens}
        if task == "speak":
            return {"原话": "先生，" + "".join(packet["选定的可说材料"].values())}
        if task == "audit":
            cited = [{"编号": token, "片段": text} for token, text in packet["允许披露的命题"].items()]
            return {"越界": False, "证词": cited if self.audit else []}
        raise AssertionError(tag)


class LiveMoorTests(unittest.TestCase):
    def setUp(self):
        self.client = WitnessClient()
        self.game = LiveGame("hound", ask=self.client)
        self.game.player_turn = True
        self.game.broker.tick = 1

    def actions(self, location):
        self.game.h.loc = location
        return {a.key: a for a in self.game.available()}

    def question(self, location, key, *facts):
        a = self.actions(location)[key]
        tokens = {fact: token for token, fact in self.game.book.local[a.target].items()}
        self.client.tokens = [tokens[fact] for fact in facts]
        self.game.converse(a)

    def test_source_and_private_context(self):
        g = self.game
        sources = {
            json.loads(line)["id"]
            for line in (DATA / "index" / "hound.jsonl").read_text(encoding="utf-8").splitlines()
        }
        for who in ("beryl", "laura", "barrymore", "mortimer"):
            self.assertIs(type(g.people[who]), Character)
            self.assertEqual(g.people[who].card, g.book.actor_view(who))
        for key, item in g.moor_tools.items():
            self.assertTrue(g.book.parts(key))
            self.assertLessEqual(set(item.get("after", [])), g.book.materials.keys())
            for part in g.book.parts(key):
                row = g.book.materials[part]
                self.assertTrue(row["refs"])
                self.assertLessEqual(set(row["refs"]), sources)
                self.assertNotIn(row["text"], str(g.h.view(g.scene())))
                for who, p in g.people.items():
                    self.assertEqual(part in g.book.local[who].values(), who == row["holder"])
        self.assertNotIn("laura", CaseBook("hound").cast)

    def test_arrival_before_delivery_and_local_decisions(self):
        g = self.game
        group = {"watson", "henry", "mortimer"}
        self.assertTrue(group.issubset(g.transit))
        code = g.send("holmes", "watson", "抵达后给我写信。", delay=1)
        g.advance(1)
        self.assertFalse(g.present("hall"))
        self.assertEqual(g.present("station"), {"holmes"})
        self.assertIsNone(g.letters[code].delivered)
        self.assertFalse(self.client.calls)
        g.advance(1)
        self.assertEqual(g.present("hall"), group)
        self.assertEqual(g.letters[code].delivered, 2)
        self.assertIsNone(g.letters[code].opened)
        self.assertIn(("watson", "initiative"), self.client.calls)
        self.assertIn(("watson", "dispatch"), self.client.calls)
        self.assertIn(("henry", "dispatch"), self.client.calls)
        self.assertNotIn("抵达后给我写信", str(g.people["henry"].obs))

    def test_autonomous_holmes_and_player_have_the_same_witness(self):
        from dataclasses import replace

        self.game.player_turn = False
        question = replace(self.actions("moor")["warning_outside"], text="小姐，听说爵士常过荒原？")
        self.client.tokens = ["m1"]
        self.game.converse(question)
        self.assertEqual(self.game.known(), {"warning_outside.walk"})
        self.assertEqual(
            [call for call in self.client.calls if call[0] == "beryl"],
            [("beryl", "exchange"), ("beryl", "speak"), ("beryl", "audit")],
        )

    def test_no_guaranteed_answer_and_audited_evidence_only(self):
        self.question("moor", "warning_outside")
        self.assertEqual(self.client.calls, [("beryl", "exchange")])
        self.assertFalse(self.game.known())
        self.question("moor", "warning_outside", "warning_outside.walk")
        self.assertEqual(self.game.known(), {"warning_outside.walk"})
        self.client.audit = False
        self.question("coombe", "correspondence", "correspondence.thanks")
        self.assertNotIn("correspondence.thanks", self.game.known())
        for who in ("beryl", "laura"):
            (line,) = (e for e in self.game.events if e["kind"] == "speech" and e["who"] == who)
            key = line["source_call"]
            self.assertIn(f".{who}.speak.", key)
            self.assertEqual(self.game.broker.output[key]["原话"], line["text"])
            self.assertIn((who, "audit"), self.client.calls)

    def test_each_statement_unlocks_only_its_own_follow_up(self):
        g = self.game
        g.advance(2)  # Mortimer must be at the manor before he can be questioned.
        self.assertNotIn("appointment", self.actions("coombe"))
        self.assertNotIn("initials", self.actions("hall"))
        self.assertNotIn("clipping", self.actions("moor"))
        g.note("推测", "她当晚没去赴约。", "福尔摩斯")
        self.assertNotIn("absence", self.actions("coombe"))
        self.question("gallery", "ashes", "ashes.signature")
        self.assertIn("initials", self.actions("hall"))
        self.assertNotIn("appointment", self.actions("coombe"))
        self.question("gallery", "ashes", "ashes.postscript")
        self.assertTrue(self.actions("coombe")["appointment"].private)
        self.assertTrue(g.known().isdisjoint({"ashes.time", "ashes.burn"}))
        self.assertNotRegex(g.moor_questions["appointment"], "十点|烧")
        self.assertNotIn("absence", self.actions("coombe"))
        self.question("coombe", "appointment", "appointment.absent", "appointment.gate")
        self.assertIn("absence", self.actions("coombe"))
        self.assertNotIn("appointment.time", g.known())
        self.assertNotIn("appointment.absent", g.known("mortimer"))

    def test_private_clipping_does_not_imply_authorship(self):
        g = self.game
        g.execute(self.actions("station")["warning"])
        self.assertTrue(self.actions("moor")["clipping"].private)
        self.question("moor", "clipping", "clipping.ink")
        self.assertIn("clipping.ink", g.known())
        self.assertNotIn("clipping.cut", g.known())

    def test_local_names_and_destinations(self):
        g = self.game
        for form in ("科姆特雷西", "库姆特雷西", "镇上"):
            options = self.actions("moor")
            self.assertEqual(g.parse("去" + form, list(options.values())).key, "coombe")
        for loc, who, names in [
            ("moor", "beryl", ("贝丽尔", "斯台普顿小姐")),
            ("coombe", "laura", ("劳拉", "莱昂斯太太")),
        ]:
            options = self.actions(loc)
            for name in names:
                item = g.parse(f"私下问{name}：认识查尔斯爵士吗？", list(options.values()))
                self.assertEqual(item.target, who)
                self.assertTrue(item.private)
        self.assertFalse(self.client.calls)

    def test_inspections_have_provenance_and_require_physical_presence(self):
        g = self.game
        self.assertIn("coombe", self.actions("hall"))
        self.assertIn("hut", self.actions("moor"))
        item = self.actions("hut")["ridge"]
        self.actions("hall")
        with self.assertRaises(ValueError):
            g.moor_execute(item)
        for place, key in (("hut", "ridge"), ("hut", "stone_bed"), ("coombe", "typewriter")):
            option = self.actions(place)[key]
            g.execute(option)
            self.assertNotIn(key, self.actions(place))
            self.assertTrue(g.events[-2]["refs"])
            self.assertIn(g.events[-1]["part"], g.known())
            self.assertNotIn(g.events[-1]["part"], g.known("laura"))


if __name__ == "__main__":
    unittest.main()
