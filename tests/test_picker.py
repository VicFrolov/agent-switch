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

    def test_terminal_switch_requires_confirmation_before_resume_or_queue(self):
        cli = self.cli["interact"].__globals__
        current = dict(id="chat", idle=True)
        prepared = []

        def select(_read, _write, _error):
            return ([0], [], []) if not seen else ([7], [], [])

        def read(fd, _size):
            seen.append(fd)
            return cli["KEY"] if fd == 0 else b""

        for target, answer, expected in (
            ("work", "n", None), ("work", "y", ("work", "chat")),
            ("codex:default", "n", None), ("codex:default", "y", ("codex:default", None)),
        ):
            seen = []
            prepared.clear()
            with self.subTest(target=target, answer=answer), patch("builtins.input", return_value=answer), \
                    patch.object(cli["select"], "select", side_effect=select), \
                    patch.object(cli["os"], "read", side_effect=read), \
                    patch.object(cli["os"], "kill"), \
                    patch.dict(cli, menu=lambda *args: contextlib.nullcontext(), snapshot=lambda *args: current,
                               choose=lambda *args: target, prepare=lambda *args: prepared.append(target),
                               send=lambda *args: None):
                self.assertEqual(cli["interact"](object(), "default", 12, 7, None), expected)
            self.assertEqual(prepared, ["work"] if target == "work" and answer == "y" else [])

    def test_handoff_uses_only_this_claude_exchange_and_git_status(self):
        cwd = self.default.parent / "demo"
        cwd.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=cwd, check=True)
        (cwd / "example.md").write_text("private file contents")
        self.session(self.default, 20)
        record = self.default / "sessions/20.json"
        data = json.loads(record.read_text())
        record.write_text(json.dumps(dict(data, cwd=str(cwd))))
        sid = data["sessionId"]
        state = dict(profile="default", pid=20, id=sid, cwd=str(cwd))
        root = self.default / "projects/demo"
        root.mkdir(parents=True)
        def row(role, content, **flags):
            return dict(type=role, sessionId=sid, message=dict(role=role, content=content), **flags)
        messages = [
            row("user", "private previous task"), row("assistant", "private previous answer"),
            row("user", [dict(type="text", text="Improve the picker")]),
            row("user", [dict(type="tool_result", content="private tool")]),
            row("assistant", [dict(type="thinking", thinking="private reasoning"),
                              dict(type="text", text="Updated spacing\n\x1b[32mDone")]),
            row("user", "private system", isMeta=True), row("user", "private child", isSidechain=True),
            row("user", "private summary", isCompactSummary=True),
            dict(row("user", "private other session"), sessionId=str(uuid.uuid4())),
        ]
        log = root / (sid + ".jsonl")
        log.write_text("\n".join(map(json.dumps, messages)))
        (root / (str(uuid.uuid4()) + ".jsonl")).write_text(json.dumps(row("user", "private new chat")))
        draft = self.cli["handoff_draft"](state)["text"]
        self.assertIn("Improve the picker", draft)
        self.assertIn("Updated spacing", draft)
        self.assertIn("?? example.md", draft)
        self.assertNotIn("private", draft)
        self.assertNotIn("\x1b", draft)
        for change in [dict(id=str(uuid.uuid4())), dict(pid=21), dict(profile="work"), dict(cwd=str(root))]:
            draft = self.cli["handoff_draft"](dict(state, **change))
            self.assertIn("No verified messages", draft["hint"])
            self.assertNotIn("Improve the picker", draft["text"])
        log.write_text("incomplete")
        self.assertIn("No verified messages", self.cli["handoff_draft"](state)["hint"])

    def test_handoff_requires_one_exact_codex_rollout(self):
        cwd = self.default.parent.resolve()
        folder = cwd / ".codex/sessions/2026/01/01"
        folder.mkdir(parents=True)
        state = dict(profile="codex:default", pid=42, cwd=str(cwd))
        sid = str(uuid.uuid4())
        path = folder / ("rollout-date-" + sid + ".jsonl")
        rows = [
            dict(type="session_meta", payload=dict(id=sid, cwd=str(cwd), source="cli")),
            dict(type="event_msg", payload=dict(type="user_message", message="Change the icon")),
            dict(type="response_item", payload=dict(type="reasoning", message="private reasoning")),
            dict(type="event_msg", payload=dict(type="agent_message", phase="final_answer", message="Changed it")),
            dict(type="event_msg", payload=dict(type="agent_message", phase="commentary", message="private status")),
        ]
        path.write_text("\n".join(map(json.dumps, rows)))
        other = folder / "rollout-other.jsonl"
        other.write_text(path.read_text())
        outside = cwd / path.name
        outside.write_text(path.read_text())
        cli = self.cli["last_exchange"].__globals__
        with patch.dict(cli, open_files=lambda pid: {path} if pid == 42 else set()):
            self.assertEqual(cli["last_exchange"](state, cwd), ("Change the icon", "Changed it"))
            self.assertEqual(cli["last_exchange"](state, folder), ("", ""))
            self.assertEqual(cli["last_exchange"](dict(state, pid=43), cwd), ("", ""))
            self.assertEqual(cli["last_exchange"](dict(state, profile="codex:work"), cwd), ("", ""))
        for files in ({path, other}, {other}, {outside}):
            with patch.dict(cli, open_files=lambda pid: files):
                self.assertEqual(cli["last_exchange"](state, cwd), ("", ""))

        rows[0]["payload"]["source"] = {"subagent": "review"}
        path.write_text("\n".join(map(json.dumps, rows)))
        with patch.dict(cli, open_files=lambda pid: {path}):
            self.assertEqual(cli["last_exchange"](state, cwd), ("", ""))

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

    def test_connected_switch_checks_hosts_and_only_cancels_its_own_jobs(self):
        cli = self.cli["preview"].__globals__
        local = dict(channel="local-pane", launcher=10, session="s", place="Local", window="w")
        state = dict(profile="default", id="current", pid=100, can_queue=True, idle=True)
        remote = dict(place="Pane 123456", source="default", status="idle")
        machines = [dict(label="Mini", status="reachable"), dict(label="Alias", status="reachable"),
                    dict(label="This Mac", status="reachable"), dict(label="Offline", status="down")]
        calls = []
        stamp = "first"

        def rex(*args, **kwargs):
            if args[0] == "hosts":
                return json.dumps(dict(hosts=machines))
            return json.dumps(dict(host_id="mini" if args[0] == "-S" and args[1] != "This Mac" else "viewer"))

        def peer(server, op, **args):
            self.assertEqual(server["label"], "Mini")
            calls.append(op)
            if op == "preview":
                return dict(stamp=stamp, rows=[remote], notes=[])
            if op == "start":
                self.assertEqual(args, dict(key="same", target="work", stamp=stamp))
                return dict(token="mini-job")
            self.assertEqual(args, dict(token="mini-job"))
            return dict(rows=[dict(remote, status="cancelled" if op == "cancel" else "waiting for idle")])

        with patch.dict(cli, terminals=lambda *_: [(local, state)], profile_key=lambda _: "same",
                        rex=rex, peer_request=peer), patch("subprocess.Popen") as follow:
            def preview():
                return cli["preview"]("connected", None, "work")
            initial = preview()
            self.assertEqual(len(initial["rows"]), 2)
            self.assertEqual(len(initial["peers"]), 1)
            self.assertIn("Offline", initial["notes"][0])
            self.assertFalse(follow.called)
            stamp = "different"
            with self.assertRaisesRegex(cli["Problem"], "chats changed"):
                cli["start_batch"](preview(), initial["stamp"])
            self.assertNotIn("start", calls)
            latest = preview()
            job = cli["start_batch"](latest, latest["stamp"])
            self.assertEqual(calls.count("start"), 1)
            self.assertEqual(len(job["rows"]), 1)
            self.assertEqual(len(cli["group_status"]()["rows"]), 2)
            with self.assertRaisesRegex(cli["Problem"], "group changed"):
                cli["group_status"](True, "different")
            self.assertNotIn("cancel", calls)
            cancelled = cli["group_status"](True, job["token"])
            self.assertEqual([r["status"] for r in cancelled["rows"]], ["cancelled", "cancelled"])

    def test_offline_peer_never_turns_a_connected_switch_into_local_only(self):
        cli = self.cli["preview"].__globals__
        local = dict(channel="local-pane", launcher=10, session="s", place="Local", window="w")
        state = dict(profile="default", id="current", pid=100, can_queue=True, idle=True)
        def rex(*args, **kwargs):
            if args[0] == "hosts":
                return json.dumps({"hosts": [{"label": "Mini", "status": "down"}]})
            return json.dumps({"host_id": "viewer"})
        with patch.dict(cli, terminals=lambda *_: [(local, state)], profile_key=lambda _: "same", rex=rex):
            plan = cli["preview"]("connected", None, "work")
            self.assertFalse(plan["rows"])
            self.assertIn("Offline", plan["notes"][0])
            with self.assertRaises(cli["Problem"]):
                cli["start_batch"](plan, plan["stamp"])

    def test_host_refuses_wrong_identity_and_never_exports_chat_or_path(self):
        cli = self.cli["host_request"].__globals__
        row = dict(channel="block:abcdef", launcher=99, source="default", child=100,
                   chat="private-session", place="private project", status="idle")
        plan = cli["plan_for"]("rex", "work", [row])
        request = dict(host="mini", op="preview", target="work", key="same")
        with patch.dict(cli, rex=lambda *_: '{"host_id":"mini"}', profile_key=lambda _: "same",
                        preview=lambda *args: plan):
            for override in (dict(host="other"), dict(key="wrong"), dict(op="unknown"),
                             dict(op="start", stamp="outdated"), dict(op="cancel", token="")):
                with self.assertRaises(cli["Problem"]):
                    cli["host_request"](dict(request, **override))
            response = cli["host_request"](request)
            self.assertNotIn("private", json.dumps(response))
            self.assertEqual(response["rows"][0]["place"], "Pane abcdef")

    def test_unmanaged_claude_is_reported_without_sending_commands(self):
        cli = self.cli["preview"].__globals__
        self.session(self.default, 32)
        tabs = [("window", "example", ["pane-abcdef"])]
        with patch.dict(cli, rex=lambda *_: "session", windows=lambda *_: tabs, foreground=lambda *_: 32,
                        contact=lambda *_: self.fail("Unmanaged pane received a command")):
            plan = cli["preview"]("rex", None, "work")
            self.assertFalse(plan["rows"])
            self.assertIn("abcdef", plan["notes"][0])
            self.assertIn("outside cs", plan["notes"][0])

    def test_hosted_picker_checks_the_original_pane_before_confirming(self):
        cli = self.cli["hosted_picker"].__globals__
        tabs = [("w", "Main", ["anchor", "menu", "other"])]
        source = dict(profile="default", id="chat", pid=100, can_queue=True, idle=True)
        row = dict(channel="anchor", launcher=10, session="session", source="default", child=100,
                   chat="chat", place="Main", status="idle")
        rows = [row, dict(row, channel="other", launcher=11, child=101, chat="other", place="Second")]
        plans = {s: cli["plan_for"](s, "work", rows[:1] if s == "pane" else rows.copy()) for s in cli["SCOPES"]}

        def select(inputs, pids):
            with patch("builtins.input", side_effect=inputs), patch.dict(
                cli, BLOCK="menu", windows=lambda s: tabs, foreground=lambda s, b: next(pids),
                inspect_pane=lambda *a: source, scope_plans=lambda *a: plans,
                preview=lambda scope, anchor, target: plans[scope],
            ), contextlib.redirect_stdout(io.StringIO()) as output:
                cli["hosted_picker"]("session", "anchor", "10")
            return output.getvalue()

        started = []
        with patch.dict(cli, start_batch=lambda plan, stamp: started.append((plan["scope"], stamp))):
            output = select(["work", "2", "n"], iter([10, 10]))
            self.assertIn("Remote Mac", output)
            self.assertIn("This Rex session", output)
            self.assertIn("Second", output)
            self.assertFalse(started)
            with self.assertRaisesRegex(cli["Problem"], "pane changed"):
                select(["work", "1", "y"], iter([10, 10, 11]))
            self.assertFalse(started)
            select(["work", "2", "y"], iter([10, 10, 10]))
            self.assertEqual(started, [("session", plans["session"]["stamp"])])
            tabs[0][2].remove("anchor")
            with self.assertRaisesRegex(cli["Problem"], "pane changed"):
                select([], iter([]))

    def test_hosted_switch_to_another_agent_only_opens_a_fresh_chat(self):
        cli = self.cli["hosted_picker"].__globals__
        opened = []
        with patch.dict(cli, BLOCK="menu", windows=lambda s: [("w", "Main", ["anchor", "menu"])],
                        foreground=lambda *a: 10, inspect_pane=lambda *a: {"profile": "default"},
                        scope_plans=lambda *a: self.fail("No cross-agent group switches"),
                        run=lambda *args: opened.append(args)), contextlib.redirect_stdout(io.StringIO()):
            for answer in ("", "n"):
                with patch("builtins.input", side_effect=["codex:default", answer]):
                    cli["hosted_picker"]("session", "anchor", "10")
            self.assertEqual(opened, [("codex:default", [], [])])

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

    def test_reset_times_follow_local_clock_with_am_pm(self):
        from datetime import datetime, timezone
        midnight = int(datetime(2026, 7, 1, tzinfo=timezone.utc).timestamp())
        self.addCleanup(time.tzset)
        with patch("time.time", return_value=midnight - 60):
            for profile in ("default", "codex:default"):
                self.cli["save_usage"](profile, [(300, 10, midnight), (10080, 50, midnight + 12 * 3600)])
                for zone, first, second in (
                    ("UTC", "Tomorrow at 12:00 AM", "Tomorrow at 12:00 PM"),
                    ("America/Los_Angeles", "Today at 5:00 PM", "Tomorrow at 5:00 AM"),
                    ("Asia/Kolkata", "Today at 5:30 AM", "Today at 5:30 PM"),
                ):
                    with self.subTest(profile=profile, zone=zone), patch.dict(os.environ, TZ=zone):
                        time.tzset()
                        usage = self.cli["usage"](profile)
                        self.assertEqual([m["reset"] for m in usage["meters"]], [first, second])
                        self.assertEqual(usage["details"], f"5h resets {first}  ·  7d resets {second}")

    def test_reset_labels_distinguish_today_and_next_week_and_update_at_midnight(self):
        from datetime import datetime
        self.addCleanup(time.tzset)
        with patch.dict(os.environ, TZ="America/Los_Angeles"):
            time.tzset()
            now = int(datetime(2026, 7, 1, 9).timestamp())
            today = int(datetime(2026, 7, 1, 10).timestamp())
            friday = int(datetime(2026, 7, 3, 9).timestamp())
            next_week = int(datetime(2026, 7, 8, 8).timestamp())
            with patch("time.time", return_value=now):
                self.cli["save_usage"]("default", [(300, 10, today), (10080, 50, next_week)])
                self.cli["save_usage"]("codex:default", [(10080, 50, friday)])
                labels = [m["reset"] for m in self.cli["usage"]("default")["meters"]]
                self.assertEqual(labels, ["Today at 10:00 AM", "In 7 days at 8:00 AM"])
                self.assertEqual(self.cli["usage"]("codex:default")["meters"][0]["reset"], "In 2 days at 9:00 AM")
            with patch("time.time", return_value=datetime(2026, 7, 2).timestamp()):
                self.assertEqual(self.cli["usage"]("codex:default")["meters"][0]["reset"], "Tomorrow at 9:00 AM")

    def test_reset_counts_local_dates_across_daylight_saving(self):
        from datetime import datetime
        self.addCleanup(time.tzset)
        with patch.dict(os.environ, TZ="America/Los_Angeles"):
            time.tzset()
            with patch("time.time", return_value=datetime(2026, 3, 7, 23, 30).timestamp()):
                reset = int(datetime(2026, 3, 9, 0, 15).timestamp())
                self.cli["save_usage"]("default", [(10080, 50, reset)])
                self.assertEqual(self.cli["usage"]("default")["meters"][0]["reset"], "In 2 days at 12:15 AM")

    def test_codex_in_rex_uses_only_absolute_login_shell_paths(self):
        home = self.default.parent
        binary = home / "Node bin/codex"
        binary.parent.mkdir()
        binary.touch(mode=0o700)
        output = f"shell startup message\nAGENT_SWITCH_PATH=.:{binary.parent}::/bin\n"
        shell = subprocess.CompletedProcess([], 0, stdout=output)
        with patch.dict(os.environ, PATH=str(home)), patch("subprocess.run", return_value=shell) as run:
            env = self.cli["codex_env"]("codex:default")
            self.assertEqual(env["PATH"], f"{binary.parent}:/bin")
            self.assertEqual(env["CODEX_HOME"], str(home / ".codex"))
            self.assertEqual(os.environ["PATH"], str(home))
            self.assertEqual(run.call_args.args[0][:2], ["/bin/zsh", "-lic"])
            shell.returncode = 1
            with self.assertRaisesRegex(self.cli["Problem"], "missing from PATH"):
                self.cli["codex_env"]("codex:default")
            run.side_effect = subprocess.TimeoutExpired("zsh", 6)
            with self.assertRaisesRegex(self.cli["Problem"], "shell startup"):
                self.cli["codex_env"]("codex:default")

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
