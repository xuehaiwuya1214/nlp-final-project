"""Control, continuity, grounding, and evaluation invariants without external calls."""

import unittest
from unittest.mock import patch

from agents import Decision, Floor
from direction import Action
from experiments.hybrid.demo import HybridServer
from experiments.hybrid.game import (
    Actor,
    Director,
    EXPRESSION,
    FollowUp,
    HybridGame,
    Plan,
    related_action,
)
from experiments.hybrid.review import ARMS, baseline, tasks, window
from experiments.hybrid.generate import identity
from experiments.study.common import CASES, snapshot
from experiments.tempo.protocol import opening
from interactions import Exchange
from tests.test_tempo import Cast
from tests import test_live_session


def fixture(case="students"):
    g = HybridGame(case, ask=Cast())
    g.tasks.clear()
    g.broker.tick = 1
    return g


class HybridContracts(test_live_session.SharedInvestigation):
    def setUp(self):
        self.client = Cast()
        self.g = HybridGame("students", ask=self.client)


class Integration(unittest.TestCase):
    def test_snapshot_and_cast(self):
        for case in CASES:
            g = HybridGame(case, ask=Cast())
            self.assertEqual(snapshot(g), opening(case))
            self.assertIs(g.people["holmes"], g.h)
            self.assertIs(g.detective.actor, g.h)
            self.assertIsInstance(g.detective.field, Plan)
            self.assertIsInstance(g.director, Director)
            self.assertTrue(all(isinstance(p, Actor) for p in g.people.values()))

    def test_demo_and_history_do_not_use_same_controller(self):
        with HybridServer(0, ask=Cast()) as srv:
            for case in CASES:
                state = srv.create(case, recording=False)
                g = srv.sessions[state["id"]][0]
                self.assertIsInstance(g, HybridGame)
                self.assertFalse(state["replay"])
                self.assertIsNone(g.broker.tape)
                self.assertTrue(srv.create(case, recording=True)["replay"])
        with HybridServer(0) as srv:
            with self.assertRaises(ValueError):
                srv.create("students", recording=False)

    def test_stated_plan_is_a_suggestion_not_an_order(self):
        g = fixture()
        e = g.speak("holmes", "我想先俯身查看门口的地毯。", target="watson", private=True)
        x = Exchange(g.h.loc, Floor(), True, False)
        x.add(e, False)
        g.revisit_commitment(x)
        self.assertEqual(g.follow_up.key, "carpet")
        self.assertEqual(g.follow_up.origin, e["id"])
        g.broker.tick += 1
        self.assertIn("刚才亲口提到的查验", g.scene())
        self.assertNotIn("刚才亲口提到的查验", g.scene("soames"))
        self.assertNotIn(e["text"], str(g.scene("soames")))
        self.assertFalse(g.known())
        action = next(a for a in g.available() if a.key == "desk")
        g.execute(action)
        self.assertFalse(g.events[-1]["confirmed"])
        self.assertIsNone(g.follow_up)
        self.assertFalse(any(e.get("part", "").startswith("carpet.") for e in g.events))

    def test_physical_receipt_required(self):
        g = fixture()
        g.broker.tick = 2
        g.follow_up = FollowUp("E1", 1, "study", "desk", "照写字台")
        g.execute(next(a for a in g.available() if a.key == "desk"))
        self.assertTrue(g.events[-1]["confirmed"])
        self.assertIsNone(g.follow_up)

    def test_failed_operation_cannot_satisfy_plan(self):
        g = fixture()
        g.broker.tick = 2
        g.follow_up = FollowUp("E1", 1, "study", "desk", "照写字台")
        with patch("live.LiveGame.execute", return_value=0):
            g.execute(next(a for a in g.available() if a.key == "desk"))
        self.assertFalse(g.events[-1]["confirmed"])

    def test_no_stale_plan_steers_player(self):
        g = fixture()
        g.player_turn = g.broker.human = True
        e = g.speak("holmes", "我想先俯身查看门口的地毯。", target="watson")
        x = Exchange(g.h.loc, Floor(), False, False)
        x.add(e, False)
        g.revisit_commitment(x)
        self.assertIsNone(g.follow_up)

    def test_ambiguous_or_cancelled_intentions(self):
        q = "我想先看一下窗下小桌。"
        m = Action("inspect", "a", "窗下小桌的边缝")
        n = Action("inspect", "b", "窗下小桌的左边")
        self.assertIsNone(related_action(q, [m, n]))
        self.assertIsNone(related_action("我想看一下窗下小桌，算了。", [m]))
        self.assertIsNone(related_action(q, [Action("move", "a", "去窗下小桌")]))
        self.assertEqual(related_action(q, [m]), m)

    def test_only_physical_actor_can_alter_props(self):
        g = fixture()
        actor = g.people["watson"]
        with patch(
            "experiments.tempo.coupled.Participant.speak",
            return_value=("我来。", "把台灯向左挪动了两寸"),
        ):
            self.assertEqual(actor.speak(g.scene("watson"), Decision("reply"), "", ""), ("我来。", ""))
        self.assertTrue(EXPRESSION.fullmatch("点了点头"))
        self.assertFalse(EXPRESSION.fullmatch("转身走进卧室"))

    def test_idle_talk_does_not_clear_stall(self):
        g = fixture()
        a = Action("say", "say", "打招呼")
        statements = [{"kind": "speech", "to": ["holmes"], "at": "study", "who": "watson"}]
        for i in (1, 2):
            state = g.director.observe("study", i, a, statements, set())
            self.assertEqual(state.stalled, i)
        self.assertEqual(g.director.observe("study", 3, a, statements, {"x"}).stalled, 0)

    def test_reader_cut_is_not_an_observation(self):
        g = fixture()
        before = len(g.h.obs)
        g.stage_line("dialogue", "隔壁的低语。", "bedroom")
        g.stage_line("action", "俯身看去。", g.h.loc)
        self.assertEqual(g.stage[-2]["place"], g.place())
        self.assertEqual(g.stage[-2]["kind"], "scene")
        self.assertEqual(before, len(g.h.obs))
        self.assertNotIn("隔壁的低语", str(g.view()))

    def test_no_extra_reaction_on_a_speaking_step(self):
        g = fixture()
        g.broker.tick = 2
        g.emit("inspect", "holmes", "走近桌旁。")
        g.speak("holmes", "刚才您说的我听到了。", target="watson")
        g.invite_initiative(Action("inspect", "desk", "看桌子"))
        self.assertFalse(g.broker.client.calls)

    def test_candidate_does_not_receive_private_findings(self):
        g = fixture()
        g.flags["offered_soames"] = True
        g.broker.tick = 2
        g.emit("inspect", "holmes", "走近桌旁。")
        g.emit("observe", "现场", "只给查验者的新情况。", {"holmes"})
        g.invite_initiative(Action("inspect", "desk", "看桌子"))
        packet = next(p for name, p in g.broker.client.calls if ".world.reaction." in name)
        self.assertEqual(packet["经过"], ["走近桌旁。"])
        self.assertNotIn("新情况", str(g.scene("watson")))

    def test_swap_inputs_are_identical_and_do_not_leak_arms(self):
        # Use a copy as a stub to exercise the window builder, never to score.
        old = baseline("students", 1)
        stub = dict(old["runs"]["final"], arm="hybrid", kernel=identity())
        choices = window("students", 1, 6, stub, old)
        self.assertEqual(len(set(map(len, choices["turns"].values()))), 1)
        jobs = list(tasks("students", 1, 6, ["steps", "turns"], stub, old))
        self.assertEqual(len(jobs), 12)
        for name, pkg, meta, _ in jobs:
            self.assertFalse(set(pkg) & set(ARMS))
            reverse = next(
                p
                for _, p, m, _ in jobs
                if m["order"] == meta["order"][::-1] and m["track"] == meta["track"]
            )
            self.assertEqual(pkg["A"], reverse["B"])

    def test_missing_turn_cannot_be_included(self):
        old = baseline("students", 1)
        stub = dict(old["runs"]["final"], arm="hybrid", kernel=identity())
        with self.assertRaises(ValueError):
            window("students", 1, 99, stub, old)


if __name__ == "__main__":
    unittest.main()
