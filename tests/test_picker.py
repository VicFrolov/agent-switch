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

    def test_terminal_picker_marks_only_the_active_row(self):
        with patch("builtins.input", return_value=""), contextlib.redirect_stdout(io.StringIO()) as out:
            self.cli["choose"]("work")
        self.assertIn("☐  default", out.getvalue())
        self.assertIn("☑︎  work  ·  Active", out.getvalue())
        self.assertEqual(out.getvalue().count("☑"), 1)


if __name__ == "__main__":
    unittest.main()
