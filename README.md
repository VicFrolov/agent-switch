# Agent Switch

Switch **OpenAI Codex** or **Anthropic Claude Code** accounts in one or more macOS terminal panes. Use `/model` to change models.

![Animated example of switching a Claude chat from default to work in Rex](docs/agent-switch.gif)

## Switch accounts

### Rex menu

In your chat pane, press <kbd>⌘ Cmd</kbd> + <kbd>⇧ Shift</kbd> + <kbd>A</kbd> to open **Agent Accounts…**

The checkmark shows the active account. Pick the account you want, then choose where to use it.

- **Switch just this chat** changes Claude here. For Codex, choose **Switch just this pane**.
- **Review 3 chats on this Mac** shows exactly which chats will change. Confirm with **Switch 3 chats**. You'll also see a session option if it covers a smaller group.

- **Claude** waits for idle and resumes your chat. Save drafts first. Claude may ask to copy it or reconnect MCP servers.
- **Codex** starts a fresh chat on the new profile after `/exit`.
- **Claude ↔ Codex** — Choose [**Hand off…**](docs/guide.md#hand-off-between-agents) to edit a note and open a split. Paste it with **⌘V** when ready. Your original chat stays open.

See [usage and reset times](docs/guide.md#account-usage) beside each account. **Refresh** checks again without interrupting open chats.

**Multiple Macs** · Install on each Mac and sign in with the same profile nickname and email. In a local Rex pane, choose [**Review connected Macs**](docs/guide.md#remote-rex-sessions) to review eligible chats and skipped hosts.

### Terminal commands

```sh
cs                   # Open the account picker
cs list              # List saved profiles
cs add work          # Add a Claude account
cs add codex:work    # Add a Codex account
cs --usage           # Check limits and reset times
cs update            # Update this Mac from GitHub
```

Press <kbd>Ctrl</kbd> + <kbd>&#92;</kbd> to reopen the picker during a `cs` session.

**Claude profiles share local history, settings, and tools.** Only add trusted accounts.

## Install

You’ll need zsh, Python 3.9+, and [Claude Code](https://code.claude.com/docs/en/setup) at `~/.local/bin/claude`. Start one Claude chat first. [Codex](https://developers.openai.com/codex/cli/) and [Rex](https://www.superlogical.com/rex) are optional. Apple Command Line Tools enable the native panel and handoffs.

```sh
git clone https://github.com/VicFrolov/agent-switch.git
cd agent-switch
./install.sh
```

Already installed? Run `cs update` on each Mac. For versions before 0.8, run `git pull --ff-only && ./install.sh` once in the original clone.

[Full guide](docs/guide.md) · [Uninstall](docs/guide.md#uninstall) · [MIT license](LICENSE)
