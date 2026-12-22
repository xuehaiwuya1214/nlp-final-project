import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from agents import Bid, Decision, Floor, verified_spans
from casebook import CASES, CaseBook, Ledger
from engine import Game
from model import ACTOR, BudgetError, reserve, totals


def choose(game, key):
    for i, action in enumerate(game.available()):
        if action.key == key:
            return game.step(game.mask(i))
    raise AssertionError(f"{key} unavailable: {game.view()['choices']}")


def shop():
    g = Game("league")
    for k in ("square", "shop"):
        choose(g, k)
    return g


class Boundaries(unittest.TestCase):
    def test_cold_visibility_and_privacy(self):
        for case in CASES:
            b = CaseBook(case)
            self.assertEqual(len(b.cold_start()), 3)
            for person in b.cast:
                view = b.actor_view(person)
                self.assertNotIn("refs", str(view))
                self.assertNotIn("outcomes", str(view))
                self.assertTrue(
                    all(b.materials[token]["holder"] == person for token in b.local[person].values())
                )
                self.assertEqual(len(b.cold_start(person)), sum(person in x["heard"] for x in b.opening))
                view["background"].clear()
                self.assertTrue(b.actor_view(person)["background"])
        g = Game("league")
        self.assertFalse(g.people["ross"].opening)
        self.assertNotIn("地道", json.dumps(g.view(), ensure_ascii=False))
        self.assertFalse(g.h.ledger.entries)
        self.assertIsNot(g.h, g.people["watson"])

    def test_utterance_is_not_truth(self):
        g = Game("league")
        g.speak("holmes", "你们的地窖里有暗道吗？", target="wilson")
        self.assertFalse(g.known())
        g.speak("wilson", "我每天十点到，两点走。", spans=[("m1", "每天十点到，两点走")])
        self.assertEqual(g.known(), {"hours.shift"})
        self.assertFalse(g.known("ross"))
        self.assertNotIn("hours.no_leave", g.known())
        with self.assertRaises(ValueError):
            g.speak("wilson", "不记得了。", spans=[("m2", "一回")])
        self.assertEqual(g.known(), {"hours.shift"})

    def test_negation_and_exact_span(self):
        cited = [{"编号": "m1", "片段": "见过他"}]
        self.assertEqual(verified_spans("我否认见过他", cited, {"m1": "我见过他"}), [])
        self.assertEqual(verified_spans("见过他", cited, {"m2": "我见过他"}), [])
        self.assertEqual(verified_spans("我见过他", cited, {"m1": "我见过他"}), [("m1", "见过他")])

    def test_new_information_does_not_overwrite(self):
        g = Game("league")
        p = g.people["watson"]
        for line, stance in (("正门有人守", "采信"), ("正门没有人守", "存疑")):
            g.speak("holmes", line)
            p.adopt(Decision("wait", idea=line, basis=p.obs[-1].id, stance=stance), g.tick)
            g.advance(1)
        self.assertEqual([b.stance for b in p.beliefs], ["采信", "存疑"])
        self.assertEqual(p.beliefs[1].revises, 0)
        self.assertEqual(len(p.ledger.entries), 2)
        self.assertEqual(g.flags["protection"], "未布置")

    def test_opposite_disclosures_change_only_listener(self):
        a, b = Game("students"), Game("students")
        for g in (a, b):
            choose(g, "bedroom")
        choose(a, "mud")
        choose(b, "casement")
        for g in (a, b):
            choose(g, "study")
            choose(g, "court")

        def local(g):
            return g.people["bannister"].view(g.scene("bannister"))

        self.assertEqual(local(a), local(b))
        a.speak("holmes", "我在卧室找到了泥。", target="bannister")
        self.assertNotEqual(local(a), local(b))
        self.assertNotIn("gloves.hide_gloves", a.known())

    def test_inference_is_personal(self):
        b = CaseBook("hound")
        ledger = Ledger(b, "holmes")
        needed = b.world["requires"]["scent.matching_pair"]
        for k in needed:
            ledger.witness("e", k, {"holmes"} if k != needed[-1] else {"watson"}, "observe")
        self.assertFalse(ledger.can_compare("scent.matching_pair"))
        ledger.witness("e", needed[-1], {"holmes"}, "observe")
        self.assertTrue(ledger.can_compare("scent.matching_pair"))

    def test_floor_after_interrupt_and_expiry(self):
        f = Floor()
        here = {"holmes", "clerk", "watson"}
        f.ask("clerk", 0, "Q1")
        f.submit(f.unanswered["Q1"])
        f.submit(Bid("watson", "warn", "holmes", 0, 1))
        self.assertEqual(f.pick(here, 0, urgent={"watson"}).who, "watson")
        self.assertIn("Q1", f.unanswered)
        q = f.pick(here, 1)
        self.assertEqual(q.who, "clerk")
        f.close(q)
        self.assertFalse(f.unanswered)
        f.ask("clerk", 1, "Q2")
        f.valid({"watson", "holmes"}, 1)
        self.assertFalse(f.unanswered)


