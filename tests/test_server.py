"""The launcher must never silently replace an online run with a script."""
from types import SimpleNamespace
import time
import unittest
from unittest.mock import patch

import server
from model import ModelError


def browser_fixture(prompt, packet, tag, **options):
    """Test double for two inspections, then a network failure. No provider access."""
    task = tag.split("/")[-2]
    if task in ("1.holmes.detective.1", "2.holmes.detective.1"):
        wanted = "旧报" if task.startswith("1.") else "白硬纸板"
        for key, action in packet["可选"].items():
            if wanted in action:
                if wanted == "旧报":
                    time.sleep(4)  # Let the browser display the non-blocking stage indicator.
                return {"选": key}
    if ".initiative." in task and "quiet" in packet["可选"]:
        return {"选": "quiet"}
    if ".narrator." in task:
        return {"旁白": ""}
    raise ModelError("test_unavailable")


def options(*, offline=False, online=False, cap=45):
    return SimpleNamespace(offline=offline, online=online, cap=cap)


class Launcher(unittest.TestCase):
    @patch("server.Client")
    @patch("server.getpass.getpass")
    @patch("server.os.getenv", return_value="test-key")
    def test_auto_detect_and_explicit_archive(self, env, read, client):
        self.assertIsNone(server.choose_client(options(offline=True)))
        env.assert_not_called()
        self.assertIs(server.choose_client(options()), client.return_value)
        client.assert_called_once_with(45, key="test-key", thinking="live")
        read.assert_not_called()

    @patch("server.Client")
    @patch("server.getpass.getpass", side_effect=["  ", "test-key", ""])
    @patch("server.sys.stdin.isatty", return_value=True)
    @patch("server.os.getenv", return_value="")
    @patch("builtins.print")
    def test_prompt_and_blank_input(self, output, env, tty, read, client):
        self.assertIsNone(server.choose_client(options()))
        self.assertIs(server.choose_client(options()), client.return_value)
        client.assert_called_once_with(45, key="test-key", thinking="live")
        with self.assertRaisesRegex(ValueError, "密钥"):
            server.choose_client(options(online=True))
        self.assertNotIn("test-key", str(output.mock_calls))

    @patch("server.getpass.getpass")
    @patch("server.sys.stdin.isatty", return_value=False)
    @patch("server.os.getenv", return_value="")
    def test_noninteractive_start_never_waits_for_input(self, env, tty, read):
        self.assertIsNone(server.choose_client(options()))
        with self.assertRaisesRegex(ValueError, "密钥"):
            server.choose_client(options(online=True))
        read.assert_not_called()

    @patch("server.Client")
    @patch("server.os.getenv", return_value="test-key")
    def test_reject_invalid_caps_before_serving(self, env, client):
        for cap in (0, -1, server.MAX_CAP + 1, float("nan")):
            with self.assertRaisesRegex(ValueError, "预算"):
                server.choose_client(options(cap=cap))
        client.assert_not_called()
