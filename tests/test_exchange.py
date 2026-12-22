"""Exercise nested exchanges through the real broker with scripted model replies."""

import unittest
from collections import defaultdict, deque

from agents import Decision
from direction import Action
from engine import Game


class Cast:
    """A role only has its own lines. Unexpected participation fails the test."""

    def __init__(self, *lines, initiative=None, floor=(), decisions=None, spans=()):
        self.lines = defaultdict(deque)
        for role, text, status in lines:
            self.lines[role].append((text, status))
        self.initiative = initiative or {}
        self.floor = deque(floor)
        self.decisions = decisions or {}
        self.spans = list(spans)
        self.calls = defaultdict(list)

    def __call__(self, prompt, packet, tag, **kwargs):
        key = tag.split("/")[-2].split(".", 1)[1].rsplit(".", 1)[0]
        self.calls[key].append(packet)
        if key == "narrator":
            return {"旁白": ""}
        if key == "world.floor":
            return {"下一个": self.floor.popleft() if self.floor else "stop"}
        role, task = key.split(".")
        if task == "initiative":
            return {"选": self.initiative.get(role, "quiet"), "打算": "等当事人说完再核对"}
        if task == "audit":
            return {"越界": False, "证词": self.spans}
        if not self.lines[role]:
            raise AssertionError(f"Unexpected turn for {role} ({task})")
        if task == "exchange":
            # Deliberately allow a reply to contain a question.
            return {"选": "reply", "回应": self.lines[role][0][1], **self.decisions.get(role, {})}
        if task == "speak":
            return {"原话": self.lines[role].popleft()[0]}
        raise AssertionError(f"Unexpected request: {key}")


def speeches(game):
    return [e for e in game.events if e["kind"] == "speech"]


