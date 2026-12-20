"""Offline accounting checks. Any synthetic export stays in a temporary directory."""
import io
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from experiments import stability
from experiments.stability import behavior, clock_minutes, aggregate, METRICS


class Stability(unittest.TestCase):
    def test_reply_counter_needs_proper_audience_time_and_location(self):
        def line(step, who, target, text, at="bank", audience=None):
            return dict(kind="speech", step=step, at=at, who=who, target=target, text=text,
                        to=audience or [who, target], private=False, spans=[])
        rows = [line(1, "a", "b", "您知道什么？"), line(1, "b", "a", "您先说？"),
                line(1, "a", "b", "那天您在哪儿？"), line(2, "b", "a", "也在店里。"),
                line(3, "a", "b", "何时？"), line(3, "b", "c", "下午。"),
                line(4, "a", "b", "哪里？"), line(4, "b", "a", "那里。", at="shop")]
        r = behavior(rows)
        self.assertEqual((r["immediate"], r["direct_questions"]), (2, 5))
        self.assertEqual((r["longest"], r["long_exchanges"]), (3, 1))

    def test_midnight_is_after_2359(self):
        self.assertLess(clock_minutes("23:59"), clock_minutes("翌日 00:00"))
        self.assertLess(clock_minutes("翌日 23:59"), clock_minutes("第三日 00:00"))

    def test_no_extra_weight_for_longer_cases(self):
        pairs = [{"new": dict.fromkeys(METRICS, a), "previous": dict.fromkeys(METRICS, b)}
                 for a, b in [(4, 3), (4, 4), (1, 4)]]
        result = aggregate(pairs, "previous")
        self.assertEqual(result["dialogue"]["new"], 3)
        self.assertEqual(result["dialogue"]["WTL"], [1, 1, 1])
        self.assertAlmostEqual(result["PC"]["diff"], -2/3, places=5)

    def test_replay_rejects_cross_version_tapes(self):
        for run, wrong in [("trial03", 4), ("trial04", 5), ("trial07", 4)]:
            tape = dict(case="league", strategy="react", schema=wrong)
            with patch.object(stability, "read_json", return_value=tape):
                with self.assertRaisesRegex(ValueError, "wrong tape"):
                    stability.replay(run, "league", {}, False)

    def test_tuned_export_isolated_from_first_series(self):
        # Reuse only the public first-series scoring inputs as a local fixture.
        # No tuned trajectory or network access is required.
        cases = stability.CASES
        first, second = stability.SERIES["scenes"], stability.SERIES["tuned"]
        self.assertEqual(second, ("trial07", "trial08", "trial09"))
        frozen = stability.load_trial("trial03", check_replay=False)
        scratch = stability.BASE / "runs"
        scratch.mkdir(exist_ok=True)
        with TemporaryDirectory(dir=scratch) as temp, redirect_stdout(io.StringIO()):
            root = Path(temp)
            for original, run in zip(first, second):
                items = {c: stability.read_json(stability.RESULTS / original / f"{c}.json") for c in cases}
                dest = root / run
                for c, item in items.items():
                    stability.save(dest / f"{c}.json", item)
                stats, scores, doc = stability.compare.report(run, items, frozen)
                stability.save(dest / "summary.json", stats)
                (dest / "scores.csv").write_bytes(scores)
                (dest / "README.md").write_text(doc, encoding="utf8")

            def fake_replay(run, case, item, publish):
                self.assertIn(run, ("trial03", *second))
                if run == "trial03":
                    self.assertFalse(publish)
                return dict(behavior([]), characters=0)

            with patch.object(stability, "RESULTS", root), patch.object(stability, "replay", fake_replay):
                for mode in ["--export", "--check"]:
                    with patch("sys.argv", ["stability", "--series", "tuned", mode]):
                        stability.main()
            self.assertFalse((root / "scenes").exists())
            result = stability.read_json(root / "tuned" / "summary.json")
            self.assertEqual(list(result["statistics"]), ["trial03", *second])
            for group in result["comparisons"].values():
                self.assertEqual(tuple(group["runs"]), second)
                self.assertEqual(sum(group["overall"]["PC"]["WTL"]), 9)
            doc = (root / "tuned" / "README.md").read_text(encoding="utf8")
            self.assertIn("第二版微调", doc)
            self.assertIn("../scenes/README.md", doc)
            self.assertIn("--series tuned --check", doc)
            for run in first:
                self.assertNotIn(run, doc)
            for run in second:
                for c in cases:
                    self.assertTrue((root / "tuned" / f"{run}-{c}.md").is_file())
