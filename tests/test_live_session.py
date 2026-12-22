"""Session state, permissions and recovery after a failed call."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from agents import asserted_spans
from direction import Action
from interactions import unconditional_permission
from live import LiveGame
from model import ModelError


class ActorStub:
    def __init__(self):
        self.calls = []
        self.counter = 0
        self.fail = False
        self.permission = False
        self.line = ""

    def __call__(self, prompt, packet, tag, **kwargs):
        key = tag.split("/")[-2]
        self.calls.append((key, packet))
        kind = key.split(".")[-2]
        if self.fail and kind == "speak":
            raise ModelError("network_TimeoutError")
        if kind == "speak":
            self.counter += 1
            return {"原话": self.line or f"先生，您问的是那把椅子么？第{self.counter}回。"}
        if kind == "audit":
            return {"越界": False, "证词": []}
        if kind == "exchange":
            return {"选": "reply", "同意": self.permission, "回应": "作答"}
        if kind == "floor":
            return {"下一个": "stop"}
        if kind == "narrator":
            return {"旁白": ""}
        if kind == "initiative":
            return {"选": "quiet"}
        if kind == "travel":
            return {"选": "stay"}
        if kind == "offer":
            return {"来客": ""}
        if kind == "dispatch":
            return {"选": "wait"}
        if kind == "detective":
            return {"选": "0", "原话": "请再说说您离开时的情形。"}
        raise AssertionError(key)


class SharedInvestigation(unittest.TestCase):
    def setUp(self):
        self.client = ActorStub()
        self.g = LiveGame("students", ask=self.client)

    def test_no_unmetered_fallback(self):
        with self.assertRaises(ValueError):
            LiveGame("students", ask=None)
        with self.assertRaises(ValueError):
            LiveGame("students", ask=self.client, strict=False)
        with self.assertRaises(ModelError):
            self.g.speak("soames", "书房里的台词。")
        with self.assertRaises(ModelError):
            self.g.send("soames", "holmes", "这是预先写好的。")
        self.g.broker.output["1.watson.speak.1"] = {"原话": "不能借用别人的发言。"}
        self.g.broker.tick = 1
        with self.assertRaises(ModelError):
            self.g.speak("soames", "不能借用别人的发言。")
        self.g.broker.tick = 2
        with self.assertRaises(ModelError):
            self.g.speak("watson", "不能借用别人的发言。")

    def test_player_autonomous_player_same_agent_and_same_memory(self):
        g = self.g
        witness = g.people["soames"]
        self.client.line = "我当时顾不上看别处。"
        g.step("", "私下问苏姆斯：您离开时朝窗边看过吗？")
        first = next(e for e in g.events if e["kind"] == "speech" and e["who"] == "soames")
        self.assertEqual(first["to"], ["holmes", "soames"])
        self.assertIn("soames.speak", first["source_call"])
        self.assertEqual(g.broker.output[first["source_call"]]["原话"], first["text"])
        self.assertFalse(any(".holmes." in key for key, _ in self.client.calls))
        self.assertFalse(any(r.text == first["text"] for r in g.people["watson"].obs))
        self.client.line = "请容我把这件事想一想。"

        # Isolate selection from the investigation planner. The detective
        # still calls his own model and hands the action to the same kernel.
        def select(options):
            d = g.h.decide(g.scene(), "如何调查", {"0": "向苏姆斯提问"}, None, kind="detective")
            return Action("say", "say", "向苏姆斯问话", "soames", d.quote, True)

        with patch.object(g, "detect", side_effect=select):
            g.step("auto")
        self.assertTrue(any(key.startswith("2.holmes.detective") for key, _ in self.client.calls))
        packet = next(p for k, p in self.client.calls if k.startswith("2.soames.exchange"))
        self.assertIn(first["text"], [r["text"] for r in packet["个人记录"]])
        self.client.line = "我不愿在别处再讲这件事。"
        g.step("", "私下问苏姆斯：那么您愿意到外面谈吗？")
        self.assertFalse(any(k.startswith("3.holmes.") for k, _ in self.client.calls))
        self.assertIs(g.people["soames"], witness)
        self.assertEqual(g.view()["turn"], 3)
        self.assertEqual(g.view()["delegatedTurns"], 1)
        self.assertEqual([s["turn"] for s in g.view()["heardLines"]], [1, 2, 3])
        self.assertEqual(len(g._used_sources), 3)

    def test_only_heard_utterances_in_public_model_record(self):
        g = self.g
        g.broker.tick = 1
        secret = "这句话只说给华生听。"
        g.broker.output["1.soames.speak.1"] = {"原话": secret}
        g.speak("soames", secret, target="watson", private=True)
        self.assertEqual(g.view()["heardLines"], [])
        self.assertNotIn(secret, str(g.view()))

    def test_call_failure_rolls_back_before_retry(self):
        before = self.g.view()
        events = list(self.g.events)
        self.client.fail = True
        with self.assertRaises(ModelError):
            self.g.step("", "私下问苏姆斯：您为何着急？")
        self.assertEqual(self.g.view(), before)
        self.assertEqual(self.g.broker.output, {})
        self.assertEqual(self.g.events, events)
        self.client.fail = False
        self.g.step("", "私下问苏姆斯：您为何着急？")
        self.assertEqual(self.g.rev, 1)

    def test_repeat_listener_and_ledger_of_own_words(self):
        g = self.g
        self.client.line = "那时我一心想的只是校样。"
        g.step("", "私下问苏姆斯：当时您想到了什么？")
        person = g.people["soames"]
        self.assertNotIn("watson", person.said_to)
        self.assertEqual(person.said_to["holmes"][0]["原话"], self.client.line)
        self.client.line = "那件事我记不甚清。"
        g.step("", "私下问苏姆斯：后来发生了什么呢？")
        audit = next(p for k, p in self.client.calls if k.startswith("2.soames.audit."))
        self.assertEqual(audit["本人曾对同一听者说过"], person.said_to["holmes"][:1])
        self.assertIn("本轮表达意图（不能当作证据）", audit)

    def test_only_detective_gets_one_last_constrained_menu(self):
        packets = []

        def invalid_twice(prompt, packet, tag, **kwargs):
            packets.append(packet)
            return {"选": "9" if len(packets) < 3 else "2"}

        g = LiveGame("students", ask=invalid_twice)
        decision = g.h.decide(g.scene(), "下一个行动", {"2": "去卧室"}, None, kind="detective")
        self.assertEqual(decision.verb, "2")
        self.assertEqual([p["可选"] for p in packets], [{"2": "去卧室"}] * 3)
        self.assertNotIn("计划", packets[-1])
        self.assertEqual(len(g.broker.output), 1)

    def test_adjacent_admission_does_not_reverse_unprompted(self):
        from grounding import live_issue

        self.assertTrue(live_issue("students", "gilchrist", "我绝无踏入卧室半步。", "我躲进卧室。"))
        self.assertFalse(live_issue("students", "gilchrist", "先生，我不愿谈那间卧室。", "我躲进卧室。"))

    def test_claims_about_physical_results_require_personal_observation(self):
        from grounding import trace_issue

        g = LiveGame("league", ask=self.client)
        w = g.people["watson"]
        w.see("13:21", "福尔摩斯", "原话", "现在换这一侧试试。")
        line = "这声音确实空洞，不像实心砖石。"
        self.assertTrue(trace_issue("league", w, line))
        self.assertFalse(trace_issue("league", w, "听听这边的声音是否空洞？"))
        w.loc = g.h.loc = "vault"
        g.witness("slabs.hollow_sound", {"watson"}, "watson", "event")
        self.assertFalse(trace_issue("league", w, line))
        self.assertTrue(trace_issue("league", g.h, line))
        g = LiveGame("hound", ask=self.client)
        g.h.loc = "mire"
        line = "毕竟亨利那只旧黑靴至今下落不明。"
        self.assertFalse(trace_issue("hound", g.h, line))
        g.examine(["scent.right_stamp"])
        self.assertTrue(trace_issue("hound", g.h, line))
        self.assertFalse(trace_issue("hound", g.people["henry"], line))

    def test_proposed_alternatives_are_not_witness_recollections(self):
        from grounding import leading_question_issue

        actor = LiveGame("hound", ask=self.client).people["mortimer"]
        q = "那扭曲是嘴角向耳根咧开，还是颈部青筋暴起？"
        actor.see("20:30", "福尔摩斯", "原话", q)
        self.assertTrue(leading_question_issue(actor, q, "是嘴角向耳根咧开，颈部倒无大碍。"))
        self.assertTrue(leading_question_issue(actor, q, "是颈部青筋暴起。"))
        self.assertFalse(leading_question_issue(actor, q, "嘴角向耳根咧开？我说不准。"))
        self.assertFalse(leading_question_issue(actor, q, "我只记得脸扭曲得几乎认不出。"))

    def test_watson_may_decline_to_travel(self):
        self.g.step("", "去卧室")
        self.assertEqual(self.g.h.loc, "bedroom")
        self.assertEqual(self.g.people["watson"].loc, "study")
        self.assertIn("1.watson.travel.1", self.g.broker.output)

    def test_question_does_not_become_admission(self):
        self.assertEqual(asserted_spans("您断定是我拼凑的警告？", [("m1", "是我拼凑的警告")]), [])
        self.assertEqual(
            asserted_spans(
                "我只写过信。难道是我派人去的？", [("m1", "我只写过信"), ("m2", "我派人去的")]
            ),
            [("m1", "我只写过信")],
        )
        self.assertEqual(asserted_spans("正是那只。", [("m1", "正是那只。")]), [])

    def test_live_boot_search_does_not_depend_on_prior_ownership(self):
        g = LiveGame("hound", ask=self.client)
        g.h.loc = "mire"
        inspect = lambda key: next(a for a in g.available() if a.key == key)
        g.execute(inspect("kennel"))
        g.execute(inspect("scent"))
        self.assertIn("scent.right_stamp", g.known())
        self.assertNotIn("owner.left_stamp", g.known())
        self.assertFalse(g.h.ledger.can_compare("scent.matching_pair"))

    def test_physical_permission_can_be_followed_by_a_question(self):
        self.assertTrue(unconditional_permission("这靴子您尽管拿去比对。是谁拴的链子？"))
        self.assertFalse(unconditional_permission("我能给您看吗？"))
        self.assertFalse(unconditional_permission("除非您说清楚，否则我不能拿给您看。"))
        for line, consent, expected in [
            ("这靴子您尽管拿去比对。还有什么要问的？", True, True),
            ("您怎么突然想起靴子来了？", True, False),
            ("您尽管拿去。", False, False),
        ]:
            g = LiveGame("hound", ask=self.client)
            g.transit.clear()
            g.h.loc = g.people["henry"].loc = "hall"
            self.client.permission, self.client.line = consent, line
            g.player_turn = True
            g.converse(Action("ask", "owner", "看靴子", "henry", "请把靴子拿给我看看。", True))
            self.assertEqual("owner.left_stamp" in g.known(), expected)

    def test_short_reply_is_not_replaced_by_a_menu_question(self):
        g = self.g
        g.h.loc = "first"
        g.broker.tick = g.turns = 1
        quote = "您真要看鞋底吗？"
        g.broker.output["1.gilchrist.speak.1"] = {"原话": quote}
        g.speak("gilchrist", quote, target="holmes", purpose="ask")
        raw = "是的，请把鞋底翻过来给我瞧瞧。"
        a = g.parse(raw, g.available())
        self.assertEqual((a.target, a.text), ("gilchrist", raw))
