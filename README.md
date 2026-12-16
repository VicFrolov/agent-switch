# Claude Accounts for Rex and zsh

Switch Claude Code accounts in the same terminal pane on macOS. Press **⌘⇧A** in Rex or **Ctrl+backslash** in a session started with the launcher. The picker shows which profile is active in that pane.

```text
☑︎  default  ·  Active
☐  personal
```

Choose an unchecked account to switch. Choosing the active account leaves your chat untouched. In a plain shell, no account is checked and the Rex picker opens the selected profile in a new tab.

Claude restarts and may ask to copy the conversation to the other account. The copy keeps the conversation history and gets a new session ID. MCP servers reconnect. Save drafts and wait for running tasks to finish before switching.

## Before installing

- Use a Mac with zsh, Python 3.9 or newer on PATH, and Claude Code installed at `~/.local/bin/claude`. The launcher expects the standard default login and an existing `~/.claude/projects` directory. Start a regular local chat first if necessary.
- The Rex integration expects the Lua action, picker and terminal process APIs in Rex 1.0.1. The optional Codex launcher expects `codex` on the interactive zsh PATH.
- Use only with accounts allowed to share **all local Claude Code project history**, memory, file history, settings, skills and plugins. These are shared using symbolic links. Changing shared files affects all profiles. Continuing a chat can transmit its content to the newly selected account.
- Account sign-ins use Claude's own login flow in separate config directories. This is not a sandbox. Shell credentials and local integrations can also remain available to both accounts.
- Review the included code. Check for existing `cs` and `claude` functions, aliases, conflicting shortcuts and destination files. Back up your shell and Rex config before making changes. These instructions assume a standard local installation.

## Set up the CLI

From the extracted directory, run the following in zsh. If a name is already taken, resolve that conflict before continuing.

```sh
mkdir -p "$HOME/.local/bin" "$HOME/.config/claude-switch"
cp -n claude-switch "$HOME/.local/bin/claude-switch"
chmod 700 "$HOME/.local/bin/claude-switch"
ln -s claude-switch "$HOME/.local/bin/cs"
cp -n interactive.zsh "$HOME/.config/claude-switch/interactive.zsh"
```

Ensure `$HOME/.local/bin` is on PATH. For automatic switching support when typing `claude`, add this line once to the end of `~/.zshrc`. Skip it to use only `cs`.

```sh
source "$HOME/.config/claude-switch/interactive.zsh"
```

Open a new terminal and check `cs --version` and `cs --help`. Use `command claude` to bypass the zsh function. Some options, external provider overrides and noninteractive calls bypass the switcher automatically.

## Optional Rex integration

```sh
mkdir -p "$HOME/.config/rex"
cp -n accounts.lua "$HOME/.config/rex/accounts.lua"
```

Add this line once to your Rex init.lua, normally `~/.config/rex/init.lua`. Keep your existing keybindings.

```lua
dofile(os.getenv("HOME") .. "/.config/rex/accounts.lua")
```

Run `rex config check && rex config reload`.

## Use and verify

1. Choose **Add Claude account…** or run `cs add`. Enter a local nickname like `Personal` or `Work Account`. The switcher saves these as `personal` or `work-account`. Enter your email in the Claude sign-in window. Use `cs list` to verify the emails. Use `cs login personal` if sign-in was interrupted.
2. Run `cs default` and start a harmless test conversation. Check `/status` and `/mcp`.
3. Let the turn finish. Press Command-Shift-A in Rex or Ctrl+backslash in the terminal. Choose the other account. Follow Claude's prompts, then compare `/status`, the transcript and `/mcp`. Switch back.
4. For a Claude session started outside the launcher with a registered profile, select the target in Rex first. If prompted, type `/exit`, then `cs resume` in that same shell within 15 minutes. Otherwise use `cs personal -r` to choose a saved chat.

**Cross-account copies.** The launcher restarts Claude Code in the same pane with the current conversation ID. Claude Code 2.1.347 asks whether to copy the chat when the signed-in account changes. If the new account is allowed to see the conversation and the contents of files Claude read, choose **Copy to … and continue**, then **Continue**. The copy gets a new ID. Each switch leaves the prior version in history, so resume the latest copy to keep subsequent turns. Your first launch on a new profile may also show theme, workspace trust and other setup prompts.

Blank chats may start fresh. Unsent drafts, running tasks and live connections do not transfer. Project MCP servers start again. Account-specific connectors and trust approvals may require separate setup. The switcher depends on Claude's local session metadata format. If that changes, use `command claude --resume` to pick a conversation manually. Claude Desktop, web chats and remote hosts are outside its scope.

## Test before sharing

From the extracted source directory run the offline checks. They use simulated logins and three local MCP processes. They make no model calls.

```sh
python3 -B -m unittest discover -s tests -v
rex config check tests/picker.lua  # Optional if you use the CLI without Rex
```

For the live round trip use a second Claude account allowed to share your local project history. Replace `personal` with your saved profile name. If adding an account for the first time, use `cs add personal` and finish sign-in in your browser. Use `cs login personal` to retry an interrupted sign-in.

```sh
python3 tests/two_accounts.py personal --preflight
python3 tests/two_accounts.py personal
```

The first command checks for distinct signed-in emails and the shared projects directory. The second runs this copy of the launcher in a fresh directory. It starts a real Claude chat and uses your account quotas. The temporary folder is removed when the test ends. Claude keeps the test transcripts in local history. No existing conversation is selected. The test uses only its own local MCP configuration. Your usual Claude settings and hooks may still run.

1. Review Claude's prompts for the temporary folder and test tool. Wait for the first successful tool call.
2. Switch to the second account at the idle prompt. Confirm the transfer of this test chat if Claude asks. Type `check`.
3. After the second success switch back to `default` and type `check` again.
4. After the third success type `/exit`. Look for the final PASS from the test script. A model reply alone does not count.

Each step requires the original session or a copy linked to it by Claude's transcript metadata, the expected profile directory and a distinct MCP process. Steps two and three require the random code returned only by the previous successful tool call. If interrupted, exit and run the test again with a fresh chat. This test does not check third-party OAuth connectors. Inspect those separately with `/mcp`.

## Disable

Remove the lines you added to your zsh and Rex configs, reload Rex and open a fresh shell. Leave profile data under `~/.local/state/claude-switch` private. Never delete files through the shared symlinks or include the profile directories when redistributing this archive.
