"""Check the message shown for a connected Mac that cannot run Agent Switch."""
import importlib.machinery
import importlib.util
from pathlib import Path
import unittest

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
    def test_recorded_path_is_used_when_path_is_short(self):
        import os, stat, tempfile
        with tempfile.TemporaryDirectory() as home:
            home = Path(home)
            fake = home / "bin/rex"
            fake.parent.mkdir()
            fake.write_text("#!/bin/sh\necho recorded\n")
            fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
            (home / ".config/claude-switch").mkdir(parents=True)
            (home / ".config/claude-switch/.rex-path").write_text(str(fake) + "\n")
            saved = (cs.HOME, os.environ.get("PATH"), os.environ.pop("REX_BIN_DIR", None))
            cs.HOME, os.environ["PATH"] = home, "/usr/bin:/bin"
            try:
                self.assertEqual(cs.rex("anything").strip(), "recorded")
            finally:
                cs.HOME, os.environ["PATH"] = saved[0], saved[1]
                if saved[2]:
                    os.environ["REX_BIN_DIR"] = saved[2]


if __name__ == "__main__":
    unittest.main()
