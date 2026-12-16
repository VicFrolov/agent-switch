# Agent Switch

Switch **OpenAI Codex** or **Anthropic Claude Code** accounts in one or more macOS terminal panes. Use `/model` to change models.

![Animated example of switching a Claude chat from default to work in Rex](docs/agent-switch.gif)

## Switch accounts

### Rex menu

In your chat pane, press <kbd>⌘ Cmd</kbd> + <kbd>⇧ Shift</kbd> + <kbd>A</kbd> to open **Agent Accounts…**

The checkmark shows the active account. Choose a profile, then **This pane**, **This Rex session**, or **All Rex sessions**. Review the affected chats before a group switch.

- **Claude** waits for idle and resumes your chat. Save drafts first. Claude may ask to copy it or reconnect MCP servers.
- **Codex or a different agent** starts a fresh chat after `/exit`.

See [usage and reset times](docs/guide.md#account-usage) beside each account. **Refresh usage** checks again without interrupting open chats. Use the bottom menu to choose which option appears first.

### Terminal commands

```sh
cs                   # Open the account picker
cs list              # List saved profiles
cs add work          # Add a Claude account
cs add codex:work    # Add a Codex account
cs --usage           # Check limits and reset times
```

Press <kbd>Ctrl</kbd> + <kbd>&#92;</kbd> to reopen the picker during a `cs` session.

**Claude profiles share local history, settings, and tools.** Only add trusted accounts.

## Install

You’ll need zsh, Python 3.9+, and [Claude Code](https://code.claude.com/docs/en/setup) at `~/.local/bin/claude`. Start one Claude chat first. [Codex](https://developers.openai.com/codex/cli/) and [Rex](https://www.superlogical.com/rex) are optional. Apple Command Line Tools enable the larger Mac panel.

```sh
git clone https://github.com/VicFrolov/agent-switch.git
cd agent-switch
./install.sh
```

[Full guide](docs/guide.md) · [Uninstall](docs/guide.md#uninstall) · [MIT license](LICENSE)
