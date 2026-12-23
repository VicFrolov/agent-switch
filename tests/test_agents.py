"""Exercise real PTYs and control messages with two disposable agent executables."""
import hashlib
import json
import os
from pathlib import Path
import pty
import subprocess
import sys
import tempfile
import threading
import time
import unittest

CLI = Path(__file__).resolve().parents[1] / "claude-switch"
PROVIDER = '''#!/usr/bin/env python3
import json, os, sys, uuid
from pathlib import Path
home = Path.home()
if sys.argv[1:2] == ["auth"]:
    print(json.dumps({"loggedIn": True, "authMethod": "claude.ai"}))
    sys.exit()
codex = Path(sys.argv[0]).name == "codex"
path = Path(os.environ["CODEX_HOME"]) if codex else Path(os.environ.get("CLAUDE_CONFIG_DIR", home / ".claude"))
if codex and sys.argv[1:] == ["app-server"]:
    for line in sys.stdin:
        request = json.loads(line)
        if request["method"] == "initialize":
            result = {"userAgent": "test"}
        elif request["method"] == "account/read":
            assert request["params"] == {"refreshToken": False}
            login = path / "test-account"
            account = json.loads(login.read_text()) if login.exists() else {"type": "chatgpt", "email": "work@example.org"}
            if os.getenv("TEST_OVERRIDE") and os.getenv(os.environ["TEST_OVERRIDE"]):
                account = {"type": "apiKey"}
            result = {"account": account}
        else:
            continue
        print(json.dumps({"id": request["id"], "result": result}), flush=True)
    sys.exit()
if not codex:
    sid = sys.argv[sys.argv.index("--resume") + 1] if "--resume" in sys.argv else str(uuid.uuid4())
    if "--fork-session" in sys.argv:
        assert os.getenv("CLAUDE_CODE_DISABLE_ACCOUNT_DIALOG") == "1"
        assert (path / "projects/test" / (sid + ".jsonl")).is_file()
        sid = str(uuid.uuid4())
    else:
        assert "CLAUDE_CODE_DISABLE_ACCOUNT_DIALOG" not in os.environ
    (path / "sessions").mkdir(exist_ok=True)
    (path / "projects/test").mkdir(exist_ok=True)
    (path / "projects/test" / (sid + ".jsonl")).write_text("{}")
    record = dict(pid=os.getpid(), kind="interactive", entrypoint="cli", status="idle", sessionId=sid, cwd=os.getcwd())
    (path / "sessions" / (str(os.getpid()) + ".json")).write_text(json.dumps(record))
with (home / "launches").open("a") as log:
    print(json.dumps([str(path.relative_to(home)), sys.argv[1:]]), file=log)
if sys.argv[1:2] == ["login"]:
    sys.exit()
sys.exit(0 if input() == "/exit" else 1)
'''


class AgentTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(scratch.cleanup)
        self.home = Path(scratch.name).resolve()
        binary = self.home / ".local/bin"
        binary.mkdir(parents=True)
        (self.home / ".claude/projects").mkdir(parents=True)
        (self.home / ".local/state/claude-switch/profiles/work").mkdir(parents=True)
        for name in ("claude", "codex"):
            path = binary / name
            path.write_text(PROVIDER)
            path.chmod(0o700)
        self.env = dict(PATH=str(binary) + os.pathsep + os.environ["PATH"],
                        HOME=str(self.home), REX_BLOCK="test", TERM="xterm")

    def invoke(self, *args, check=True):
        return subprocess.run([sys.executable, CLI, *args], env=self.env, text=True,
                              capture_output=True, check=check, timeout=5)

    def launch(self, *args, executable=CLI):
        self.master, slave = pty.openpty()
        self.addCleanup(os.close, self.master)
        self.agent = subprocess.Popen([sys.executable, executable, *args], env=self.env, cwd=self.home,
                                      stdin=slave, stdout=slave, stderr=subprocess.PIPE, start_new_session=True)
        os.close(slave)
        self.addCleanup(self.agent.stderr.close)
        def drain():
            try:
                while os.read(self.master, 4096):
                    pass
            except OSError:
                pass
        reader = threading.Thread(target=drain, daemon=True)
        reader.start()
        self.addCleanup(reader.join, 2)
        self.addCleanup(self.close)

    def close(self):
        if self.agent.poll() is None:
            os.write(self.master, b"/exit\n")
            try:
                self.agent.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.agent.terminate()
                self.agent.wait(timeout=2)

    def query(self, *args, block="test", check=True):
        result = self.invoke("_rex", str(self.agent.pid), block, *args, check=check)
        return json.loads(result.stdout) if result.returncode == 0 else {}

    def wait_profile(self, name, launches):
        end = time.monotonic() + 6
        while time.monotonic() < end:
            if self.agent.poll() is not None:
                self.fail(self.agent.stderr.read().decode(errors="replace"))
            state = self.query(check=False)
            path = self.home / "launches"
            if path.exists() and len(path.read_text().splitlines()) == launches and state.get("profile") == name:
                return state
            time.sleep(.04)
        self.fail(f"{name} did not start, launcher exit {self.agent.poll()}")

    def setup_work_login(self):
        account = dict(emailAddress="work@example.org", accountUuid="user-1", organizationUuid="org-1")
        path = self.home / ".local/state/claude-switch/profiles/work/.claude.json"
        path.write_text(json.dumps(dict(oauthAccount=account)))
        (self.home / ".local/bin/claude").write_text(PROVIDER.replace(
            '"loggedIn": True', '"loggedIn": True, "email": "work@example.org", "orgId": "org-1"'))

    def test_mcp_servers_carry_over_once(self):
        self.setup_work_login()
        default = self.home / ".claude.json"
        config = self.home / ".local/state/claude-switch/profiles/work/.claude.json"
        account = json.loads(config.read_text())["oauthAccount"]
        def launch(count):
            self.launch("work")
            self.wait_profile("work", count)
            self.close()
            saved = json.loads(config.read_text())
            self.assertEqual(saved["oauthAccount"], account)
            return saved
        default.write_text(json.dumps(dict(oauthAccount={"emailAddress": "home@example.org"},
                                           mcpServers={"one": {"command": "a"}, "two": {"command": "b"}})))
        saved = json.loads(config.read_text())
        saved["mcpServers"] = {"two": {"command": "own"}}
        config.write_text(json.dumps(saved))
        lock = config.with_name(".claude.json.lock")
        lock.mkdir()
        self.assertEqual(launch(1)["mcpServers"], {"two": {"command": "own"}})
        lock.rmdir()
        saved = launch(2)
        self.assertEqual(saved["mcpServers"], {"one": {"command": "a"}, "two": {"command": "own"}})
        self.assertFalse(lock.exists())
        self.assertEqual(config.stat().st_mode & 0o777, 0o600)
        # A server removed from this profile stays removed. A new default server still arrives.
        del saved["mcpServers"]["one"]
        config.write_text(json.dumps(saved))
        shared = json.loads(default.read_text())
        shared["mcpServers"]["three"] = {"command": "c"}
        default.write_text(json.dumps(shared))
        self.assertEqual(launch(3)["mcpServers"], {"two": {"command": "own"}, "three": {"command": "c"}})

    def test_two_macs_preview_then_resume_each_local_chat(self):
        remote = AgentTests()
        remote.setUp()
        self.addCleanup(remote.doCleanups)
        router = """#!/usr/bin/env python3
import json, os, subprocess, sys
from pathlib import Path
args = sys.argv[4:]
home = Path.home()
if args[:1] == ["-S"]:
    assert args[1] == "Mini"
    home = Path(os.environ["PEER_HOME"])
    args = args[2:]
if args[0] == "hosts":
    print(json.dumps({"hosts": [{"status": "reachable", "label": "Mini"}]}))
elif args[0] == "api":
    print(json.dumps({"host_id": home.name}))
elif args[0] == "ls":
    print("s")
elif args[0] == "session":
    pane = dict(block_id="test", creator_name="com.superlogical.terminal", host_id=home.name)
    window = dict(window_id="w", layers=[dict(blocks=[pane])])
    print(json.dumps(dict(session_id="s", windows=[window])))
elif args[0] == "block":
    print(json.dumps({"foreground":{"pid":int((home / "launcher").read_text())}}))
elif args[0] == "do":
    assert args[1:6] == ["agent_accounts_host", "-s", "s", "-b", "test"]
    request = json.loads(args[args.index("--args")+1])["request"]
    reply = subprocess.check_output([sys.executable, os.environ["TEST_CLI"], "_host"],
        input=request, text=True, env=dict(os.environ, HOME=str(home), PATH=str(home/".local/bin")+":"+os.environ["PATH"]))
    print(json.dumps(dict(reply=reply)))
else:
    sys.exit(1)
"""
        before = []
        for host in (self, remote):
            host.env.update(PEER_HOME=str(remote.home), TEST_CLI=str(CLI))
            binary = host.home / ".local/bin"
            (binary / "rex").write_text(router)
            (binary / "rex").chmod(0o700)
            host.setup_work_login()
            host.launch("default")
            (host.home / "launcher").write_text(str(host.agent.pid))
            before.append(host.wait_profile("default", 1)["id"])
        def group(*args):
            result = subprocess.run([sys.executable, CLI, "_group", *args], env=self.env, text=True,
                                    capture_output=True, check=True, timeout=25)
            return json.loads(result.stdout)
        preview = group("connected", "test", "work")
        self.assertTrue(preview["available"])
        self.assertEqual(len(preview["rows"]), 2)
        self.assertIn("Mini", preview["rows"][1]["place"])
        self.assertFalse(any((h.home / ".local/state/claude-switch/switch.json").exists() for h in (self, remote)))
        group("connected", "test", "work", preview["stamp"])
        after = [host.wait_profile("work", 2)["id"] for host in (self, remote)]
        for index, host in enumerate((self, remote)):
            self.assertNotEqual(before[index], after[index])
            launch = json.loads((host.home / "launches").read_text().splitlines()[-1])
            self.assertEqual(launch[1], ["--resume", before[index], "--fork-session"])
        self.assertNotEqual(after[0], after[1])
        self.assertEqual([r["status"] for r in group("status")["rows"]], ["switched · copied chat"] * 2)

    def test_only_approved_switches_suppress_the_dialog_and_fork_the_exact_chat(self):
        self.env["CLAUDE_CODE_DISABLE_ACCOUNT_DIALOG"] = "1"
        self.setup_work_login()
        identity = json.dumps(["work@example.org", "user-1", "org-1"]).encode()
        key = "claude:" + hashlib.sha256(identity).hexdigest()
        self.launch("default", "--model", "test")
        first = self.wait_profile("default", 1)
        selection = [str(first["pid"]), first["id"], "work"]
        self.assertFalse(self.query("copy", "changed", *selection, check=False))
        self.assertEqual(first["pid"], self.query()["pid"])
        self.query("copy", key, *selection)
        second = self.wait_profile("work", 2)
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(second["copiedFrom"], first["id"])
        self.query(str(second["pid"]), second["id"], "default")
        third = self.wait_profile("default", 3)
        self.assertNotIn("copiedFrom", third)
        launches = [json.loads(line)[1] for line in (self.home / "launches").read_text().splitlines()]
        self.assertEqual(launches[1], ["--resume", first["id"], "--model", "test", "--fork-session"])
        self.assertEqual(launches[2], ["--resume", second["id"], "--model", "test"])

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.home, env=self.env, capture_output=True, check=True)

    def setup_worktrees(self):
        self.env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        self.git("init", "-b", "main")
        self.git("-c", "user.name=Tester", "-c", "user.email=test@example.org", "commit", "--allow-empty", "-m", "base")
        self.setup_work_login()
        binary = self.home / ".local/bin/claude"
        enter = '''
    import subprocess
    trees = home / ".claude/worktrees"
    for i, arg in enumerate(sys.argv):
        if arg in ("-w", "--worktree") or arg.startswith("--worktree="):
            name = arg.split("=", 1)[1] if "=" in arg else sys.argv[i + 1]
            tree = trees / name.replace("/", "+")
            if not tree.exists():
                subprocess.run(["git", "worktree", "add", "--detach", str(tree)], check=True)
            os.chdir(tree)
    if "--resume" not in sys.argv and "MOVE_TO" in os.environ:
        os.chdir(trees / os.environ["MOVE_TO"] if os.environ["MOVE_TO"] else home)
    if os.getenv("MOVE_ON_EXIT"):
        import signal
        def move_on_exit(*_):
            Path.cwd().rename(trees / "gone")
            sys.exit()
        signal.signal(signal.SIGTERM, move_on_exit)
'''
        binary.write_text(binary.read_text().replace("    record = ", enter + "    record = ", 1))

    def approved_copy(self, first, check=True):
        identity = json.dumps(["work@example.org", "user-1", "org-1"]).encode()
        key = "claude:" + hashlib.sha256(identity).hexdigest()
        return self.query("copy", key, str(first["pid"]), first["id"], "work", check=check)

    def test_worktree_chats_return_to_the_same_worktree(self):
        self.setup_worktrees()
        self.launch("--worktree", "--model", "test")
        os.write(self.master, b"default\n")
        first = self.wait_profile("default", 1)
        self.approved_copy(first)
        self.wait_profile("work", 2)
        launches = [json.loads(line)[1] for line in (self.home / "launches").read_text().splitlines()]
        name = launches[0][1]
        self.assertRegex(name, "^cs-[0-9a-f]{8}$")
        self.assertEqual(launches[0], ["--worktree", name, "--model", "test"])
        self.assertEqual(launches[1], ["--resume", first["id"], "--model", "test", "--worktree", name, "--fork-session"])

    def test_worktree_names_are_kept(self):
        self.setup_worktrees()
        for options in (["--worktree", "fix"], ["-w", "fix"], ["--worktree=fix"]):
            with self.subTest(options=options):
                (self.home / "launches").unlink(missing_ok=True)
                self.launch("default", *options)
                first = self.wait_profile("default", 1)
                self.query(str(first["pid"]), first["id"], "work")
                self.wait_profile("work", 2)
                launches = [json.loads(line)[1] for line in (self.home / "launches").read_text().splitlines()]
                self.assertEqual(launches, [options, ["--resume", first["id"], "--worktree", "fix"]])
                self.close()

    def test_resume_follows_the_live_worktree_when_both_still_exist(self):
        self.setup_worktrees()
        self.git("worktree", "add", "--detach", ".claude/worktrees/B")
        self.env["MOVE_TO"] = "B"
        self.launch("default", "-w", "A")
        first = self.wait_profile("default", 1)
        self.query(str(first["pid"]), first["id"], "work")
        self.wait_profile("work", 2)
        args = json.loads((self.home / "launches").read_text().splitlines()[1])[1]
        self.assertEqual(args, ["--resume", first["id"], "--worktree", "B"])

    def test_copy_follows_the_live_worktree_even_after_the_original_was_removed(self):
        self.setup_worktrees()
        self.git("worktree", "add", "--detach", ".claude/worktrees/feature+B")
        self.env["MOVE_TO"] = "feature+B"
        self.launch("default", "-w", "A")
        first = self.wait_profile("default", 1)
        self.git("worktree", "remove", ".claude/worktrees/A")
        self.approved_copy(first)
        self.wait_profile("work", 2)
        args = json.loads((self.home / "launches").read_text().splitlines()[1])[1]
        self.assertEqual(args, ["--resume", first["id"], "--worktree", "feature/B", "--fork-session"])
        self.assertFalse((self.home / ".claude/worktrees/A").exists())

    def test_copy_after_exiting_a_worktree_stays_in_main(self):
        self.setup_worktrees()
        self.env["MOVE_TO"] = ""
        self.launch("default", "--worktree=A")
        first = self.wait_profile("default", 1)
        self.git("worktree", "remove", ".claude/worktrees/A")
        self.approved_copy(first)
        self.wait_profile("work", 2)
        args = json.loads((self.home / "launches").read_text().splitlines()[1])[1]
        self.assertEqual(args, ["--resume", first["id"], "--fork-session"])
        self.assertFalse((self.home / ".claude/worktrees/A").exists())

    def test_copy_after_entering_a_worktree_from_a_regular_launch(self):
        self.setup_worktrees()
        self.git("worktree", "add", "--detach", ".claude/worktrees/B")
        self.env["MOVE_TO"] = "B"
        self.launch("default")
        first = self.wait_profile("default", 1)
        self.approved_copy(first)
        self.wait_profile("work", 2)
        args = json.loads((self.home / "launches").read_text().splitlines()[1])[1]
        self.assertEqual(args, ["--resume", first["id"], "--worktree", "B", "--fork-session"])

    def test_stale_worktree_record_keeps_the_original_child_running(self):
        self.setup_worktrees()
        self.launch("default", "-w", "A")
        first = self.wait_profile("default", 1)
        record = self.home / ".claude/sessions" / (str(first["pid"]) + ".json")
        record.write_text(json.dumps(dict(json.loads(record.read_text()), cwd=str(self.home))))
        self.assertFalse(self.approved_copy(first, check=False))
        self.assertEqual(self.query()["pid"], first["pid"])
        self.assertEqual(len((self.home / "launches").read_text().splitlines()), 1)

    def test_another_repository_in_the_worktree_folder_is_not_a_valid_destination(self):
        self.setup_worktrees()
        self.git("init", ".claude/worktrees/foreign")
        self.env["MOVE_TO"] = "foreign"
        self.launch("default", "-w", "A")
        first = self.wait_profile("default", 1)
        self.assertFalse(self.approved_copy(first, check=False))
        self.assertEqual(self.query()["pid"], first["pid"])

    def test_moved_worktree_during_exit_is_not_recreated(self):
        self.setup_worktrees()
        self.env["MOVE_ON_EXIT"] = "1"
        self.launch("default", "-w", "A")
        first = self.wait_profile("default", 1)
        self.approved_copy(first)
        self.assertNotEqual(self.agent.wait(timeout=5), 0)
        self.assertIn("worktree changed", self.agent.stderr.read().decode())
        self.assertFalse((self.home / ".claude/worktrees/A").exists())
        self.assertEqual(len((self.home / "launches").read_text().splitlines()), 1)

    def test_email_only_receipt_keeps_the_native_account_dialog(self):
        binary = self.home / ".local/bin/claude"
        binary.write_text(PROVIDER.replace('"loggedIn": True', '"loggedIn": True, "email": "work@example.org"'))
        self.launch("default")
        first = self.wait_profile("default", 1)
        self.query("copy", hashlib.sha256(b"work@example.org").hexdigest(), str(first["pid"]), first["id"], "work")
        self.assertEqual(self.wait_profile("work", 2)["id"], first["id"])
        self.assertEqual(json.loads((self.home / "launches").read_text().splitlines()[1])[1], ["--resume", first["id"]])

    def test_installed_launcher_attributes_usage_to_each_profile_after_resume(self):
        installed = self.home / ".local/bin/claude-switch"
        installed.symlink_to(CLI)
        binary = self.home / ".local/bin/claude"
        meter = """    import subprocess, time
    assert sys.argv[1] == "--settings"
    settings = json.loads(Path(sys.argv[2]).read_text())
    del sys.argv[1:3]
    percent = 19 if path.name == "work" else 73
    data = {"rate_limits": {"five_hour": {"used_percentage": percent, "resets_at": int(time.time()) + 600}}}
    subprocess.run(["/bin/sh", "-c", settings["statusLine"]["command"]], check=True,
                   input=json.dumps(data).encode())
"""
        binary.write_text(PROVIDER.replace("    sid = ", meter + "    sid = ", 1))
        self.launch("default")
        first = self.wait_profile("default", 1)
        self.query(str(first["pid"]), first["id"], "work")
        second = self.wait_profile("work", 2)
        self.assertEqual(first["id"], second["id"])
        profiles = {row["name"]: row.get("usage") for row in second["profiles"]}
        self.assertIn("73% used", profiles["default"])
        self.assertIn("19% used", profiles["work"])
        self.assertIsNone(profiles["codex:default"])

    def test_rex_launcher_adopts_an_update_only_after_a_switch(self):
        installed = self.home / ".local/bin/claude-switch"
        installed.write_bytes(CLI.read_bytes())
        installed.chmod(0o700)
        self.launch("default", executable=installed)
        before = self.wait_profile("default", 1)
        updated = installed.with_suffix(".new")
        updated.write_text(CLI.read_text().replace('VERSION = "', 'VERSION = "updated-'))
        updated.chmod(0o700)
        os.replace(updated, installed)
        self.assertEqual(self.query()["launcherVersion"], before["launcherVersion"])
        self.query(str(before["pid"]), before["id"], "work")
        after = self.wait_profile("work", 2)
        self.assertEqual(after["id"], before["id"])
        self.assertEqual(after["launcherVersion"], "updated-" + before["launcherVersion"])

    def test_switch_then_queue_cancel_and_cross_agents(self):
        self.launch("default", "--model", "claude-test", "--append-system-prompt", "Follow the brief.")
        first = self.wait_profile("default", 1)
        self.assertFalse(self.query("next", str(first["pid"]), "codex:default", block="wrong", check=False))
        self.query(str(first["pid"]), first["id"], "work")
        second = self.wait_profile("work", 2)
        self.assertEqual(first["id"], second["id"])
        pid = str(second["pid"])
        self.assertFalse(self.query("next", "0", "codex:default", check=False))
        self.assertFalse(self.query("next", pid, "codex:unknown", check=False))
        self.assertEqual(self.query("next", pid, "codex:default")["queued"], "codex:default")
        self.assertNotIn("queued", self.query("next", pid, "work"))
        self.query("next", pid, "codex:default")
        self.assertEqual(self.query()["pid"], second["pid"])
        os.write(self.master, b"/exit\n")
        third = self.wait_profile("codex:default", 3)
        self.query("next", str(third["pid"]), "default")
        os.write(self.master, b"/exit\n")
        fourth = self.wait_profile("default", 4)
        self.assertNotEqual(fourth["id"], first["id"])
        launches = [json.loads(line) for line in (self.home / "launches").read_text().splitlines()]
        self.assertEqual(launches[1][1], ["--resume", first["id"], "--model", "claude-test",
                                              "--append-system-prompt", "Follow the brief."])
        self.assertEqual(launches[2:], [[".codex", []], [".claude", []]])

    def test_fresh_only_switch_rejects_a_saved_chat_and_never_resumes_another_one(self):
        self.launch("default")
        first = self.wait_profile("default", 1)
        self.assertTrue(first["canStartFresh"])
        selection = ["fresh", str(first["pid"]), first["id"], "work"]
        self.assertFalse(self.query(*selection, check=False))
        self.assertEqual(self.query()["pid"], first["pid"])
        (self.home / ".claude/projects/test" / (first["id"] + ".jsonl")).unlink()
        self.query(*selection)
        second = self.wait_profile("work", 2)
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(json.loads((self.home / "launches").read_text().splitlines()[1])[1], [])

    def launch_app(self, name="default"):
        self.env.pop("REX_BLOCK")
        self.env["TERM_PROGRAM"] = "ghostty"
        self.launch(name)
        end = time.monotonic() + 5
        while time.monotonic() < end:
            if (self.home / "launches").exists():
                return
            time.sleep(.05)
        self.fail("Agent did not launch")

    def group(self, *args):
        return json.loads(self.invoke("_group", *args).stdout)

    def wait_status(self, expected):
        end = time.monotonic() + 8
        while time.monotonic() < end:
            job = self.group("status")
            if job["rows"][0]["status"] == expected:
                return job
            time.sleep(.1)
        self.fail(f"Expected {expected}, got {job}")

    def test_terminal_scope_and_idle_gate(self):
        self.launch_app()
        self.env["TERM_PROGRAM"] = "iTerm.app"
        self.assertEqual(self.group("app", "", "work")["rows"], [])
        self.env["TERM_PROGRAM"] = "ghostty"
        plan = self.group("app", "", "work")
        row, = plan["rows"]
        record = self.home / ".claude/sessions" / (str(row["child"]) + ".json")
        data = json.loads(record.read_text())
        record.write_text(json.dumps(dict(data, status="blocked")))
        self.assertIn("waiting for idle", self.invoke("--switch", "work", "--scope", "app", "--preview").stdout)
        self.assertFalse(self.group("status")["rows"])
        self.group("app", "", "work", plan["stamp"])
        time.sleep(2.3)
        self.assertEqual(self.group("status")["rows"][0]["status"], "waiting for idle")
        self.assertEqual(len((self.home / "launches").read_text().splitlines()), 1)
        record.write_text(json.dumps(data))
        self.wait_status("switched")
        self.assertEqual(self.group("app", "", "work")["rows"], [])
        self.assertEqual(self.group("app", "", "default")["rows"][0]["chat"], row["chat"])

    def test_group_rejects_changed_preview_and_stale_cancel(self):
        self.launch_app()
        plan = self.group("app", "", "work")
        self.assertNotEqual(self.invoke("_group", "app", "", "work", "stale", check=False).returncode, 0)
        self.assertFalse(self.group("status")["rows"])
        job = self.group("app", "", "work", plan["stamp"])
        self.assertNotEqual(self.invoke("_group", "cancel", "stale", check=False).returncode, 0)
        self.assertEqual(self.group("cancel", job["token"])["rows"][0]["status"], "cancelled")
        self.assertEqual(self.group("app", "", "work")["stamp"], plan["stamp"])

    def test_switch_waits_for_first_save_then_resumes_the_same_chat(self):
        self.launch_app()
        row, = self.group("app", "", "work")["rows"]
        transcript = self.home / ".claude/projects/test" / (row["chat"] + ".jsonl")
        transcript.unlink()
        plan = self.group("app", "", "work")
        self.assertEqual(plan["rows"][0]["status"], "waiting for first save")
        job = self.group("app", "", "work", plan["stamp"])
        self.assertEqual(self.group("cancel", job["token"])["rows"][0]["status"], "cancelled")
        self.group("app", "", "work", plan["stamp"])
        time.sleep(2.5)
        self.assertEqual(self.group("status")["rows"][0]["status"], "waiting for first save")
        registry = self.home / ".claude/sessions" / (str(row["child"]) + ".json")
        original = json.loads(registry.read_text())
        registry.write_text(json.dumps(dict(original, status="shell")))
        transcript.write_text("{}")
        self.wait_status("waiting for shell to finish")
        self.assertEqual(len((self.home / "launches").read_text().splitlines()), 1)
        registry.write_text(json.dumps(original))
        self.wait_status("switched")
        launches = (self.home / "launches").read_text().splitlines()
        self.assertEqual(len(launches), 2)
        self.assertEqual(json.loads(launches[1])[1], ["--resume", row["chat"]])

    def test_group_codex_queues_without_interrupting_and_can_cancel(self):
        (self.home / ".local/state/claude-switch/codex/work").mkdir(parents=True)
        self.launch_app("codex:default")
        self.assertFalse(self.group("app", "", "work")["rows"])
        plan = self.group("app", "", "codex:work")
        self.group("app", "", "codex:work", plan["stamp"])
        self.wait_status("queued")
        self.assertFalse(self.group("app", "", "codex:work")["rows"])
        self.assertIn("cancelled", self.invoke("--cancel").stdout)
        self.group("app", "", "codex:work", plan["stamp"])
        self.wait_status("queued")
        self.assertEqual(len((self.home / "launches").read_text().splitlines()), 1)
        os.write(self.master, b"/exit\n")
        self.wait_status("switched")
        self.assertIn("codex/work", (self.home / "launches").read_text())

    def test_codex_rechecks_queued_account_after_exit(self):
        self.launch("default")
        state = self.wait_profile("default", 1)
        self.query("next", str(state["pid"]), "codex:default")
        login = self.home / ".codex/test-account"
        login.parent.mkdir(exist_ok=True)
        login.write_text(json.dumps({"type": "chatgpt", "email": "other@example.org"}))
        os.write(self.master, b"/exit\n")
        self.assertNotEqual(self.agent.wait(timeout=5), 0)
        self.assertIn(b"login changed", self.agent.stderr.read())
        self.assertEqual(len((self.home / "launches").read_text().splitlines()), 1)

    def test_codex_queue_rejects_a_different_login_in_the_pane(self):
        self.launch("codex:default")
        state = self.wait_profile("codex:default", 1)
        self.assertTrue(state["canVerifyCodex"])
        self.invoke("add", "codex:work")
        reviewed = hashlib.sha256(b"other@example.org").hexdigest()
        result = self.invoke("_rex", str(self.agent.pid), "test", "next", str(state["pid"]),
                             "codex:work", reviewed, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("login changed", result.stderr)
        self.assertNotIn("queued", self.query())
        matched = hashlib.sha256(b"work@example.org").hexdigest()
        self.assertEqual(self.query("next", str(state["pid"]), "codex:work", matched)["queued"], "codex:work")

    def test_codex_switch_requires_an_updated_launcher_but_cancellation_still_works(self):
        old = self.home / ".local/bin/claude-switch"
        old.write_text(CLI.read_text().replace('current["canVerifyCodex"] = True', 'pass'))
        self.invoke("add", "codex:work")
        self.launch("codex:default", executable=old)
        state = self.wait_profile("codex:default", 2)
        pid = str(state["pid"])
        result = self.invoke("_rex", str(self.agent.pid), "test", "next", pid, "codex:work", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Relaunch", result.stderr)
        self.assertNotIn("queued", self.query("next", pid, "codex:default"))

    def test_launcher_update_cannot_drop_a_queued_codex_identity(self):
        installed = self.home / ".local/bin/claude-switch"
        installed.write_bytes(CLI.read_bytes())
        self.launch("default", executable=installed)
        state = self.wait_profile("default", 1)
        self.query("next", str(state["pid"]), "codex:default")
        updated = installed.with_suffix(".new")
        updated.write_text("#!/bin/sh\nexit 0\n")
        updated.chmod(0o700)
        os.replace(updated, installed)
        os.write(self.master, b"/exit\n")
        self.assertNotEqual(self.agent.wait(timeout=5), 0)
        self.assertIn(b"updated while the switch was queued", self.agent.stderr.read())

    def test_codex_conflict_rejects_queue_without_disclosing_credentials(self):
        self.env.update(CODEX_API_KEY="dummy-secret", TEST_OVERRIDE="CODEX_API_KEY")
        self.launch("default")
        state = self.wait_profile("default", 1)
        result = self.invoke("_rex", str(self.agent.pid), "test", "next", str(state["pid"]),
                             "codex:default", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("CODEX_API_KEY", result.stderr)
        self.assertNotIn("dummy-secret", result.stderr + result.stdout)
        self.assertNotIn("queued", self.query())

    def test_codex_resume_requires_a_signed_in_profile(self):
        path = self.home / ".local/state/claude-switch/codex/work"
        path.mkdir(parents=True)
        (path / "test-account").write_text("null")
        self.launch("codex:work", "resume")
        self.assertNotEqual(self.agent.wait(timeout=5), 0)
        self.assertIn(b"cs login codex:work", self.agent.stderr.read())
        self.assertFalse((self.home / "launches").exists())

    def test_codex_homes_and_failed_exit(self):
        self.env["OPENAI_API_KEY"] = "unrelated-to-this-login"
        self.invoke("add", "codex:work")
        self.assertNotEqual(self.invoke("add", "codex:work", check=False).returncode, 0)
        self.assertNotEqual(self.invoke("add", "codex:../outside", check=False).returncode, 0)
        self.launch("codex:work", "resume")
        state = self.wait_profile("codex:work", 2)
        self.query("next", str(state["pid"]), "codex:default")
        os.write(self.master, b"/exit\n")
        new = self.wait_profile("codex:default", 3)
        self.query("next", str(new["pid"]), "default")
        os.write(self.master, b"error\n")
        self.assertEqual(self.agent.wait(timeout=5), 1)
        launches = [json.loads(line) for line in (self.home / "launches").read_text().splitlines()]
        self.assertEqual(launches, [[".local/state/claude-switch/codex/work", ["login"]],
                                    [".local/state/claude-switch/codex/work", ["resume"]], [".codex", []]])


if __name__ == "__main__":
    unittest.main()
