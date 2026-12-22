"""Check the message shown for a connected Mac that cannot run Agent Switch."""
import importlib.machinery
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

CLI = Path(__file__).resolve().parents[1] / "claude-switch"
loader = importlib.machinery.SourceFileLoader("claude_switch", str(CLI))
cs = importlib.util.module_from_spec(importlib.util.spec_from_loader("claude_switch", loader))
loader.exec_module(cs)


class HostErrorTests(unittest.TestCase):
    def test_missing_install_is_named(self):
        error = cs.Problem('Could not reach the local Rex session. Error: no action named '
                           '"agent_accounts_host". Run "rex actions" to list them.')
        self.assertIn("not installed", cs.host_error(error))

    def test_other_rex_failures_stay_generic(self):
        self.assertIn("Unreachable or incompatible", cs.host_error(cs.Problem("Could not reach the local Rex session. timeout")))

    def test_specific_problems_pass_through(self):
        self.assertEqual(cs.host_error(cs.Problem("Profile missing.")), "Profile missing.")


class RexPathTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.fake = self.home / "Rex Server/bin/rex"
        self.fake.parent.mkdir(parents=True)
        self.fake.write_text("#!/bin/sh\necho recorded\n")
        self.fake.chmod(0o700)
        self.record = self.home / ".config/claude-switch/.rex-path"
        self.record.parent.mkdir(parents=True)
        self.record.write_text(str(self.fake) + "\n")
        for change in (patch.object(cs, "HOME", self.home),
                       patch.dict(os.environ, {"PATH": "/usr/bin:/bin", "REX_BIN_DIR": ""})):
            change.start()
            self.addCleanup(change.stop)

    def test_recorded_path_is_used_when_path_is_short(self):
        self.assertEqual(cs.rex("anything").strip(), "recorded")

    def test_explicit_rex_locations_take_precedence(self):
        other = self.home / "rex"
        other.write_text("#!/bin/sh\necho preferred\n")
        other.chmod(0o700)
        for key in ("PATH", "REX_BIN_DIR"):
            with self.subTest(key=key), patch.dict(os.environ, {key: str(self.home)}):
                self.assertEqual(cs.rex("anything").strip(), "preferred")

    def test_invalid_record_uses_bundle_or_fails_closed(self):
        for value in (b"", b"\xff", os.fsencode(os.path.relpath(self.fake)), b"/bin/sh", b"/missing/rex"):
            with self.subTest(value=value):
                self.record.write_bytes(value)
                with self.assertRaisesRegex(cs.Problem, "Rex CLI unavailable"):
                    cs.rex("anything")
        self.record.write_text(str(self.fake))
        self.fake.chmod(0o600)
        bundle = self.home / "Library/Application Support/com.superlogical.rex/RexServer/Versions/Current/Rex Server.app/Contents/MacOS/rex"
        bundle.parent.mkdir(parents=True)
        bundle.write_text("#!/bin/sh\necho bundle\n")
        bundle.chmod(0o700)
        self.assertEqual(cs.rex("anything").strip(), "bundle")

    def test_update_rejects_relative_record_before_changing_path(self):
        picker = self.home / ".config/rex/accounts.lua"
        picker.parent.mkdir()
        picker.touch()
        self.record.write_text(os.path.relpath(self.fake))
        with self.assertRaisesRegex(cs.Problem, "Open a shell with Rex"):
            cs.update_install()
        self.assertEqual(os.environ["PATH"], "/usr/bin:/bin")


if __name__ == "__main__":
    unittest.main()
