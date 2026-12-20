import io
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from experiments import trajectory
from experiments.judge import SCRIPT_BUDGET
from experiments.trajectory import Reader, average, measure, replay


def action(g, step, tool="wait", key="wait"):
    g.broker.tick = step
    g.log("act", "holmes", key, {"holmes"}, action=key, tool=tool)


class TrajectoryTests(unittest.TestCase):
    def test_whole_records_only_even_inside_last_step(self):
        g = Reader("hound")
        action(g, 1, "inspect", "warning")
        g.tell("scene", "【删去这条记录】")
        g.tell("scene", "纸 " * SCRIPT_BUDGET)
        # Both the speech and remote action share the final included step,
        # but the retained script ends before either of them.
        g.speak("watson", "您可有亲眼看见？", target="henry")
        g.send("watson", "holmes", "未能确认。")
        action(g, 2, "inspect", "warning")
        g.tell("scene", "又翻了一遍。")
        r = measure(g)
        self.assertEqual(r, dict(chars=SCRIPT_BUDGET, steps=1, voiced=0, gap=1,
                                share=1, checks=1, repeats=0, away=0))

    def test_letter_and_thoughts_are_not_speech_and_both_ends_count(self):
        g = Reader("league")
        for step in range(1, 7):
            action(g, step)
            if step == 3:
                g.speak("holmes", "您去过吗？", target="wilson", private=True)
                g.speak("wilson", "我去过。", target="holmes", private=True)
            else:
                g.log("decision", "wilson", "我要找人谈谈。")
                g.tell("letter", "福尔摩斯拆开了信，信上写道：“我去过。”")
        r = measure(g)
        self.assertEqual((r["steps"], r["voiced"], r["gap"], r["share"]), (6, 1, 3, 0.5))
        action(g, 7)
        g.speak("holmes", "您愿意作证吗？", target="wilson")
        self.assertEqual(measure(g)["gap"], 3)

    def test_split_by_place_and_tool_but_never_by_subturn(self):
        g = Reader("league")
        for n, (place, tool, key) in enumerate([
            ("baker", "ask", "hours"), ("baker", "say", "say"), ("baker", "say", "say"),
            ("baker", "inspect", "hours"), ("bank", "ask", "hours"), ("baker", "ask", "hours")
        ], 1):
            g.h.loc = place
            action(g, n, tool, key)
            g.speak("holmes", "请告诉我。")
            if n == 1:
                g.speak("wilson", "我未必记得。", target="holmes")
                g.speak("holmes", "今天也去过吗？", target="wilson")
        r = measure(g)
        self.assertEqual((r["steps"], r["voiced"], r["gap"]), (6, 6, 0))
        self.assertEqual((r["checks"], r["repeats"]), (4, 1))

    def test_remote_actors_are_unique_and_must_act_while_away(self):
        g = Reader("hound")
        action(g, 1)
        g.speak("mortimer", "我只能说这么多。", target="watson")
        g.emit("intend", "mortimer", "医生打算告辞。")
        g.emit("deliver", "mortimer", "医生收到一封信。", {"mortimer"})
        g.send("watson", "holmes", "请回信。")
        g.send("watson", "holmes", "又有一事。")
        g.move("watson", "moor", 1, companions=["henry"])
        self.assertEqual(measure(g)["away"], 2)
        action(g, 2)
        g.witness("signal.raised_candle", {"barrymore"}, "barrymore", "event")
        g.h.loc = "hall"
        g.emit("read", "mortimer", "医生私下读信。", {"mortimer"})
        self.assertEqual(measure(g)["away"], 3)

    def test_trial03_matches_published_window(self):
        r = replay("trial03", "hound")
        self.assertEqual((r["chars"], r["steps"], r["voiced"], r["gap"]), (1396, 14, 1, 13))
        self.assertEqual(r["repeats"], 1)

    def test_average_uses_individual_rates(self):
        r = average([dict(steps=3, gap=3, share=1), dict(steps=15, gap=3, share=0.2)])
        self.assertAlmostEqual(r["share"], 0.6)

    def test_filter_excludes_incomplete_rounds(self):
        with TemporaryDirectory() as folder, patch.object(trajectory, "RECORDINGS", Path(folder)):
            for run, cases in [("trial10", trajectory.CASES), ("trial11", ("students",))]:
                path = Path(folder) / run
                path.mkdir()
                for case in cases:
                    (path / f"{case}.json").touch()
            row = dict(chars=1400, steps=10, voiced=6, gap=2, share=0.2, checks=8, repeats=1, away=2)
            with patch.object(trajectory, "replay", return_value=row) as played, redirect_stdout(io.StringIO()):
                trajectory.main(["--series", "verified"])
            self.assertEqual([call.args for call in played.call_args_list],
                             [(run, c) for run in ("trial03", "trial10") for c in trajectory.CASES])
