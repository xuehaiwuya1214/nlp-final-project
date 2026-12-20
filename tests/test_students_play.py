"""Player-level cases for The Three Students. No paid model or recorded replies."""
import json
import unittest

from casebook import DATA, CaseBook, read_json


class StudentDataTests(unittest.TestCase):
    def test_background_is_local_and_traceable(self):
        case = CaseBook("students")
        player = read_json(DATA / "player" / "students.json")
        paragraphs = {json.loads(line)["id"] for line in
                      (DATA / "index" / "three-students.jsonl").read_text(encoding="utf-8").splitlines()}
        self.assertEqual(len(player["opening"]), 3)
        self.assertEqual(set(player["epilogues"]), {"spikes", "gloves", "wrong"})
        self.assertLessEqual(set(player["places"]), set(case.zones))
        self.assertEqual(set(player["places"]), set(player["placeRefs"]))
        keys = set(case.tools) | set(case.zones) | {"deduce." + k for k in case.world["requires"]}
        self.assertLessEqual(set(player["labels"]) | set(player["aliases"]), keys)
        self.assertEqual(len(player["extras"]), len({row["id"] for row in player["extras"]}))
        for row in player["extras"]:
            self.assertIn(row["loc"], case.zones)
            if "who" in row:
                self.assertIn(row["who"], case.cast)
            self.assertLessEqual(set(row.get("requires", [])), set(case.materials))
            self.assertTrue(row["aliases"])
            self.assertNotIn(row["id"], keys)
            self.assertNotRegex(row["text"], "手套|偷看|退考申请")
        for refs in [player["openingRefs"], player["epilogueRefs"], *player["placeRefs"].values(),
                     *(row["refs"] for row in player["extras"])]:
            self.assertTrue(refs)
            self.assertLessEqual(set(refs), paragraphs)


class StudentPlayerTests(unittest.TestCase):
    def setUp(self):
        from tests.legacy.play import PlayerGame
        self.game = PlayerGame("students")

    def say(self, text):
        before = len(self.game.story)
        self.game.step(text=text)
        return "\n".join(r["text"] for r in self.game.story[before:])

    def click(self, contains):
        buttons = [c for c in self.game.view()["choices"] if contains in c["label"]]
        self.assertEqual(len(buttons), 1, (contains, buttons))
        self.game.step(buttons[0]["id"])

    def test_key_owner_is_not_an_interview_with_the_servant(self):
        start = str(self.game.view()["story"])
        self.assertIn("来找您之前", start)
        self.assertIn("班尼斯特", start)
        self.assertNotRegex(start, "手套|钉鞋|吉尔克里斯特")
        reply = self.say("苏姆斯先生，门上那把钥匙是谁的？")
        self.assertIn("班尼斯特", reply)
        self.assertIn("两把", reply)
        place = self.say("我问苏姆斯，您的仆人在哪儿？")
        self.assertIn("石院", place)
        self.assertNotIn("我问苏姆斯", place)
        self.assertNotIn("key.forgot_key", self.game.known())
        self.assertNotIn("gloves.private_meeting", self.game.known())
        self.assertEqual(self.game.h.loc, "study")

    def test_soames_distinguishes_his_opinion_from_direct_observation(self):
        self.click("楼上三名考生")
        self.assertIn("roster.three_candidates", self.game.known())
        reply = self.say("苏姆斯先生，三位考生平日为人如何？")
        for keyword in ("赛马", "希腊文", "麦克拉伦"):
            self.assertIn(keyword, reply)
        self.assertNotIn("practice.shown_spikes", self.game.known())
        self.assertFalse(self.game.done)

    def test_pencil_options_are_distinct_and_negative_evidence_is_possible(self):
        self.say("检查窗下的小桌")
        labels = [c["label"] for c in self.game.view()["choices"]]
        self.assertEqual(len(labels), len(set(labels)))
        self.assertTrue(any("笔杆" in s for s in labels))
        self.assertTrue(any("刀口" in s for s in labels))
        marks = self.say("把小桌侧向灯光，看看是否有压痕")
        self.assertIn("半个字", marks)
        self.assertNotIn("pencil.unusual_width", self.game.known())
        self.assertNotIn("pencil.blunt_edge", self.game.known())

    def test_accusation_without_evidence_does_not_elicit_a_confession(self):
        self.say("去石院")
        self.say("去一楼")
        line = self.say("私下问吉尔克里斯特，试卷是你偷看的吗？")
        self.assertIn("凭据", line)
        self.assertFalse(self.game.flags.get("confessed"))
        self.assertNotIn("gloves.private_meeting", self.game.known())
        self.assertFalse(self.game.solved)

    def test_witness_is_not_forced_to_show_shoes_by_a_negative_command(self):
        self.say("去石院")
        self.say("去一楼")
        self.say("吉尔克里斯特，你先不用把运动鞋给我看。")
        self.assertNotIn("practice.shown_spikes", self.game.known())
        self.say("吉尔克里斯特，你下午去哪儿了？")
        self.assertNotIn("practice.shown_spikes", self.game.known())
        self.say("好，给我看看")
        self.assertIn("practice.shown_spikes", self.game.known())

    def test_bannister_protects_the_student_until_questioned_in_confidence(self):
        g = self.game
        self.click("当时坐在哪")
        self.click("发现校样")
        self.click("红皮")
        self.say("去卧室")
        self.assertEqual(g.h.loc, "bedroom")
        self.say("掀开衣帘，看看后面有没有人")
        self.assertIn("mud.floor_clay", g.known())
        self.say("回书房")
        self.say("去石院")
        self.assertEqual(g.h.loc, "court")
        self.say("班尼斯特，你为何忘了拔钥匙？")
        self.say("你为何偏挑窗边的椅子？")
        self.assertIn("key.forgot_key", g.known())
        reply = self.say("主人走后见到谁？")
        self.assertNotIn("手套", reply)
        self.assertNotIn("gloves.private_meeting", g.known())
        self.assertNotIn("gloves.hide_gloves", g.known())
        self.say("去楼上第一间")
        self.click("练的什么")
        self.assertIn("practice.shown_spikes", g.known())
        self.say("回到石院")
        self.say("私下问班尼斯特，锁门前见到了谁？")
        self.assertIn("gloves.private_meeting", g.known())
        self.assertIn("gloves.hide_gloves", g.known())
        self.assertFalse(g.done)
        self.assertFalse(any(c["kind"] == "solve" for c in g.view()["choices"]))
        self.click("展开可提交")
        self.click("说明手套")
        self.assertTrue(g.solved)
        self.assertIn("试题是我偷看的", str(g.story))
