"""Exercise the public player controls, including the moment a theft is still preventable."""
import unittest

from tests.legacy.play import PlayerGame


class LeaguePlay(unittest.TestCase):
    def say(self, game, line):
        before = len(game.view()["story"])
        game.step(text=line)
        return "\n".join(s["text"] for s in game.view()["story"][before:])

    def choose(self, game, phrase):
        matches = [o for o in game.view()["choices"] if phrase in o["label"]]
        self.assertEqual(len(matches), 1, (phrase, game.view()["choices"]))
        game.step(matches[0]["id"])

    def to_vault(self):
        game = PlayerGame("league")
        for line, place in (
            ("每天什么时候上班？为什么不许离开？", "baker"),
            ("那告示上究竟写的什么？", "baker"),
            ("你那个伙计，平常空下来做些什么？", "baker"),
            ("华生，咱们去科堡广场走走。", "square"),
            ("用手杖敲当铺门口的铺路石，听听底下是否中空", "square"),
            ("去当铺，敲门。", "shop"),
            ("请问，从这里去河岸街怎么走？", "shop"),
            ("低头看他的裤子膝盖", "shop"),
            ("退回广场", "square"),
            ("绕到当铺背后看看", "street"),
            ("看看当铺背后挨着什么建筑", "street"),
            ("去银行", "bank"),
            ("梅里韦瑟先生，您行里可有什么贵重的东西？", "bank"),
            ("带我去地库瞧瞧", "vault"),
        ):
            self.say(game, line)
            self.assertEqual(game.h.loc, place, line)
        self.assertTrue({"paving.solid_sound", "knees.trouser_wear", "row.frontages",
                         "slabs.hollow_sound"} <= game.known())
        self.assertFalse(game.view()["done"])
        return game

    def test_client_responds_before_newspaper_is_read(self):
        game = PlayerGame("league")
        answer = self.say(game, "威尔逊先生，您是怎么知道红发会的？")
        self.assertIn("斯波尔丁", answer)
        self.assertNotIn("您说的是哪一件事", answer)
        self.assertNotIn("ad.issue", game.known())
        before = game.known().copy()
        self.assertIn("太太", self.say(game, "威尔逊先生，家里还有谁？"))
        self.assertEqual(game.known(), before)

    def test_inspect_and_confirm_before_deploying(self):
        game = self.to_vault()
        known = game.known().copy()
        self.assertIn("放大镜", self.say(game, "仔细看看石板的接缝"))
        self.assertEqual(game.known(), known)
        self.say(game, "今晚派人守住银行地库")
        self.assertFalse(game.view()["done"])
        self.assertFalse(game.flags["arrested"])
        self.choose(game, "地库守夜")
        self.assertTrue(game.view()["done"])
        self.assertTrue(game.flags["arrested"])
        self.assertEqual(game.flags["gold"], "在库")

    def wait_for_intruder(self):
        game = self.to_vault()
        for _ in range(game.deadline + 1):
            if any("截住" in c["label"] for c in game.view()["choices"]):
                self.assertEqual(game.flags["gold"], "在库")
                self.assertFalse(game.flags["arrested"])
                return game
            if game.view()["done"] or game.flags["gold"] == "失窃":
                break
            self.say(game, "等")
        self.fail("An eyewitness had no opportunity to intervene in the vault")

    def test_witness_can_act_before_theft(self):
        game = self.wait_for_intruder()
        self.assertNotIn("文森特·斯波尔丁", game.view()["company"])
        self.choose(game, "截住")
        self.assertTrue(game.flags["arrested"])
        self.assertEqual(game.flags["gold"], "在库")
        self.assertTrue(game.flags["caught_clerk"])
        self.assertEqual(game.people["clerk"].loc, "vault")
        self.assertEqual(game.people["ross"].loc, "cellar")
        self.say(game, "结案")
        self.choose(game, "地库守夜")
        self.assertIn("约翰·克莱", game.story[-1]["text"])

    def test_witness_can_miss_their_chance(self):
        game = self.wait_for_intruder()
        self.say(game, "等")
        self.assertEqual(game.flags["gold"], "失窃")
        self.assertFalse(game.flags["arrested"])
