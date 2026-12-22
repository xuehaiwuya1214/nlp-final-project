"""No network. Check visibility, grants, auditability and the review controls."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from agents import Decision, Floor
from direction import Action
from experiments.study.common import CASES, snapshot, digest
from experiments.tempo.evidence import links
from experiments.tempo.coupled import CoupledGame, leading
from experiments.tempo.demo import SceneServer
from experiments.tempo.metrics import pair
from experiments.tempo.narrate import eligible, render, slots, CHECK, WRITER
from experiments.tempo.presentation import guarded
from experiments.tempo.policy import RelayGame, visible
from experiments.tempo.protocol import opening
from experiments.tempo.review import archive, reblock
from experiments.tempo.scene import FocusGame
from interactions import Exchange
from model import ModelError
from tests.test_live_session import ActorStub


class Cast(ActorStub):
    def __init__(self):
        super().__init__()
        self.choose = "stop"

    def __call__(self, prompt, packet, tag, **kwargs):
        key = tag.split("/")[-2]
        if ".world.reaction." in key:
            self.calls.append((key, packet))
            return {"下一个": self.choose}
        if ".world.focus." in key:
            self.calls.append((key, packet))
            return {"承接": "stop"}
        return super().__call__(prompt, packet, tag, **kwargs)


def fixture(cls=FocusGame):
    g = cls("students", ask=Cast())
    g.tasks.clear()
    g.broker.tick = 1
    g.flags["offered_soames"] = True
    return g


class SceneTests(unittest.TestCase):
    def test_lab_server_keeps_historical_replays_separate(self):
        with SceneServer(0, ask=Cast()) as server:
            for case in CASES:
                live = server.create(case, recording=False)
                game, _ = list(server.sessions.values())[-1]
                self.assertIsInstance(game, CoupledGame)
                self.assertFalse(game.broker.output)
                historical = server.create(case, recording=True)
                self.assertTrue(historical["replay"])
                self.assertFalse(live["replay"])
                self.assertEqual(historical["playback"], live["playback"])
            with self.assertRaises(ValueError):
                server.create("missing", recording=False)
            with self.assertRaises(ValueError):
                server.create("league", recording="false")
        with SceneServer(0) as offline:
            with self.assertRaises(ValueError):
                offline.create("students", recording=False)

    def test_cold_start(self):
        for case in CASES:
            for cls in (RelayGame, FocusGame, CoupledGame):
                g = cls(case, ask=Cast())
                self.assertEqual(opening(case), snapshot(g))
                self.assertIs(g.h, g.detective.actor)
                self.assertIs(g.h, g.people["holmes"])

    def test_trigger_sees_only_common_ground(self):
        g = fixture()
        g.speak("holmes", "私下留下的提醒。", private=True, target="soames")
        g.emit("observe", "现场", "只有一人知道的东西。", {"holmes"})
        cue = g.emit("inspect", "holmes", "福尔摩斯查看地面。")
        g.emit("observe", "现场", "查验后的个人发现。", {"holmes"})
        g.invite_initiative(Action("inspect", "carpet", "查看地面"))
        packet = next(v for k, v in g.broker.client.calls if ".world.reaction." in k)
        self.assertEqual([cue["text"]], packet["经过"])
        self.assertNotIn("私下留下的提醒", str(g.scene("watson")))
        self.assertIn("私下留下的提醒", str(g.scene("soames")))
        self.assertNotIn("个人发现", str(g.scene("soames")))
        self.assertIn("个人发现", str(g.scene()))
        self.assertEqual([cue["id"]], [e["cue"] for e in links(g.events) if e["kind"] == "nominate"])

    def test_no_reaction_to_private_probe(self):
        g = fixture()
        g.emit("inspect", "holmes", "默想。", {"holmes"})
        g.invite_initiative(Action("inspect", "private", "默想"))
        self.assertFalse(g.broker.client.calls)

    def test_absence_and_reentry(self):
        g = fixture()
        old = g.emit("inspect", "holmes", "早些时候")
        g.emit("arrive", "watson", "华生到了。", travelers=["watson"])
        g.emit("inspect", "holmes", "现在")
        rec = visible(g.events, g.h.loc, {"watson", "holmes"})
        self.assertNotIn(old, rec)
        self.assertEqual([], visible(g.events, g.h.loc, set()))
        self.assertEqual([], visible(g.events, None, {"watson"}))

    def test_nomination_is_not_mandatory_or_a_player_command(self):
        g = fixture()
        g.player_turn = g.broker.human = True
        g.broker.client.choose = "watson"
        g.emit("inspect", "holmes", "福尔摩斯查看门锁。")
        g.invite_initiative(Action("inspect", "door", "看门锁"))
        self.assertNotIn("holmes", g.broker.client.calls[0][1]["候选"])
        self.assertTrue(any(e["kind"] == "bid" and e["text"] == "quiet" for e in g.events))
        self.assertFalse(any(e["kind"] == "speech" for e in g.events))
        self.assertFalse(any(".holmes." in k for k, _ in g.broker.client.calls))

    def test_bad_nominee_rolls_back(self):
        g = fixture()
        g.broker.client.choose = "absent"
        action = next(a for a in g.available() if a.key == "carpet")
        idx = g.available().index(action)
        old = len(g.events), len(g.story), g.clock()
        with self.assertRaises(ModelError):
            g.step(g.mask(idx))
        self.assertEqual(old, (len(g.events), len(g.story), g.clock()))
        self.assertIs(g.people["holmes"], g.detective.actor)

    def test_one_last_reply_but_never_control_the_player(self):
        for target in ("holmes", "soames"):
            g = fixture()
            g.player_turn = g.broker.human = target == "holmes"
            other = "soames" if target == "holmes" else "holmes"
            x = Exchange(g.h.loc, Floor(), False, False)
            for n in range(4):
                e = g.log(
                    "speech",
                    other if n == 3 else target,
                    "如何？",
                    g.present(g.h.loc),
                    target=target if n == 3 else other,
                    private=False,
                    purpose="ask",
                )
                x.add(e, n == 3)
            with patch.object(g, "respond", return_value=(Decision("quiet"), None)) as reply:
                g.revisit_commitment(x)
                self.assertEqual(int(target != "holmes"), reply.call_count)

    def test_audit_rejects_unseen_cue(self):
        g = fixture()
        private = g.emit("inspect", "holmes", "未曾公开。", {"holmes"})
        g.log(
            "nominate",
            "导演",
            "watson",
            cue=private["id"],
            viewed=[private["id"]],
            audience=["holmes", "watson"],
        )
        with self.assertRaisesRegex(ValueError, "hidden prompt"):
            links(g.events)

    def test_private_claim_does_not_become_a_public_reconstruction(self):
        g = fixture(CoupledGame)
        g.speak("holmes", "请依您当时的记忆摆一摆。", private=True, target="soames")
        with patch.object(g.people["soames"], "decide") as decide:
            g.emit("display", "soames", "苏姆斯取出校样。")
            decide.assert_not_called()

    def test_consent_is_not_a_claim_about_the_past(self):
        g = fixture(CoupledGame)
        g.speak("holmes", "请照原来的位置摆一摆。", target="soames")
        with patch.object(g.people["soames"], "decide", return_value=Decision("quiet")) as decide:
            g.emit("display", "soames", "苏姆斯取出校样。")
            decide.assert_called_once()
        self.assertFalse(g.known())
        self.assertFalse(any(e["kind"] == "display_reply" for e in g.events))

    def test_compound_question(self):
        self.assertFalse(leading("您记得他平常有什么嗜好吗？"))
        self.assertTrue(leading("他都做些什么？比如，去过后门？"))

    def test_hypothesis_does_not_add_knowledge(self):
        g = fixture(CoupledGame)
        g.focus_question = "这说明他一定去过花园，是吗？"
        g.link(Action("move", "court", "出门"))
        self.assertFalse(g.broker.client.calls)
        self.assertFalse(g.known())
        self.assertFalse(g.stage)


class ProtocolTests(unittest.TestCase):
    def test_narrator_changes_only_adjacent_unquoted_prose(self):
        rows = [
            {"text": t, "step": 1, "place": loc, "time": "12:00", "kind": typ}
            for loc, typ, t in (
                ("书房", "action", "甲拿起信。"),
                ("书房", "scene", "信封是白色的。"),
                ("书房", "dialogue", "乙：“让我们仔细研究一下信封上的这枚邮戳。”"),
                ("站台", "action", "丙：“这封信确实是我亲自写的，昨天寄出去的。”"),
                ("站台", "scene", "一行小字写着“银色列车”。"),
                (
                    "站台",
                    "dialogue",
                    "丙：“那时还没有人知道这封信会到谁的手上。我把它交到了车站的邮局，随后便动身去了巴黎。”",
                ),
            )
        ]
        doc = {"rows": rows}
        fixed, _, candidates = slots(doc)
        self.assertEqual({"0": fixed[:2]}, candidates)
        changed = render(doc, {"0": "甲拿起信，信封是白色的。"}, mark_cuts=True)
        self.assertEqual([fixed[2], "站台，12:00。", *fixed[3:]], changed[1:])
        with self.assertRaises(ValueError):
            render(doc, {"1": "他又说了一句话。"})
        self.assertEqual(fixed, render(doc, {}))

    def test_narrator_preserves_exact_measurements(self):
        src = ["纸上写着英文字母 NN。", "划痕长三英寸。"]
        self.assertTrue(eligible(src, "纸上写着英文字母 NN，划痕长三英寸。"))
        self.assertFalse(eligible(src, "纸上写着英文字母 MM，划痕长三英寸。"))
        self.assertFalse(eligible(src, "纸上写着英文字母 NN，划痕长五英寸。"))
        self.assertFalse(eligible(src, "纸上写着英文字母“NN”，划痕长三英寸。"))

    def test_no_accepting_arrival_as_departure_in_paired_view(self):
        doc = {
            "rows": [
                {"text": s, "step": 2, "kind": "action", "place": "客厅", "time": "14:30"}
                for s in ("甲动身前往车站。", "乙：“请把这几封信交给收发室值班的先生。”")
            ]
        }
        src, _, slots_to_edit = slots(doc)
        data = dict(
            source=digest([WRITER, CHECK, src, slots_to_edit]),
            eligible=1,
            edits={"0": "甲动身来到车站。"},
        )
        text, stats = guarded(doc, data)
        self.assertEqual(src, text)
        self.assertEqual(stats["rejected"], ["0"])
        data["source"] = "stale"
        with self.assertRaises(ValueError):
            guarded(doc, data)

    def test_regroup_keeps_every_character(self):
        for case in CASES:
            for rep in (1, 2, 3):
                material = archive(case, rep)
                self.assertEqual("".join(material["final"]), "".join(material["grouped"]))
                self.assertLess(len(material["grouped"]), len(material["final"]))

    def test_regroup_cannot_cross_location_or_turn(self):
        rows = [
            {"text": k, "step": i, "place": site}
            for k, i, site in (("甲", 1, "A"), ("乙", 1, "A"), ("丙", 1, "B"), ("丁", 2, "B"))
        ]
        self.assertEqual(["甲乙", "丙", "丁"], reblock(rows, list("甲乙丙丁")))

    def test_order_bias_cancels(self):
        rows = []
        for x, y in (("one", "two"), ("two", "one")):
            side = lambda v: {k: [v, 1, "证据"] for k in ("VO", "RE", "NA")}
            rows.append(
                dict(
                    case="hound",
                    replicate=1,
                    track="dialogue",
                    order=[x, y],
                    scores={"A": side(5), "B": side(2)},
                )
            )
        result = pair(rows, "one", "two", "dialogue")["mean"]
        self.assertEqual([0, 1, 0], result["wtl"])
        self.assertEqual(0, result["delta"])
        self.assertEqual(3, result["first"])
        with self.assertRaises(ValueError):
            pair(rows[:1], "one", "two", "dialogue")


if __name__ == "__main__":
    unittest.main()
