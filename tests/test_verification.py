"""Evidence and permission checks during replay and handoff."""

import unittest

from agents import Decision, supports_attribution
from direction import Action
from engine import KERNELS, Game, open_replay
from tests.test_exchange import Cast, speeches


class Verification(unittest.TestCase):
    def test_described_shoes_still_require_a_display_after_takeover(self):
        g = open_replay("students", "trial10")
        while g.replaying:
            g.step()
        self.assertTrue({"practice.training", "practice.carried_shoes"} <= g.known())
        self.assertNotIn("practice.shown_spikes", g.known())
        self.assertFalse(g.supported({"requires": ["practice"]}))
        i = next(i for i, a in enumerate(g.available()) if a.key == "practice")
        g.step(g.mask(i))
        self.assertIn("practice.shown_spikes", g.known())
        self.assertTrue(g.supported({"requires": ["practice"]}))
        self.assertNotIn("practice", [a.key for a in g.available()])

    def test_invalid_detective_choice_repeats_only_the_current_options(self):
        calls = []

        def ask(prompt, packet, tag, **kw):
            calls.append((packet, kw["temp"]))
            return {"选": "9" if len(calls) == 1 else "0"}

        g = Game("students", ask=ask, strict=True)
        d = g.h.decide(g.scene(), "走哪条路？", {"0": "回到院子"}, Decision("0"), kind="detective")
        self.assertEqual(d.verb, "0")
        self.assertEqual(len(calls), 2)
        self.assertNotIn("本次有效操作", calls[0][0])
        self.assertEqual(calls[1][0]["本次有效操作"], {"0": "回到院子"})
        self.assertLess(calls[1][1], calls[0][1])
        self.assertEqual(g.turns, 0)

    def test_named_third_listener_cannot_consent_for_original_witness(self):
        cast = Cast(
            ("soames", "我先问一件事——华生医生，您能作保吗？", "反问"),
            ("watson", "我可以担保。", "收束"),
            decisions={"watson": {"同意": True}},
        )
        g = Game("students", ask=cast, strict=True)
        g.converse(Action("ask", "proofs", "查校样", "soames", "请取出校样让我看看。"))
        self.assertEqual(
            [(e["who"], e["target"]) for e in speeches(g)],
            [("holmes", "soames"), ("soames", "watson"), ("watson", "soames")],
        )
        self.assertFalse(any(e["kind"] == "display" for e in g.events))
        self.assertNotIn("proofs.relocked", g.known())

    def test_private_exchange_does_not_invite_a_named_third_party(self):
        cast = Cast(("soames", "华生医生，您能作保吗？", "反问"))
        g = Game("students", ask=cast, strict=True)
        g.player_turn = True
        g.converse(Action("say", "say", "询问", "soames", "您愿意解释一下吗？", True))
        self.assertTrue(all(e["to"] == ["holmes", "soames"] for e in speeches(g)))
        self.assertFalse(g.people["watson"].obs)

    def test_historical_generation_modes_respect_player_whispers(self):
        for kernel, version in KERNELS.items():
            with self.subTest(kernel=kernel):
                cast = Cast(("watson", "明白了。", "收束"))
                g = Game("students", ask=cast, kernel=kernel)
                g.step(text="低声说，华生，苏姆斯的话未必可靠。")
                self.assertEqual(g.broker.schema, version)
                self.assertEqual(speeches(g)[0]["to"], ["holmes", "watson"])
                self.assertNotIn("未必可靠", str(g.people["soames"].obs))

    def test_whisper_keeps_actual_recipient_and_excludes_subject(self):
        msg = "低声说，华生，我怀疑苏姆斯在隐瞒，先不要告诉他。"
        for live in (False, True):
            g = Game("students", ask=Cast(("watson", "明白了。", "收束")) if live else None)
            g.step(text=msg)
            first = speeches(g)[0]
            self.assertEqual(first["to"], ["holmes", "watson"])
            self.assertIn("隐瞒", str(g.people["watson"].obs))
            self.assertNotIn("隐瞒", str(g.people["soames"].obs))

    def test_ambiguous_private_instruction_performs_nothing(self):
        for text in ("低声说，华生和苏姆斯，先把门关上。", "悄悄说，苏姆斯是不是关门了？"):
            g = Game("students")
            with self.assertRaises(ValueError):
                g.step(text=text)
            self.assertEqual(g.objects["study_door"]["state"], "open")
            self.assertFalse(g.turns or speeches(g))

    def test_explicit_confidentiality_in_dialogue(self):
        g = Game("students")
        g.step(text="我说，华生，这话只说给你听，我怀疑苏姆斯。")
        self.assertEqual(speeches(g)[0]["to"], ["holmes", "watson"])
        self.assertNotIn("只说给你听", str(g.people["soames"].obs))

    def test_model_cannot_overrule_recipient(self):
        for op in ("say", "0", "close"):
            g = Game(
                "students", ask=lambda *a, **k: {"操作": op, "对象": "soames", "原话": "关门了吗？"}
            )
            self.assertIsNone(g.parse("我小声问华生，苏姆斯关门了吗？", g.available()))

    def test_quoted_door_action_goes_to_witness_not_world(self):
        g = Game("students")
        g.step(text="我问苏姆斯：你几点关门？")
        self.assertEqual(g.objects["study_door"]["state"], "open")
        self.assertEqual(speeches(g)[0]["target"], "soames")
        self.assertEqual(speeches(g)[0]["text"], "你几点关门？")

    def test_refusal_is_not_admission_even_when_judge_accepts(self):
        def approve(*args, **kwargs):
            return {"越界": False, "证词": [], "转述依据": "r1", "原句": "我下午的事"}

        g = Game("students", ask=approve)
        g.h.see("14:00", "麦克拉伦", "原话", "我下午的事，不跟门外人交代。")
        issue, spans = g.h.check_speech(g.scene(), "", "他承认下午在屋里。", "", [])
        self.assertTrue(issue)
        self.assertFalse(spans)
        row = dict(id="r1", source="麦克拉伦", channel="原话", text="我下午一直在屋里。")
        claim = {"转述依据": "r1", "原句": "我下午一直在屋里"}
        self.assertTrue(supports_attribution([row], claim, "福尔摩斯"))
        for changed in (
            {"id": "r2"},
            {"channel": "收到信封"},
            {"source": "福尔摩斯"},
            {"text": "我下午一直在屋里？"},
        ):
            self.assertFalse(supports_attribution([{**row, **changed}], claim, "福尔摩斯"))

    def test_audit_retrieves_relevant_opened_letter_by_proposed_claim(self):
        cast = Cast()
        g = Game("hound", ask=cast)
        g.h.see("14:00", "华生", "拆信", "华生提到庄园西回廊的烛光。")
        for i in range(25):
            g.h.see("15:00", "现场", "目击", str(i))
        g.h.see("16:00", "华生", "收到信封", "另有一封来信。")
        g.h.check_speech(g.scene(), "什么？", "西回廊的烛光。", "", [])
        sources = cast.calls["holmes.audit"][0]["亲历"]
        self.assertTrue(any(r["id"] == "r1" for r in sources))
        self.assertFalse(any(r["channel"] == "收到信封" for r in sources))

    def test_withheld_initiative_never_becomes_a_stock_reply(self):
        cast = Cast(("watson", "我见过那座金库。", "作答"), ("watson", "正是那座金库。", "作答"))
        g = Game("students", ask=cast, strict=True)
        g.initiate("watson", "holmes", Decision("ask"), "询问")
        self.assertFalse(speeches(g))
        self.assertTrue(any(e["kind"] == "withheld" for e in g.events))

    def test_watson_can_consult_after_opening_once(self):
        cast = Cast(
            ("watson", "您当时在场吗？", "追问"),
            ("henry", "我不在。", "收束"),
            initiative={"watson": "henry"},
        )
        g = Game("hound", ask=cast, strict=True)
        g.tasks.clear()
        uid = g.send("holmes", "watson", "请核实一件事。", 1)
        g.tick = 1
        g.deliver(uid)
        self.assertFalse(any(t.data.get("consult") for t in g.tasks))
        g.dispatch("watson", Decision("read"))
        (task,) = [t for t in g.tasks if t.data.get("consult")]
        g.complete(task.kind, task.who, task.data)
        self.assertEqual([e["who"] for e in speeches(g)], ["watson", "henry"])
        self.assertNotIn("我不在", str(g.h.obs))

    def test_broken_narration_is_suppressed(self):
        g = Game("hound", ask=lambda *a, **kw: {"旁白": "拇指按在", "荒原": "二字上。"})
        self.assertFalse(g.director.frame(g.scene(), [{"text": "他读了信。"}], []))

    def test_lights_question_does_not_grant_plan(self):
        g = Game("hound")
        for line in ("电灯是什么？", "我要在车道装电灯吗？", "他打算在车道装电灯。"):
            g.speak("henry", line, target="watson")
        self.assertNotIn("plans.drive_lights", g.known("watson"))
        g.speak("henry", "我打算给车道装一排电灯。", target="watson")
        self.assertIn("plans.drive_lights", g.known("watson"))

    def test_frontier_memory_only_uses_seen_exits(self):
        d = Game("students").detective
        step = lambda place: Action("move", place, "去" + place)
        self.assertEqual(d.frontiers("甲", [step("乙"), step("丙")]), ["甲 → 乙", "甲 → 丙"])
        self.assertEqual(d.frontiers("乙", [step("甲")]), ["乙 → 甲 → 丙"])
        self.assertEqual(d.frontiers("丙", [step("甲")]), [])
