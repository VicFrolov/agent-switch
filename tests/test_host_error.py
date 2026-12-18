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


if __name__ == "__main__":
    unittest.main()
