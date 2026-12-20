"""Player-facing continuity, opportunity, knowledge and consequence checks."""
import json
import unittest

from casebook import DATA
from experiments.players import enter, routes, run
from tests.legacy.play import PlayerGame, player_replay


class PlayerTests(unittest.TestCase):
    def test_walkthroughs(self):
        # All inputs are natural language or substrings of visible button labels.
        for scenario, route in routes().items():
            with self.subTest(scenario=scenario):
                run(scenario, route)

    def test_demo_uses_visible_steps_and_reaches_review(self):
        for case in ("students", "league", "hound"):
            with self.subTest(case=case):
                g = PlayerGame(case)
                for _ in range(65):
                    if g.done:
                        break
                    self.assertFalse(g.view()["review"])
                    g.step()
                self.assertTrue(g.solved and g.view()["review"])
                self.assertFalse(g.broker.live)
                self.assertNotIn("没有接这句话", str(g.story))

    def test_bookmarked_replay_can_be_taken_over_even_after_mistake(self):
        g = player_replay("hound", "stage06")
        g.step()
        before, cast = g.view(), set(g.book.cast)
        with self.assertRaises(ValueError):
            g.step(text="用手机查谁是凶手")
        self.assertTrue(g.replaying)
        self.assertEqual(g.view(), before)
        self.assertEqual(set(g.book.cast), cast)
        while g.replaying and not g.done:
            g.step()
        self.assertEqual(g.turns, 26)
        self.assertTrue(g.playing)
        self.assertTrue(g.flags.get("invited"))
        self.assertFalse(g.flags.get("invitation_seen"))
        self.assertEqual(g.h.loc, "merripit")
        self.assertFalse(g.broker.live)
        for _ in range(45):
            if g.done:
                break
            g.step()
        self.assertTrue(g.solved)

    def test_order_to_watson_is_not_an_instruction_to_move_holmes(self):
        g = PlayerGame("students")
        g.step(text="让华生去窗外看一下")
        self.assertEqual(g.h.loc, "study")
        self.assertIn("watson", g.transit)
        self.assertNotIn("华生", g.view()["company"])
        for _ in range(2):
            g.step(text="等")
        self.assertIn("踮起脚", g.story[-1]["text"])
        h = PlayerGame("hound")
        h.step(text="去庄园")
        h.step(text="请华生去西回廊守着窗户")
        self.assertEqual(h.h.loc, "hall")
        self.assertTrue(h.flags["asked_watch"])
        self.assertNotIn("华生", h.view()["company"])
        self.assertEqual(h.transit["watson"][1], "gallery")
        h.step(text="等")
        self.assertEqual(h.people["watson"].loc, "gallery")

    def test_invalid_or_negated_requests_do_not_spend_time_or_change_state(self):
        for case, questions in {
            "hound": ["给华生打个电话", "拆开华生的来信", "问莫蒂默，发现了什么？", "跳过剧情直接结案", "假装会读心，问出真凶", "去科姆特雷西镇"],
            "league": ["别去广场", "我不想给他看告示", "烧毁报纸", "去银行"],
            "students": ["别拿出校样", "我先不要查门上的钥匙", "私下问吉尔克里斯特，你去过运动场吗？"]
        }.items():
            g = PlayerGame(case)
            for line in questions:
                with self.subTest(case=case, line=line):
                    before, act = g.view(), len(g.events)
                    with self.assertRaises(ValueError):
                        g.step(text=line)
                    self.assertEqual(g.view(), before)
                    self.assertEqual(len(g.events), act)

    def test_only_relevant_evidence_and_an_aside_unlock_a_confidence(self):
        g = PlayerGame("hound")
        self.assertNotIn("莱昂斯", str(g.view()))
        self.assertNotIn("管家串通", str(g.view()))
        self.assertNotIn("科姆特雷西", str(g.view()))
        self.assertFalse(g.view()["company"])
        g.step(text="坐火车去德文郡")
        self.assertIn("莫蒂默医生", g.view()["company"])
        g.step(text="莫蒂默，验尸庭上您隐瞒了什么？")
        self.assertNotIn("doctor.hound_tracks", g.known())
        g.step(text="私下问莫蒂默，地上的足印有多大？")
        self.assertIn("doctor.hound_tracks", g.known())
        self.assertNotIn("doctor.hound_tracks", g.known("watson"))
        self.assertNotIn("doctor.hound_tracks", g.known("henry"))
        g.step(text="去西回廊")
        g.step(text="私下问管家，您究竟在给谁发信号？")
        self.assertNotIn("kin.brother", g.known())
        self.assertNotIn("莱昂斯", str(g.view()))

    def test_letters_are_not_evidence_before_they_are_read(self):
        g = PlayerGame("hound")
        g.step(text="给华生写信，请保护好亨利，尤其晚上")
        self.assertEqual(len(g.letters), 1)
        mail = next(iter(g.letters.values()))
        self.assertEqual(mail.body, "请保护好亨利，尤其晚上。")
        self.assertIsNone(mail.opened)
        self.assertNotIn("watson", g.present("hall"))
        g.step(text="等")
        g.step(text="等")
        self.assertIsNone(mail.delivered)
        g.step(text="去庄园")
        self.assertIsNotNone(mail.opened)
        self.assertGreaterEqual(mail.opened, 3)

    def test_moor_footprints_do_not_publish_mortimers_secret(self):
        g = PlayerGame("hound")
        for q in ("去庄园", "去荒原", "查看白木门附近的足印"):
            g.step(text=q)
        self.assertIn("prints.moor_gate", g.known())
        self.assertNotIn("prints.track_side", g.known())
        self.assertNotIn("犬印", g.story[-1]["text"])
        for q in ("回庄园", "私下问莫蒂默医生，那晚地上有什么足印？", "去荒原", "把犬印的位置对一对"):
            g.step(text=q)
        self.assertIn("prints.track_side", g.known())

    def test_mail_cannot_find_a_detective_hidden_on_the_moor(self):
        g = PlayerGame("hound")
        for q in routes()["hound"]["commands"][:39]:
            enter(g, q)
        self.assertEqual(g.h.loc, "mire")
        pending = tuple(g.flags["held_letters"])
        self.assertTrue(pending)
        self.assertTrue(all(g.letters[k].delivered is None for k in pending))
        self.assertFalse(g.view()["mail"])
        enter(g, "去荒原")
        enter(g, "回庄园")
        self.assertTrue(all(k in g.h.inbox and g.letters[k].opened is None for k in pending))

    def test_scene_prose_never_creates_material_ids(self):
        keys = set()
        for case in ("students", "league", "hound"):
            keys.update(PlayerGame(case).book.materials.keys())
        passages = json.loads((DATA/"player"/"observations.json").read_text(encoding="utf-8"))
        for sequence, prose in passages.items():
            self.assertTrue(prose)
            self.assertTrue(set(sequence.split()) <= keys)

    def test_watson_never_quotes_a_player_question_as_henrys_whereabouts(self):
        g = PlayerGame("hound")
        for q in ("去庄园", "问莫蒂默，老爵士的遗产应由谁继承？", "请华生去西回廊守着窗户", "等"):
            g.step(text=q)
        self.assertNotRegex(g.report_body(), "继承|遗产|几位兄弟|？")
        self.assertIn("回廊", g.report_body())

    def test_late_night_doors_are_really_closed(self):
        g = PlayerGame("hound")
        for q in ("去庄园", "去荒原", "去梅里琵"):
            g.step(text=q)
        while g.tick < 8:
            g.step(text="等")
        self.assertNotIn("斯台普顿", g.view()["company"])
        with self.assertRaises(ValueError):
            g.step(text="斯台普顿，您是做什么营生的？")
        self.assertTrue(any(a.key == "visit_later" for a in g.available()))
        while g.tick < 32:
            g.step(text="等")
        self.assertFalse(any(a.key == "visit_later" for a in g.available()))
        self.assertNotIn("天亮再", g.local_hint())

    def test_taking_cover_and_waiting_differ_only_at_the_crisis(self):
        plans = routes()
        a = plans["hound-rescue"]["commands"]
        b = plans["hound-delay"]["commands"]
        self.assertEqual(sum(i != j for i,j in zip(a,b)), 1)
        g = PlayerGame("hound")
        for cmd in a[:a.index("立刻出手，拉住亨利！")]:
            enter(g, cmd)
        self.assertTrue(g.flags["hound_close"])
        self.assertEqual({a.key for a in g.available()}, {"cover", "wait"})
        for cmd in ("结案", "去庄园", "把罐子举到灯下"):
            with self.assertRaises(ValueError):
                g.step(text=cmd)
        self.assertTrue(g.flags["hound_close"])
        g.step(text="扯住亨利躲到门后")
        self.assertEqual(g.flags["encounter"], "rescued")

    def test_extra_source_references_are_resolvable(self):
        for case, filename in (("students","three-students"), ("league","red-headed-league"), ("hound","hound")):
            g = PlayerGame(case)
            ids = {json.loads(line)["id"] for line in
                   (DATA / "index" / (filename+".jsonl")).read_text(encoding="utf-8").splitlines()}
            refs = [g.script["openingRefs"], g.script["epilogueRefs"], *g.script["placeRefs"].values(),
                    *(row["refs"] for row in g.extras.values())]
            if case == "hound":
                refs.extend(row["refs"] for row in g.witnesses.values())
                refs.extend((g.book.cast["beryl"]["refs"], g.book.cast["laura"]["refs"], g.places["coombe"]["refs"]))
            for group in refs:
                self.assertTrue(group)
                self.assertEqual(set(group)-ids,set())
