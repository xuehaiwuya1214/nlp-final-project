"""Receipt, hearing and travel tests. No network requests."""

import unittest

from commitment import Promise
from agents import Decision, Observation, asserted_spans
from direction import Action
from dialogue import verbatim_echo
from interactions import live_request_text
from experiments.live_audit import plan_sources
from grounding import trace_issue
from inquiry import Question
from live import LiveGame


def silent(instruction, packet, tag, **opts):
    return {"选": "quiet"}


def record(g, site):
    g.h.loc = site
    choices = [a for a in g.available() if a.kind != "solve"]
    g.detective.inquiry.refresh(g.place(), choices, g.h.ledger.entries, 12)
    g.detective.field.remember(g.place(), choices)
    return choices


class PlanTest(unittest.TestCase):
    def setUp(self):
        self.game = LiveGame("students", ask=silent)
        self.plan = self.game.detective.field
        for k in ("study", "court", "first", "second", "third"):
            self.options = record(self.game, k)

    def choose(self, key, place):
        q = Question(key, self.game.place(place), "一件待办的事", "可见操作", 3)
        self.plan.active = Promise(q, 24)
        self.plan.started = 15

    def attempt(self, choices, step):
        g = self.game
        return self.plan.attempt(g.detective, g.scene(), choices, "", 5, step)

    def test_retrace_to_a_forgotten_source(self):
        self.choose("desk", "study")
        g, p = self.game, self.plan
        opts = self.options
        for step, dest in enumerate(("second", "first", "court", "study"), start=15):
            a = self.attempt(opts, step)
            self.assertEqual(a.key, dest)
            status = p.commit(a, g.place(dest), step)
            self.assertEqual(status, "arrived" if dest == "study" else "travelling")
            self.assertNotIn("desk", p.tried)
            self.assertFalse(g.known())
            opts = record(g, dest)
        a = self.attempt(opts, 19)
        self.assertEqual(a.key, "desk")
        self.assertNotIn("desk", p.tried)
        g.inspect(a)
        self.assertEqual(p.commit(a, g.place(), 19), "attempted")
        self.assertIn("desk", p.tried)
        self.assertIn("desk.cut_direction", g.known())
        self.assertIsNone(p.active)

    def test_rejected_action_not_completed(self):
        self.choose("desk", "study")
        g, p = self.game, self.plan
        self.attempt(self.options, 15)
        self.assertEqual(p.commit(Action("say", "say", ""), g.place(), 15), "replaced")
        self.assertNotIn("desk", p.tried)
        self.assertIsNone(p.active)
        self.assertFalse(self.game.known())

    def test_revisit_recalls_only_the_answer_heard_from_that_person(self):
        g, plan = self.game, self.plan
        opt = next(a for a in record(g, "first") if a.key == "practice")
        records = [
            Observation("r1", "19", "吉尔克里斯特", "低语", "明天再来吧。"),
            Observation("r2", "19", "华生", "原话", "他有顾虑。"),
            Observation("r3", "19", "吉尔克里斯特", "推测", "是双旧鞋。"),
        ]
        plan.remember_exchange(opt, g.place(), "吉尔克里斯特", records, 12)

        def candidates(step):
            return [
                q.text
                for q in plan.catalogue(g.detective.inquiry, g.place(), [], step)
                if q.key == "practice"
            ]

        self.assertEqual(candidates(13), [])
        self.assertIn("明天再来", candidates(16)[0])
        self.assertNotRegex(candidates(16)[0], "顾虑|旧鞋")
        self.assertFalse(g.known())

    def test_exit_not_imagined_when_witness_is_absent(self):
        self.choose("practice", "first")
        for i, dest in enumerate(("second", "first"), 15):
            a = self.attempt(self.options, i)
            self.plan.commit(a, self.game.place(dest), i)
            self.options = record(self.game, dest)
        self.game.people["gilchrist"].loc = "court"
        self.assertIsNone(self.attempt(record(self.game, "first"), 17))
        self.assertIsNone(self.plan.active)
        self.assertNotIn("practice", self.plan.tried)
        self.assertFalse(self.game.known())

    def test_known_exits_do_not_reveal_unvisited_contents(self):
        g = self.game
        pool = self.plan.catalogue(g.detective.inquiry, g.place(), [], 24)
        self.assertTrue(any(q.place == g.place("bedroom") and q.way for q in pool))
        self.assertFalse(any(q.key in ("mud", "track") for q in pool))
        self.assertFalse(any(goal["label"] in str(pool) for goal in g.outcomes))

    def test_choice_without_enactment_cannot_backfill_audit(self):
        events = [
            {"step": 14, "kind": "commitment", "choice": "practice"},
            {
                "step": 14,
                "kind": "attention",
                "offered": "practice",
                "method": "first",
                "followed": True,
                "route": ["楼上第一间"],
            },
            {"step": 14, "kind": "act", "tool": "move", "controller": "agent", "action": "third"},
        ]
        calls = {"14.holmes.intention.1": {"选": "0"}}
        self.assertFalse(plan_sources(events, calls))
        events[-1]["action"] = "first"
        self.assertEqual(plan_sources(events, calls)[14]["source"], next(iter(calls)))
        events[-1]["controller"] = "player"
        self.assertFalse(plan_sources(events, calls))


