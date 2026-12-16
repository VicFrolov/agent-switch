# Claude account picker for interactive sessions. Use "command claude" to bypass.
if [[ -o interactive && -x "$HOME/.local/bin/claude-switch" ]]; then
  function claude {
    if [[ -t 0 && -t 1 && ${commands[claude]} == "$HOME/.local/bin/claude" ]]; then
      "$HOME/.local/bin/claude-switch" _claude "$@"
    else
      command claude "$@"
    fi
  }
fi
