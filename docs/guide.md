# Agent Switch guide

[Quick start](../README.md) · [Commands](#terminal-commands) · [What carries over](#what-carries-over) · [Troubleshooting](#troubleshooting) · [Uninstall](#uninstall)

## Install

You need macOS, zsh, Git, Python 3.9 or later, and [Claude Code](https://code.claude.com/docs/en/setup) at `~/.local/bin/claude`. Sign in to Claude and start one regular chat first. To use Codex, install [Codex CLI](https://developers.openai.com/codex/cli/) on your shell PATH and run `codex login`. The shortcut requires Rex. Tested with Rex 1.0.1.

**Check before adding a second Claude login.** Each Claude profile can access all the local Claude project histories, memory, settings and tools described below. Only add accounts you trust with that data.

Clone the repository and review the installer.

```sh
git clone https://github.com/VicFrolov/agent-switch.git
cd agent-switch
```

Run `./install.sh` for zsh and Rex, or `./install.sh --no-rex` for zsh alone. With Xcode selected (`sudo xcode-select -s /Applications/Xcode.app`), the installer builds the native panel locally from `AgentPanel.swift`. Command Line Tools alone can't build it, because they lack SwiftUI's macros. Use `./install.sh --compact` to keep the smaller Rex command palette. That picker also works without Swift.

Open a **new shell** and run `cs --version` and `cs list`. The two default profiles use your normal Claude and Codex locations. A profile in the list can still need a login. Confirm the signed-in identity with `/status` in the agent.

The installer adds `~/.local/bin/claude-switch`, the `cs` shortcut, a zsh integration and, when Rex is available, `~/.config/rex/accounts.lua`. It adds marked sections to `~/.zshrc` and `~/.config/rex/init.lua` and checks the configuration. If `~/.zshrc` is a symlink, such as one kept in a dotfiles repository, the installer edits the file it points to and keeps the link. Check for existing shell aliases and **⌘⇧A** bindings first.

The installer stores backups under `~/.local/state/claude-switch/backups`. On install and reinstall it sets the switcher’s state, backup and configuration directories to owner-only access (`0700`). This protects local files from other ordinary macOS users. Claude profiles under the same macOS user still share the data described below.

## Update

Run `cs update` in a shell on each Mac. It downloads the main branch from [VicFrolov/agent-switch](https://github.com/VicFrolov/agent-switch) into a temporary folder and runs the installer. Your working copy stays untouched. The installer keeps your sign-ins and switch preferences, preserves shell-only installs, and checks for edited files. Each update tries to build the native panel, so a Mac that couldn't build it before picks it up once Xcode is ready. A newer local version stays in place.

For an older release without this command, run `git pull --ff-only && ./install.sh` in the clone once. Reuse your original installation flags. If a saved profile uses a command name, use `cs --update`, `cs --auto-update` or `cs --doctor`.

**Daily checks are off by default.** Click the version in the picker and enable **Check for updates daily**, or run `cs auto-update on`. Each Mac checks on use at most once every 24 hours. Use `cs auto-update status` for the result or `cs auto-update off` to stop checks.

Without a trusted signer, daily checks only report available updates and manual `cs update` trusts the current GitHub main branch. [Verify updates](#verify-updates) to require signatures for both.

**Different panes look out of date?** Reopen **⌘⇧A** after updating. Rex reloads the shortcut across sessions. The version button shows the viewing Mac’s picker, the remote host build and the current pane’s launcher when available. A remote chat shows that host’s accounts and cached usage. Click **Refresh** for a new reading. Run `cs doctor` in a shell on either Mac for a per-session report.

You can keep Rex and your chats open. Pre-0.11 launchers need a one-time relaunch of the agent in that pane to pick up launcher changes. The current shortcut still works with compatible older launchers. From 0.11, Rex launchers pick up new code between agent launches during a switch. If a shortcut still looks stale, run `rex config reload` locally on the affected Mac.

### Verify updates

Signed release tags start at **v0.11.5**. In a current clone, run `ssh-keygen -lf docs/agent-switch-signing.pub`. Confirm the fingerprint of the [release key](agent-switch-signing.pub) with the maintainer through a separate trusted channel before installing it. The expected fingerprint is `SHA256:ppV8fiOjoHbjQ5d/CPusjcFvLlIq1Pz1ZZzczgl1qEY`.

After verifying the key, run these commands on each Mac. They leave an existing trust file intact.

```sh
mkdir -p ~/.config/claude-switch
(umask 077 && set -C && awk 'NR == 1 {print "agent-switch namespaces=\"git\"", $1, $2}' docs/agent-switch-signing.pub > ~/.config/claude-switch/allowed_signers)
cs update
```

Agent Switch checks the annotated, SSH-signed version tag against the exact commit at the tip of `main` before running its installer. If the tag is missing or untrusted, the update stops. This setting leaves daily checks unchanged.

### Publish a signed release

Contributors should [sign their commits](https://docs.github.com/en/authentication/managing-commit-signature-verification/signing-commits) before opening a pull request. GitHub can block a squash merge if the branch includes unsigned commits.

After fetching `main` and checking the version, maintainers create a signed tag with `git tag -s vX.Y.Z -m "Agent Switch X.Y.Z" origin/main`. Verify it with `git verify-tag vX.Y.Z`, push the tag, then use `gh release create vX.Y.Z --verify-tag`. Keep existing tags intact.

## First switch

1. Run `cs add personal` or `cs add codex:work` from a shell. In Rex, you can also press **⌘⇧A** and choose **Add account…** followed by **Claude Code** or **OpenAI Codex** to sign in using a split. Choose a nickname such as `Personal` or `Work Account`. The saved names become `personal` and `work-account`. Use your email in the agent's sign-in flow.
2. In a shell run `cs default` for Claude or `cs codex:default` for Codex. Once the prompt is idle, check `/status` and `/mcp`.
3. Press **⌘⇧A** and select a profile. Use **Ctrl+backslash** inside a launcher session outside Rex. Save unsent text before switching.
4. Type `/model` inside either agent to choose from the models available to that account.

| What you choose | What happens |
| --- | --- |
| The checked profile | The current chat stays put. If other chats can switch to this profile, you can choose a group. |
| Another Claude profile while using Claude | Choose **Copy this chat & switch** to confirm. Claude copies the saved conversation when idle. |
| A different agent | Focus an existing chat or open a split to keep the original chat and its connections running. **Start here after /exit** opens a separate chat in the same folder. |
| A different Codex profile | Choose **Switch just this pane**. Finish the turn and type `/exit`. After a clean exit the launcher starts a fresh chat here, in the same directory. Reopen the picker to cancel a queued switch. |
| **Go to existing chat** | Focus that profile's existing pane in this Rex session. The chat keeps its history and live connections. |
| **Start in a split** | Open a second pane beside this one and keep both agents running. |
| A profile from zsh or bash | A shell has no active account. Choose **Paste** at an empty prompt, review the command, and press Return. |

**Already in a chat when you installed?** Older sessions keep their original launcher. For an unmanaged Claude chat, select the destination Claude profile first. If prompted, type `/exit`, then `cs resume` in the same pane and directory within 15 minutes. To change agents from a session without a launcher, exit to the shell and run the command shown in the picker. For example, run `cs codex:default`. A Rex pane launched directly without a shell can close on exit. Use a split in that case.

## Hand off between agents

In the native Rex panel, press **⌘⇧A**, choose a profile for the other agent and select **Hand off to Codex…** or **Hand off to Claude…**. Edit the draft, then choose **Copy & open split** (⌘Return). In the new chat, press **⌘V** and review before pressing Return. Your original chat and its connections stay open.

The draft uses the latest user message and available reply from the matching local chat, plus the Git branch and changed paths when available. These can include sensitive text and unrelated work. Remove anything you don’t want to share. If Agent Switch cannot match a Claude session or a single open Codex transcript to the pane and folder, fill in the outline yourself.

Only the reviewed note goes on the Mac clipboard. Clipboard managers may retain it. Cancel with **Esc** before copying to leave the clipboard and panes alone. To start fresh, choose **Open … beside …**.

## Switch multiple chats

Press **⌘⇧A** and pick the destination account. Choose **Switch just this chat** for Claude or **Switch just this pane** for local Codex. Review the destination and confirm before the switch starts or is queued. In the **Ctrl+backslash** picker, type **y** to confirm or press **Enter** to cancel.

**Review** shows which chats will switch. For example, if two chats are in this session and one more is in another session, you’ll see **Review 2 chats in this session** and **Review 3 chats on this Mac**. If both cover the same chats, you only see one choice.

<img src="choose-chats.png" alt="Switch this chat or review two chats in this session, three on this Mac, or connected Macs" width="560">

Check the list, then click **Copy & switch 3 chats** for Claude or **Switch 3 chats** for Codex. In the native panel, **⌘Return** confirms, **←** goes back and **Esc** closes. The picker remembers your last confirmed choice separately for Claude and Codex. The compact picker puts it first.

The review groups chats by Mac and session. Named Rex panes show their task name next to the tab and pane numbers. Unnamed panes and older remote hosts keep their numbered labels. The viewing Mac reads labels through Rex. Selecting a chat always uses the verified pane and chat identifiers.

In the native picker, **Select all** starts checked for the scope you chose. Click **Only** next to a session to exclude every other session and Mac. Session checkboxes select or clear all its panes. You can also check individual panes. The confirmation count updates with your selection. If a pane changes during review, preview again. The compact and terminal pickers still confirm the full scope.

<img src="review-chats.png" alt="Only the three Analytics panes on Studio are selected. The other two sessions are unchecked." width="560">

A Claude group only changes Claude accounts. A Codex group only changes Codex accounts. [Handoffs](#hand-off-between-agents) apply to one chat at a time.

From a shell, replace `work` with a saved nickname. Omit `--preview` to review and confirm.

```sh
cs --switch work --scope session --preview
cs --switch work --scope app
cs --switch codex:work --scope rex
cs --switch work --scope connected --preview
cs --status
cs --cancel
```

| Scope | Chats included |
| --- | --- |
| `tab` | Panes in the current Rex tab |
| `session` | All tabs in the current Rex session |
| `rex` | All local Rex sessions |
| `connected` | This Mac and eligible configured Rex hosts, with a separate preview for each Mac in the list |
| `app` | The current terminal app, identified by `TERM_PROGRAM` outside Rex, including iTerm2 and Ghostty |
| `all` | All reachable managed terminals for this user on this Mac |

Only listed chats of the chosen agent participate. The switcher skips unmanaged panes, the destination profile and existing queues. After an upgrade, relaunch older non-Rex chats through `cs` to make them discoverable. The switch applies once. New chats keep their usual defaults.

- **Claude** waits up to an hour for the original chat to be saved and idle. **Waiting for shell to finish** means Claude still reports a running shell, even if the prompt is visible. Finish any approval prompts yourself. A [copy prompt](#claude-account-prompts) or MCP sign-in may still need your attention.
- **Blank prompt?** Choose **Start fresh in this pane** to use the new account before your first message. Save drafts first. A group switch waits for the first saved message. Until **Active here** changes, new messages use the original account.
- **Codex** queues a fresh chat on the chosen profile after a clean `/exit` in each pane. Finish active work first.
- Reopen **⌘⇧A** to see which profile is active and whether the latest switch is pending or failed in this chat. Select the status row for details, or run `cs --status` on the Mac that queued the switch. **Cancel pending switches** or `cs --cancel` stops pending changes. A restart already sent to Claude cannot be undone. Cancel an individual Codex queue from its account picker.

**Saw `action "claude_accounts": context deadline exceeded`?** Check `cs --status` before retrying a group switch. Earlier versions kept the native picker inside [Rex’s 30-second action limit](https://www.superlogical.com/rex/docs/customize/actions). From 0.10.2 the native panel runs separately and keeps the original pane selected for the switch. You can also preview from a shell with `cs --switch work --scope rex --preview`.

## Remote Rex sessions

Install Agent Switch 0.10 or later on both Macs for the native remote picker. Connect to the remote host in Rex and open a pane there. Press **⌘⇧A**. The panel opens on the Mac you're using, with the host name at the top and that host’s accounts, usage and reset times. Token breakdowns stay local. Run **⌘U** in a local picker on the host to see its breakdown.

**One Mac can have extra accounts.** For example, a Claude profile named `work` only on the Mini can still resume a Mini chat. To use the same profile on both Macs, run `cs add work` on the laptop and sign in with the same email. A Codex profile named `codex:work` is separate. Existing profiles use `cs login work` or `cs login codex:work`. If you see **Missing nickname · Same login as…**, the account already exists under another name. Check the intended login on each Mac before adding any profile.

The native picker checks sign-ins in the background when you open it or press **⌘R**. From a local pane it checks configured Rex hosts. From a remote pane it checks your Mac and that host. A green dot means the agent, nickname, login and Claude organization match on that Mac. Hover over a gray dot for details. Each Mac still needs its own sign-in.

The sign-in check compares nicknames and account fingerprints. The viewing Mac supplies the email labels. A remote account without a verified local match keeps its email private. This check never copies credentials or chats between Macs.

- **Check Macs** and `cs --check` show each saved nickname, including aliases. Choose **Show each saved nickname separately** to expand the picker until you close it.
- Single-chat, session and host choices only affect the Mac named in the panel. Review the affected panes before confirming. Adding an account, signing in or deliberately starting another chat opens a split.
- **Review connected Macs** uses the viewing Mac's host list. Use the same agent, nickname and login on each Mac. For Claude, select the same organization too. A gap in a different profile is fine. Check the affected panes and any skips before confirming. From a shell, preview with `cs --switch work --scope connected --preview`, then omit `--preview` and answer **y** to confirm.

If the destination profile is missing, an updated host reports how many managed chats it skipped. Sign in on that host with the same nickname and email, then preview again. If the account already exists under another name, Agent Switch shows the nickname and leaves those chats alone.

Agent Switch compares fingerprints of signed-in email addresses. For Claude it also includes the account and organization IDs when available. A match does not verify identical workspace access, plans or permissions. Rex carries profile names, usage readings, host and pane identifiers, switch requests and status. Credentials, transcripts and MCP connections stay on each Mac.

An older host or a viewer without the native panel can still use the numbered terminal picker. Press Return without a selection to close it. Updating and reloading the Rex configuration changes the shortcut for existing panes. Running chats keep their current launcher and environment until relaunched.

Each Mac handles its own queue. A disconnect can leave some hosts switched and others pending. Check `cs --status` or run `cs --cancel` on the initiating Mac. Check the affected Mac directly if it cannot be reached. Cancellation stops pending work only. New panes and reconnecting hosts are never added to an approved switch.

**Missing Claude pane?** A pane started outside `cs` has no launcher to restart it. In that pane, press **⌘⇧A**, choose a different Claude account and **Copy this chat & switch**, then follow the prompt to run `/exit` and `cs resume` in the same pane within 15 minutes. For new chats, start with `cs default` or `cs work`.

## Account usage

Press **⌘⇧A** to see how much of each plan limit you have **used** and when it resets in your Mac’s local time. Resets use local calendar days, such as **Today at 6:30 PM**, **Tomorrow at 9:00 AM**, or **In 3 days at 2:30 PM**. For example, **5h 30%** means 70% remains in the five-hour window. The context window measures a single chat.

The clock beside each account shows the last successful reading in your local time. Hover for details. Readings at least five minutes old refresh when you open the picker. **Refresh** (⌘R) or `cs --usage` checks again. If a check fails, the clock stays unchanged and expired limits disappear.

Claude nicknames for the same account and organization share one reading on each Mac. If one nickname can’t refresh, the switcher tries another matching nickname. Separate organizations and profiles with incomplete identity information keep independent readings.

- **Claude** checks the built-in [`/usage` screen](https://code.claude.com/docs/en/commands) in a separate, short-lived [safe-mode CLI](https://code.claude.com/docs/en/cli-reference) for each profile. No model prompt is sent. The check needs a project that profile already trusts in the current directory or a running Claude session. It never accepts trust prompts. It reads the five-hour and all-model weekly limits on supported English screens. A model-specific week or extra credits can have separate limits.
- New managed Claude sessions also receive [status line readings](https://code.claude.com/docs/en/statusline) after a response on supported plans. A temporary settings file forwards input to your existing status command. Project status line overrides and custom settings files can prevent this. Your Claude settings remain unchanged.
- **Codex** reports plan limits through its [app server](https://developers.openai.com/codex/app-server/). Hover over the account or use `cs --usage` to see lifetime tokens when available. They have no fixed conversion to a plan percentage.

Usage snapshots stay in the private state directory. The meter saves no prompts, terminal output, transcripts or login tokens.

### Claude token breakdown

In the native **⌘⇧A** panel, click the chart beside a Claude account or highlight it and press **⌘U**. Pick the last **5h**, **24h** or **7d**. Click a session to see its agents, then an agent to see individual runs. Use the back arrow to undo a filter. Escape returns to accounts.

- **Runs** shows task descriptions when available. Filter by a word like `review` to see the combined share of matching tasks. **Branches** groups by project folder and Git branch.
- **Activity** estimates which tool a response called. **Test commands** counts responses invoking known test runners. **Test results** counts replies linked to those results. A reply launching another test counts once under commands. Custom scripts and work writing tests can appear under other activities.
- **Models**, **Skills** and **MCP** use Claude’s recorded labels. Each view groups the same tokens. Hover over a row for input, output and cache counts.

Percentages are shares of the selected local tokens. They include input, output and cache writes. Turn on **Include cache reads** to count reused context. These rolling windows and token shares can differ from provider reset windows, plan usage and billing.

The report reads local Claude Code history on demand. It matches account IDs in session records and assigns a subagent to its parent only when ownership is clear. It skips copied responses and reports unknown ownership across profiles. Older history can be incomplete. No transcripts or commands are uploaded or saved by the report. Session titles, branch names and task descriptions may be private.

For a terminal or a different Mac, run `cs --breakdown work 7d` on that Mac. Omit the nickname for the default Claude account and the period for 24 hours.

### Claude sign-ins

Run `cs login` to choose a Claude profile by number or nickname. Press **+** for a new sign-in or **Enter** to cancel. The interactive zsh wrapper offers the same choice for `claude auth login` when a Claude sign-in or additional profile already exists. To refresh a specific profile directly, run `cs login default` or `cs login work`.

The native **⌘⇧A** picker groups nicknames when the saved Claude account ID, organization ID and email all match. It shows the active nickname first, then prefers `default`. Use **←** or **→** to change agents. The terminal picker and `cs list` still show each nickname.

If **Same login as** appears in `cs list`, both profiles have the same saved login details. Run `cs login default --email you@example.com` with the email you want for that profile. Confirm the browser account before authorizing. Claude uses the address as a hint and may reuse a browser session. Agent Switch checks the resulting email and warns on a duplicate or mismatch. Claude may already have saved the returned login. Retry with the intended account if that happens.

Direct binaries, `command claude`, explicit Claude configuration directories, noninteractive calls and Console logins bypass the chooser. The chooser only handles Claude Code subscription sign-ins. Shared projects and tools stay in place.

## Terminal commands

```sh
cs                           # Pick an agent and profile
cs list                      # Show local profiles
cs --check                   # Compare logins across Macs
cs --usage                   # Refresh Claude and Codex plan usage
cs add personal              # Add a Claude login
cs add codex:work            # Add a Codex login
cs login personal            # Retry or refresh Claude login
cs login codex:work          # Retry or refresh Codex login
cs personal -r               # Pick a saved Claude chat
cs codex:work resume         # Pick a saved Codex chat for work
cs codex:work -m MODEL       # Launch Codex with a specific model ID
cs personal --model MODEL    # Launch Claude with a specific model ID
cs personal --worktree NAME  # Start in a Git worktree and keep it across switches
cs --worktree                # Pick a profile, then start in a new worktree
```

In a fresh interactive zsh shell, standard `claude` and bare `codex` launches use the switcher. Use `command claude` or `command codex` to bypass it. Noninteractive calls, existing aliases or functions, custom homes and some command options can bypass the integration. Use `cs` directly for an unambiguous launch.

**Codex sign-in.** Named profiles, resumes, launches with a model flag and queued switches require a ChatGPT login with an email address. API-key-only users can run `command codex` directly. Run `cs login codex:work` to sign in again. A bare `codex:default` launch still allows first-time sign-in.

Agent Switch checks the destination email when you queue a switch and again after `/exit`. If the email changes or the launcher updates while you wait, the new chat stays closed. This check cannot distinguish workspaces that use the same email.

Update each Mac. For panes opened before 0.11.7, cancel old queues and relaunch the agent when ready. The updated Rex picker skips older launchers for Codex switches. The in-chat terminal shortcut still uses the running launcher until you relaunch it.

If `OPENAI_API_KEY`, `CODEX_API_KEY` or `CODEX_ACCESS_TOKEN` is set, the local check compares the account Codex reports with and without those variables. If the accounts differ or the check fails, retry from a clean shell. Connected Mac checks still require all three variables to be unset.

**Worktrees.** Switches follow Claude’s current Git checkout, including moves between worktrees under `.claude/worktrees/` and returns to the main checkout. If the switcher can’t verify the checkout, it leaves the chat running. If the worktree moves or disappears during exit, it stops before relaunching. Check the checkout and use `cs NAME -r` there to resume manually.

## Claude account prompts

Confirm once with **Copy this chat & switch** or **Copy & switch** for a group. Review the destination and the selected chats first. The destination account can see the saved history, including file contents Claude read. Use only accounts authorized to share that information.

Agent Switch rechecks the destination login and uses [Claude’s session fork](https://code.claude.com/docs/en/cli-reference) to continue the exact saved chat under a new ID. The original is preserved. To resume later, choose the latest copy. Each Mac handles its own chats.

On [Claude Code 2.1.339+](https://github.com/anthropics/claude-code/releases/tag/v2.1.339), Agent Switch sets `CLAUDE_CODE_DISABLE_ACCOUNT_DIALOG=1` only in the Claude process launched for an approved copy. The setting lasts for that process, including any manual account change inside it. Ordinary managed launches, manual resumes and fresh chats do not get the flag. Remove any old global export from `~/.zshrc` to restore Claude's usual behavior outside Agent Switch in new shells.

A change of destination login or Claude organization stops the switch. Older launchers and profiles without a verifiable account and organization may still show Claude's own confirmation. A dialog already on screen needs your response. Folder trust, tool permissions, MCP sign-ins and administrator policies remain in effect.

## What carries over

- **Claude to Claude** continues the selected conversation in a [new copy](#claude-account-prompts). A blank prompt may start fresh.
- **Connections** restart with the agent. Local MCP servers can reconnect. OAuth services, workspace trust and account-specific connectors may need approval or sign-in again. Unsent text and running tasks do not transfer.
- **Claude storage** uses separate sign-in directories. Existing project histories, plans, file history, tasks, skills, commands, agents, rules, plugins, settings, keybindings and CLAUDE.md can be linked back to `~/.claude`. Editing shared files affects both profiles. User MCP servers from `~/.claude.json` are copied into each profile once, at launch, including any keys in their configuration. Later edits and removals stay separate.
- **Codex storage** uses `~/.codex` for the default and a separate [CODEX_HOME](https://developers.openai.com/codex/config-advanced/) per added profile. Each has its own local chat history, user configuration and login flow. The native picker can display the email reported by Codex for a verified login. It does not read Codex tokens. Project rules, the working directory, shell environment and machine-level integrations can still be shared.
- **Changing agents** starts an independent conversation. The new agent has its own history, model settings and MCP connections. Agent Switch never submits a prompt for you. Use the original profile's resume picker when you come back.

## Troubleshooting

- **No checkmark** is normal at a shell. For an already-running Codex CLI, detection matches an open state database to a registered profile. If the match is uncertain, check `/status` and relaunch with `cs`. The picker supports terminal chats, including [configured Rex hosts](#remote-rex-sessions). Browser and desktop app chats are separate.
- **Shortcut missing** — run `rex config check && rex config reload` and look for **Agent Accounts…** in the command palette. Check shortcut conflicts and reopen your shell.
- **Hook exited with code 1** — the picker installs no agent hooks. Check the failing command in the agent's hook configuration. If it runs a separate skills manager, check that tool's log and repository access. Keep SSH host verification enabled.
- **Claude cannot resume** — check the profile, working directory and signed-in account. Use `cs personal -r` to select a saved conversation manually. Detection depends on Claude's local session metadata.

## Uninstall

Run `./install.sh --uninstall` from the source directory and open a fresh shell. It removes the integration while keeping logins and history. Review local edits if the installer reports a conflict. Keep the entire `~/.local/state/claude-switch` directory private, including backups. Never delete files through shared symlinks. Share the Git repository only.

## Testing

From the repository root run the offline checks. They use simulated logins and three local MCP processes. They make no model calls.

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