class PerceptionTest(unittest.TestCase):
    def test_latest_complete_request_not_a_negated_past_mention(self):
        g = LiveGame("league", ask=silent)
        for text in (
            "您以前让谁看过地库？",
            "能否带我下地库？且慢，先不用了。",
            "不要领我去地库，麻烦您说说营业时间。",
            "能否说一下地库的作息？",
        ):
            self.assertFalse(g.request_matches("slabs", live_request_text(text)))
        line = "您不必告诉我方位——只请赏脸引我下去走一趟，让我亲眼瞧瞧地库的石板。"
        self.assertTrue(g.request_matches("slabs", live_request_text(line)))
        self.assertTrue(
            g.request_matches("proofs", live_request_text("谁看过校样？现在能拿校样给我看吗？"))
        )

    def test_echoing_a_whole_reply_is_different_from_confirming_a_word(self):
        quote = "泥浆下沉或水位上涨都会发出闷响，更有那罕见的麻鳽。"
        self.assertTrue(verbatim_echo("向我解释道，" + quote, quote))
        self.assertFalse(verbatim_echo(quote, "闷响？"))
        self.assertFalse(verbatim_echo(quote, "那您夜里总得有个认路的法子。"))

    def test_consent_leaves_physical_details_to_the_operation(self):
        requests = []

        def ask(prompt, packet, tag, **kwargs):
            requests.append((prompt, packet))
            return {"原话": "那就劳您看一眼吧。"}

        g = LiveGame("students", ask=ask)
        p = g.people["gilchrist"]
        before = g.objects["spiked_shoes"].copy()
        for verb, consent in (("reply", True), ("decline", False)):
            p.speak(g.scene(p.who), Decision(verb, consent=consent), "请看鞋底。", "")
        self.assertIn("只表达现在的意愿", requests[0][0])
        self.assertNotIn("只表达现在的意愿", requests[1][0])
        self.assertEqual(g.objects["spiked_shoes"], before)
        self.assertNotIn("practice.shown_spikes", g.known())

    def test_mention_of_neighboring_business_needs_a_source(self):
        g = LiveGame("league", ask=silent)
        query = "若是通向隔壁银行的墙根，岂不费事？"
        self.assertTrue(trace_issue(g.case, g.h, query))
        self.assertTrue(trace_issue(g.case, g.h, "您那位伙计罗斯平日爱做什么？"))
        self.assertFalse(trace_issue(g.case, g.h, "您那位伙计平日爱做什么？"))
        g.h.loc = "street"
        g.examine(g.book.parts("row", "observe"))
        self.assertFalse(trace_issue(g.case, g.h, query))
        self.assertTrue(trace_issue(g.case, g.people["watson"], query))

    def test_distance_is_not_reworded_as_contact(self):
        g = LiveGame("hound", ask=silent)
        doctor = g.people["mortimer"]
        self.assertTrue(trace_issue(g.case, doctor, "具体尺数我记不清，但离尸身极近。"))
        self.assertFalse(trace_issue(g.case, doctor, "犬印离尸体约二十码。"))

    def test_private_recipient_has_a_local_receipt(self):
        g = LiveGame("students", ask=silent)
        g.player_turn = True
        e = g.speak("holmes", "请明天来。", target="watson", private=True)
        watson = g.people["watson"]
        row = watson.retrieve("")[-1]
        self.assertIn("私下对我说", row["传递关系"])
        self.assertEqual(watson.hearing[row["id"]][0], e["id"])
        self.assertNotIn("请明天来", str(g.people["soames"].view(g.scene("soames"))))
        self.assertNotIn(e["id"], str(row))
        self.assertIn("说给华生", g.h.retrieve("")[-1]["传递关系"])

    def test_rhetorical_tail_does_not_erase_a_separate_assertion(self):
        claim = "中途哪怕因病离开一回，这份差事也就永远丢了"
        spans = [("m2", claim)]
        self.assertEqual(asserted_spans(claim + "，我哪敢擅动？", spans), spans)
        self.assertEqual(asserted_spans("您认为" + claim + "，我哪敢擅动？", spans), [])
        self.assertEqual(asserted_spans("如果" + claim + "，您问这个做什么？", spans), [])
        self.assertEqual(asserted_spans(claim + "，对吗？", spans), [])

    def test_an_embedded_assumption_is_not_a_medical_observation(self):
        g = LiveGame("hound", ask=silent)
        for who in ("holmes", "mortimer"):
            actor = g.people[who]
            self.assertTrue(trace_issue(g.case, actor, "除了颈部，身上可还有其他痕迹？"))
            self.assertFalse(trace_issue(g.case, actor, "您验看尸身时，发现过什么痕迹？"))

    def test_compartment_conversation_not_a_telegram(self):
        def speak(instruction, packet, tag, **kw):
            task = tag.split("/")[-2].split(".")[-2]
            return {
                "initiative": {"选": "henry"},
                "exchange": {"选": "reply", "回应": "作答"},
                "speak": {
                    "原话": "爵士，您当真愿意让我一道走吗？" if ".watson." in tag else "这倒随您。"
                },
                "audit": {"越界": False, "证词": []},
            }[task]

        for human in (True, False):
            g = LiveGame("hound", ask=speak)
            g.broker.tick, g.player_turn, g.broker.human = 1, human, human
            before = (len(g.story), len(g.h.obs), dict(g.transit), len(g.tasks))
            g.en_route()
            g.en_route()
            lines = [e for e in g.events if e["kind"] == "speech"]
            self.assertEqual([e["who"] for e in lines], ["watson", "henry"])
            for line in lines:
                self.assertEqual(line["at"], "compartment")
                self.assertEqual(set(line["to"]), {"watson", "henry", "mortimer"})
            self.assertIn("一道走吗", str(g.people["mortimer"].obs))
            self.assertNotIn("一道走吗", str(g.h.obs))
            self.assertIn("一道走吗", str(g.stage))
            self.assertEqual(before, (len(g.story), len(g.h.obs), dict(g.transit), len(g.tasks)))
            self.assertFalse(g.present("compartment"))
            self.assertIsNone(g.people["henry"].loc)
            self.assertFalse(g.present("hall"))
            self.assertFalse(g.known())

    def test_compartment_does_not_change_transit_on_failure(self):
        def fail(*args, **kw):
            raise RuntimeError("connection closed")

        g = LiveGame("hound", ask=fail)
        g.broker.tick = 1
        with self.assertRaisesRegex(RuntimeError, "connection"):
            g.en_route()
        self.assertFalse(g.present("compartment"))
        self.assertTrue(all(g.people[k].loc is None for k in g.transit))
