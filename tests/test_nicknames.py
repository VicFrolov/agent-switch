"""Test nickname prompts without launching a browser or using real profiles."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

CLI = Path(__file__).resolve().parents[1] / "claude-switch"


class NicknameTests(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.env = dict(os.environ, HOME=home.name)
        self.profiles = Path(home.name) / ".local/state/claude-switch/profiles"
        (self.profiles / "team-account").mkdir(parents=True)

    def invoke(self, cmd, text):
        return subprocess.run([sys.executable, CLI, cmd], env=self.env, text=True, input=text,
                              capture_output=True, timeout=5, check=True).stdout

    def test_nicknames(self):
        for value, expected in [("Personal", "personal"), (" Work   Account  ", "work-account"),
                                ("Team_One-2", "team_one-2")]:
            self.assertEqual(json.loads(self.invoke("_nickname", value)), {"name": expected})

    def test_codex_uses_an_independent_nickname(self):
        result = subprocess.run([sys.executable, CLI, "_nickname", "codex"], env=self.env, text=True,
                                input="Team Account", capture_output=True, timeout=5, check=True)
        self.assertEqual(json.loads(result.stdout), {"name": "codex:team-account"})

    def test_retry_messages(self):
        for value, reason in [("", "Start"), ("../bad", "Start"), ("1", "Start"),
                              ("a@example.org", "email"), ("LOGIN", "command"),
                              ("Team Account", "taken"), ("Default", "taken")]:
            self.assertIn(reason, json.loads(self.invoke("_nickname", value))["error"])

    def test_interactive_retry_then_cancel(self):
        output = self.invoke("add", "team account\na@example.org\n\n")
        self.assertIn("taken", output)
        self.assertIn("Enter your email at sign-in", output)
        self.assertEqual([item.name for item in self.profiles.iterdir()], ["team-account"])


if __name__ == "__main__":
    unittest.main()
