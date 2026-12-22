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
from unittest.mock import Mock, patch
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
        tree = object()
        for source, target, answer, expected in (
            ("default", "work", "n", None),
            ("default", "work", "y", ("work", "chat", "verified", tree)),
            ("default", "codex:default", "", None),
            ("default", "codex:default", "y", ("codex:default", None, "codex-key", None)),
            ("codex:default", "codex:work", "n", None),
            ("codex:default", "codex:work", "y", ("codex:work", None, "codex-key", None)),
            ("codex:default", "work", "y", ("work", None, None, None)),
        ):
            ready = [([0], [], []), ([7], [], [])]
            with self.subTest(source=source, target=target, answer=answer), patch("builtins.input", side_effect=[answer]) as confirm, \
                    patch.object(cli["select"], "select", side_effect=ready), \
                    patch.object(cli["os"], "read", side_effect=[cli["KEY"], b""]), \
                    patch.object(cli["os"], "kill") as kill, \
                    patch.dict(cli, menu=lambda *args: contextlib.nullcontext(), snapshot=lambda *args: current,
                               choose=lambda *args: target, prepare=lambda *args: ("verified", tree),
                               codex_env=lambda name: {}, codex_launch_key=lambda name, env: "codex-key",
                               claude_identity=lambda name: ("work@example.org", "verified")):
                self.assertEqual(cli["interact"](object(), source, 12, 7, None, None), expected)
                confirm.assert_called_once()
                self.assertEqual(kill.called, source == "default" and target == "work" and answer == "y")

    def test_mac_check_preserves_missing_install_message(self):
        cli = self.cli["compare_macs"].__globals__
        def missing(route, request):
            raise cli["Problem"]('Could not reach host: no action named "agent_accounts_host"')
        with patch.dict(cli, panel_call=missing, identities=lambda: {}):
            result = cli["compare_macs"]({"server": "Mini", "host": "mini"})
        self.assertFalse(result[0]["match"])
        self.assertIn("not installed", result[0]["detail"])

    def test_picker_reads_pending_snapshot_without_waiting_for_the_switch_worker(self):
        cli = self.cli["pending_group"].__globals__
        job = dict(target="work", until=time.time() + 60, rows=[{"status": "idle"}, {"status": "switched"}])
        with patch.dict(cli, read_json=lambda _: job, batch_status=lambda: self.fail("would take worker lock")):
            self.assertEqual(cli["pending_group"](), dict(target="work", count=1, connected=False))
            job["until"] = 0
            self.assertIsNone(cli["pending_group"]())
            job["peers"] = [{"pending": True}]
            self.assertTrue(cli["pending_group"]()["connected"])

    def test_picker_only_reports_a_failed_switch_for_the_same_live_chat(self):
        cli = self.cli["pending_group"].__globals__
        row = dict(channel="here", source="default", child=81, chat="original", status="skipped · no saved messages")
        job = dict(target="work", token="receipt", until=time.time() + 60, rows=[row])
        state = dict(profile="default", pid=81, id="original")
        cli["save_batch"](job)
        notice = cli["pending_group"]("here", state)
        self.assertEqual(notice["here"], row["status"])
        self.assertFalse(notice["waiting"])
        self.assertEqual(notice["token"], "receipt")
        self.assertIsNone(cli["pending_group"]("elsewhere", state))
        for changed in (dict(pid=82), dict(id="new"), dict(profile="work")):
            self.assertIsNone(cli["pending_group"]("here", dict(state, **changed)))
        row["status"] = cli["WAIT_FOR_SAVE"]
        cli["save_batch"](job)
        self.assertTrue(cli["pending_group"]("here", state)["waiting"])
        cli["save_batch"](dict(job, until=0))
        self.assertEqual(cli["pending_group"]("here", state)["here"], "expired")
        self.assertEqual(cli["batch_status"]()["rows"][0]["status"], "expired")

    def test_missing_remote_profile_explains_skips_without_offering_an_alias_or_exposing_panes(self):
        cli = self.cli["host_request"].__globals__
        request = dict(host="mini", op="preview", target="other", key="different")
        panes = [({"place": "private"}, dict(profile=n, can_queue=managed))
                 for n, managed in [("default", True), ("work", True), ("codex:default", True), ("work", False)]]
        with patch.dict(cli, rex=lambda *_: '{"host_id":"mini"}', terminals=lambda *_: panes,
                        identities=lambda names: {"default": {"key": "same"}}):
            response = cli["host_request"](request)
            self.assertEqual(response["rows"], [])
            self.assertNotIn("private", json.dumps(response))
            self.assertIn("2 managed Claude chats", response["notes"][0])
            self.assertIn("cs add other", response["notes"][0])
            alias = cli["host_request"](dict(request, key="same"))
            self.assertEqual(alias["rows"], [])
            self.assertIn("signed in as default", alias["notes"][0])
            self.assertNotIn("cs add", alias["notes"][0])
            with self.assertRaisesRegex(cli["Problem"], "Profile missing"):
                cli["host_request"](dict(request, op="start", key="same"))

    def test_account_comparison_unions_profiles_and_keeps_the_provider(self):
        shared = "claude:" + "c" * 64
        local = {"work": {"key": shared}, "codex:work": {"key": "e" * 64}, "default": {"key": "claude:" + "a" * 64},
                 "personal": {"key": shared}, "third": {"issue": "Signed out"}}
        remote = {"work": {"key": shared}, "default": {"key": "claude:" + "b" * 64}, "third": {"key": "claude:" + "d" * 64},
                  "codex:personal": {"key": "c" * 64}, "unknown": {"issue": "Couldn’t verify login"}}
        rows = {r["name"]: r for r in self.cli["compare_accounts"](local, remote, "Mini")}
        self.assertEqual([k for k, r in rows.items() if r["match"]], ["work"])
        self.assertIn("Mini · Missing · cs add codex:work", rows["codex:work"]["detail"])
        self.assertIn("This Mac · Missing", rows["codex:personal"]["detail"])
        self.assertIn("Same login as work", rows["personal"]["detail"])
        self.assertNotIn("cs add", rows["personal"]["detail"])
        self.assertIn("cs add codex:personal", rows["codex:personal"]["detail"])
        self.assertIn("Different logins", rows["default"]["detail"])
        self.assertIn("This Mac · Signed out", rows["third"]["detail"])
        self.assertIn("Couldn’t verify", rows["unknown"]["detail"])
        self.assertFalse(self.cli["compare_accounts"]({"x": {}}, {"x": {}}, "Mini")[0]["match"])

    def test_inventory_does_not_export_email_or_treat_failures_as_matches(self):
        cli = self.cli["identities"].__globals__
        def check(name, link):
            if name == "work":
                raise cli["SignedOut"]("signed out")
            return dict(email="Private@example.org")
        with patch.dict(cli, check_login=check, codex_usage=lambda *a, **kw: None):
            inventory = cli["identities"]()
        self.assertNotIn("example.org", json.dumps(inventory))
        self.assertEqual(len(inventory["default"]["key"]), 64)
        self.assertEqual(inventory["work"]["issue"], "Signed out")
        self.assertNotIn("key", inventory["codex:default"])

    def test_panel_host_rechecks_selection_and_exports_no_chat_or_path(self):
        cli = self.cli["panel_request"].__globals__
        pid = 123
        def rex(*args):
            if args[0] == "hosts":
                return '{"hosts":[]}'
            if args[0] == "api":
                return '{"host_id":"mini"}'
            self.assertEqual(args, ("block", "call", "-s", "s", "-b", "b", "process"))
            return json.dumps({"foreground": dict(pid=pid, cwd="/private/work")})
        live = dict(profile="default", id="secret sid", pid=80, can_queue=True, idle=True)
        row = dict(channel="b", launcher=pid, source="default", child=80, session="s", window="w",
                   chat="secret sid", place="private project", status="idle")
        def panel(op, **extra):
            return cli["panel_request"](dict(op=op, host="mini", **extra), "s", "b")
        def start(plan, stamp):
            calls.append(stamp)
            self.assertEqual(bool(plan["rows"][0].get("fresh")), len(calls) == 2)
            return plan
        calls = []
        with patch.dict(cli, rex=rex, windows=lambda s: [("w", "name", ["b"])],
                        inspect_pane=lambda *args: live, profile_key=lambda name: "valid",
                        terminals=lambda *a: [(row, live)], start_batch=start, remember_scope=lambda *a: None):
            state = panel("open")
            params = dict(anchor=state["anchor"], target="work")
            options = panel("options", **params)
            for value in ("secret sid", "/private/work", "private project"):
                self.assertNotIn(value, json.dumps([state, options]))
            stamp = options["plans"]["pane"]["stamp"]
            with self.assertRaises(cli["Problem"]):
                panel("switch", **params, scope="pane", key="other", stamp=stamp)
            pid = 234
            with self.assertRaises(cli["Problem"]):
                panel("switch", **params, scope="pane", key="valid", stamp=stamp)
            pid = 123
            with self.assertRaises(cli["Problem"]):
                panel("switch", **params, scope="all", key="valid", stamp=stamp)
            self.assertFalse(calls)
            panel("switch", **params, scope="pane", key="valid", stamp=stamp)
            self.assertEqual(calls, [stamp])
            fresh = dict(params, key="valid", stamp=stamp, fresh=True)
            with self.assertRaises(cli["Problem"]):
                panel("switch", **fresh, scope="session")
            with patch.dict(live, idle=False), self.assertRaises(cli["Problem"]):
                panel("switch", **fresh, scope="pane")
            with patch.dict(cli, resume_args=lambda sid: ["--resume", sid]), self.assertRaises(cli["Problem"]):
                panel("switch", **fresh, scope="pane")
            panel("switch", **fresh, scope="pane")
            self.assertEqual(calls, [stamp, stamp])

    def test_remote_viewer_can_switch_one_host_without_a_local_match(self):
        cli = self.cli["viewer"].__globals__
        data = dict(route=dict(host="mini"), request=dict(op="options", target="work"))
        with patch.dict(cli, panel_call=lambda *a: {"key": "remote", "verified": True},
                        profile_key=lambda n: "local"):
            self.assertFalse(cli["viewer"](data)["matched"])
            data["request"].update(op="connected", key="remote")
            with self.assertRaises(cli["Problem"]):
                cli["viewer"](data)
            data["request"].update(op="switch", scope="pane")
            self.assertTrue(cli["viewer"](data)["verified"])

    def test_codex_group_skips_old_launchers_and_passes_the_reviewed_login_to_the_pane(self):
        cli = self.cli["advance"].__globals__
        old = dict(profile="codex:work", pid=8, can_queue=True)
        new = dict(old, pid=9, canVerifyCodex=True)
        panes = [(dict(launcher=1, channel="old"), old), (dict(launcher=2, channel="new"), new)]
        sent = []
        def contact(pid, channel, selection, timeout=12):
            if selection:
                sent.append(selection)
            return new
        with patch.dict(cli, terminals=lambda *args: panes, contact=contact, profile_key=lambda _: "approved"):
            plan = cli["preview"]("all", None, "codex:default")
            self.assertEqual([row["channel"] for row in plan["rows"]], ["new"])
            self.assertIn("relaunch", plan["notes"][0])
            self.assertTrue(cli["panel_rows"](plan)[0]["canVerifyCodex"])
            self.assertEqual(cli["advance"](plan["rows"][0], "codex:default", expected_key="approved"), "queued")
            self.assertEqual(sent, [["next", "9", "codex:default", "approved"]])

    def test_older_remote_host_cannot_offer_unverified_codex_switches(self):
        cli = self.cli["viewer"].__globals__
        row = dict(source="codex:work", status="after /exit", place="Mini", pick="test")
        def rex(*args, **kwargs):
            if args[0] == "hosts":
                return json.dumps(dict(hosts=[dict(label="Mini", status="reachable")]))
            return json.dumps(dict(host_id="mini" if args[0] == "-S" else "local"))
        def peer(*args, **kwargs):
            return dict(stamp="a", rows=[row], notes=[])
        def panel(*args):
            return dict(key="same", plans={scope: peer() for scope in ("pane", "session", "rex")}, notes=[])
        data = dict(route=dict(server="Mini"), request=dict(op="options", target="codex:default"))
        with patch.dict(cli, rex=rex, peer_request=peer, panel_call=panel, terminals=lambda *_: [],
                        profile_key=lambda _: "same"):
            old = cli["connected_preview"]("codex:default")
            self.assertFalse(old["peers"])
            self.assertIn("cs update", old["notes"][0])
            options = cli["viewer"](data)
            self.assertFalse(options["matched"])
            self.assertTrue(all(not plan["rows"] for plan in options["plans"].values()))
            self.assertIn("cs update", options["notes"][0])
            row["canVerifyCodex"] = True
            self.assertEqual(len(cli["connected_preview"]("codex:default")["rows"]), 1)
            self.assertTrue(cli["viewer"](data)["matched"])

    def test_waiting_switch_rechecks_identity_before_sending(self):
        cli = self.cli["advance"].__globals__
        for target in ("work", "codex:work"):
            row = dict(launcher=1, channel="b", source="default", chat="sid", child=22, status="idle")
            def contact(pid, block, selection, timeout):
                self.assertEqual(selection, [])
                return dict(profile="default", id="sid", pid=22, idle=True)
            with patch.dict(cli, profile_key=lambda _: "different", contact=contact):
                self.assertEqual(cli["advance"](row, target, expected_key="approved"),
                                 "skipped · destination login changed")

    def test_same_email_cannot_move_a_copy_to_another_organization_or_account(self):
        cli = self.cli["advance"].__globals__
        account = dict(emailAddress="work@example.org", accountUuid="user-1", organizationUuid="org-1")
        path = self.other / ".claude.json"
        path.write_text(json.dumps(dict(oauthAccount=account)))
        login = dict(email="work@example.org", orgId="org-1")
        row = dict(launcher=1, channel="here", source="default", child=3, chat="original", status="idle")
        def contact(pid, channel, selection, timeout):
            self.assertEqual(selection, [])
            return dict(profile="default", pid=3, id="original", idle=True)
        with patch.dict(cli, contact=contact, check_login=lambda *a, **kw: login):
            reviewed = cli["plan_for"]("pane", "work", [row])
            key = reviewed["expected_key"]
            self.assertEqual(key, cli["profile_key"]("work"))
            self.assertTrue(key.startswith("claude:"))
            with patch.dict(login, orgId="org-2"), self.assertRaisesRegex(cli["Problem"], "organization"):
                cli["profile_key"]("work")
            for change in (dict(organizationUuid="org-2"), dict(accountUuid="user-2")):
                path.write_text(json.dumps(dict(oauthAccount=dict(account, **change))))
                login["orgId"] = change.get("organizationUuid", "org-1")
                self.assertNotEqual(reviewed["stamp"], cli["plan_for"]("pane", "work", [row])["stamp"])
                self.assertIn("login changed", cli["advance"](row, "work", expected_key=key))
            result = json.dumps(cli["panel_profiles"]())
            for value in ("work@example.org", "user-2", "org-1"):
                self.assertNotIn(value, result)

    def test_reloaded_launcher_only_accepts_the_exact_pending_copy(self):
        cli = self.cli["restart_copy_key"].__globals__
        row = dict(channel="here", launcher=os.getpid(), chat="original", status="requested",
                   check_until=time.time() + 60)
        job = dict(target="work", expected_key="approved", rows=[row])
        with patch.dict(cli, BLOCK="here"):
            def read(name="work", args=("--resume", "original")):
                cli["save_batch"](job)
                return cli["restart_copy_key"](name, args)
            self.assertEqual(read(), "approved")
            self.assertIsNone(read("default"))
            self.assertIsNone(read(args=("--continue",)))
            self.assertIsNone(read(args=("--resume", "other")))
            for change in (dict(channel="elsewhere"), dict(launcher=0), dict(check_until=0),
                           dict(status="cancelled"), dict(status="waiting for idle"), dict(fresh=True)):
                with patch.dict(row, **change):
                    self.assertIsNone(read())
            with patch.dict(job, expected_key=None):
                self.assertIsNone(read())

    def test_new_switch_rechecks_finished_remote_work_after_the_picker_closed(self):
        cli = self.cli["start_batch"].__globals__
        previous = dict(target="work", token="last", until=time.time() + 60, rows=[],
                        peers=[dict(label="Mini", pending=True, token="remote")])
        cli["save_batch"](previous)
        plan = cli["plan_for"]("pane", "work", [dict(chat="original", launcher=1, status="idle")])
        def status(peer, op, token):
            self.assertEqual((op, token), ("status", "remote"))
            return dict(rows=[dict(place="remote pane", status=outcome)])
        with patch.dict(cli, peer_request=status), patch("subprocess.Popen"):
            outcome = "waiting for idle"
            with self.assertRaisesRegex(cli["Problem"], "previous connected"):
                cli["start_batch"](plan, plan["stamp"])
            outcome = "switched · copied chat"
            self.assertNotEqual(cli["start_batch"](plan, plan["stamp"])["token"], "last")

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
        tabs = {"s1": [("w1", "One", {"anchor": None, "a": "Lead", "b": "Other"}), ("w2", "Two", {"c": "Search API"})],
                "s2": [("w3", "Three", {"d": "Lead", "e": None, "f": None})]}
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
            named = cli["preview"]("session", "anchor", "work")["rows"]
            self.assertEqual([r["paneName"] for r in named], ["Lead", "Search API"])
            self.assertEqual(named[0]["place"], "One · Lead · Tab 1 · Pane 2")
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

    def test_selected_remote_session_never_starts_local_or_other_host_panes(self):
        cli = self.cli["preview"].__globals__
        local = dict(channel="local", launcher=10, session="s", place="Local", window="w")
        live = dict(profile="default", id="chat", pid=100, can_queue=True, idle=True)
        calls = []

        def rex(*args, **kwargs):
            if args[0] == "hosts":
                return json.dumps({"hosts": [dict(label=n, status="reachable") for n in ("Mini", "Third")]})
            return json.dumps(dict(host_id=args[1] if args[0] == "-S" else "viewer"))

        def peer(server, op, **args):
            if op == "preview":
                rows = [dict(place="Pane " + token, source="default", status="idle", pick=token)
                        for token in ("first", "second", "unrelated")]
                return dict(stamp="original", rows=rows, notes=[])
            calls.append((server["label"], op, args["selected"]))
            return {"token": "job"}

        with patch.dict(cli, terminals=lambda *_: [(local, live)], profile_key=lambda _: "same",
                        rex=rex, peer_request=peer), patch("subprocess.Popen") as worker:
            plan = cli["connected_preview"]("work")
            selected = cli["selected_plan"](plan, ["Mini/first", "Mini/second"])
            with self.assertRaisesRegex(cli["Problem"], "chats changed"):
                cli["start_batch"](selected, "different")
            self.assertFalse(calls)
            job = cli["start_batch"](selected, plan["stamp"])
            self.assertEqual(job["rows"], [])
            self.assertEqual(calls, [("Mini", "start_selected", ["first", "second"])])
            worker.assert_not_called()

    def test_selected_host_rejects_empty_duplicate_unknown_and_stale_panes(self):
        cli = self.cli["host_request"].__globals__
        local = dict(channel="pane", launcher=27, session="s", place="secret", window="w")
        live = dict(profile="default", id="first", pid=42, can_queue=True, idle=True)
        request = dict(op="preview", target="work", key="right", host="mini")
        with patch.dict(cli, terminals=lambda *_: [(local, live)], profile_key=lambda _: "right",
                        rex=lambda *_: '{"host_id":"mini"}'), patch("subprocess.Popen") as worker:
            preview = cli["host_request"](request)
            token = preview["rows"][0]["pick"]
            request.update(op="start_selected", stamp=preview["stamp"])
            for invalid in ([], [token, token], ["unknown"], None, token):
                with self.assertRaises(cli["Problem"]):
                    cli["host_request"](dict(request, selected=invalid))
            live["id"] = "new"
            with self.assertRaises(cli["Problem"]):
                cli["host_request"](dict(request, selected=[token]))
            worker.assert_not_called()

    def test_codex_cache_refreshes_from_gui_without_codex_on_path(self):
        cli = self.cli["needs_refresh"].__globals__
        cli["codex_home"]("codex:default").mkdir()
        with patch("shutil.which", return_value=None):
            cli["save_usage"]("codex:default", [(300, 27, int(time.time()) + 3600)])
            self.assertFalse(cli["needs_refresh"]("codex:default"))
            with patch("time.time", return_value=time.time() + 601):
                self.assertTrue(cli["needs_refresh"]("codex:default"))
                self.assertIn("Cached", cli["usage"]("codex:default")["age"])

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

    def test_remote_labels_follow_the_exact_pane_without_exporting_titles(self):
        import hashlib
        cli = self.cli["windows"].__globals__
        session, channel = "session:one", "block:secret-abc123"
        key = hashlib.sha256(session.encode()).hexdigest()
        def fake(*args):
            self.assertEqual(args[:2], ("-S", "Studio"))
            if args[2] == "ls":
                return json.dumps({"sessions": [dict(session_id=session, label="Example"),
                                                dict(session_id="other", label="Private")]})
            self.assertEqual(args[2:], ("session", "inspect", session, "--json"))
            blocks = [dict(block_id="file", creator_name="files"),
                      dict(block_id=channel, creator_name="com.superlogical.terminal", label="Search\n API"),
                      dict(block_id="other", creator_name="com.superlogical.terminal", label="shell")]
            return json.dumps(dict(session_id=session, windows=[dict(window_id="w", layers=[dict(blocks=blocks)])]))
        row = dict(channel=channel, tab=1, pane=1, paneName="Private label", source="work",
                   status="idle", sessionKey=key, pick="stable")
        rows = cli["panel_rows"](dict(rows=[row, dict(row, channel="block:changed-abc123"),
                                            dict(row, pane=2, channel="other"), dict(row, pane=2)]))
        self.assertNotIn("Private", json.dumps(rows))
        self.assertNotIn("secret", json.dumps(rows))
        with patch.dict(cli, rex=fake):
            cli["remote_sessions"]("Studio", rows)
        self.assertEqual(rows[0]["place"], "Example · Search API · Tab 1 · Pane 1")
        self.assertEqual(rows[0]["pick"], "stable")
        self.assertFalse(any(r.get("paneName") for r in rows[1:]))

    def test_older_host_needs_only_the_session_listing(self):
        import hashlib
        cli = self.cli["windows"].__globals__
        row = dict(sessionKey=hashlib.sha256(b"s").hexdigest(), tab=1, pane=2, place="Pane abcdef")
        listing = json.dumps({"sessions": [dict(session_id="s", label="Example")]})
        with patch.dict(cli, rex=lambda *args: listing if args == ("-S", "Studio", "ls", "--json") else self.fail(args)):
            cli["remote_sessions"]("Studio", [row])
        self.assertEqual(row["sessionName"], "Example")
        self.assertNotIn("paneName", row)

    def test_unmanaged_claude_is_reported_without_sending_commands(self):
        cli = self.cli["preview"].__globals__
        self.session(self.default, 32)
        tabs = [("window", "example", {"pane-abcdef": None})]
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
                self.assertEqual(cli["advance"](row, "work"), "waiting for first save")
            with patch.dict(cli, resume_args=lambda sid: ["--resume", sid]):
                with self.assertRaisesRegex(cli["Problem"], "moved"):
                    cli["advance"](row, "work")

    def test_fresh_start_cannot_restart_a_busy_or_newly_saved_chat(self):
        cli = self.cli["advance"].__globals__
        row = dict(launcher=7, child=8, channel="pane", chat="original", source="default", status="idle", fresh=True)
        state = dict(profile="default", id="original", pid=8, idle=True)
        sends = []
        def contact(pid, block, selection, timeout=None):
            if selection:
                sends.append(selection)
            return state
        with patch.dict(cli, contact=contact):
            with patch.dict(state, idle=False):
                self.assertIn("skipped", cli["advance"](row, "work"))
            with patch.dict(cli, resume_args=lambda sid: ["--resume", sid]):
                self.assertIn("skipped", cli["advance"](row, "work"))
            self.assertFalse(sends)
            self.assertEqual(cli["advance"](row, "work"), "requested")
            self.assertEqual(sends, [["8", "original", "work"]])
            state.update(profile="work", pid=9, id="new")
            self.assertEqual(cli["advance"](dict(row, status="requested"), "work"), "started fresh")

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

    def set_logins(self, *, user="account", org="org"):
        login = dict(emailAddress="sam@example.org", accountUuid="account", organizationUuid="org")
        (self.default.parent / ".claude.json").write_text(json.dumps({"oauthAccount": login}))
        login.update(emailAddress="SAM@example.org", accountUuid=user, organizationUuid=org)
        (self.other / ".claude.json").write_text(json.dumps({"oauthAccount": login}))

    def test_presence_for_aliases_uses_verified_local_email_without_exporting_it(self):
        self.set_logins()
        cli = self.cli["account_presence"].__globals__
        key = cli["claude_identity"]("default")[1]
        expected = {"default": key, "work": key, "codex:default": ""}
        codex_key = cli["account_key"]("sam@example.org")
        peer = {"default": {"key": key}, "codex:default": {"key": codex_key}}
        login = {"email": "sam@example.org", "orgId": "org"}
        with patch.dict(cli, check_login=lambda *a, **kw: login, codex_usage=lambda *a, **kw: login["email"],
                        CODEX_PROVIDER_ENV=(),
                        mac_inventories=lambda route: [("Mini", peer, "")]):
            local = cli["account_presence"]({}, expected)
            remote = cli["account_presence"]({"server": "Mini"}, {"default": key, "codex:default": ""})
            self.assertNotIn("@", json.dumps(cli["identities"]()))
        for report in (local, remote):
            for name in ("default", "codex:default"):
                row = report["accounts"][name]
                self.assertEqual(row["email"].lower(), login["email"])
                self.assertEqual([s["host"] for s in row["machines"]], ["This Mac", "Mini"])
                self.assertTrue(all(s["ready"] for s in row["machines"]))
            self.assertNotIn("@", json.dumps(report["rows"]))
        alias = local["accounts"]["work"]
        self.assertEqual([s["ready"] for s in alias["machines"]], [True, False])
        self.assertIn("nickname", alias["machines"][1]["detail"])

    def test_presence_never_guesses_by_name_email_or_provider(self):
        cli = self.cli["account_presence"].__globals__
        key = "claude:" + "a" * 64
        altered = "claude:" + "b" * 64
        incomplete = cli["account_key"]("first@example.org")
        here = {"default": dict(key=key, email="first@example.org"),
                "work": dict(key=incomplete, email="first@example.org"),
                "codex:default": dict(key=incomplete, email="first@example.org")}
        for name, saved, other in (("default", altered, altered), ("work", incomplete, incomplete),
                                   ("codex:default", "", key), ("codex:default", "", "c" * 64)):
            peer = {name: dict(key=other, email="forged@example.org")}
            with self.subTest(name=name, key=other), patch.dict(
                    cli, identities=lambda **kw: here, mac_inventories=lambda route: [("Mini", peer, "")]):
                result = cli["account_presence"]({"server": "Mini"}, {name: saved})
                entry = result["accounts"][name]
                self.assertIsNone(entry["email"])
                self.assertFalse(entry["machines"][0]["ready"])
                self.assertNotIn("forged", json.dumps(result))
                if name == "work" or other == key:
                    self.assertFalse(entry["machines"][1]["ready"])
                    self.assertFalse(any(r["match"] for r in result["rows"]))

    def test_open_picker_cannot_label_changed_account_with_previous_identity(self):
        cli = self.cli["account_presence"].__globals__
        saved, current = "claude:" + "a" * 64, "claude:" + "b" * 64
        here = {"default": dict(key=current, email="new@example.org")}
        with patch.dict(cli, identities=lambda **kw: here, mac_inventories=lambda route: []):
            account = cli["account_presence"]({}, {"default": saved})["accounts"]["default"]
        self.assertIsNone(account["email"])
        self.assertFalse(account["machines"][0]["ready"])

    def test_presence_keeps_offline_and_missing_macs_gray_and_preserves_local_switching(self):
        cli = self.cli["account_presence"].__globals__
        key = "claude:" + "a" * 64
        here = {"default": dict(key=key, email="valid@example.org")}
        peers = [("Office", {}, "Offline"), ("Desk", {"default": {"issue": "Signed out"}}, ""),
                 ("Server", {}, "")]
        with patch.dict(cli, identities=lambda **kw: here, mac_inventories=lambda route: peers):
            states = cli["account_presence"]({}, {"default": key})["accounts"]["default"]["machines"]
        self.assertEqual([s["ready"] for s in states], [True, False, False, False])
        self.assertEqual([s["detail"] for s in states[1:3]], ["Offline", "Signed out"])

    def test_remote_presence_request_sends_no_local_identity_data(self):
        cli = self.cli["account_presence"].__globals__
        key = "claude:" + "a" * 64
        route = {"server": "Mini", "host": "id"}
        check = Mock(return_value={"accounts": {"other": {"key": key}}})
        with patch.dict(cli, identities=lambda **kw: {"work": dict(key=key, email="valid@example.org")},
                        panel_call=check):
            report = cli["account_presence"](route, {"other": key})
        check.assert_called_once_with(route, {"op": "inventory"})
        self.assertEqual(report["accounts"]["other"]["email"], "valid@example.org")
        self.assertFalse(report["accounts"]["other"]["machines"][0]["ready"])

    def test_conflicting_inventory_status_cannot_show_a_verified_login(self):
        cli = self.cli["account_presence"].__globals__
        key = "claude:" + "a" * 64
        peer = {"accounts": {"work": {"key": key, "issue": "Signed out"}}}
        with patch.dict(cli, identities=lambda **kw: {}, panel_call=lambda *a: peer):
            report = cli["account_presence"]({"server": "Mini", "host": "id"}, {"work": key})
        self.assertFalse(report["accounts"]["work"]["machines"][1]["ready"])
        self.assertIn("Invalid account inventory", report["rows"][0]["detail"])

    def test_damaged_host_inventory_fails_closed(self):
        cli = self.cli["account_presence"].__globals__
        with patch.dict(cli, identities=lambda **kw: {}, panel_call=lambda *a: {"accounts": {"work": 42}}):
            report = cli["account_presence"]({"server": "Mini", "host": "id"}, {"work": ""})
        self.assertFalse(any(d["ready"] for d in report["accounts"]["work"]["machines"]))
        self.assertIn("Invalid account inventory", report["rows"][0]["detail"])

    def test_aliases_share_the_latest_reading_and_clock_in_both_pickers(self):
        self.set_logins()
        cli = self.cli["profiles"].__globals__
        now = int(time.time())
        reset = now + 86400
        with patch("time.time", return_value=now - 37 * 3600):
            cli["save_usage"]("default", [(10080, 79, reset)])
        with patch("time.time", return_value=now):
            cli["save_usage"]("work", [(10080, 88, reset)])
            for picker in ("profiles", "panel_profiles"):
                read = Mock(wraps=cli["read_usage"])
                with patch.dict(cli, codex_names=lambda: [], read_usage=read):
                    first, second = cli[picker]()
                read.assert_called_once_with(cli["cache_file"]("default"))
                self.assertEqual(first["updatedAt"], now)
                self.assertEqual(second["updatedAt"], now)
                self.assertEqual(first["meters"], second["meters"])
                self.assertEqual(first["meters"][0]["percent"], 88)
            self.assertFalse(cli["needs_refresh"]("default"))
            self.assertFalse(cli["needs_refresh"]("work"))
            self.assertNotIn("sam@", str(cli["cache_file"]("work")))
            self.assertNotIn("sam@", cli["cache_file"]("work").read_text().lower())

    def test_duplicate_refresh_tries_other_trusted_folder_and_stops_at_first_success(self):
        self.set_logins()
        cli = self.cli["refresh_usage"].__globals__
        calls = []
        def probe(name):
            calls.append(name)
            if name == "default" and len(calls) == 1:
                return
            return cli["save_usage"](name, [(300, 22, int(time.time()) + 600)])
        with patch.dict(cli, claude_usage=probe, codex_names=lambda: []):
            cli["refresh_usage"]()
            self.assertEqual(calls, ["default", "work"])
            cli["refresh_usage"]()
            self.assertEqual(calls, ["default", "work"])
            cli["refresh_usage"](force=True)
            self.assertEqual(calls, ["default", "work", "default"])

    def test_same_email_never_shares_limits_across_accounts_organizations_or_incomplete_logins(self):
        reset = int(time.time()) + 86400
        for user, org in (("account", "other"), ("other", "org"), (None, "org"), ("account", None)):
            with self.subTest(user=user, org=org):
                self.set_logins(user=user, org=org)
                self.cli["save_usage"]("default", [(300, 79, reset)])
                self.assertNotEqual(self.cli["cache_file"]("default"), self.cli["cache_file"]("work"))
                self.assertNotIn("work", self.cli["duplicate_logins"]())
                self.assertFalse(self.cli["usage"]("work"))
        for directory in (self.default.parent, self.other):
            (directory / ".claude.json").write_text(json.dumps({"oauthAccount": {"emailAddress": "sam@example.org"}}))
        self.cli["save_usage"]("default", [(300, 79, reset)])
        self.assertFalse(self.cli["usage"]("work"))

    def test_old_status_line_cannot_save_usage_after_a_login_change(self):
        self.set_logins()
        home = self.default.parent
        installed = home / ".local/bin/claude-switch"
        installed.parent.mkdir()
        installed.symlink_to(Path(self.cli["__file__"]).resolve())
        with patch.object(Path, "cwd", return_value=home), self.cli["metered_args"]("work", []) as args:
            command = json.loads(Path(args[1]).read_bytes())["statusLine"]["command"]
            self.set_logins(org="different")
            payload = {"rate_limits": {"seven_day": {"used_percentage": 79, "resets_at": int(time.time()) + 600}}}
            subprocess.run(["/bin/sh", "-c", command], cwd=home, env=dict(os.environ, HOME=str(home)),
                           input=json.dumps(payload).encode(), capture_output=True, check=True)
            self.assertFalse(self.cli["usage"]("work"))
            self.assertFalse(self.cli["usage"]("default"))

    def test_failed_refresh_keeps_last_success_time_and_marks_old_readings(self):
        from datetime import datetime
        self.set_logins()
        cli = self.cli["refresh_usage"].__globals__
        now = int(datetime(2026, 7, 1, 15, 7).timestamp())
        reset = now + 86400
        with patch("time.time", return_value=now):
            cli["save_usage"]("work", [(10080, 88, reset)])
            self.assertEqual(cli["usage"]("default")["age"], "Updated 3:07 PM")
        with patch("time.time", return_value=now + 300), patch.dict(cli, codex_names=lambda: [],
                claude_usage=lambda name: cli["save_usage"](name, [])):
            self.assertTrue(cli["needs_refresh"]("work"))
            cli["refresh_usage"](force=True)
            self.assertEqual(cli["usage"]("default")["updatedAt"], now)
            self.assertEqual(cli["usage"]("work")["age"], "Cached 3:07 PM")
        with patch("time.time", return_value=reset - 1):
            self.assertEqual(cli["usage"]("default")["age"], "Cached Jul 1, 3:07 PM")
        with patch("time.time", return_value=reset):
            self.assertFalse(cli["usage"]("work"))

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
        with patch.object(Path, "cwd", return_value=home), \
                self.cli["metered_args"]("default", ["--settings", '{"model":"example"}']) as args:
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

    def test_codex_compares_logins_only_for_nonempty_provider_variables(self):
        cli = self.cli["codex_launch_key"].__globals__
        def account(name, *, identity, env):
            self.assertTrue(identity)
            calls.append(env.copy())
            return "other@example.org" if env.get(variable) else "work@example.org"

        for variable in ("OPENAI_API_KEY", "CODEX_API_KEY", "CODEX_ACCESS_TOKEN"):
            with self.subTest(variable=variable), patch.dict(cli, codex_usage=account):
                calls = []
                env = {"CODEX_HOME": "/test", variable: "dummy"}
                with self.assertRaisesRegex(cli["Problem"], variable):
                    cli["codex_launch_key"]("codex:work", env)
                self.assertEqual(calls, [{"CODEX_HOME": "/test"}, env])
                calls.clear()
                env[variable] = ""
                self.assertEqual(cli["codex_launch_key"]("codex:work", env), cli["account_key"]("work@example.org"))
                self.assertEqual(calls, [env])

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


class BreakdownTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir="/tmp")
        self.addCleanup(temporary.cleanup)
        home = Path(temporary.name)
        self.root = home / ".claude/projects/demo"
        self.root.mkdir(parents=True)
        work = home / ".local/state/claude-switch/profiles/work"
        work.mkdir(parents=True)
        (work / "projects").symlink_to(self.root.parent)
        for path, uid in ((home, "one"), (work, "two")):
            (path / ".claude.json").write_text(json.dumps(dict(
                oauthAccount=dict(accountUuid=uid, organizationUuid="team", emailAddress="private@example.org"))))
        with patch.dict(os.environ, HOME=str(home)):
            self.cli = runpy.run_path(str(Path(__file__).resolve().parents[1] / "claude-switch"))
        self.sid = str(uuid.uuid4())
        self.parent = self.root / (self.sid + ".jsonl")
        self.child = self.root / self.sid / "subagents/agent-123.jsonl"
        self.child.parent.mkdir(parents=True)
        self.one = dict(type="session-owner", accountUuid="one", organizationUuid="team")
        self.two = dict(self.one, accountUuid="two")

    def write(self, path, *events):
        path.write_text("".join(json.dumps({"sessionId": self.sid, **row}) + "\n" for row in events))

    def response(self, key, hours=1, output=5, command=None, **extra):
        stamp = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 3600 * hours))
        content = [dict(type="text", text="private answer")]
        if command:
            content.append(dict(type="tool_use", name="Bash", input={"command": command}))
        usage = dict(input_tokens=7, output_tokens=output, cache_creation_input_tokens=3, cache_read_input_tokens=900)
        message = dict(id=key, content=content, usage=usage, model="claude-test")
        return dict(type="assistant", message=message, timestamp=stamp, gitBranch="feat/ui", cwd="/private/demo", **extra)

    def test_shared_logs_split_owners_and_exclude_ambiguous_subagents(self):
        self.write(self.parent, self.one, self.response("a"), self.two, self.response("b", output=20),
                   dict(self.two, organizationUuid="elsewhere"), self.response("c"))
        self.write(self.child, self.response("child"))
        for name, expected in (("default", 5), ("work", 20)):
            report = self.cli["breakdown"](name, "24h")
            self.assertEqual([r["output"] for r in report["rows"]], [expected])
            self.assertEqual(report["unassigned"], 1)

    def test_one_response_per_message_with_tool_blocks_and_inherited_subagent(self):
        self.write(self.parent, self.two, self.response("split", output=2),
                   self.response("split", command="cd private && pnpm run test:unit"),
                   self.response("copy", requestSessionId="other"), self.response("fork", forkedFrom="old"),
                   self.response("foreign", sessionId="other"), dict(type="custom-title", customTitle="Demo chat"))
        self.write(self.child, self.response("agent", attributionAgent="reviewer", agentId="123",
                                            attributionSkill="review", attributionMcpServer="demo-server"))
        self.child.with_suffix(".meta.json").write_text(json.dumps(dict(description="Review sidebar")))
        with patch("subprocess.Popen", side_effect=AssertionError("No process should be launched")):
            report = self.cli["breakdown"]("work", "5h")
        self.assertFalse(report["incomplete"])
        self.assertNotIn("private", json.dumps(report))
        main, agent = report["rows"]
        self.assertEqual([main[k] for k in ("requests", "input", "output", "written", "cached")], [1, 7, 5, 3, 900])
        self.assertEqual(main["tags"]["Activity"], "Test commands")
        self.assertEqual(main["tags"]["Branches"], "demo · feat/ui")
        self.assertEqual(main["tags"]["Sessions"], agent["tags"]["Sessions"])
        self.assertIn("Demo chat", agent["tags"]["Sessions"])
        self.assertEqual(agent["tags"]["Agents"], "reviewer")
        self.assertEqual(agent["tags"]["Runs"], "Review sidebar · 123")
        self.assertEqual(agent["tags"]["Skills"], "review")
        self.assertEqual(agent["tags"]["MCP"], "demo-server")
        self.assertFalse(self.cli["breakdown"]("default", "5h")["rows"])

    def test_test_results_follow_the_tool_id_and_attachment_chain_once(self):
        call = self.response("run", command="pytest")
        call["message"]["content"][-1]["id"] = "tool1"
        result = dict(type="tool_result", tool_use_id="tool1", content="private failure")
        self.write(self.parent, self.one, call, dict(type="user", uuid="a", message=dict(content=[result])),
                   dict(type="attachment", parentUuid="a", uuid="b"),
                   self.response("reply", parentUuid="b"), self.response("reply", parentUuid="later"),
                   self.response("unrelated", parentUuid="elsewhere"))
        report = self.cli["breakdown"]("default", "5h")
        self.assertEqual({r["tags"]["Activity"]: r["requests"] for r in report["rows"]},
                         {"Test commands": 1, "Test results": 1, "No tool call": 1})
        self.assertNotIn("private", json.dumps(report))

    def test_time_windows_copies_and_missing_ownership(self):
        self.write(self.parent, self.response("unknown"), self.one, self.response("new"),
                   self.response("morning", 10), self.response("last", 48), self.response("old", 170),
                   self.response("invalid", output=-1), self.response("future", -1))
        self.write(self.child, self.response("new"))
        with self.parent.open("a") as log:
            log.write('{"type":"assistant","message":')
        for period, expected in (("5h", 1), ("24h", 2), ("7d", 3)):
            report = self.cli["breakdown"]("default", period)
            self.assertEqual(report["unassigned"], 1)
            self.assertTrue(report["incomplete"])
            self.assertEqual(sum(r["requests"] for r in report["rows"]), expected)

    def test_cli_excludes_reads_and_handles_missing_profiles(self):
        self.write(self.parent, self.one, self.response("first"))
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.cli["main"](["--breakdown", "5h"])
        self.assertIn("15 tokens excluding cache reads · 900 cache reads", output.getvalue())
        self.assertNotIn("private", output.getvalue())
        for args in (("default", "1d"), ("codex:default", "5h"), ("../work", "7d")):
            with self.assertRaises(self.cli["Problem"]):
                self.cli["breakdown"](*args)
        (self.root.parents[2] / ".claude.json").write_text("{}")
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.cli["main"](["_breakdown", "default", "24h"])
        self.assertIn("cs login default", json.loads(output.getvalue())["error"])

    def test_activity_uses_executables_instead_of_matching_arbitrary_text(self):
        for command in ("python3 -m pytest", "cd ios\nxcodebuild test", "uv run pytest", "moon run api:test", "go test ./..."):
            self.assertEqual(self.cli["shell_activity"](command), "Test commands", command)
        for command in ("echo 'pytest'", "git grep test", "cat test.py", "echo '", "printf 'pnpm test'"):
            self.assertNotEqual(self.cli["shell_activity"](command), "Test commands", command)


if __name__ == "__main__":
    unittest.main()