class Dynamics(unittest.TestCase):
    def test_mutation_persists_without_remote_knowledge(self):
        g = Game("students")
        g.step("", "把纸条夹在门缝里")
        self.assertNotIn("mark", g.objects["study_door"])
        choose(g, "close")
        choose(g, "seal")
        self.assertEqual(g.objects["study_door"]["mark"], "intact")
        choose(g, "bedroom")
        g.door("open", "soames")
        self.assertNotIn("掉了下来", str(g.view()))
        self.assertEqual(g.objects["paper"]["state"], "fallen")
        choose(g, "study")
        choose(g, "check")
        self.assertIn("看不出是谁", str(g.view()["story"][-1]))
        self.assertNotIn("掉了下来", str(g.view()["story"]))

    def test_temporary_witness(self):
        g = Game("league")
        choose(g, "square")
        choose(g, "V1")
        choose(g, "shop")
        g.advance(4)
        self.assertTrue(g.h.inbox)
        self.assertFalse(any("离开了" in o.text for o in g.h.obs if o.channel == "拆信"))
        choose(g, next(iter(g.h.inbox)))
        self.assertIn("离开了", str(g.notes))
        self.assertNotIn("V1", {a.key for a in g.available()})

    def test_open_warning_private_denial_paraphrase(self):
        for msg, alert in (
            ("我说，今晚守正门。", True),
            ("低声说，华生，今晚守正门。", False),
            ("我说，今晚正门没人守。", False),
            ("我说，警员会在门外把守。", True),
        ):
            with self.subTest(msg):
                g = shop()
                g.step("", msg)
                self.assertEqual(bool(g.letters), alert)
                self.assertEqual(g.flags["protection"], "未布置")
                if "低声" in msg:
                    self.assertNotIn("守正门", str(g.people["clerk"].obs))
                    self.assertIn("守正门", str(g.people["watson"].obs))
                g.advance(22)
                self.assertEqual(g.flags["gold"], "在库" if alert else "失窃")
                self.assertFalse(g.flags["arrested"])

    def test_unread_mail_and_in_flight_effect(self):
        g = Game("league")
        key = g.send("clerk", "ross", "今晚守正门。", delay=1)
        g.people["clerk"].adopt(Decision("work"), 0)
        g.tick += 1
        g.deliver(key)
        self.assertEqual(g.letters[key].delivered, 1)
        self.assertIsNone(g.letters[key].opened)
        self.assertNotIn("守正门", str(g.people["ross"].obs))
        g.resolve_wakes()
        self.assertEqual(g.letters[key].opened, 1)
        self.assertIn("守正门", str(g.people["ross"].obs))
        self.assertEqual(g.flags["risk"], "待定")
        g.advance(1)
        self.assertEqual(g.flags["risk"], "暂缓")
        g.advance(21)
        self.assertTrue(any(e["kind"] == "cancel" and e["who"] == "ross" for e in g.events))
        self.assertEqual(g.flags["gold"], "在库")

    def test_late_message_cannot_erase_departure(self):
        g = Game("league")
        key = g.send("clerk", "ross", "今晚守正门。", delay=23)
        g.advance(22)
        self.assertIn("ross", g.transit)
        g.advance(3)
        self.assertEqual(g.flags["gold"], "失窃")
        self.assertTrue(g.letters[key].opened >= 23)

    def test_carry_warning_and_travel(self):
        g = Game("hound")
        choose(g, "london")
        choose(g, "warning")
        choose(g, "article")
        self.assertIn("article", g.topics())
        choose(g, "station")
        g.move("holmes", "hall", 3)
        self.assertNotIn("holmes", g.present("station"))
        self.assertNotIn("holmes", g.present("hall"))
        g.advance(2)
        self.assertIn("holmes", g.transit)
        g.advance(1)
        self.assertEqual(g.h.loc, "hall")

    def test_remote_observation_and_read(self):
        g = Game("hound")
        letter = g.send("watson", "holmes", "刚才见一盏奇异的蓝灯。")
        g.advance(2)
        self.assertIn(letter, g.h.inbox)
        self.assertNotIn("蓝灯", str(g.view()))
        self.assertNotIn("蓝灯", str(g.h.view(g.scene())))
        choose(g, letter)
        self.assertIn("蓝灯", str(g.notes))
        self.assertNotIn("signal", g.topics())
        with self.assertRaises(ValueError):
            g.read("holmes", letter)

    def test_signals_need_matching_conditions(self):
        g = Game("hound")
        g.people["holmes"].loc = "gallery"
        g.raise_lamp()
        self.assertFalse(g.known())
        g.tick = 5
        g.flags["watched"].add("holmes")
        g.raise_lamp()
        self.assertEqual(g.known(), {"signal.raised_candle"})
        g.flags["obscured"] = True
        g.lamp_reply()
        self.assertNotIn("signal.answer_light", g.known())
        g.flags["obscured"] = False
        g.lamp_reply()
        self.assertIn("signal.mirrored_motion", g.known())
        self.assertFalse(g.known("watson"))

    def test_deadline_and_masked_options(self):
        for case in CASES:
            g = Game(case)
            options = g.view()["choices"]
            self.assertTrue(all(set(a) == {"id", "kind", "label"} for a in options))
            self.assertNotIn("solve", {a["kind"] for a in options})
            g.step("hint")
            g.step("", "我怀疑有人说谎")
            self.assertEqual(g.tick, 0)
            with self.assertRaises(ValueError):
                g.step(options[0]["id"])
            for _ in range(g.deadline):
                choose(g, "wait")
            self.assertTrue(g.done)
            self.assertFalse(g.available())
            self.assertIsNone(g.solved)

    def test_full_offline_campaign(self):
        for case in CASES:
            g = Game(case)
            for _ in range(40):
                if g.done:
                    break
                g.step()
            self.assertTrue(g.done)
            self.assertTrue(g.solved, case)
            self.assertTrue(g.view()["review"])
            self.assertLessEqual(sum(e["kind"] == "withdraw" for e in g.events), 1)

    def test_ledger_cap(self):
        with TemporaryDirectory() as d:
            path = Path(d) / "unit.sqlite"
            reserve(path, "one", ACTOR, 0.6, 1)
            with self.assertRaises(BudgetError):
                reserve(path, "two", ACTOR, 0.5, 1)
            self.assertEqual(totals(path)["reserved_cny"], 0.6)
