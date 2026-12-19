# Agent Switch

Switch **Anthropic Claude Code** or **OpenAI Codex** accounts in one macOS terminal pane or across Rex sessions and connected Macs.

![Switching three Claude chats to work in Rex](docs/agent-switch.gif)

## Switch accounts in Rex

Press <kbd>⌘ Cmd</kbd> + <kbd>⇧ Shift</kbd> + <kbd>A</kbd> to open **Agent Accounts**. Check [usage and reset times](docs/guide.md#account-usage), then pick an account. ✓ marks the active one.

**Using two Macs?** The panel names the Mac hosting your chat. **Check Macs** compares logins. A missing profile only affects that Mac. To switch across Macs, match the agent, nickname and signed-in email. [How it works](docs/guide.md#remote-rex-sessions)

**Where did my Claude tokens go?** Click the chart beside a Claude account or highlight it and press **⌘U**. [Explore sessions, agents and activity](docs/guide.md#claude-token-breakdown) on this Mac without switching.

| Where | Example choices |
| --- | --- |
| Here | **Switch just this chat** for Claude or **Switch just this pane** for Codex |
| One Rex session | **Review 2 chats in this session** |
| All local Rex sessions | **Review 3 chats on this Mac** |
| [Connected Macs](docs/guide.md#remote-rex-sessions) | **Review connected Macs** using the same profile nickname and email on each Mac |

**Review** groups panes by Rex session and Mac. All eligible panes in that scope start checked. Click **Only** beside a session to select it alone, or adjust individual checkboxes. Confirm with **⌘Return**. [See the panel](docs/guide.md#switch-multiple-chats)

**Claude** resumes saved chats when idle. Save drafts first. Reopen **⌘⇧A** to check **Active here** and any pending switch. On a blank prompt, **Start fresh in this pane** switches before your first message. **Codex** starts fresh after `/exit`. Use [**Hand off…**](docs/guide.md#hand-off-between-agents) to change agents or `/model` to change models.

## Skip repeated Claude prompts

If Claude asks to copy the session in every pane, choose **Don’t ask again** when offered. To skip the account dialog in **all new zsh panes** on [Claude Code 2.1.339+](https://github.com/anthropics/claude-code/releases/tag/v2.1.339), add this line to `~/.zshrc` on each Mac.

```sh
export CLAUDE_CODE_DISABLE_ACCOUNT_DIALOG=1
```

Open new panes or restart Claude from a shell that has loaded the setting. Existing chats keep their original environment. Agent Switch still asks you to confirm group switches.

**Use only with trusted accounts.** Claude profiles share local history, settings and tools. This setting also affects Claude outside Agent Switch. The destination account can see the chat and files Claude read. [Limit it to one session or undo it](docs/guide.md#claude-account-prompts).

## Terminal commands

```sh
cs                   # Open the picker
cs list              # List profiles and flag duplicate Claude logins
cs --check           # Compare logins across Rex hosts
cs login             # Choose which Claude sign-in to refresh
cs add work          # Sign in to Claude
cs add codex:work    # Sign in to Codex
cs --usage           # Refresh usage
cs --breakdown work  # Explore local Claude tokens over the last 24 hours
cs --status          # Check the latest queued switch
cs update            # Update this Mac
cs doctor            # Check the shortcut, launchers and usage age
```

In a managed zsh shell, `claude auth login` asks which profile to update when you already have a Claude sign-in. Use **+** to add another account. [Fix a duplicate login](docs/guide.md#claude-sign-ins).

During a `cs` chat, press <kbd>Ctrl</kbd> + <kbd>&#92;</kbd> to reopen the picker.

## Install

You’ll need zsh, Git, Python 3.9+, and [Claude Code](https://code.claude.com/docs/en/setup) at `~/.local/bin/claude`. Start one Claude chat first. [Codex](https://developers.openai.com/codex/cli/) and [Rex](https://www.superlogical.com/rex) are optional. Xcode enables the native panel and handoffs (Command Line Tools alone are not enough).

```sh
git clone https://github.com/VicFrolov/agent-switch.git
cd agent-switch
./install.sh
```

Open a new shell. Update each Mac with `cs update`. To opt in to [automatic updates](docs/guide.md#update) from GitHub main, click the version in the native picker or run `cs auto-update on`. For versions before 0.8, run `git pull --ff-only && ./install.sh` once in the original clone.

[Full guide](docs/guide.md) · [Uninstall](docs/guide.md#uninstall) · [MIT license](LICENSE)
