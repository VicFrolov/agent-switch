"""Verify pane-local account detection without accessing real sign-ins."""
import contextlib
import io
import json
import os
from pathlib import Path
import runpy
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch
import uuid


class PickerTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(temporary.cleanup)
        home = Path(temporary.name)
        self.default = home / ".claude"
        self.other = home / ".local/state/claude-switch/profiles/work"
        for path in (self.default, self.other):
            (path / "sessions").mkdir(parents=True)
        with patch.dict(os.environ, HOME=str(home)):
            self.cli = runpy.run_path(str(Path(__file__).resolve().parents[1] / "claude-switch"))

    def session(self, path, pid):
        record = {"pid": pid, "kind": "interactive", "entrypoint": "cli",
                  "sessionId": str(uuid.uuid4()), "status": "idle"}
        (path / "sessions" / f"{pid}.json").write_text(json.dumps(record))

    def inspect(self, pid):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.cli["remote"]([str(pid), "test-pane"])
        return json.loads(output.getvalue()).get("profile")

    def test_matches_the_foreground_process_across_profiles(self):
        self.session(self.default, 20)
        self.session(self.other, 21)
        self.assertEqual(self.inspect(20), "default")
        self.assertEqual(self.inspect(21), "work")
        self.assertIsNone(self.inspect(22))

    def test_ambiguous_process_is_not_marked_active(self):
        self.session(self.default, 20)
        self.session(self.other, 20)
        with self.assertRaises(self.cli["Problem"]):
            self.inspect(20)

    def test_rex_tab_session_and_machine_boundaries(self):
        cli = self.cli["preview"].__globals__
        tabs = {"s1": [("w1", "One", ["anchor", "a", "b"]), ("w2", "Two", ["c"])],
                "s2": [("w3", "Three", ["d", "e", "f"])]}
        pids = {"anchor": 10, "a": 11, "b": 12, "c": 13, "d": 14, "e": 15, "f": 16}

        def contact(pid, block, selection, timeout):
            self.assertFalse(selection)
            self.assertEqual(pid, pids[block])
            if block == "anchor":
                raise FileNotFoundError
            record = dict(profile="default", id="chat", pid=pid + 100, can_queue=True, idle=True)
            if block == "b":
                record["profile"] = "codex:default"
            if block == "e":
                record["queued"] = "codex:default"
            if block == "f":
                record["profile"] = "work"
            return record

        def select(scope):
            return [row["channel"] for row in cli["preview"](scope, "anchor", "work")["rows"]]

        with patch.object(Path, "is_socket", return_value=True), patch.dict(
            cli, rex=lambda *args: "s1\ns2\n", windows=tabs.get,
            foreground=lambda session, block: pids[block], contact=contact
        ):
            self.assertEqual(select("tab"), ["a"])
            self.assertEqual(select("session"), ["a", "c"])
            self.assertEqual(select("rex"), ["a", "c", "d"])
            with self.assertRaises(cli["Problem"]):
                cli["preview"]("session", "missing", "work")

    def test_never_switch_a_replaced_moved_or_unsaved_chat(self):
        cli = self.cli["advance"].__globals__
        row = dict(launcher=7, child=8, chat="original", source="default", status="idle",
                   channel="pane", session="s1", window="w1")
        state = dict(profile="default", id="original", pid=8, idle=True)

        def inspect(pid, block, selection, timeout):
            self.assertFalse(selection, "Unexpected mutation")
            return state

        with patch.dict(cli, contact=inspect, windows=lambda s: [("w2", "Other", ["pane"])]):
            with patch.dict(state, id="different"):
                self.assertIn("changed", cli["advance"](row, "work"))
            with patch.dict(state, pid=123):
                self.assertIn("changed", cli["advance"](row, "work"))
            with patch.dict(state, idle=False):
                self.assertEqual(cli["advance"](row, "work"), "waiting for idle")
            with patch.dict(cli, resume_args=lambda sid: []):
                self.assertIn("no saved", cli["advance"](row, "work"))
            with patch.dict(cli, resume_args=lambda sid: ["--resume", sid]):
                with self.assertRaisesRegex(cli["Problem"], "moved"):
                    cli["advance"](row, "work")

    def test_last_scope_is_automatic_and_separate_per_agent(self):
        read = self.cli["last_scopes"]
        remember = self.cli["remember_scope"]
        self.assertEqual(read(), {"claude": "pane", "codex": "pane"})
        remember("claude", "rex")
        self.assertEqual(read(), {"claude": "rex", "codex": "pane"})
        remember("codex", "session")
        self.assertEqual(read(), {"claude": "rex", "codex": "session"})
        for args in (("claude", "all"), ("unknown", "session"), ("codex", "split")):
            with self.assertRaises(self.cli["Problem"]):
                remember(*args)
        self.assertEqual(read(), {"claude": "rex", "codex": "session"})

    def test_older_picker_preferences_are_read_once(self):
        self.cli["SETTINGS"].write_text('{"default":"pane","last":"session","remember":true}')
        self.assertEqual(self.cli["last_scopes"](), {"claude": "session", "codex": "session"})
        self.cli["remember_scope"]("claude", "pane")
        self.assertEqual(json.loads(self.cli["SETTINGS"].read_text()), {"claude": "pane", "codex": "session"})

    def test_usage_screen_excludes_model_specific_and_extra_limits(self):
        import datetime
        reset = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=2)
        clock = reset.strftime("%I:%M%p")
        day = reset.strftime("%b %d")
        screen = (
            f"Current session    11% used Resets {clock} (UTC) "
            f"Current week (all models) 100% used Rese s {day} at {clock} (UTC) "
            f"Current week (Other model) 99% used Resets {day} at {clock} (UTC) "
            f"Usage credits 35% used Resets {day} at {clock} (UTC)"
        )
        rows = self.cli["claude_windows"](screen.encode())
        self.assertEqual([(mins, used) for mins, used, _ in rows], [(300, 11), (10080, 100)])
        self.assertFalse(self.cli["claude_windows"](b"Current week (Other) 35% used"))
        self.assertFalse(self.cli["claude_windows"](b"Loading usage data"))
        self.assertFalse(self.cli["claude_windows"](b"Current session 99% used Resets 1pm (Unknown/Zone)"))

    def test_never_opens_usage_in_a_folder_without_saved_trust(self):
        with patch("subprocess.Popen") as spawn:
            self.cli["claude_usage"]("default")
            spawn.assert_not_called()

    def test_claude_limit_cache_is_private_and_preserves_existing_status_line(self):
        home = self.default.parent
        installed = home / ".local/bin/claude-switch"
        installed.parent.mkdir()
        installed.symlink_to(Path(self.cli["__file__"]).resolve())
        settings = self.default / "settings.json"
        settings.write_text(json.dumps({"statusLine": {"type": "command", "command": "cat", "padding": 2}}))
        before = settings.read_bytes()
        payload = json.dumps({"transcript_path": "never-store-this", "rate_limits": {
            "five_hour": {"used_percentage": 36.5, "resets_at": int(time.time()) + 600},
            "seven_day": {"used_percentage": 100, "resets_at": int(time.time()) + 1200},
        }}).encode()
        with self.cli["metered_args"]("default", ["--settings", '{"model":"example"}']) as args:
            path = Path(args[1])
            overlay = json.loads(path.read_bytes())
            self.assertEqual(overlay["model"], "example")
            self.assertEqual(overlay["statusLine"]["padding"], 2)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            result = subprocess.run(["/bin/sh", "-c", overlay["statusLine"]["command"]], cwd=home,
                                    env=dict(os.environ, HOME=str(home)), input=payload, capture_output=True, check=True)
            self.assertEqual(result.stdout, payload)
        self.assertFalse(path.exists())
        self.assertEqual(settings.read_bytes(), before)
        cache = self.cli["cache_file"]("default")
        self.assertEqual(cache.stat().st_mode & 0o777, 0o600)
        self.assertNotIn("never-store-this", cache.read_text())
        self.assertIn("5h 36.5%", self.cli["usage"]("default")["usage"])
        self.assertIn("7d 100%", self.cli["usage"]("default")["usage"])
        self.assertFalse(self.cli["usage"]("work"))
        with patch("time.time", return_value=time.time() + 1300):
            self.assertFalse(self.cli["usage"]("default"))
        (home / ".claude.json").write_text(json.dumps({"oauthAccount": {"emailAddress": "changed@example.org"}}))
        self.assertFalse(self.cli["usage"]("default"))

    def test_codex_app_server_reports_actual_windows_and_token_totals(self):
        home = self.default.parent
        binary = home / ".local/bin/codex"
        binary.parent.mkdir()
        binary.write_text('''#!/usr/bin/env python3
import sys, json, os, time
assert sys.argv[1:] == ["app-server"]
assert os.environ["CODEX_HOME"].endswith("/codex/work")
for line in sys.stdin:
    request = json.loads(line)
    method = request["method"]
    if method == "initialized":
        continue
    if method == "initialize":
        result = {"userAgent": "test"}
    elif method == "account/rateLimits/read":
        result = {"rateLimitsByLimitId": {"codex": {"primary": {
            "usedPercent": 88, "windowDurationMins": 10080, "resetsAt": int(time.time()) + 60
        }}}}
    elif method == "account/usage/read":
        result = {"summary": {"lifetimeTokens": 1234}, "threadUsage": ["never-store-this"]}
    else:
        raise ValueError(method)
    print(json.dumps({"id": request["id"], "result": result}), flush=True)
''')
        binary.chmod(0o700)
        (self.cli["CODEX_PROFILES"] / "work").mkdir(parents=True)
        with patch.dict(os.environ, PATH=str(binary.parent) + os.pathsep + os.environ["PATH"]):
            self.cli["codex_usage"]("codex:work")
        cached = self.cli["usage"]("codex:work")
        self.assertIn("7d 88% used", cached["usage"])
        self.assertIn("1,234 lifetime tokens", cached["details"])
        self.assertNotIn("never-store-this", self.cli["cache_file"]("codex:work").read_text())
        self.assertFalse(self.cli["usage"]("codex:default"))

    def test_terminal_picker_marks_only_the_active_row(self):
        with patch("builtins.input", return_value=""), contextlib.redirect_stdout(io.StringIO()) as out:
            self.cli["choose"]("work")
        self.assertIn("☐  default", out.getvalue())
        self.assertIn("☑︎  work  ·  Active", out.getvalue())
        self.assertEqual(out.getvalue().count("☑"), 1)


if __name__ == "__main__":
    unittest.main()
