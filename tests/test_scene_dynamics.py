"""Counterfactuals at scene boundaries, using the production event queue."""
import random
import unittest

from agents import Decision
from direction import Action
from engine import CASES, Game
from experiments.stability import clock_minutes
from grounding import draft_issue, fresh_line, unsupported_quantity
from tests.test_exchange import Cast, speeches


class Scenes(unittest.TestCase):
    def test_seeded_walks_on_all_public_actions(self):
        # An offline check of the rules shared by people, agents and replays.
        # These runs never enter the model-quality scores.
        rng = random.Random(7)
        for case in CASES:
            for i in range(60):
                g = Game(case)
                for _ in range(30):
                    if g.done:
                        break
                    choices = g.available()
                    self.assertTrue(choices)
                    recent = {e["action"] for e in g.events[-14:] if e["kind"] == "act"}
                    fresh = [j for j, a in enumerate(choices) if a.key not in recent]
                    idx = rng.choice(fresh or list(range(len(choices))))
                    old, rev = len(g.events), g.rev
                    g.step(g.mask(idx))
                    self.assertEqual(g.rev, rev + 1)
                    self.assertTrue(0 <= g.tick <= g.deadline)
                    for event in g.events[old:]:
                        if event["kind"] == "speech":
                            self.assertIn(event["who"], event["to"])
                            if event["private"]:
                                self.assertEqual(set(event["to"]), {event["who"], event["target"]})
                times = [clock_minutes(e["time"]) for e in g.events]
                self.assertEqual(times, sorted(times), (case, i))

    def test_consent_after_a_challenge_uses_the_original_request_once(self):
        cast = Cast(("soames", "您何必要动它们呢？", "反问"),
                    ("holmes", "我想核对摆放的顺序。", "作答"),
                    ("soames", "好，我来摆，您请看。", "作答"),
                    decisions={"soames": {"同意": True}})
        g = Game("students", ask=cast, strict=True)
        g.converse(Action("ask", "proofs", "查校样", "soames", "请取出校样让我看看。"))
        self.assertEqual(len(speeches(g)), 4)
        self.assertEqual(sum(e["kind"] == "display" for e in g.events), 1)
        self.assertIn("proofs.relocked", g.known())
        self.assertFalse(g.floor.unanswered or g.requests)
        self.assertEqual(cast.calls["soames.exchange"][1]["先前请求的原话"], speeches(g)[0]["text"])

    def test_player_clarification_can_unlock_no_other_action(self):
        cast = Cast(("soames", "方便说说您的来意吗？", "反问"),
                    ("soames", "好，我来摆。", "作答"),
                    decisions={"soames": {"同意": True}})
        g = Game("students", ask=cast, strict=True)
        i = next(i for i, a in enumerate(g.available()) if a.key == "proofs")
        g.step(g.mask(i))
        self.assertTrue(g.requests)
        g.step(text="我说，苏姆斯先生，我要核对顺序。")
        self.assertFalse(g.requests)
        self.assertEqual(sum(e["kind"] == "display" for e in g.events), 1)
        self.assertEqual(g.objects["proofs"]["state"], "locked")

    def test_clock_boundary_revalidates_the_exchange(self):
        cast = Cast(("wilson", "那天铺里只有我一个人。", "收束"))
        g = Game("league", ask=cast, strict=True)
        g.minute_offset = 24
        g.schedule(1, "wake", "wilson", task="料理铺子")
        g.step(text="我说，威尔逊先生，当天还有谁？")
        self.assertEqual([e["time"] for e in speeches(g)], ["11:24", "11:25"])
        times = [e["time"] for e in g.events]
        self.assertEqual(times, sorted(times))
        self.assertEqual(next(e["time"] for e in g.events if e["kind"] == "due"), "11:25")
        self.assertFalse(g.outstanding())

    def test_only_addressee_can_cancel_a_planned_departure(self):
        for choice in ("stay", "keep"):
            cast = Cast(("henry", "听您的，我暂且留下。" if choice == "stay" else "我还得出门。", "收束"))
            def decide(prompt, packet, tag, **kw):
                if ".reconsider." in tag:
                    self.assertIn(".henry.", tag)
                    self.assertIn("留下", str(packet))
                    return {"选": choice}
                return cast(prompt, packet, tag, **kw)
            g = Game("hound", ask=decide, strict=True)
            g.tasks.clear()
            g.dispatch("henry", Decision("out"))
            e = g.speak("watson", "您能留下吗？", target="henry", private=True)
            g.exchange(e, "")
            # Isolate the original departure from future letters and wake-ups.
            g.tasks = [t for t in g.tasks if t.kind == "go_out"]
            g.advance(2)
            self.assertEqual(g.people["henry"].loc == "hall", choice == "stay")
            self.assertEqual(any(e["kind"] == "cancel" for e in g.events), choice == "stay")
            self.assertNotIn("留下", str(g.h.obs))

    def test_declared_condition_is_not_evidence(self):
        g = Game("league")
        p = g.people["wilson"]
        p.engage(Decision("reply", motive="查问金库", condition="亲眼看到金库"), 0, "福尔摩斯")
        self.assertNotIn("金库", p.grounded(g.scene("wilson")))
        self.assertFalse(g.known() or g.h.obs)

    def test_specific_numbers_need_units_and_rooms_need_a_source(self):
        self.assertTrue(unsupported_quantity("他一天做十二个钟头。", "十二个人应征。"))
        self.assertFalse(unsupported_quantity("我离开一个小时。", "离开一小时。"))
        self.assertTrue(draft_issue("students", "麦克拉伦住第二间。", ""))
        self.assertFalse(draft_issue("students", "拉斯住第二间。", ""))
        self.assertTrue(draft_issue("hound", "莱昂斯是寡妇。", ""))

    def test_recycled_question_is_removed_without_deleting_the_answer(self):
        g = Game("league")
        g.speak("wilson", "告诉我，您打听这个干什么？", target="holmes")
        p = g.people["wilson"]
        self.assertEqual(fresh_line(p, "我每天都去。告诉我，您打听这个干什么？"), "我每天都去。")
