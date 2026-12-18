"""Test nickname prompts without launching a browser or using real profiles."""
import contextlib
import io
import json
import runpy
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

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


class LoginTests(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.home = Path(home.name)
        self.profiles = self.home / ".local/state/claude-switch/profiles"
        self.work = self.profiles / "work"
        self.work.mkdir(parents=True)
        (self.home / ".claude/projects").mkdir(parents=True)
        self.profile(self.home, "first@example.org")
        self.profile(self.work, "second@example.org")
        binary = self.home / ".local/bin/claude"
        binary.parent.mkdir(parents=True)
        binary.write_text('''#!/usr/bin/env python3
from pathlib import Path
import json, os, sys
home = Path.home()
directory = Path(os.environ.get("CLAUDE_CONFIG_DIR", home))
config = directory / ".claude.json"
with (home / "calls").open("a") as stream:
    print(json.dumps([str(directory.relative_to(home)), sys.argv[1:]]), file=stream)
if sys.argv[1:3] == ["auth", "login"] and os.getenv("BROWSER_ACCOUNT"):
    config.write_text(json.dumps(dict(oauthAccount=dict(emailAddress=os.environ["BROWSER_ACCOUNT"]))))
if sys.argv[1:3] == ["auth", "status"]:
    email = json.loads(config.read_text())["oauthAccount"]["emailAddress"]
    print(json.dumps(dict(loggedIn=True, authMethod="claude.ai", email=email)))
''')
        binary.chmod(0o700)
        self.env = dict(HOME=str(self.home), PATH=os.environ["PATH"])
        self.calls = self.home / "calls"

    def profile(self, folder, email):
        (folder / ".claude.json").write_text(json.dumps({"oauthAccount": {"emailAddress": email}}))

    def invoke(self, *args, text="", success=True, **env):
        result = subprocess.run([sys.executable, CLI, *args], text=True, input=text, cwd=self.home,
                                env=dict(self.env, **env), capture_output=True, timeout=5)
        self.assertEqual(result.returncode == 0, success, result.stderr)
        return result.stdout + result.stderr

    def interactive(self, args, answers, **env):
        with patch.dict(os.environ, dict(self.env, **env), clear=True):
            cli = runpy.run_path(str(CLI))
            with contextlib.redirect_stdout(io.StringIO()), patch("sys.stdin.isatty", return_value=True), \
                    patch("builtins.input", side_effect=answers), patch("os.execv", side_effect=SystemExit) as direct, \
                    patch("sys.stdout.isatty", return_value=True):
                with contextlib.suppress(SystemExit):
                    cli["main"](["_claude", *args])
                return direct.call_args

    def test_picker_cancels_or_refreshes_only_selected_profile(self):
        self.invoke("login", text="\n")
        self.assertIsNone(self.interactive(["auth", "login"], [""]))
        self.assertFalse(self.calls.exists())
        before = (self.home / ".claude.json").read_bytes()
        self.assertIsNone(self.interactive(["auth", "login", "--sso"], ["2"]))
        calls = list(map(json.loads, self.calls.read_text().splitlines()))
        self.assertEqual(calls[0][1], ["auth", "login", "--sso", "--email", "second@example.org"])
        self.assertEqual([c[0] for c in calls], [str(self.work.relative_to(self.home))] * 2)
        self.assertEqual(before, (self.home / ".claude.json").read_bytes())
        self.invoke("login", text="default\n", CLAUDE_CONFIG_DIR=str(self.work))
        self.assertEqual(json.loads(self.calls.read_text().splitlines()[2]), [".", ["auth", "login", "--email", "first@example.org"]])

    def test_new_account_shares_projects_and_has_its_own_login(self):
        self.invoke("login", text="+\nTeam\n", BROWSER_ACCOUNT="third@example.org")
        self.assertTrue((self.profiles / "team/projects").samefile(self.home / ".claude/projects"))
        self.assertIn("team   third@example.org", self.invoke("list"))
        self.assertIn("default   first@example.org", self.invoke("list"))

    def test_reject_conflicting_email_before_opening_the_browser(self):
        result = self.invoke("login", "default", "--email", "SECOND@example.org", success=False)
        self.assertIn("already saved as work", result)
        self.assertFalse(self.calls.exists())

    def test_picker_does_not_replace_a_known_email_with_a_new_one(self):
        with patch.dict(os.environ, self.env, clear=True):
            cli = runpy.run_path(str(CLI))
            with patch("builtins.input", return_value="1"), contextlib.redirect_stdout(io.StringIO()), \
                    self.assertRaisesRegex(cli["Problem"], "Choose"):
                cli["login_picker"](["--email=third@example.org"])
        self.assertFalse(self.calls.exists())
        self.invoke("login", "default", "--email", "third@example.org", BROWSER_ACCOUNT="third@example.org")
        self.assertIn("default   third@example.org", self.invoke("list"))

    def test_duplicate_browser_login_is_visible_and_repairable(self):
        warning = self.invoke("login", "default", BROWSER_ACCOUNT="SECOND@example.org", success=False)
        self.assertIn("same login as work", warning)
        self.assertNotIn("Saved default", warning)
        self.assertIn("Same login as work", self.invoke("list"))
        profiles = json.loads(self.invoke("_profiles"))
        self.assertEqual(profiles[0]["duplicate"], "work")
        self.assertEqual(profiles[1]["duplicate"], "default")
        self.assertNotIn("duplicate", profiles[2])
        self.interactive(["auth", "login"], ["default", "first@example.org"], BROWSER_ACCOUNT="first@example.org")
        self.assertNotIn("Same login", self.invoke("list"))
        self.assertIn("work   second@example.org", self.invoke("list"))

    def test_unexpected_browser_identity_is_not_reported_as_success(self):
        warning = self.invoke("login", "work", BROWSER_ACCOUNT="third@example.org", success=False)
        self.assertIn("Expected second@example.org", warning)
        self.assertNotIn("Saved work", warning)

    def test_passthrough_preserves_help_status_custom_config_and_console(self):
        for args, options in ((["auth", "login", "--help"], {}), (["auth", "status"], {}),
                              (["auth", "login", "--console"], {}), (["auth", "login"], {"CLAUDE_CONFIG_DIR": "/custom"})):
            with self.subTest(args=args, options=options):
                call = self.interactive(args, [], **options)
                self.assertEqual(call.args[1], ["claude", *args])
        self.assertFalse(self.calls.exists())


if __name__ == "__main__":
    unittest.main()
