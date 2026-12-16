# Agent Switch

Switch Claude Code and Codex accounts in the same terminal pane on macOS.

![Animated example of switching a Claude chat from default to work in Rex](docs/agent-switch.gif)

## Install

You’ll need zsh, Python 3.9+, and [Claude Code](https://code.claude.com/docs/en/setup) at `~/.local/bin/claude`. Start one Claude chat first. [Codex](https://developers.openai.com/codex/cli/) and [Rex](https://www.superlogical.com/rex) are optional.

```sh
git clone https://github.com/VicFrolov/agent-switch.git
cd agent-switch
./install.sh
```

## Switch accounts

**Claude profiles share local history, settings, and tools.** Only add accounts you trust with that data.

In a new shell, add the accounts you want and run `cs`.

```sh
cs add work          # Claude
cs add codex:work    # Codex
cs                   # Pick a profile
```

During a chat, press <kbd>Ctrl</kbd> + <kbd>&#92;</kbd> or **⌘⇧A** in Rex. The checkmark shows the active profile.

Claude may ask to copy the chat. MCP servers reconnect and may need another sign-in. Changing agents or Codex profiles starts a fresh chat after `/exit`.

[Full guide](docs/guide.md) · [Uninstall](docs/guide.md#uninstall) · [MIT license](LICENSE)
