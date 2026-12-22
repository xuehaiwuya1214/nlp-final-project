"""Exercise the live scheduling contracts with controlled provider responses."""

from collections import defaultdict, deque
import unittest

from agents import Decision
from direction import Opportunity
from live import LiveGame


class Provider:
    def __init__(self, answers):
        self.answers = {name: deque(rows) for name, rows in answers.items()}
        self.requests = defaultdict(list)

    def __call__(self, prompt, packet, tag, **kwargs):
        name = tag.split("/")[-2].split(".", 1)[1].rsplit(".", 1)[0]
        self.requests[name].append(packet)
        if self.answers.get(name):
            return self.answers[name].popleft()
        if name.endswith(".initiative"):
            return {"选": "quiet"}
        if name.endswith(".dispatch") and "wait" in packet["可选"]:
            return {"选": "wait"}
        raise AssertionError(f"Unexpected request: {name}")


def setup(case, answers):
    provider = Provider(answers)
    game = LiveGame(case, ask=provider)
    game.tasks.clear()  # Isolate the jobs under test from unrelated case events.
    for who, (_, dest, _) in list(game.transit.items()):
        game.people[who].loc = dest
        game.transit.pop(who)
    game.broker.tick = 1
    return game, provider


class LiveScheduleTests(unittest.TestCase):
    def test_wait_until_dawn_interrupted_by_real_mail(self):
        for interrupt in (False, True):
            g, model = setup("hound", {})
            g.tick, g.minute_offset = 12, 30  # 02:30
            if interrupt:
                g.broker.output["1.watson.letter.1"] = {"正文": "我已到达庄园。"}
                g.send("watson", "holmes", "我已到达庄园。", delay=2)
            g.step("", "等到天亮")
            self.assertEqual(g.turns, 1)
            self.assertEqual(g.clock(), "翌日 04:00" if interrupt else "翌日 07:00")
            self.assertEqual(any(a.key == "wait_light" for a in g.available()), interrupt)
            self.assertEqual(any(e["kind"] == "deliver" for e in g.events), interrupt)
            self.assertFalse(model.requests)

    def test_measurement_is_private_until_watson_reports(self):
        quote = "我踮起脚来，才看得见那张桌面。"
        for action in ("report", "wait"):
            g, model = setup(
                "students",
                {
                    "watson.dispatch": [{"选": action}],
                    "watson.speak": [{"原话": quote}],
                    "watson.audit": [{"越界": False, "证词": []}],
                },
            )
            g.people["watson"].loc = "court"
            g.complete("measure", "watson", {})
            g.advance(1)
            self.assertIn("踮脚", str(model.requests["watson.dispatch"]))
            speeches = [e for e in g.events if e["kind"] == "speech"]
            self.assertEqual([e["text"] for e in speeches], [quote] if action == "report" else [])
            if speeches:
                self.assertEqual(g.broker.output[speeches[0]["source_call"]]["原话"], quote)
            else:
                self.assertNotIn("watson.speak", model.requests)
                self.assertFalse(g.letters)

    def test_distant_report_travels_by_mail(self):
        text = "我试过了，须踮脚才能望见桌面。"
        g, _ = setup(
            "students", {"watson.dispatch": [{"选": "report"}], "watson.letter": [{"正文": text}]}
        )
        g.h.loc = "bedroom"
        g.people["watson"].loc = "court"
        g.complete("measure", "watson", {})
        g.advance(1)
        self.assertEqual(g.letters["L1"].body, text)
        self.assertNotIn(text, str(g.h.obs))
        g.advance(2)
        self.assertNotIn(text, str(g.h.obs))
        self.assertEqual(g.read("holmes", "L1"), text)
        send = next(e for e in g.events if e["kind"] == "send")
        self.assertEqual(g.broker.output[send["source_call"]]["正文"], text)

    def test_invalid_letter_never_replaced_by_a_script(self):
        for second in ("我担心猎犬。", "我打算放弃这次考试。"):
            g, model = setup(
                "students", {"gilchrist.letter": [{"正文": "我看到了猎犬。"}, {"正文": second}]}
            )
            g.dispatch("gilchrist", Decision("withdraw"))
            self.assertEqual(len(model.requests["gilchrist.letter"]), 2)
            if "猎犬" in second:
                self.assertFalse(g.letters)
                self.assertFalse(g.tasks)
                self.assertEqual(g.people["gilchrist"].plan.version, 0)
            else:
                self.assertEqual(g.letters["L1"].body, second)

    def test_visitor_can_report_or_decline_without_receiving_the_case(self):
        for remote, approve, answer in (
            (True, True, "我只瞧见华生走了。"),
            (False, True, "我只瞧见华生走了。"),
            (True, False, "还有一位太太从门边过去。"),
            (False, False, ""),
        ):
            kind, field = ("letter", "正文") if remote else ("speak", "原话")
            key = "visitor.V1." + kind
            g, model = setup(
                "students", {key: [{field: answer}], "visitor.V1.audit": [{"通过": approve}]}
            )
            g.h.loc = "study" if remote else "court"
            g.opportunities["V1"] = Opportunity(
                "V1", "court", "留意", "校工", "", 1, True, [(0, "华生离开了。")]
            )
            g.expire("V1")
            self.assertEqual(model.requests[key][0]["留意期间亲眼所见的来往"], ["华生离开了。"])
            self.assertNotIn("校样", str(model.requests[key]))
            report = [e for e in g.events if e["kind"] == "report"]
            self.assertEqual(bool(report), approve)
            self.assertEqual(bool(g.letters), approve and remote)
            self.assertEqual(any(e["kind"] == "temp_speech" for e in g.events), approve and not remote)
            if approve:
                self.assertEqual(g.broker.output[report[0]["source_call"]][field], answer)

    def test_ross_reassesses_if_he_sees_a_bystander(self):
        for choice in ("retreat", "take"):
            g, _ = setup("league", {"ross.dispatch": [{"选": choice}]})
            g.h.loc = "vault"
            g.breach()
            self.assertEqual(g.flags["gold"] == "失窃", choice == "take")
            self.assertEqual(g.people["ross"].loc, "vault" if choice == "take" else "cellar")

    def test_second_dusk_creates_another_decision_not_a_scripted_signal(self):
        for choice in ("signal", "wait"):
            g, model = setup("hound", {"barrymore.dispatch": [{"选": "wait"}, {"选": choice}]})
            g.h.loc = "gallery"
            g.schedule(4, "wake", "barrymore", task="日落了。")
            g.advance(28)
            self.assertEqual(len(model.requests["barrymore.dispatch"]), 2)
            self.assertEqual(g.objects["candle"]["state"] == "lit", choice == "signal")
            self.assertEqual("signal.raised_candle" in g.known(), choice == "signal")
            self.assertNotIn("signal.answer_light", g.known())
            self.assertEqual(any(a.key == "signal" for a in g.available()), choice == "signal")

    def test_henry_and_watson_decide_independently_after_opening_the_invitation(self):
        for henry, watson in (("stay", "escort"), ("out", "escort"), ("out", "wait")):
            g, model = setup(
                "hound",
                {
                    "stapleton.letter": [{"正文": "若有闲暇，明日傍晚请到梅里琵来坐一坐。"}],
                    "henry.dispatch": [{"选": "read"}, {"选": henry}],
                    "watson.dispatch": [{"选": watson}],
                },
            )
            g.tick = 7
            g.dispatch("stapleton", Decision("invite"))
            self.assertIsNone(g.visit_due())
            g.advance(2)
            self.assertIsNotNone(g.visit_due())
            g.advance(19)
            if henry == "stay":
                self.assertEqual(g.people["henry"].loc, "hall")
                self.assertNotIn("watson.dispatch", model.requests)
                continue
            self.assertEqual(g.people["henry"].loc, "merripit")
            self.assertEqual(g.people["watson"].loc, "merripit" if watson == "escort" else "hall")
            self.assertIn("stapleton.initiative", model.requests)
            g.advance(3)
            self.assertEqual(g.people["henry"].loc, "hall")
            self.assertEqual(g.people["watson"].loc, "hall")

    def test_two_agents_can_talk_in_front_of_the_player_without_bidding_for_holmes(self):
        g, model = setup(
            "hound",
            {
                "stapleton.initiative": [{"选": "ask"}],
                "stapleton.speak": [{"原话": "爵士，路上走得辛苦吗？"}],
                "stapleton.audit": [{"越界": False, "证词": []}],
                "henry.exchange": [{"选": "quiet"}],
            },
        )
        g.h.loc = g.people["henry"].loc = "merripit"
        g.player_turn = True
        g.complete("receive_guest", "stapleton", {})
        self.assertIn("henry.exchange", model.requests)
        self.assertIn("路上走得辛苦", str(g.h.obs))
        self.assertFalse([key for key in model.requests if key.startswith("holmes.")])
