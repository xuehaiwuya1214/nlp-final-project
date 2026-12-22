"""A fact-finding conversation can yield without leaking a different character's memory."""

import unittest

from direction import Action, SceneProgress
from engine import Game
from pacing import alternatives, exhausted, needs_verification, open_slot, repeated
from tests.test_exchange import Cast, speeches


class Pacing(unittest.TestCase):
    def test_no_echo_of_a_prior_instruction_in_another_action(self):
        g = Game("league")
        g.speak("holmes", "通道的事走远再说。你蹲下去看接缝，哪几块比旁边的新？", target="watson")
        self.assertTrue(repeated(g.h, "你蹲下去看接缝——哪几块比旁边的新？"))
        self.assertFalse(repeated(g.people["watson"], "你蹲下去看接缝，哪几块比旁边的新？"))
        self.assertFalse(repeated(g.h, "这里的房子离后街有多远？"))

    def test_no_infinite_mining_of_an_unknown_answer(self):
        cast = Cast(("soames", "天色太暗，我没看清是谁。", "作答"), floor=["holmes"])
        g = Game("students", ask=cast, strict=True)
        g.converse(Action("ask", "visitor", "询问来客", "soames", "那时有谁在？"))
        self.assertTrue(exhausted(speeches(g)[1]["text"]))
        self.assertNotIn("world.floor", cast.calls)
        self.assertEqual(len(speeches(g)), 2)

    def test_an_unresolved_request_takes_priority_over_a_cut(self):
        g = Game("students")
        state = SceneProgress("study", 0, actions=["ask", "say"])
        self.assertFalse(open_slot(state, []))
        pending = ["请先说说理由。"]
        self.assertTrue(open_slot(state, pending))
        options = g.available()
        self.assertEqual(options, alternatives(g, options, state, pending))

    def test_question_presupposing_an_observation_has_to_be_checked(self):
        self.assertTrue(
            needs_verification(Action("ask", "hours", "问工时", "wilson", "您刚才说工钱有三份？"))
        )
        self.assertTrue(
            needs_verification(Action("say", "say", "请教", "watson", "这两家原来共用一面墙。"))
        )
        self.assertFalse(needs_verification(Action("ask", "hours", "问工时", "wilson", "几点上工？")))

    def test_revisit_advances_time_and_preserves_observations_without_repeating_arrival(self):
        g = Game("league", ask=Cast())
        g.new_opportunity = lambda loc: None
        for loc in ("square", "street", "square"):
            g.move("holmes", loc, 1)
            g.advance(1)
        self.assertEqual(g.tick, 3)
        self.assertEqual(g.h.loc, "square")
        self.assertEqual(sum(e["kind"] == "arrive" and e["at"] == "square" for e in g.events), 2)
        self.assertEqual(sum(e["kind"] == "setting" and e["at"] == "square" for e in g.events), 1)
