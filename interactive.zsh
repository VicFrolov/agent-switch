# Only wrap standard interactive launches. "command claude" and "command codex" bypass these functions.
if [[ -o interactive && -x "$HOME/.local/bin/claude-switch" ]]; then
  if (( ! $+aliases[claude] && ! $+functions[claude] )); then
    function claude {
      if [[ -t 0 && -t 1 && ${commands[claude]} == "$HOME/.local/bin/claude" ]]; then
        "$HOME/.local/bin/claude-switch" _claude "$@"
      else
        command claude "$@"
      fi
    }
  fi
  if (( ! $+aliases[codex] && ! $+functions[codex] && $+commands[codex] )); then
    function codex {
      if [[ -t 0 && -t 1 && $# == 0 && -z "$CODEX_HOME" && -z "$CODEX_THREAD_ID" ]]; then
        "$HOME/.local/bin/claude-switch" codex:default
      else
        command codex "$@"
      fi
    }
  fi
fi
