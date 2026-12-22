"""A spoken promise and an authorized action are separate parts of a live exchange."""

import unittest

from direction import Action
from live import LiveGame
from tests.test_live_session import ActorStub


def scene(case="students", *, consent=True, line="我这就去。"):
    client = ActorStub()
    client.permission, client.line = consent, line
    g = LiveGame(case, ask=client)
    g.tasks.clear()
    if case == "hound":
        g.transit.clear()
        g.h.loc = g.people["henry"].loc = "hall"
    return g, client


def speech(g, who, question, purpose="offer"):
    g.broker.tick = g.turns = 1
    g.broker.output[f"1.{who}.speak.1"] = {"原话": question}
    g.speak(who, question, target="holmes", purpose=purpose)


class ExplicitConsentTests(unittest.TestCase):
    def test_trip_requires_watsons_own_consent(self):
        for consent, line, sent in [
            (False, "我来解释，我没法帮您去试。", False),
            (False, "我这就去。", False),
            (True, "恐怕我现在没法去。", False),
            (True, "我这就去。", True),
        ]:
            with self.subTest(consent=consent, line=line):
                g, client = scene(consent=consent, line=line)
                g.step("", "私下对华生说：您愿意到窗外试试看吗？")
                packet = next(p for k, p in client.calls if ".watson.exchange." in k)
                self.assertIn("窗外", packet["当面希望你配合的动作"])
                self.assertEqual("watson" in g.transit, sent)
                self.assertEqual(any(t.kind == "measure" for t in g.tasks), sent)
                self.assertFalse(any(".holmes." in k for k, _ in client.calls))

    def test_past_hypothetical_or_another_actor_does_not_dispatch_watson(self):
        for line in (
            "您刚才去窗外试过吗？",
            "您去窗外能看见桌面吗？",
            "请不要到窗外试看。",
            "您能请苏姆斯去窗外试试看吗？",
            "如果去窗外看看，您觉得会怎样？",
            "请您去石院看看鞋。",
        ):
            with self.subTest(line=line):
                g, client = scene()
                g.converse(Action("say", "say", "", "watson", line, True))
                packet = next(p for k, p in client.calls if ".watson.exchange." in k)
                self.assertEqual(packet["当面希望你配合的动作"], "无")
                self.assertNotIn("watson", g.transit)

    def test_new_addressee_overrides_previous_offer(self):
        for text in ("好的，华生，请去窗外试看。", "好的，请华生去窗外试试。"):
            g, client = scene()
            speech(g, "soames", "您要看看校样吗？")
            g.step("", text)
            packet = next(p for k, p in client.calls if ".watson.exchange." in k)
            self.assertIn("窗外", packet["当面希望你配合的动作"])
            self.assertIn("watson", g.transit)
            self.assertNotIn("proofs.relocked", g.known())

    def test_a_witness_cannot_consent_for_someone_else(self):
        g, client = scene(line="请您过目。")
        g.converse(Action("ask", "proofs", "", "watson", "请取出校样给我看看。", True))
        self.assertNotIn("proofs.relocked", g.known())
        packet = next(p for k, p in client.calls if ".watson.exchange." in k)
        self.assertEqual(packet["当面希望你配合的动作"], "无")

    def test_short_acceptance_retains_words_and_asks_the_actual_owner(self):
        for case, who, request, offer, reply, evidence in [
            (
                "students",
                "soames",
                "校样",
                "您要亲自看看那份校样吗？",
                "我这就给您取校样。",
                "proofs.relocked",
            ),
            ("league", "wilson", "告示", "您想看看告示么？", "请您过目。", "notice.dissolution"),
            ("hound", "henry", "靴", "您要看看那只旧靴子吗？", "您尽管拿去。", "owner.left_stamp"),
        ]:
            for human in (True, False):
                with self.subTest(case=case, human=human):
                    g, client = scene(case, line=reply)
                    speech(g, who, offer)
                    if human:
                        g.step("", "好的，请吧。")
                    else:
                        # The autonomous controller passes a prepared utterance to converse.
                        g.broker.tick += 1
                        g.converse(Action("say", "say", "", who, "好的，请吧。"))
                    packet = next(p for k, p in client.calls if f".{who}.exchange." in k)
                    self.assertIn(request, packet["当面希望你配合的动作"])
                    self.assertIn(evidence, g.known())
                    spoken = [e["text"] for e in g.events if e["kind"] == "speech"]
                    self.assertEqual(spoken, [offer, "好的，请吧。", reply])

    def test_acceptance_never_forces_cooperation(self):
        for consent, answer in [
            (False, "请您过目。"),
            (True, "我现在没法拿给您看。"),
            (True, "除非您能说出缘由。"),
        ]:
            g, _ = scene(consent=consent, line=answer)
            speech(g, "soames", "您要看看校样吗？")
            g.step("", "好的，请吧。")
            self.assertNotIn("proofs.relocked", g.known())

    def test_only_the_adjacent_offer_can_be_accepted(self):
        for condition in ("stale", "another", "interruption", "question", "declined", "about_the_past"):
            with self.subTest(condition=condition):
                g, client = scene(line="请您过目。")
                speech(g, "soames", "您要看看校样吗？", "ask" if condition == "question" else "offer")
                if condition == "interruption":
                    speech(g, "watson", "可以动身了吗？", "ask")
                if condition == "stale":
                    g.turns += 1
                g.broker.tick = g.turns + 1
                line = {"declined": "好的，不用拿了。", "about_the_past": "谁看过校样？"}.get(
                    condition, "好。"
                )
                target = "watson" if condition == "another" else "soames"
                g.converse(Action("say", "say", "", target, line))
                packet = next(p for k, p in client.calls if ".exchange." in k)
                self.assertEqual(packet["当面希望你配合的动作"], "无")
                self.assertNotIn("proofs.relocked", g.known())
