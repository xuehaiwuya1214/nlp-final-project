"""Exercise the new comparison pipeline entirely offline with synthetic judge replies."""
import codecs
import csv
import io
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from experiments import compare
from experiments.archive import load_trial
from model import BudgetError


class PairedComparisons(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scratch = compare.BASE / "runs"
        cls.scratch.mkdir(exist_ok=True)
        cls.frozen = load_trial(compare.FROZEN, check_replay=False)

    def fixture(self, root):
        for c, original in self.frozen.items():
            case_dir = root / "baker" / c
            # A longer new Hound trajectory than the frozen two spoken lines.
            script = original["records"] * (4 if c == "hound" else 1)
            compare.save(case_dir / "trace.json",
                         dict(story=[{"text": s} for s in original["common"]["开场"]],
                              script=script, events=[], usage=original["usage"]))

    def test_cli_resume_export_and_offline_check(self):
        """Use real archived inputs, a temporary run root and a fake judge only."""
        run = "synthetic"
        reasons = '第一个人说 "是,您呢？"\n换行测试'
        first = {"students": 1, "league": 2, "hound": 4}

        def cli(*args):
            with patch("sys.argv", ["compare", "--run", run, *args]):
                compare.main()

        def fake(system, pkg, tag, **options):
            self.assertEqual(options["model"], compare.JUDGE)
            self.assertFalse(options["thinking"])
            self.assertEqual(set(pkg) - set(self.frozen["hound"]["common"]),
                             {"A", "B", "评分维度", "评阅材料"})
            # Make both the case and the panel order identifiable in the CSV.
            _, _, opponent, case, _, rev, _ = tag.split("/")
            new = "BA" if rev == "1" else "AB"
            return {arm: {k: [score, len(pkg[arm]), reasons] for k in reversed(pkg["评分维度"])}
                    for arm, score in zip(new, (first[case] + int(rev), 3 if opponent == "previous" else 2))}

        with TemporaryDirectory(dir=self.scratch) as temp, redirect_stdout(io.StringIO()):
            base = Path(temp)
            dest = base / "results" / run
            self.fixture(base / "runs" / run)
            with patch.object(compare, "BASE", base), patch.object(compare, "RESULTS", dest.parent), \
                 patch.object(compare, "Client") as client, \
                 patch.object(compare, "totals", return_value={"models": [compare.JUDGE]}):
                client.return_value.side_effect = fake
                cli("--online", "--cases", "hound")
                self.assertEqual(client.return_value.call_count, 8)
                cli("--online")
                self.assertEqual(client.return_value.call_count, 24)
                client.side_effect = AssertionError("offline mode should never initialize a client")
                cli("--export", "--cases", *reversed(compare.CASES))
                # Simulate a fresh checkout without local traces or review cache.
                with patch.object(compare, "BASE", base / "absent"):
                    cli("--check")

            data = {c: compare.read_json(dest / f"{c}.json") for c in compare.CASES}
            results = compare.read_json(dest / "summary.json")
            self.assertEqual(list(results["pairs"]), ["previous", "bookworld"])
            self.assertEqual(results["historical"]["overall"]["baker"]["KB"], 3.833333)
            for opp, expected, n in (("previous", 3, 2), ("bookworld", 2, 8)):
                pair = results["pairs"][opp]
                self.assertEqual(list(pair["cases"]), list(compare.CASES))
                self.assertEqual(pair["matched_turns"]["hound"], n)
                self.assertEqual(pair["overall"][opp]["PC"], expected)
                self.assertEqual(pair["overall"]["new"]["dialogue"], 2.833333)
                self.assertEqual([d["new"]["PC"] for d in pair["by_order"]], [2.333333, 3.333333])
                self.assertEqual(pair["dialogue_turn_weighted"]["new"], 2.277778 if n == 2 else 2.833333)
            table = (dest / "scores.csv").read_bytes()
            self.assertTrue(table.startswith(codecs.BOM_UTF8))
            rows = list(csv.DictReader(io.StringIO(table.decode("utf-8-sig"), newline="")))
            self.assertEqual(list(rows[0]), ["run", "case", "track", "order", "arm", "method", "dimension",
                                             "score", "record_id", "reason", "record_text"])
            expected_order = [(f"{run}_vs_{opp}", c, track, rev, arm, dim)
                              for opp in compare.OPPONENTS for c in compare.CASES for track in compare.RUBRICS
                              for rev in ("1", "2") for arm in "AB" for dim in compare.RUBRICS[track]]
            self.assertEqual(len(rows), 240)
            for row, keys in zip(rows, expected_order):
                self.assertEqual(tuple(row[k] for k in ("run", "case", "track", "order", "arm", "dimension")), keys)
                opp = row["run"].removeprefix(run + "_vs_")
                is_new = row["arm"] == ("A" if row["order"] == "1" else "B")
                method = "new" if is_new else opp
                self.assertEqual(row["method"], method)
                expected = first[row["case"]] + int(row["order"]) - 1 if is_new else (3 if opp == "previous" else 2)
                self.assertEqual(int(row["score"]), expected)
                samples = data[row["case"]]["pairs"][opp]["samples"][row["track"]][method]
                self.assertEqual(int(row["record_id"]), len(samples))
                self.assertEqual(row["record_text"], samples[-1])
                self.assertEqual(row["reason"], reasons)
            self.assertIn("对白均分", (dest / "README.md").read_text(encoding="utf-8"))
            data["hound"]["pairs"]["previous"]["reviews"]["script"][1]["input_sha256"] = "changed"
            compare.save(dest / "hound.json", data["hound"])
            with self.assertRaisesRegex(ValueError, "Stale cached review"):
                compare.collect(base / "absent", ["hound"], self.frozen, archived=dest)

    def test_budget_failure_and_no_cherry_picking(self):
        with TemporaryDirectory(dir=self.scratch) as temp:
            root = Path(temp) / "offline"
            self.fixture(root)
            old = self.frozen["league"]
            own = compare.trajectory(root, "league", old["common"])
            item = compare.prepare("league", own, old)
            client = Mock(side_effect=BudgetError("budget"))
            with self.assertRaises(BudgetError):
                compare.review(root, client, item, "previous", "dialogue", False)
            client.assert_called_once()
            with self.assertRaisesRegex(ValueError, "Cold start"):
                compare.trajectory(root, "league", self.frozen["students"]["common"])
            with self.assertRaisesRegex(ValueError, "Insufficient"):
                compare.prepare("league", {**own, "records": own["records"][:1]}, old)
