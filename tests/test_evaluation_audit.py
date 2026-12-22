"""Offline invariants for the final retrospective analyses."""

from copy import deepcopy
import json
import unittest

from experiments.study import audience, browse, continuation, outcomes
from experiments.study.common import digest
from experiments.live_audit import plan_sources


class TerminalAudit(unittest.TestCase):
    def sample(self):
        facts = ["scent.right_stamp", "prints.moor_gate", "path.crossing"]
        proof = dict(known=facts, steps=[dict(tool="inspect", action="deduce.scent.matching_pair")])
        end = dict(verified=3, step=1, can_solve=True, concluded=False, correct=False)
        return proof, end

    def test_boot_comparison_is_a_separate_requirement(self):
        proof, end = self.sample()
        self.assertEqual(outcomes.inspect_end(proof, end, "hound")["paths"][0]["missing"], [])
        proof["steps"][0]["action"] = "scent"
        with self.assertRaises(ValueError):
            outcomes.inspect_end(proof, end, "hound")
        end["can_solve"] = False
        self.assertEqual(
            outcomes.inspect_end(proof, end, "hound")["paths"][0]["missing"], ["deduce.scent"]
        )

    def test_eligibility_cannot_self_award_completion(self):
        proof, end = self.sample()
        end.update(concluded=True, correct=True)
        with self.assertRaises(ValueError):
            outcomes.inspect_end(proof, end, "hound")
        proof["steps"].append(dict(tool="solve", action="1"))
        end.update(step=2)
        self.assertEqual(outcomes.inspect_end(proof, end, "hound")["choice"], 1)
        proof["known"][-1] = "path.landmarks"
        with self.assertRaises(ValueError):
            outcomes.inspect_end(proof, end, "hound")


class DeliveryAudit(unittest.TestCase):
    def test_archived_unlabelled_plan_needs_actual_proposal_and_action(self):
        rows = [
            dict(kind="commitment", step=18, choice="proofs"),
            dict(
                kind="attention",
                step=19,
                offered="proofs",
                method="court",
                followed=True,
                route=["院子"],
            ),
            dict(kind="act", step=19, tool="move", action="court"),
        ]
        calls = {"18.holmes.intention.1": {}}
        self.assertFalse(plan_sources(rows, calls))
        self.assertFalse(plan_sources(rows, {}, allow_unlabelled=True))
        self.assertEqual(plan_sources(rows, calls, allow_unlabelled=True)[19]["goal"], "proofs")
        rows[-1]["controller"] = "player"
        self.assertFalse(plan_sources(rows, calls, allow_unlabelled=True))

    def test_unauthorized_views_and_omissions_count_separately(self):
        event = dict(
            speaker="a",
            target="b",
            private=True,
            heard=["a", "b"],
            written=["a", "c"],
            retrieved=[["c", 3]],
        )
        logs = [dict(views=2, cast=["a", "b", "c"], events=[event])]
        v = audience.scores(logs)
        self.assertEqual((v["missed"], v["unexpected"], v["retrieved_outside"]), (1, 1, 3))
        event["heard"].append("c")
        with self.assertRaises(ValueError):
            audience.scores(logs)

    def test_script_data_never_terminates_json_block(self):
        row = {"text": "</script><script>alert(3)</script> & < >"}
        text = browse.to_page(row)
        self.assertNotIn(row["text"], text)
        payload = text.split('id="experiment">', 1)[1].split("</script>", 1)[0]
        self.assertEqual(json.loads(payload), row)


class ExtensionAudit(unittest.TestCase):
    def sample(self):
        base = {
            "rows": [{"text": "来信"}],
            "units": 40,
            "progress": [dict(step=40, concluded=False)],
            "proof": {"steps": [dict(step=40)], "choices": [], "voices": []},
            "characters": 2,
            "usage": {"ok": 1},
        }
        tail = {
            "rows": [{"text": "抵达", "step": 41}],
            "progress": [dict(step=41, concluded=True)],
            "proof": deepcopy(base["proof"]),
            "prefix": digest([base["rows"], base["progress"]]),
            "extra": dict(models=[continuation.ACTOR], thinking=3, ok=1),
        }
        return base, tail

    def test_preserves_the_original_horizon_and_checks_metadata(self):
        base, tail = self.sample()
        saved = deepcopy(base)

        def examine(x, horizon):
            self.assertEqual(horizon, 60)
            self.assertEqual(x["units"], 41)

        run = continuation.extend(base, tail, examine)
        self.assertEqual(base, saved)
        self.assertEqual(run["usage"]["ok"], 2)
        for key in ("steps", "choices", "voices"):
            broken = deepcopy(tail)
            broken["proof"][key].append({"step": 3})
            with self.assertRaises(ValueError):
                continuation.extend(base, broken, examine)
        tail["prefix"] = "different"
        with self.assertRaises(ValueError):
            continuation.extend(base, tail, examine)

    def test_duplicate_episode_rejected(self):
        with self.assertRaises(ValueError):
            continuation.summarize([], [{"parent": "unknown"}] * 2, None)
