"""自主调查入口的控制权与输出范围。"""

from contextlib import redirect_stdout
from io import StringIO
import unittest

from casebook import CASES
from experiments.hybrid.simulate import investigate
from model import ModelError
from tests.test_tempo import Cast


class AutonomousRun(unittest.TestCase):
    def test_one_step_per_case(self):
        for case in CASES:
            with self.subTest(case=case), redirect_stdout(StringIO()) as output:
                view = investigate(case, Cast(), 1)
                self.assertEqual(view["turn"], 1)
                self.assertEqual(view["delegatedTurns"], 1)
                self.assertFalse(view["replay"])
                self.assertGreater(view["calls"], 0)
                for row in view["story"]:
                    self.assertIn(row["text"], output.getvalue())

    def test_interrupted_request(self):
        def unavailable(*args, **kwargs):
            raise ModelError("network_TimeoutError")

        with redirect_stdout(StringIO()), self.assertRaises(ModelError):
            investigate("league", unavailable, 1)
