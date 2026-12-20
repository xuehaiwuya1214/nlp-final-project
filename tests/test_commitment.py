"""An intention can survive a scene change. The environment can still defeat it."""
import unittest

from commitment import FieldPlan, Promise
from direction import Action
from engine import Game
from experiments.longform import metrics
from experiments.revisit import prefix
from inquiry import Question


class PersistentIntent(unittest.TestCase):
    def test_named_object_in_another_room_never_teleports(self):
        calls = []
        def client(prompt, data, tag, **kwargs):
            calls.append(tag)
            return {"选": "0", "原话": "请取出校样给我看看。"}
        g = Game("students", ask=client)
        mem, plan = g.detective.inquiry, g.detective.field
        target = g.place()
        mem.refresh(target, g.available(), [], 1)
        plan.active = Promise(mem.open[target]["proofs"], 20)
        g.h.loc = "court"
        mem.refresh(g.place(), g.available(), [], 15)
        step = plan.attempt(g.detective, g.scene(), g.available(), "", 10, 15)
        self.assertEqual((step.kind, step.key), ("move", "study"))
        self.assertFalse(calls or g.known())
        self.assertEqual(g.objects["proofs"]["state"], "locked")
        g.h.loc = "study"
        g.people["soames"].loc = "court"
        failed = plan.attempt(g.detective, g.scene(), g.available(), "", 10, 16)
        self.assertIsNone(failed)
        self.assertIsNone(plan.active)
        self.assertFalse(g.known())
        self.assertFalse(calls)

    def test_actor_can_drop_the_question_even_at_the_door(self):
        g = Game("students", ask=lambda *a, **kw: {"选": "1"})
        plan = g.detective.field
        plan.active = Promise(Question("proofs", g.place(), "纸在哪儿？", "可见操作", 3), 20)
        self.assertIsNone(plan.attempt(g.detective, g.scene(), g.available(), "", 5, 17))
        self.assertFalse(g.known())
        self.assertIsNone(plan.active)

    def test_intention_does_not_force_a_question(self):
        packets = []
        def client(prompt, data, tag, **kwargs):
            packets.append(data)
            return {"选": "skip"}
        g = Game("league", ask=client)
        g.detective.inquiry.refresh(g.place(), g.available(), [], 16)
        plan = g.detective.field
        self.assertIsNone(plan.attempt(g.detective, g.scene(), g.available(), "", 5, 16))
        self.assertEqual(plan.last_decision, "skip")
        self.assertNotIn("correct", str(packets))
        self.assertNotIn("requires", str(packets))
        self.assertFalse(any(goal["label"] in str(packets) for goal in g.outcomes))
        self.assertFalse(g.known())

    def test_same_prefix_is_used_by_both_arms(self):
        for case in ("students", "league", "hound"):
            baseline, candidate = prefix("repeat1", case), prefix("return1", case)
            self.assertEqual(baseline["calls"], candidate["calls"])
            self.assertEqual(baseline["steps"], candidate["transition"])
            self.assertNotEqual(candidate["schema"], baseline["schema"])
            self.assertNotIn("transition", baseline)

    def test_unseen_doors_never_appear_in_the_plan(self):
        g = Game("hound")
        m = g.detective.inquiry
        m.refresh(g.place(), g.available(), [], 15)
        plan = FieldPlan()
        plan.remember(g.place(), g.available())
        content = str(plan.catalogue(m, g.place(), g.h.ledger.entries))
        self.assertNotIn("旧矿", content)
        self.assertNotIn("梅里琵", content)
        self.assertNotIn("泥沼", content)
        self.assertNotIn("铁链", content)

    def test_review_requires_two_different_citations(self):
        from reflection import consider
        roles = []
        def client(prompt, packet, tag, **kw):
            roles.append(tag)
            return {"决断": True, "依据": ["0", "0"], "陈述": "我已核对了这件事。"}
        g = Game("students", ask=client)
        g.examine(g.book.parts("desk", "observe"))
        g.broker.tick = 18
        self.assertIsNone(consider(g))
        self.assertEqual(len(roles), 1)
        self.assertNotIn("review.intent", roles[0])

    def test_one_piece_of_a_multi_part_observation_is_not_a_whole_goal(self):
        g = Game("league")
        speaker = g.people["wilson"]
        for k in ("m1", "m2"):
            text = speaker.personal[k]["text"]
            g.speak("wilson", text, spans=[(k, text)])
            self.assertEqual(g.supported({"requires": ["hours"]}), k == "m2")
        row = metrics(g)
        self.assertFalse(row["eligible"])
        self.assertAlmostEqual(row["coverage"], 0.25)
        self.assertIsNone(g.solved)

    def test_undertaking_without_a_visible_route_can_fail(self):
        g = Game("students", ask=lambda *a, **kw: self.fail("no new chooser expected"))
        p = g.detective.field
        p.active = Promise(Question("track", "学院运动场", "土质如何？", "可见操作", 3), 17)
        self.assertIsNone(p.attempt(g.detective, g.scene(), [], "", 5, 16))
        self.assertIsNone(p.active)
        self.assertEqual(g.h.loc, "study")
        self.assertFalse(g.known())

    def test_window_access_does_not_establish_an_actual_entry(self):
        from agents import Broker
        from reflection import check_account
        calls = []
        def fake(prompt, data, tag, **kw):
            calls.append(tag)
            if "revise" in tag:
                return {"陈述": "请核实他的鞋。窗子能开，进出路线还有疑问。"}
            return {"可用": True, "存疑片段": [], "保留原处置": True}
        seen = [{"kind": "物证", "text": "窗子能打开，空隙容得下一人。"}]
        text = check_account(Broker(fake, strict=True), "students", "他从窗子爬入。请核实他的鞋。",
                             [], seen, [])
        self.assertEqual(len(calls), 3)
        self.assertIn("疑问", text)
        self.assertNotIn("爬入", text)

    def test_revision_cannot_swap_the_suspect_or_remedy(self):
        from agents import Broker
        from reflection import check_account
        def fake(prompt, data, tag, **kw):
            if "revise" in tag:
                return {"陈述": "请去问另一个人。"}
            return {"可用": True, "存疑片段": [], "保留原处置": False}
        self.assertEqual(check_account(Broker(fake, strict=True), "students", "他从窗子爬入。请查验鞋底。",
                                       [], [], []), "")


if __name__ == "__main__":
    unittest.main()
