"""Reachability checks after scored autonomous investigations.

The paths below know the answer and use offline NPCs. They are test fixtures,
never instructions to the model or evidence of autonomous solution quality.
"""
import unittest

from casebook import read_json
from engine import Game
from experiments.archive import RESULTS, recording
from experiments.endurance import SERIES
from experiments.judge import fingerprint


PATHS = {
    "verified": {
        "students": "proofs court first practice 1",
        "league": "baker hours notice 3",
        "hound": "moor hall family portrait moor merripit path likeness deduce.likeness.facial_match 2",
    },
    "verified2": {
        "students": "study proofs court first practice 1",
        "league": "baker hours notice 3",
        "hound": "family portrait moor merripit path likeness deduce.likeness.facial_match 2",
    },
    "verified3": {
        "students": "first court study proofs court field track court first practice 1",
        "league": "square baker hours notice 1",
        "hound": "moor hall family portrait moor merripit likeness deduce.likeness.facial_match 2",
    },
}


class Continuations(unittest.TestCase):
    def test_all_nine_end_states_allow_a_legitimate_solution_after_takeover(self):
        for series, cases in PATHS.items():
            origin, folder = SERIES[series]
            for case, route in cases.items():
                with self.subTest(origin=origin, case=case):
                    short = read_json(recording(origin, case))
                    tail = read_json(RESULTS / folder / (case + ".json"))
                    tape = dict(short, steps=tail["steps"], calls={**short["calls"], **tail["extra"]})
                    g = Game(case, recording=tape, playback=origin)
                    while g.replaying:
                        g.step()
                    self.assertEqual(fingerprint(g.events), tail["event_sha256"])
                    self.assertFalse(g.broker.live or g.done)
                    self.assertFalse(tail["eligible_after"]["correct"])
                    self.assertEqual(g.turns, 26)
                    for command in route.split():
                        index = next((i for i, a in enumerate(g.available()) if a.key == command), None)
                        self.assertIsNotNone(index, command)
                        g.step(g.mask(index))
                    self.assertTrue(g.solved and g.done)
                    self.assertLessEqual(g.tick, g.deadline)
