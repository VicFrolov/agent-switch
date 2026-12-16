local cli = os.getenv("HOME") .. "/.local/bin/claude-switch"
local terminal = "com.superlogical.terminal"

local function process()
  return assert(rex.block.call(terminal, "process", {})).foreground
end

local function launch(proc, command)
  assert(rex.session.new_window{
    layout = rex.layout.block{
      flavor = terminal .. ".shell",
      options = { cwd = proc and proc.cwd, command = command },
    },
  })
end

local function accounts(ctx, proc, ...)
  if ctx.server or not ctx.block_id then error("Choose a local Rex terminal.", 0) end
  local result = assert(rex.exec({cli, "_rex", tostring(proc.pid), ctx.block_id, ...}, {timeout = 15}))
  if not result.ok then error(result.stderr, 0) end
  return rex.json.decode(result.stdout)
end

local function pick(question)
  local value, why = rex.ui.pick(question)
  if not value and why ~= "cancelled" then error("Account picker unavailable (" .. tostring(why) .. "). Use cs in a shell.", 0) end
  return value
end

rex.action{
  name = "claude_accounts",
  title = "Claude Accounts…",
  description = "Switch this chat, start Claude, or add a sign-in",
  run = function(ctx)
    local proc = assert(process(), "Select a running terminal.")
    local state = accounts(ctx, proc)
    local choices = {}
    for _, item in ipairs(state.profiles) do
      local active = item.name == state.profile
      local title = active and ("☑︎  " .. item.name .. "  ·  Active") or ("☐  " .. item.name)
      local detail = state.id and "Switch" or "New tab"
      table.insert(choices, {
        id = item.name, title = title, subtitle = item.email,
        detail = not active and detail or nil,
      })
    end
    table.insert(choices, {id = "+", title = "Add Claude account…", subtitle = "Choose a nickname, then sign in. Shares local history and settings."})
    local choice = pick{
      title = state.id and "Switch Claude account" or "Start Claude in a new tab",
      items = choices,
    }
    if not choice or choice == state.profile then return end
    if choice == "+" then
      local title = "Choose a local nickname for this Claude account"
      while true do
        local value = rex.ui.input{
          title = title,
          placeholder = "Personal or Work Account",
          confirm = "Next, sign in with your email",
        }
        if not value then return end
        local result = assert(rex.exec({cli, "_nickname"}, {stdin = value}))
        if not result.ok then error(result.stderr, 0) end
        local checked = rex.json.decode(result.stdout)
        if checked.name then
          launch(proc, {cli, "add", checked.name})
          return
        end
        title = checked.error
      end
    elseif state.id then
      if not state.idle then error("Claude is busy. Wait for the prompt and try again.", 0) end
      local confirm = pick{
        title = "Continue this chat as " .. choice .. "?",
        items = {
          {id = "yes", title = "Switch to " .. choice, subtitle = "Claude may ask to copy this chat and file contents. Unsent text is lost."},
          {id = "no", title = "Stay on " .. state.profile},
        },
      }
      if confirm ~= "yes" then return end
      local live = process()
      if not live or live.pid ~= proc.pid then error("The pane changed. Choose again.", 0) end
      local result = accounts(ctx, live, tostring(state.pid), state.id, choice)
      if result.unmanaged then
        pick{
          title = "This chat started outside the switcher",
          items = {{id = "ok", title = "Type /exit, then cs resume in this pane", subtitle = "Saved for 15 minutes. Future switches happen in place."}},
        }
      end
    else
      launch(proc, {cli, choice})
    end
  end,
}
rex.bind("shift+cmd+a", "claude_accounts")

rex.action{
  name = "new_codex",
  title = "Launch Codex",
  description = "Open Codex in a new tab here. Use /model to choose a model.",
  run = function()
    launch(process(), {"/bin/zsh", "-ic", "exec codex"})
  end,
}
