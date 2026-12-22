"""Install in a temporary home. Never reload the real Rex configuration."""
import os
import json
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest

INSTALL = Path(__file__).resolve().parents[1] / "install.sh"
SOURCES = ("install.sh", "claude-switch", "interactive.zsh", "accounts.lua", "AgentPanel.swift")
RELEASE_083 = "b34bed4f05b359c9a3157679c890000da4f86127"
RELEASE_0112 = "4c96851c71d64e479567fff4ebda8b745e7095a7"
RELEASE_0113 = "95e79557f3b0e058def1148d8b298fd31da41c12"
RELEASE_0114 = "3b890dd53df18a9c24e9132eff7feee9829dd4bc"
RELEASE_0115 = "11eb631e9468caba6e269bc89f80362697cdc5c1"


class InstallTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="picker install ")
        self.addCleanup(scratch.cleanup)
        self.home = Path(scratch.name)
        self.bin = self.home / ".local/bin"
        self.init = self.home / ".config/rex/init.lua"
        self.zsh = self.home / ".zshrc"
        self.state = self.home / ".local/state/claude-switch"
        self.init.parent.mkdir(parents=True)
        self.init.write_text("-- My bindings\n")
        self.zsh.write_text("export TEST_PICKER=1\n")
        self.bin.mkdir(parents=True)
        (self.home / ".claude/projects").mkdir(parents=True)
        self.env = dict(HOME=str(self.home), PATH=str(self.bin) + os.pathsep + str(Path(sys.executable).parent) + ":/bin:/usr/bin")
        for name in ("rex", "claude", "codex"):
            binary = self.bin / name
            binary.write_text('#!/bin/sh\nexit 0\n')
            binary.chmod(0o700)

    def run_install(self, *args, success=True, umask=0o022):
        result = subprocess.run([INSTALL, "--compact", *args], env=self.env, capture_output=True, text=True, umask=umask)
        self.assertEqual(result.returncode == 0, success, result.stderr)

    def local_updater(self):
        source = self.home / "upstream"
        source.mkdir()
        for name in SOURCES:
            (source / name).write_bytes((INSTALL.parent / name).read_bytes())
        def git(*args):
            subprocess.run(["git", *args], cwd=source, env=self.env, capture_output=True, check=True)
        git("init", "-b", "main")
        git("add", ".")
        git("-c", "user.name=Test", "-c", "user.email=test@example.org", "commit", "-m", "test release")
        env = dict(self.env, GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0=f"url.{source.as_uri()}.insteadOf",
                   GIT_CONFIG_VALUE_0="https://github.com/VicFrolov/agent-switch.git", GIT_ALLOW_PROTOCOL="file")
        def update():
            return subprocess.run([self.bin / "cs", "update"], cwd=self.home, env=env, capture_output=True, text=True)
        return update

    def check_update_from(self, revision, *, rex):
        # Use the shipped installer and launcher, including their original update behavior.
        previous = self.home / "previous"
        previous.mkdir()
        git = ["git", "-C", str(INSTALL.parent)]
        offline = dict(self.env, GIT_ALLOW_PROTOCOL="file", GIT_NO_LAZY_FETCH="1")
        if subprocess.run([*git, "cat-file", "-e", revision], env=offline, capture_output=True).returncode:
            self.skipTest(f"Upgrade test needs {revision[:7]} in local Git history")
        for name in SOURCES:
            blob = subprocess.run([*git, "show", f"{revision}:{name}"], env=offline, capture_output=True, check=True)
            (previous / name).write_bytes(blob.stdout)
        options = ["--compact"] if rex else ["--no-rex"]
        subprocess.run(["/bin/sh", previous / "install.sh", *options], env=self.env, capture_output=True, check=True)
        (self.bin / "xcode-select").write_text("#!/bin/sh\nexit 1\n")
        (self.bin / "xcode-select").chmod(0o700)
        update = self.local_updater()
        launcher = self.bin / "claude-switch"
        picker = self.init.parent / "accounts.lua"
        edited = picker if rex else launcher
        original = edited.read_bytes()
        modified = original + (b"\n-- local edit\n" if rex else b"\n# local edit\n")
        edited.write_bytes(modified)
        rejected = update()
        self.assertNotEqual(rejected.returncode, 0)
        self.assertIn(f"{edited.name} has local changes", rejected.stderr)
        self.assertEqual(edited.read_bytes(), modified)
        edited.write_bytes(original)

        result = update()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(launcher.read_bytes(), (INSTALL.parent / launcher.name).read_bytes())
        if rex:
            self.assertEqual(picker.read_bytes(), (INSTALL.parent / picker.name).read_bytes())
        else:
            self.assertFalse(picker.exists())

    def test_update_from_083_shell_only(self):
        self.check_update_from(RELEASE_083, rex=False)

    def test_update_from_083_with_rex(self):
        self.check_update_from(RELEASE_083, rex=True)

    def test_update_from_0112_shell_only(self):
        self.check_update_from(RELEASE_0112, rex=False)

    def test_update_from_0112_with_rex(self):
        self.check_update_from(RELEASE_0112, rex=True)

    def test_update_from_0113_shell_only(self):
        self.check_update_from(RELEASE_0113, rex=False)

    def test_update_from_0113_with_rex(self):
        self.check_update_from(RELEASE_0113, rex=True)

    def test_update_from_0114_shell_only(self):
        self.check_update_from(RELEASE_0114, rex=False)

    def test_update_from_0114_with_rex(self):
        self.check_update_from(RELEASE_0114, rex=True)

    def test_update_from_0115_shell_only(self):
        self.check_update_from(RELEASE_0115, rex=False)

    def test_update_from_0115_with_rex(self):
        self.check_update_from(RELEASE_0115, rex=True)

    def test_update_from_0116_shell_only(self):
        self.check_update_from("v0.11.6", rex=False)

    def test_update_from_0116_with_rex(self):
        self.check_update_from("v0.11.6", rex=True)

    def test_update_from_0117_shell_only(self):
        self.check_update_from("v0.11.7", rex=False)

    def test_update_from_0117_with_rex(self):
        self.check_update_from("v0.11.7", rex=True)

    def test_update_from_0118_shell_only(self):
        self.check_update_from("v0.11.8", rex=False)

    def test_update_from_0118_with_rex(self):
        self.check_update_from("v0.11.8", rex=True)

    def test_update_downloads_main_without_touching_the_checkout_or_account_data(self):
        self.run_install()
        update = self.local_updater()
        marker = self.state / "picker.json"
        marker.write_text('{"claude":"session"}')
        before = self.zsh.read_bytes(), self.init.read_bytes()
        # Stand-ins for the Swift toolchain: first missing, then able to build.
        def toolchain(selected):
            for name, script in (("xcode-select", f"#!/bin/sh\nexit {0 if selected else 1}\n"),
                                 ("xcrun", '#!/bin/sh\nwhile [ "$1" != "-o" ]; do shift; done\nprintf panel > "$2"\n')):
                (self.bin / name).write_text(script)
                (self.bin / name).chmod(0o700)
        panel = self.home / ".config/claude-switch/AgentPanel"
        toolchain(selected=False)
        first = update()
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertIn("Agent Switch", first.stdout)
        self.assertIn("Install Xcode", first.stdout)
        self.assertEqual(marker.read_text(), '{"claude":"session"}')
        self.assertFalse(panel.exists())
        self.assertEqual(before, (self.zsh.read_bytes(), self.init.read_bytes()))
        # A later update retries the panel once the toolchain can build it.
        toolchain(selected=True)
        retry = update()
        self.assertEqual(retry.returncode, 0, retry.stderr)
        self.assertEqual(panel.read_bytes(), b"panel")
        picker = self.home / ".config/rex/accounts.lua"
        picker.write_text("-- local edits")
        self.assertNotEqual(update().returncode, 0)
        self.assertEqual(picker.read_text(), "-- local edits")

    def test_fresh_install_keeps_state_private_with_permissive_umask(self):
        self.run_install(umask=0)
        subprocess.run([self.bin / "cs", "list"], env=self.env, capture_output=True, check=True, umask=0)
        for path in (self.state, self.state / "profiles", self.state / "codex",
                     self.state / "backups", self.home / ".config/claude-switch"):
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o700, path)

    def test_auto_update_is_opt_in_and_rechecks_only_once_daily(self):
        self.run_install()
        cs = self.bin / "cs"
        def command(*args):
            return subprocess.check_output([cs, *args], env=self.env, text=True)
        git = self.bin / "git"
        git.write_text('#!/bin/sh\necho check >> "$HOME/checks"\nexit 1\n')
        git.chmod(0o700)
        checks = self.home / "checks"
        self.assertIn("off", command("auto-update"))
        command("_auto_update")
        self.assertFalse(checks.exists())
        self.assertTrue(json.loads(command("_updates", "on"))["enabled"])
        command("_auto_update")
        command("_auto_update")
        self.assertEqual(checks.read_text().splitlines(), ["check"])
        self.assertIn("failed", command("auto-update", "status"))
        state = self.state / "auto-update.json"
        state.write_text('{"checked":0}')
        command("_auto_update")
        self.assertEqual(len(checks.read_text().splitlines()), 2)
        command("auto-update", "off")
        command("_auto_update")
        self.assertEqual(len(checks.read_text().splitlines()), 2)
        self.assertFalse(state.exists())

    def test_background_installer_requires_a_trusted_tag_on_the_exact_commit(self):
        self.run_install()
        cs = self.bin / "cs"
        source = self.home / "upstream"
        source.mkdir()
        env = dict(self.env, GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0=f"url.{source.as_uri()}.insteadOf",
                   GIT_CONFIG_VALUE_0="https://github.com/VicFrolov/agent-switch.git", GIT_ALLOW_PROTOCOL="file")
        def git(*args):
            subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.org", *args],
                           cwd=source, env=env, capture_output=True, check=True)
        git("init", "-b", "main")
        (source / "claude-switch").write_text('VERSION = "99.0.1"\n')
        marker = self.home / "installed"
        (source / "install.sh").write_text('echo ok > "$HOME/installed"\n')
        git("add", ".")
        git("commit", "-m", "fixture")
        def check():
            (self.state / "auto-update.json").write_text('{"checked":0}')
            subprocess.run([cs, "_auto_update"], cwd=self.home, env=env, check=True)
            return json.loads((self.state / "auto-update.json").read_text())["result"]
        subprocess.run([cs, "auto-update", "on"], env=env, check=True, capture_output=True)
        self.assertIn("available", check())
        self.assertFalse(marker.exists())
        allowed = self.home / ".config/claude-switch/allowed_signers"
        allowed.write_text("")
        self.assertIn("No signed", check())
        self.assertFalse(marker.exists())
        key = self.home / "test-key"
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", key], env=env, check=True)
        git("-c", "gpg.format=ssh", "-c", f"user.signingkey={key}", "tag", "-s", "v99.0.1", "-m", "test")
        self.assertIn("Untrusted", check())
        self.assertFalse(marker.exists())
        allowed.write_text("test@example.org " + key.with_suffix(".pub").read_text())
        self.assertEqual(check(), "Installed 99.0.1")
        self.assertTrue(marker.exists())
        marker.unlink()
        git("commit", "--allow-empty", "-m", "unsigned later commit")
        self.assertIn("No signed", check())
        self.assertFalse(marker.exists())

    def test_repeat_install_reloads_even_if_already_current(self):
        (self.bin / "rex").write_text('#!/bin/sh\necho "$@" >> "$HOME/rex-calls"\n')
        self.run_install()
        self.run_install()
        self.assertEqual((self.home / "rex-calls").read_text().count("config reload"), 2)

    def test_shell_only_reinstall_repairs_modes_without_changing_shared_directories(self):
        self.run_install("--no-rex")
        backups = self.state / "backups"
        previous = set(backups.iterdir())
        for path in (self.state, backups, self.state.parent):
            path.chmod(0o755)
        self.run_install("--no-rex")
        self.assertEqual(stat.S_IMODE(self.state.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(backups.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(self.state.parent.stat().st_mode), 0o755)
        self.assertEqual(set(backups.iterdir()), previous)

    def test_install_refuses_linked_state_before_touching_the_target(self):
        target = self.home / "unrelated"
        target.mkdir()
        target.chmod(0o755)
        self.state.parent.mkdir(parents=True)
        self.state.symlink_to(target)
        self.run_install(success=False)
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o755)
        self.assertEqual(list(target.iterdir()), [])
        self.assertFalse((self.bin / "cs").is_symlink())

    def test_rex_path_is_absolute_even_for_relative_path_entries(self):
        self.env["PATH"] = os.path.relpath(self.bin, INSTALL.parent) + os.pathsep + self.env["PATH"]
        self.run_install()
        self.assertEqual((self.home / ".config/claude-switch/.rex-path").read_text(), str(self.bin / "rex"))

    def test_repeat_install_and_uninstall_preserve_config_and_logins(self):
        self.run_install()
        self.run_install()
        self.assertEqual(self.init.read_text().count("accounts.lua"), 1)
        rex_path = self.home / ".config/claude-switch/.rex-path"
        self.assertEqual(rex_path.read_text(), str(self.bin / "rex"))
        self.assertEqual(self.zsh.read_text().count("interactive.zsh"), 1)
        self.assertTrue((self.bin / "cs").is_symlink())
        subprocess.run([self.bin / "cs", "--version"], env=self.env, check=True, capture_output=True)
        profile = self.home / ".local/state/claude-switch/codex/second"
        profile.mkdir(parents=True)
        self.run_install("--uninstall")
        self.run_install("--uninstall")
        self.assertTrue(profile.is_dir())
        self.assertFalse((self.bin / "cs").is_symlink())
        self.assertFalse((self.bin / "claude-switch").exists())
        self.assertFalse(rex_path.exists())
        self.assertEqual(self.init.read_text(), "-- My bindings\n")
        self.assertEqual(self.zsh.read_text(), "export TEST_PICKER=1\n")

    def test_linked_zshrc_is_edited_in_place_and_stays_linked(self):
        dotfiles = self.home / "dotfiles/zsh"
        dotfiles.mkdir(parents=True)
        target = dotfiles / "zshrc"
        self.zsh.rename(target)
        self.zsh.symlink_to(target)
        self.run_install()
        self.assertTrue(self.zsh.is_symlink())
        self.assertEqual(self.zsh.resolve(), target.resolve())
        self.assertEqual(target.read_text().count("interactive.zsh"), 1)
        self.assertTrue((self.bin / "cs").is_symlink())
        self.run_install("--uninstall")
        self.assertTrue(self.zsh.is_symlink())
        self.assertEqual(target.read_text(), "export TEST_PICKER=1\n")

    def test_dangling_zshrc_link_stops_before_any_change(self):
        self.zsh.unlink()
        self.zsh.symlink_to(self.home / "missing")
        self.run_install(success=False)
        self.assertFalse((self.home / "missing").exists())
        self.assertFalse((self.bin / "cs").is_symlink())
        self.assertEqual(self.init.read_text(), "-- My bindings\n")

    def test_roll_back_on_invalid_rex_config(self):
        (self.bin / "rex").write_text("#!/bin/sh\nexit 1\n")
        self.run_install(success=False)
        self.assertFalse((self.bin / "cs").is_symlink())
        self.assertFalse((self.bin / "claude-switch").exists())
        self.assertEqual(self.init.read_text(), "-- My bindings\n")
        self.assertEqual(self.zsh.read_text(), "export TEST_PICKER=1\n")

    def test_conflict_and_manual_edit(self):
        shortcut = self.bin / "cs"
        shortcut.write_text("mine")
        self.run_install(success=False)
        self.assertEqual(shortcut.read_text(), "mine")
        shortcut.unlink()
        self.run_install("--no-rex")
        self.assertEqual(self.init.read_text(), "-- My bindings\n")
        cli = self.bin / "claude-switch"
        cli.write_text("local changes")
        self.run_install("--uninstall", success=False)
        self.assertEqual(cli.read_text(), "local changes")


if __name__ == "__main__":
    unittest.main()
