# Agent Switch

Switch **OpenAI Codex** or **Anthropic Claude Code** accounts in one or more macOS terminal panes. Use `/model` to change models.

![Animated example of switching a Claude chat from default to work in Rex](docs/agent-switch.gif)

## Switch accounts

### Rex menu

In your chat pane, press <kbd>⌘ Cmd</kbd> + <kbd>⇧ Shift</kbd> + <kbd>A</kbd> to open **Agent Accounts…**

A checkmark shows the active profile for this pane. Select another profile or add an account.

- **Claude to Claude** — Confirm to resume your chat. Claude may ask to copy it. MCP servers may need another sign-in.
- **New agent or Codex profile** — Choose **Start here after /exit**, then type `/exit` for a fresh chat.

**Switch multiple chats…** previews this tab, this Rex session, all Rex sessions, or all managed terminals on this Mac. Claude waits for idle. Codex waits for `/exit`. [Scopes and cancellation](docs/guide.md#switch-multiple-chats)

### Terminal commands

```sh
cs                   # Open the account picker
cs list              # List saved profiles
cs add work          # Add a Claude account
cs add codex:work    # Add a Codex account
cs --switch work --scope app --preview  # Check this terminal app
```

Press <kbd>Ctrl</kbd> + <kbd>&#92;</kbd> to reopen the picker during a `cs` session.

**Claude profiles share local history, settings, and tools.** Only add trusted accounts.

## Install

You’ll need zsh, Python 3.9+, and [Claude Code](https://code.claude.com/docs/en/setup) at `~/.local/bin/claude`. Start one Claude chat first. [Codex](https://developers.openai.com/codex/cli/) and [Rex](https://www.superlogical.com/rex) are optional.

```sh
git clone https://github.com/VicFrolov/agent-switch.git
cd agent-switch
./install.sh
```

[Full guide](docs/guide.md) · [Uninstall](docs/guide.md#uninstall) · [MIT license](LICENSE)
