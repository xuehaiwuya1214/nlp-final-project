"""Behavioural checks for private cues, voluntary help and independent disposition."""
import copy
import unittest
from unittest.mock import patch

import openings
import reflection
from agents import Decision
from casebook import Entry
from direction import Action
from engine import Game
from experiments.longform import metrics
from grounding import clock_equivalents, duration_facts, unsupported_quantity
from inquiry import Inquiry, safe_thought
from tests.test_exchange import Cast


def choose(g, key):
    i = next(i for i, a in enumerate(g.available()) if a.key == key)
    g.step(g.mask(i))


class InquiryTests(unittest.TestCase):
    def test_hint_preserves_turn_time_notes_observations_and_evidence(self):
        for case in ("students", "league", "hound"):
            g = Game(case)
            state = (g.tick, g.turns, g.events, g.notes, g.h.obs, g.known(), g.stage)
            old = copy.deepcopy(state)
            g.step("hint")
            self.assertEqual(old, (g.tick, g.turns, g.events, g.notes, g.h.obs, g.known(), g.stage))
            self.assertEqual(g.story[-1]["kind"], "hint")
            self.assertFalse(any(o["label"] in g.story[-1]["text"] for o in g.outcomes))
            self.assertEqual(g.detective.inquiry.offered, {})

    def test_hidden_answers_do_not_change_suggestion(self):
        a, b = Game("league"), Game("league")
        b.outcomes = [{"label": "测试中的绝密结局", "requires": [], "correct": True}]
        for g in a, b:
            g.step("hint")
        self.assertEqual(a.story[-1], b.story[-1])
        self.assertNotIn("绝密", str(b.view()["choices"]))

    def test_future_label_absent_from_agent_packet_even_when_currently_eligible(self):
        calls = []
        def fake(prompt, packet, tag, **kw):
            calls.append((tag, str(packet)))
            return {"选": "0"}
        g = Game("students", ask=fake, strict=True)
        g.outcomes = [{"label": "这名字不该泄漏", "requires": [], "correct": True}]
        g.broker.tick = 2
        a = g.detect(g.available())
        self.assertNotEqual(a.kind, "solve")
        self.assertTrue(calls)
        self.assertNotIn("不该泄漏", str(calls))
        self.assertNotIn("不该泄漏", str(g.detective.seen))

    def test_standalone_thought_cannot_create_evidence(self):
        g = Game("league", ask=lambda *a, **kw: {"可用": True})
        a = next(a for a in g.available() if a.key == "hours")
        goal = g.detective.inquiry
        goal.refresh(g.place(), [a], [], 2)
        goal.attend(g.scene(), [a], 2)
        g.detective.last_choice = Decision("0", thought="要是店里有事，抄书的人走得开吗？")
        reflection.publish_thought(g, a)
        self.assertEqual(g.events[-1]["kind"], "thought")
        self.assertEqual(g.events[-1]["to"], ["holmes"])
        self.assertFalse(g.h.ledger.entries or g.known() or g.people["wilson"].obs)
        self.assertNotIn("要是店里有事", str(g.people["watson"].view(g.scene("watson"))))

    def test_rejected_nudge_never_turns_into_narration(self):
        g = Game("league", ask=lambda *a, **kw: self.fail("unnecessary review"))
        a = next(a for a in g.available() if a.key == "hours")
        q = g.detective.inquiry
        q.refresh(g.place(), [a], [], 2)
        q.attend(g.scene(), [a], 2)
        g.detective.last_choice = Decision("0", thought="要是店里有事，抄书的人走得开吗？")
        reflection.publish_thought(g, Action("wait", "wait", "稍候"))
        self.assertEqual(g.events[-1]["kind"], "attention")
        self.assertFalse(g.events[-1]["followed"])
        self.assertEqual(len(g.story), 3)
        self.assertFalse(g.known())
        self.assertIsNone(q.choose(g.place(), [a], 3))

    def test_private_impulse_rejects_answers_assertions_and_unseen_names(self):
        self.assertFalse(safe_thought("league", "果然是那个伙计在挖地道？", "地道"))
        self.assertFalse(safe_thought("students", "窗台上怎么会有手套？", "窗台"))
        self.assertFalse(safe_thought("students", "班尼斯特一定拿过校样。", "班尼斯特、校样"))
        self.assertTrue(safe_thought("students", "纸原先放在桌上的哪里？", "桌上的纸"))

    def test_callback_uses_only_known_walk_and_provenance(self):
        memory = Inquiry()
        mud = Action("inspect", "mud", "查地板")
        away = Action("move", "a", "去书房")
        back = Action("move", "b", "去卧室")
        memory.refresh("卧室", [mud, away], [], 1)
        self.assertNotIn("mud", memory.open["卧室"])
        seen = [Entry("E1", "亲历", "现场", "细痕朝里逐渐加深。", "desk.cut_direction")]
        memory.refresh("卧室", [mud, away], seen, 2)
        memory.refresh("书房", [], seen, 3)
        self.assertFalse(memory.walk("书房", "卧室"))
        memory.refresh("书房", [back], seen, 4)
        self.assertEqual(memory.walk("书房", "卧室"), ("卧室",))
        q = memory.choose("书房", [back], 6)
        self.assertEqual((q.key, q.way, q.source), ("mud", ("卧室",), "E1"))
        memory.hypothesis_test = (q, 7)
        self.assertIs(memory.pursue({"地点": "书房"}, [back], 6), back)
        self.assertIsNone(memory.pursue({"地点": "书房"}, [], 7))
        self.assertIsNone(memory.pursue({"地点": "书房"}, [back], 8))

    def test_optional_departure_never_repeated_at_same_location(self):
        g = Game("students", ask=lambda *a, **kw: {"选": "0"})
        before = list(g.events)
        m = g.detective.inquiry
        m.refresh(g.place(), g.available(), [], 1)
        walk = next(a for a in g.available() if a.kind == "move")
        self.assertIs(g.detective.depart(g.scene(), walk, g.available(), "核对情况"), walk)
        self.assertEqual(m.before_leaving(g.place(), g.available()), [])
        self.assertEqual(g.events, before)
        self.assertFalse(g.known())

    def test_invitation_opens_no_lock_and_cannot_follow_the_actor_elsewhere(self):
        cast = Cast(("soames", "要我把校样给您看看吗？", "提议"), initiative={"soames": "offer"})
        g = Game("students", ask=cast, strict=True)
        g.broker.tick = 1
        a = next(a for a in g.available() if a.key == "desk")
        g.inspect(a)
        g.invite_initiative(a)
        self.assertEqual(g.events[-1]["purpose"], "offer")
        self.assertNotIn("proofs.relocked", g.known())
        self.assertEqual(g.objects["proofs"]["state"], "locked")
        g.broker.tick = 2
        self.assertEqual(openings.hear(g, g.available())[1].key, "proofs")
        g.people["soames"].loc = "court"
        self.assertIsNone(openings.hear(g, g.available()))
        g.people["soames"].loc = "study"
        g.broker.tick = 3
        self.assertIsNone(openings.hear(g, g.available()))

    def test_private_inspection_cannot_trigger_a_volunteer(self):
        cast = Cast(initiative={"soames": "offer"})
        g = Game("students", ask=cast)
        g.broker.tick = 2
        g.emit("inspect", "holmes", "翻自己的笔记", {"holmes"})
        g.invite_initiative(Action("inspect", "private", "翻笔记"))
        self.assertFalse(cast.calls)

    def test_offer_with_no_matching_text_is_not_a_trigger(self):
        cast = Cast(("soames", "我还得去办件事。", "提议"), initiative={"soames": "offer"})
        g = Game("students", ask=cast)
        g.broker.tick = 1
        a = next(a for a in g.available() if a.key == "desk")
        g.inspect(a)
        g.invite_initiative(a)
        self.assertFalse(any(e.get("purpose") == "offer" for e in g.events))

    def test_menu_reveal_requires_explicit_click_and_never_changes_eligibility(self):
        g = Game("league")
        for key in ("hours", "notice", "cellar"):
            choose(g, key)
        self.assertTrue(any(a.kind == "solve" for a in g.available()))
        before = (g.turns, g.tick, g.known(), g.rev)
        menu = g.view()["choices"]
        self.assertNotIn("solve", [a["kind"] for a in menu])
        button = next(a for a in menu if a["id"].endswith("-theories"))
        g.step(button["id"])
        self.assertEqual((g.turns, g.tick, g.known(), g.rev - 1), before)
        self.assertTrue(any(a["kind"] == "solve" for a in g.view()["choices"]))
        self.assertFalse(g.done)
        choose(g, "wait")
        self.assertNotIn("solve", [a["kind"] for a in g.view()["choices"]])

    def test_duration_must_be_implied_by_one_selected_statement(self):
        s = "一连八个礼拜，我每天上午十点到，下午两点走。"
        extra = duration_facts([s])
        self.assertFalse(unsupported_quantity("四个钟头", str(extra)))
        self.assertTrue(unsupported_quantity("五个钟头", str(extra)))
        self.assertFalse(duration_facts(["上午十点到", "下午两点走"]))
        self.assertFalse(duration_facts(["上午十点半到，下午两点走。"]))
        self.assertFalse(duration_facts(["上午十点到，下午两点半走。"]))

    def test_realign_can_never_create_a_new_quote_or_a_new_token(self):
        calls = []
        def ask(prompt, packet, tag, **kw):
            calls.append(packet)
            return {"匹配": [{"命题": "m7", "原话": "1"}, {"命题": "m5", "原话": "0"},
                                {"命题": "m7", "原话": "原封不动引用我"}]}
        g = Game("league", ask=ask, strict=True)
        p = g.people["wilson"]
        line = "他爱摆弄相机，一拍完就往地窖里钻。"
        chosen = {"m7": p.personal["m7"]["text"]}
        self.assertEqual(p.realign(line, chosen), [("m7", line)])
        self.assertEqual(p.realign("我没说他拍完就往地窖里钻。", chosen), [])
        self.assertEqual(len(calls), 1)

    def test_conclusion_may_convert_an_explicit_audited_day_shift_only(self):
        words = "上午十点到下午两点，八个礼拜没落过一天。"
        rows = [Entry("E1", "证词", "威尔逊", words, "hours.shift")]
        extra = clock_equivalents(rows)
        self.assertFalse(unsupported_quantity("每天四小时（10至14点）", str(extra)))
        self.assertTrue(unsupported_quantity("每天五小时（10至15点）", str(extra)))
        self.assertFalse(clock_equivalents([Entry("E2", "原话", "福尔摩斯", words)]))
        self.assertFalse(clock_equivalents([Entry("E3", "证词", "威尔逊", "十点到两点。")]))

    def test_one_fresh_observation_can_trigger_review_without_showing_an_answer(self):
        seen = []
        def ask(prompt, packet, tag, **kw):
            seen.append(packet)
            return {"决断": False, "待核": "桌上的划痕往哪边去？"}
        g = Game("students", ask=ask)
        g.examine(g.book.parts("desk", "observe"))
        g.broker.tick = 40
        g.detective.inquiry.proposed = 39
        g.detective.inquiry.last_new = 39
        with patch.object(g, "supported", side_effect=AssertionError("answer accessed")):
            reflection.consider(g)
            reflection.consider(g)
        self.assertEqual(len(seen), 1)
        self.assertTrue(all(goal["label"] not in str(seen) for goal in g.outcomes))

    def test_claim_and_reader_verdict_cannot_override_world(self):
        calls = []
        def ask(prompt, packet, tag, **kw):
            calls.append((tag, packet))
            if ".holmes.reflect." in tag:
                return {"决断": True, "依据": ["0", "1"], "陈述": "我请人当场核实这件事。"}
            return {"匹配": "1", "有依据": True}
        g = Game("students", ask=ask)
        g.broker.tick = 18
        g.examine(g.book.parts("desk", "observe"))
        self.assertIsNone(reflection.consider(g))
        self.assertFalse(g.done)
        self.assertEqual(len(calls), 2)
        self.assertNotIn(g.outcomes[1]["label"], str(calls[0]))
        self.assertNotIn("correct", str(calls[1]))
        self.assertNotIn("requires", str(calls[1]))
        self.assertFalse(any("我请人" in e["text"] for e in g.story))

    def test_success_still_requires_action_and_two_distinct_citations(self):
        g = Game("students")
        for key in ("proofs", "desk", "bedroom", "mud", "study", "court", "field",
                    "track", "court", "first", "practice"):
            choose(g, key)
        self.assertTrue(metrics(g)["eligible"])
        self.assertFalse(g.solved)
        claim = "我请吉尔克里斯特解释钉鞋，割痕一路指向里间。"
        def ask(prompt, packet, tag, **kw):
            if ".holmes.reflect." in tag:
                return {"决断": True, "依据": ["0", "1"], "陈述": claim}
            if ".review.account." in tag:
                return {"可用": True, "存疑片段": []}
            return {"匹配": "1", "有依据": True}
        g.broker.client = ask
        g.broker.tick = 18
        a = reflection.consider(g)
        self.assertEqual(a.text, claim)
        self.assertFalse(g.done)
        g.execute(a)
        self.assertTrue(g.solved)
        self.assertEqual(g.events[-1]["text"], claim)

    def test_revised_explanation_must_preserve_action(self):
        g = Game("students")
        g.examine(g.book.parts("desk", "observe"))
        claim = "我请吉尔克里斯特解释钉鞋，割痕一路指向里间。"
        g.broker.client = lambda *a, **kw: {"决断": True, "依据": ["0", "1"], "陈述": claim}
        g.broker.tick = 18
        with patch.object(g, "supported", return_value=True), \
                patch.object(reflection, "classify", side_effect=["1", ""]) as reader, \
                patch.object(reflection, "check_account", return_value="我建议更换试题。"):
            self.assertIsNone(reflection.consider(g))
            self.assertEqual(reader.call_count, 2)
        self.assertFalse(g.done)

    def test_actor_may_refrain_even_when_eligible(self):
        g = Game("students", ask=lambda *a, **kw: {"决断": False, "待核": "桌边这点痕迹究竟有多深？"})
        g.broker.tick = 18
        g.examine(g.book.parts("desk", "observe"))
        with patch.object(g, "supported", side_effect=AssertionError("no answer access")):
            self.assertIsNone(reflection.consider(g))
        self.assertFalse(g.done or g.solved)
        self.assertNotIn("桌边这点痕迹", str(g.notes))
