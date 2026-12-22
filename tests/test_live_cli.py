"""Exercise the autonomous command with a local provider and isolated tapes."""

import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from engine import KERNELS, RECORDINGS
from experiments import baker
from model import MAX_CAP


class LiveCommand(unittest.TestCase):
    def setUp(self):
        runs = baker.ROOT / "runs"
        runs.mkdir(exist_ok=True)
        folder = tempfile.TemporaryDirectory(dir=runs)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.tags = []
        self.path = self.root / "usage.sqlite"
        self.directory = self.root / "runs" / "sample" / "baker" / "league"
        self.tape = self.directory / "tape.json"
        self.trace = self.directory / "trace.json"

    def answer(self, prompt, packet, tag, **options):
        self.tags.append(tag)
        task = tag.split("/")[-2]
        if ".detective." in task:
            choices = packet["可选"]
            for key, label in choices.items():
                if task.startswith("1.") and "抄多久" in label:
                    return {"选": key, "原话": "您每天抄多久？"}
            return {"选": next(iter(choices))}
        if ".initiative." in task:
            return {"选": "quiet"}
        if ".wilson.exchange." in task:
            return {"选": "reply", "回应": "收束"}
        if ".wilson.speak." in task:
            return {"原话": "我可不愿多谈这件事。"}
        if ".audit." in task:
            return {"越界": False, "证词": []}
        if ".narrator." in task:
            return {"旁白": ""}
        if ".floor." in task:
            return {"下一个": "stop"}
        self.fail(task)

    def run_cli(self, *args, steps=1, online=True):
        def usage(path, prefix):
            return {"calls": sum(tag.startswith(prefix) for tag in self.tags)}

        def client(prompt, packet, tag, **options):
            return self.answer(prompt, packet, tag, **options)

        client.path = self.path
        with (
            patch.object(baker, "ROOT", self.root),
            patch.object(baker, "totals", usage),
            patch.object(baker, "Client", return_value=client) as init,
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            baker.main(
                [
                    "--run",
                    "sample",
                    "--cases",
                    "league",
                    "--steps",
                    str(steps),
                    *(["--online"] if online else []),
                    *args,
                ]
            )
            return init

    def read(self, path):
        return json.loads(path.read_text(encoding="utf-8"))

    def test_default_live_and_replayed_speech_attribution(self):
        init = self.run_cli()
        init.assert_called_once_with(MAX_CAP, thinking="live")
        first = self.read(self.tape)
        self.assertEqual(first["kernel"], "live")
        calls = len(self.tags)
        self.assertGreater(calls, 0)
        self.assertTrue(all(tag.startswith("sample/baker/league/") for tag in self.tags))
        self.run_cli(steps=2)
        second = self.read(self.tape)
        trace = self.read(self.trace)
        self.assertEqual((trace["kernel"], second["steps"]), ("live", 2))
        self.assertEqual(trace["usage"]["calls"], len(self.tags))
        self.assertGreater(len(self.tags), calls)
        self.assertTrue(all(tag.split("/")[-2].startswith("2.") for tag in self.tags[calls:]))
        self.assertEqual(len({tag.split("/")[3] for tag in self.tags}), 2)
        event = next(e for e in trace["events"] if e["kind"] == "speech" and e["who"] == "wilson")
        self.assertEqual(first["calls"][event["source_call"]]["原话"], event["text"])
        self.assertEqual(second["calls"][event["source_call"]], first["calls"][event["source_call"]])
        # Current historical Game has the same schema number but cannot take over.
        with self.assertRaises(SystemExit):
            self.run_cli("--kernel", "current", steps=3)
        self.assertEqual(self.read(self.tape), second)

    def test_named_historical_kernels_and_implicit_resume(self):
        for name in ("verified", "current"):
            with self.subTest(kernel=name):
                self.tape.unlink(missing_ok=True)
                self.tags.clear()
                self.run_cli("--kernel", name).assert_called_once_with(MAX_CAP, thinking=True)
                old = self.read(self.tape)
                self.assertEqual(old["schema"], KERNELS[name])
                self.assertNotIn("kernel", old)
                self.assertTrue(all(len(tag.split("/")) == 5 for tag in self.tags))
                self.tags.clear()
                self.run_cli().assert_called_once_with(MAX_CAP, thinking=True)
                self.assertEqual(self.tags, [])
                with self.assertRaises(SystemExit):
                    self.run_cli("--kernel", "live")
                self.assertEqual(self.read(self.tape), old)

    def test_archived_transition_replays_without_network(self):
        previous = self.read(RECORDINGS / "return1" / "league.json")
        self.assertEqual(previous["transition"], 26)
        baker.save(self.tape, previous)
        self.run_cli(steps=previous["steps"])
        self.assertEqual(self.tags, [])
        self.assertEqual(self.read(self.tape), previous)

    def test_no_live_tape_without_online_mode(self):
        with self.assertRaises(SystemExit):
            self.run_cli("--kernel", "live", online=False)
        self.assertFalse(self.tape.exists())
        self.assertFalse(self.tags)
