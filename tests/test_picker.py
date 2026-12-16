"""Verify pane-local account detection without accessing real sign-ins."""
import contextlib
import io
import json
import os
from pathlib import Path
import runpy
import tempfile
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

    def test_terminal_picker_marks_only_the_active_row(self):
        with patch("builtins.input", return_value=""), contextlib.redirect_stdout(io.StringIO()) as out:
            self.cli["choose"]("work")
        self.assertIn("☐  default", out.getvalue())
        self.assertIn("☑︎  work  ·  Active", out.getvalue())
        self.assertEqual(out.getvalue().count("☑"), 1)


if __name__ == "__main__":
    unittest.main()
