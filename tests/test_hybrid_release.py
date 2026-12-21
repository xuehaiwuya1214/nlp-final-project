"""Offline checks for public results, including all three input windows."""
import copy
import unittest

from experiments.hybrid.__main__ import assemble, validate
from experiments.hybrid.generate import ARMS, PUBLIC
from experiments.hybrid.probes import audit
from experiments.hybrid.review import baseline, window
from experiments.hybrid.viewer import package
from experiments.study.common import read
from experiments.tempo.protocol import opening


class Release(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.info = read(PUBLIC / "protocol.json")
        cls.blocks, cls.summary = assemble(cls.info)

    def test_public_table_and_charge_ledger(self):
        self.assertEqual(self.summary, read(PUBLIC / "summary.json"))
        self.assertEqual(self.summary["reviews"], len(self.blocks)*len(self.info["views"])*6)
        self.assertIn("steps", self.info["views"])
        # This release has no unrelated generation calls in its experiment ledger.
        made = [r["usage"] for b in self.blocks for r in b["reviews"].values() if not r["reused"]]
        for b in self.blocks:
            path = PUBLIC / "blocks" / f"{b['case']}{b['replicate']}.json"
            made.append(read(path)["hybrid"]["audit"]["usage"])
        usage = self.info["usage"]
        for name in ("calls", "ok", "input", "output", "thinking"):
            self.assertEqual(sum(r[name] for r in made), usage[name], name)
        self.assertAlmostEqual(sum(r["estimated_cny"] for r in made), usage["estimated_cny"], places=4)

    def test_ratings_match_readme(self):
        report = (PUBLIC / "README.md").read_text(encoding="utf8")
        labels = dict(final="原版", coupled="场景调度版", hybrid="混合版")
        for content in self.summary["views"].values():
            for arm, scores in content["board"].items():
                text = " | ".join(f"{v:.2f}" for v in scores.values())
                self.assertIn(f"| {labels[arm]} | {text} |", report)

    def test_continuation_is_not_judged(self):
        for block in self.blocks:
            case, rep = block["case"], block["replicate"]
            old = baseline(case, rep)
            prop = read(PUBLIC / "blocks" / f"{case}{rep}.json")["hybrid"]
            horizon = self.info["horizon"]
            for run in [prop, old["runs"]["final"], old["runs"]["coupled"]]:
                for row in run["rows"] + run.get("tail", []):
                    if row["step"] > horizon:
                        row["text"] = "不得送入评分的后续内容"
            self.assertEqual(block["texts"], window(case, rep, horizon, prop, old))

    def test_reject_outsider_or_unattributed_speech(self):
        case = "students"
        doc = read(PUBLIC / "blocks" / "students1.json")["hybrid"]
        damaged = copy.deepcopy(doc)
        cue = next(e for e in damaged["audit"]["links"] if e["kind"] == "nominate")
        cue["nominee"] = "offstage"
        with self.assertRaisesRegex(ValueError, "jointly available"):
            validate(damaged, case, 1, opening(case))
        damaged = copy.deepcopy(doc)
        damaged["audit"]["proof"]["voices"].pop()
        with self.assertRaises(ValueError):
            validate(damaged, case, 1, opening(case))

    def test_audible_speech_and_probes(self):
        data = package()
        for c in data["cases"]:
            for a in ARMS:
                run = c["timeline"][a][:data["horizon"]]
                gap = longest = 0
                for r in run:
                    gap = gap+1 if r["heard"] == 0 else 0
                    longest = max(longest, gap)
                self.assertEqual(longest, c["stats"][a]["max_silent"])
        self.assertEqual(len(audit()), self.summary["behavior"]["hybrid"]["nominated"])


if __name__ == "__main__":
    unittest.main()
