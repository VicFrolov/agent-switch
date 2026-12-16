"""Offline checks for the live test's pass and fail conditions."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import uuid

import two_accounts as test


class AccountChecks(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.home = Path(self.scratch.name).resolve()
        self.default = self.home / ".claude"
        self.other = self.home / ".local/state/claude-switch/profiles/second"
        (self.default / "projects").mkdir(parents=True)
        self.other.mkdir(parents=True)
        (self.other / "projects").symlink_to(self.default / "projects")
        config = patch.multiple(test, DEFAULT=self.default, PROFILES=self.other.parent)
        config.start()
        self.addCleanup(config.stop)
        self.sid = str(uuid.uuid4())

    def login(self, path, email):
        status = {"configDirectory": str(path), "projectsDirectory": str(path / "projects"),
                  "email": email, "authMethod": "claude.ai", "loggedIn": True}
        return subprocess.CompletedProcess([], 0, stdout=json.dumps(status))

    def test_same_login_cannot_pass(self):
        responses = [self.login(self.default, "first@example.invalid"),
                     self.login(self.other, "First@example.invalid")]
        with patch.object(test.subprocess, "run", side_effect=responses):
            with self.assertRaisesRegex(SystemExit, "same email"):
                test.preflight("second", self.home)

    def test_distinct_logins(self):
        responses = [self.login(self.default, "first@example.invalid"),
                     self.login(self.other, "second@example.invalid")]
        with patch.object(test.subprocess, "run", side_effect=responses):
            self.assertEqual(len(test.preflight("second", self.home)), 2)

    def test_ids_and_mcp_instance(self):
        with patch.dict(os.environ, CLAUDE_CONFIG_DIR=str(self.default), CLAUDE_CODE_SESSION_ID=self.sid):
            self.assertFalse(test.check(self.home, "other-chat", "second", "one", "start")[0])
            self.assertTrue(test.check(self.home, self.sid, "second", "one", "start")[0])
            code = test.events(self.home)[0]["next"]
            self.assertFalse(test.check(self.home, self.sid, "second", "two", code)[0])
            os.environ["CLAUDE_CONFIG_DIR"] = str(self.other)
            self.assertFalse(test.check(self.home, self.sid, "second", "one", code)[0])
            self.assertFalse(test.check(self.home, self.sid, "second", "two", "wrong")[0])
            self.assertEqual(len(test.events(self.home)), 1)

    def test_only_copies_of_the_original_chat_are_accepted(self):
        projects = self.default / "projects"
        folder = projects / "scratch"
        folder.mkdir()
        copy, returned, unrelated = (str(uuid.uuid4()) for _ in range(3))
        for child, parent in [(copy, self.sid), (returned, copy), (unrelated, unrelated)]:
            record = {"type": "derived-from", "sessionId": child,
                      "sessions": [{"type": "claude_code_session", "id": parent, "via": "branch"}]}
            (folder / (child + ".jsonl")).write_text(json.dumps(record) + "\n")
        self.assertTrue(test.continues(copy, self.sid, projects))
        self.assertTrue(test.continues(returned, self.sid, projects))
        self.assertFalse(test.continues(unrelated, self.sid, projects))
        self.assertFalse(test.continues(None, self.sid, projects))

    def test_three_stdio_connections(self):
        code = "start"
        for profile in [self.default, self.other, self.default]:
            env = dict(os.environ, HOME=str(self.home), CLAUDE_CONFIG_DIR=str(profile),
                       CLAUDE_CODE_SESSION_ID=self.sid)
            requests = [
                {"method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                {"method": "tools/list"},
                {"method": "tools/call", "params": {"name": "check_handoff", "arguments": {"code": code}}},
            ]
            wire = "".join(json.dumps(dict(req, id=i, jsonrpc="2.0")) + "\n"
                           for i, req in enumerate(requests))
            result = subprocess.run([sys.executable, test.HERE, "--serve", self.home, self.sid, "second"],
                                    env=env, text=True, input=wire, capture_output=True, check=True, timeout=10)
            ready, tools, call = [json.loads(line)["result"] for line in result.stdout.splitlines()]
            self.assertEqual(ready["serverInfo"]["name"], "handoff-test")
            self.assertEqual(tools["tools"][0]["name"], "check_handoff")
            self.assertFalse(call["isError"])
            code = test.events(self.home)[-1]["next"]
        self.assertEqual(len({row["server"] for row in test.events(self.home)}), 3)


if __name__ == "__main__":
    unittest.main()