class ExchangeTests(unittest.TestCase):
    def test_counterquestion_is_directed_back_to_the_asker_in_the_same_action(self):
        cast = Cast(
            ("wilson", "我每天都去。您问这个做什么？", "部分回答"),
            ("holmes", "我要弄清当时店里有谁。", "收束"),
        )
        g = Game("league", ask=cast, strict=True)
        g.converse(Action("ask", "hours", "询问时间", "wilson", "您每天去吗？"))
        lines = speeches(g)
        self.assertEqual(
            [(e["who"], e["target"]) for e in lines],
            [("holmes", "wilson"), ("wilson", "holmes"), ("holmes", "wilson")],
        )
        self.assertIn(lines[1]["text"], cast.calls["holmes.exchange"][0]["触发"])
        self.assertNotIn("world.floor", cast.calls)
        self.assertFalse(g.outstanding())
        self.assertEqual({e["tick"] for e in lines}, {0})

    def test_player_keeps_holmes_and_can_answer_later(self):
        cast = Cast(("wilson", "您为何打听我的伙计？", "反问"), ("wilson", "原来如此。", "收束"))
        g = Game("league", ask=cast, strict=True)
        g.step(text="低声说，威尔逊先生，店里还有人吗？")
        self.assertEqual([e["who"] for e in speeches(g)], ["holmes", "wilson"])
        self.assertEqual([e["id"] for e in g.outstanding()], [speeches(g)[1]["id"]])
        g.step(text="低声说，威尔逊先生，我想知道您走后谁招呼客人。")
        self.assertFalse(g.outstanding())
        self.assertFalse(any(key.startswith("holmes.") for key in cast.calls))
        self.assertEqual(len(speeches(g)), 4)

    def test_remote_followup_never_appears_in_london(self):
        cast = Cast(
            ("watson", "您听到什么了？", "追问"),
            ("mortimer", "您指的是昨天那一声？", "反问"),
            ("watson", "是的，从哪边传来的？", "追问"),
            ("mortimer", "我辨不出方位。", "收束"),
            initiative={"watson": "mortimer"},
        )
        g = Game("hound", ask=cast, strict=True)
        story = list(g.story)
        g.background_exchange("watson")
        lines = speeches(g)
        self.assertEqual([e["who"] for e in lines], ["watson", "mortimer"] * 2)
        self.assertTrue(all(e["at"] == "hall" and set(e["to"]) == g.present("hall") for e in lines))
        self.assertIn(lines[-1]["text"], str(g.stage))
        self.assertEqual(g.story, story)
        self.assertFalse(g.h.obs or g.h.ledger.entries or g.floor.last or g.floor.unanswered)
        self.assertNotIn("holmes.exchange", cast.calls)
        self.assertIn(lines[1]["text"], cast.calls["watson.exchange"][0]["触发"])

    def test_whisper_stays_private_through_all_followups_and_testimony(self):
        cast = Cast(
            ("wilson", "上午十点到，下午两点走。您也想去？", "作答"),
            ("holmes", "不，我只想核对钟点。", "收束"),
            initiative={"watson": "join"},
            decisions={"wilson": {"资料": ["m1", "m2"]}},
            spans=[
                {"编号": "m1", "片段": "上午十点到，下午两点走"},
                {"编号": "m2", "片段": "中途不可离开"},
            ],
        )
        g = Game("league", ask=cast, strict=True)
        g.converse(Action("ask", "hours", "询问时间", "wilson", "您几点走？", True))
        self.assertEqual(len(speeches(g)), 3)
        self.assertTrue(all(e["private"] and e["to"] == ["holmes", "wilson"] for e in speeches(g)))
        self.assertEqual(g.known(), {"hours.shift"})
        self.assertFalse(g.people["watson"].obs or g.known("watson"))
        self.assertFalse(any(key.startswith("watson.") for key in cast.calls))

    def test_aside_waits_for_direct_answer_and_is_reconsidered(self):
        cast = Cast(
            ("wilson", "那天我一个人开的店。", "作答"),
            ("watson", "那您可有帮手？", "追问"),
            ("wilson", "那天没有。", "收束"),
            initiative={"watson": "join"},
            floor=["watson"],
        )
        g = Game("league", ask=cast, strict=True)
        g.converse(Action("say", "say", "问话", "wilson", "谁开的店？"))
        self.assertEqual([e["who"] for e in speeches(g)], ["holmes", "wilson", "watson", "wilson"])
        self.assertEqual(cast.calls["world.floor"][0]["等着发言的人"], ["watson"])
        self.assertNotIn("等当事人说完再核对", str(cast.calls["world.floor"]))
        packet = cast.calls["watson.exchange"][0]
        self.assertIn(speeches(g)[1]["text"], packet["触发"])
        self.assertEqual(packet["此前想说（先确认是否仍有必要）"], "等当事人说完再核对")

    def test_private_motive_does_not_cancel_scheduled_work(self):
        cast = Cast(
            ("soames", "是，我明天还要主持考试。", "收束"),
            decisions={"soames": {"本幕目的": "维护学院名声", "让步条件": "私下说明"}},
        )
        g = Game("students", ask=cast, strict=True)
        p = g.people["soames"]
        plan = p.adopt(Decision("register", "登记申请"), g.tick, due=1)
        g.schedule(1, "publish", "soames", version=plan.version)
        g.converse(Action("say", "say", "问话", "soames", "明天照常考试吗？"))
        self.assertIs(p.plan, plan)
        self.assertEqual((p.intent.aim, p.intent.condition), ("维护学院名声", "私下说明"))
        self.assertNotIn("维护学院名声", str(g.h.obs))
        g.advance(1)
        self.assertTrue(g.flags["withdrawn"])

    def test_repeated_question_is_never_spoken_twice(self):
        question = "您是什么时候到店里的？"
        cast = Cast(("wilson", "您又是几时到的？", "反问"), ("holmes", question, "追问"))
        g = Game("league", ask=cast, strict=True)
        g.converse(Action("say", "say", "问话", "wilson", question))
        self.assertEqual([e["text"] for e in speeches(g)], [question, "您又是几时到的？"])
        self.assertTrue(any(e["kind"] == "repeat_blocked" for e in g.events))
        self.assertEqual(g.events[-1]["kind"], "exchange_end")
        self.assertEqual(g.events[-1]["turns"], 2)

    def test_contradictory_consent_flag_cannot_unlock_proofs(self):
        cast = Cast(
            ("soames", "请先告诉我，您为什么要看？", "反问"), decisions={"soames": {"同意": True}}
        )
        g = Game("students", ask=cast, strict=True)
        g.player_turn = True
        g.converse(Action("ask", "proofs", "看校样", "soames", "请取出校样给我看看。"))
        self.assertNotEqual(cast.calls["soames.exchange"][0]["当面希望你配合的动作"], "无")
        self.assertFalse(any(e["kind"] in {"mutate", "display"} for e in g.events))
        self.assertNotIn("proofs.relocked", g.known())
        self.assertEqual(len(g.outstanding()), 1)

    def test_only_the_repaired_utterance_reaches_witnesses_and_the_evidence_ledger(self):
        supported = "我每天上午十点到，下午两点走。"
        cast = Cast(
            ("wilson", supported + "有人要去金库。", "收束"),
            decisions={"wilson": {"资料": ["m1", "m2"]}},
            spans=[{"编号": "m1", "片段": supported}, {"编号": "m2", "片段": "金库"}],
        )
        g = Game("league", ask=cast, strict=True)
        g.converse(Action("ask", "hours", "问工作时间", "wilson", "您每天几点去？"))
        self.assertEqual(cast.calls["wilson.audit"][0]["原话"], supported)
        self.assertEqual(speeches(g)[-1]["text"], supported)
        for who in ("holmes", "watson"):
            self.assertEqual(g.people[who].obs[-1].text, supported)
            self.assertEqual(g.known(who), {"hours.shift"})
        self.assertNotIn("金库", str(g.stage) + str(g.story) + str(g.notes))

    def test_unending_questions_stop_at_the_exchange_limit(self):
        cast = Cast(
            ("wilson", "您指哪一日？", "反问"),
            ("holmes", "星期六那天下午有谁在？", "追问"),
            ("wilson", "您何必查问这些小事？", "反问"),
            ("holmes", "难道那天有什么不同？", "追问"),
            ("wilson", "您怀疑店里的人？", "反问"),
        )
        g = Game("league", ask=cast, strict=True)
        g.converse(Action("say", "say", "问话", "wilson", "您亲自守店吗？"))
        self.assertEqual(len(speeches(g)), g.VOICE_LIMIT)
        self.assertEqual(g.outstanding(), [speeches(g)[-1]])
        self.assertNotIn("world.floor", cast.calls)
