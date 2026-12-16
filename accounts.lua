local cli = os.getenv("HOME") .. "/.local/bin/claude-switch"
local terminal = "com.superlogical.terminal"

local function process(id)
  return assert(rex.block.call(terminal, "process", {block_id = id})).foreground
end

local function invoke(argv, input)
  local result = assert(rex.exec(argv, {timeout = 15, stdin = input}))
  if not result.ok then error(result.stderr, 0) end
  return rex.json.decode(result.stdout)
end

local function accounts(id, proc, ...)
  return invoke({cli, "_rex", tostring(proc.pid), id, ...})
end

local function pick(question)
  local value, why = rex.ui.pick(question)
  if not value and why ~= "cancelled" then error("Picker unavailable. Run cs in a shell.", 0) end
  return value
end

local function title(name)
  if name:sub(1, 6) == "codex:" then return "Codex  ·  " .. name:sub(7) end
  return "Claude  ·  " .. name
end

local function layout(proc, ...)
  return rex.layout.block{
    flavor = terminal .. ".shell",
    options = {cwd = proc.cwd, command = {"/bin/zsh", "-ic", 'exec "$@"', "accounts", cli, ...}},
  }
end

local function split(id, proc, ...)
  assert(rex.session.new_split{
    anchor_id = id, direction = "horizontal", side = "after", focus = true, layout = layout(proc, ...),
  })
end

local function add(id, proc, agent)
  local prompt = "Choose a local nickname for " .. agent
  while true do
    local value = rex.ui.input{
      title = prompt, placeholder = "Personal or Work Account", confirm = "Sign in in a split",
    }
    if not value then return end
    local checked = invoke({cli, "_nickname", agent}, value)
    if checked.name then
      split(id, proc, "add", checked.name)
      return
    end
    prompt = checked.error
  end
end

local function other_panes(id)
  local blocks, host = {}, nil
  for index, window in ipairs(assert(rex.session.view{}).windows) do
    for _, layer in ipairs(window.layers or {}) do
      for _, block in ipairs(layer.blocks or {}) do
        if block.block_id == id then
          host = block.host_id
        elseif block.creator_name == terminal then
          table.insert(blocks, {id = block.block_id, host = block.host_id, tab = index})
        end
      end
    end
  end
  local list, query = {}, {}
  for _, block in ipairs(blocks) do
    if block.host == host then
      local ok, proc = pcall(process, block.id)
      if ok and proc then
        table.insert(query, {block = block.id, pid = proc.pid, process = proc.name or ""})
        table.insert(list, {id = block.id, tab = block.tab, proc = proc})
      end
    end
  end
  if #query == 0 then return list end
  local matches = invoke({cli, "_panes"}, rex.json.encode(query))
  for _, pane in ipairs(list) do pane.profile = matches[pane.id] end
  return list
end

local function verify(id, proc)
  local live = process(id)
  if not live or live.pid ~= proc.pid then error("The pane changed. Choose again.", 0) end
end

local function switch_claude(id, proc, state, choice)
  if not state.idle then error("Claude is busy. Wait for the prompt and try again.", 0) end
  local confirm = pick{
    title = "Continue this chat as " .. choice .. "?",
    items = {
      {id = "yes", title = "Switch to " .. choice, subtitle = "Claude may copy this chat and file contents. Unsent text is lost."},
      {id = "no", title = "Stay on " .. state.profile},
    },
  }
  if confirm ~= "yes" then return end
  verify(id, proc)
  local result = accounts(id, proc, tostring(state.pid), state.id, choice)
  if result.unmanaged then
    pick{
      title = "This chat started outside the switcher",
      items = {{id = "ok", title = "Type /exit, then cs resume in this pane", subtitle = "Saved for 15 minutes. Future switches happen in place."}},
    }
  end
end

local function open_agent(id, proc, state, choice)
  local items = {}
  local shell = proc.name == "zsh" or proc.name == "bash"
  if state.can_queue then
    table.insert(items, {id = "next", title = "Start here after /exit", subtitle = "New chat. Finish your turn, then type /exit. No history is copied."})
  elseif shell then
    table.insert(items, {id = "paste", title = "Paste cs " .. choice .. " here", subtitle = "Check the command at your shell prompt, then press Return."})
  elseif state.agent or state.id then
    table.insert(items, {id = "manual", title = "Type /exit, then cs " .. choice, subtitle = "This session predates the launcher. Start a separate chat from the shell."})
  end
  local panes = other_panes(id)
  for _, pane in ipairs(panes) do
    if pane.profile == choice then
      table.insert(items, {id = pane.id, title = "Go to existing chat  ·  Tab " .. pane.tab,
        subtitle = pane.proc.cwd, detail = pane.id:sub(-6)})
    end
  end
  table.insert(items, {id = "split", title = "Start in a split beside this pane", subtitle = "Keep this pane running. Start a separate chat."})
  local action = pick{title = title(choice), items = items}
  if not action or action == "manual" then return end
  verify(id, proc)
  if action == "next" then
    accounts(id, proc, "next", tostring(state.pid), choice)
  elseif action == "paste" then
    assert(rex.call("block.event", {session_id = rex.session.view{}.session_id, block_id = id,
      event = {type = "paste", payload = {text = "cs " .. choice}}}))
  elseif action == "split" then
    split(id, proc, choice)
  else
    for _, pane in ipairs(panes) do
      if pane.id == action then
        verify(action, pane.proc)
        if accounts(action, pane.proc, "inspect", pane.proc.name).profile ~= choice then
          error("The account changed. Choose again.", 0)
        end
        assert(rex.session.focus_block{block_id = action})
        return
      end
    end
  end
end

local function summary(job)
  local items = {}
  for i, row in ipairs(job.rows) do
    table.insert(items, {id = "row" .. i, title = row.place, subtitle = title(row.source), detail = row.status})
  end
  return items
end

local function progress(job)
  local items = summary(job)
  if #items == 0 then
    pick{title = "No recent group switch", items = {{id = "ok", title = "Close"}}}
    return
  end
  local pending = false
  for _, row in ipairs(job.rows) do
    if row.status == "waiting for idle" or row.status == "idle" or row.status == "after /exit" or row.status == "queued" then
      pending = true
    end
  end
  if pending then
    table.insert(items, {id = "cancel", title = "Cancel pending switches", subtitle = "Leaves switches already sent to Claude alone."})
  end
  table.insert(items, 1, {id = "refresh", title = "Refresh status", subtitle = "Reopen Group status or run cs --status later."})
  table.insert(items, 1, {id = "ok", title = "Close"})
  local action = pick{title = "Group switch  ·  " .. title(job.target), items = items}
  if action == "refresh" then return progress(invoke({cli, "_group", "status"})) end
  if action == "cancel" then return progress(invoke({cli, "_group", "cancel", job.token})) end
end

local function multiple(id, profiles)
  local scope = pick{title = "Switch multiple chats on this Mac", items = {
    {id = "tab", title = "This Rex tab"},
    {id = "session", title = "This Rex session", subtitle = "All tabs and panes in this session"},
    {id = "rex", title = "All Rex sessions"},
    {id = "all", title = "All managed terminals", subtitle = "Includes other apps such as iTerm2 and Ghostty"},
    {id = "status", title = "Group status", subtitle = "Review or cancel the last switch"},
  }}
  if not scope then return end
  if scope == "status" then return progress(invoke({cli, "_group", "status"})) end
  local choices = {}
  for _, item in ipairs(profiles) do
    local subtitle = item.name:sub(1, 6) == "codex:" and "Codex chats only · after /exit" or item.email
    table.insert(choices, {id = item.name, title = title(item.name), subtitle = subtitle})
  end
  local name = pick{title = "Choose a profile to preview matching chats", items = choices}
  if not name then return end
  local plan = invoke({cli, "_group", scope, id, name})
  local items = summary(plan)
  if #items == 0 then
    pick{title = "No matching chats", items = {{id = "ok", title = "Close",
      subtitle = "Only managed chats on other profiles of this agent without a queued switch are eligible."}}}
    return
  end
  local note = "Wait for idle. Claude may copy chats and files. Unsent text is lost."
  if name:sub(1, 6) == "codex:" then note = "Start a new Codex chat in each pane after a clean /exit." end
  local heading = "Switch " .. #items .. " to " .. title(name) .. "?"
  table.insert(items, 1, {id = "no", title = "Cancel"})
  table.insert(items, 2, {id = "yes", title = "Switch listed chats", subtitle = note})
  if pick{title = heading, items = items} == "yes" then
    progress(invoke({cli, "_group", scope, id, name, plan.stamp}))
  end
end

rex.action{
  name = "agent_switch_group",
  title = "Switch Multiple Chats…",
  description = "Preview a profile change for this tab, session or Mac",
  run = function(ctx)
    if ctx.server or not ctx.block_id then error("Run cs --switch NAME --scope rex in a shell on the host.", 0) end
    multiple(ctx.block_id, invoke({cli, "_profiles"}))
  end,
}

rex.action{
  name = "claude_accounts",
  title = "Agent Accounts…",
  description = "Switch Claude or Codex accounts in this pane",
  run = function(ctx)
    local id = ctx.block_id
    if ctx.server or not id then error("Choose a local Rex terminal.", 0) end
    local proc = assert(process(id), "Select a running terminal.")
    local state = accounts(id, proc, "inspect", proc.name or "")
    local heading = "Choose an agent"
    if state.profile then heading = "Active here  ·  " .. title(state.profile)
    elseif state.agent then heading = "Codex is running  ·  Check /status for the account" end
    local items = {}
    if state.queued then
      table.insert(items, {id = "!", title = "Cancel switch to " .. title(state.queued), subtitle = "Currently queued for /exit"})
    end
    for _, item in ipairs(state.profiles) do
      local active = item.name == state.profile
      local prefix = active and "☑︎  " or (state.profile and "☐  " or "")
      local detail = active and "Active" or "Open…"
      local is_codex = item.name:sub(1, 6) == "codex:"
      if state.id and not active and not is_codex then detail = "Switch account…" end
      local subtitle = is_codex and "Separate Codex history" or item.email
      if active then
        subtitle = (is_codex and "" or (item.email or "") .. "  ·  ") .. "Use /model to change models"
      end
      table.insert(items, {id = item.name, title = prefix .. title(item.name),
        subtitle = subtitle, detail = detail})
    end
    table.insert(items, {id = "*", title = "Switch multiple chats…", subtitle = "Preview by tab, session or Mac. Check group status."})
    table.insert(items, {id = "+", title = "Add Claude account…", subtitle = "Sign in in a split. Shares local history and settings."})
    table.insert(items, {id = "+codex", title = "Add Codex account…", subtitle = "Sign in in a split. Uses a separate Codex home."})
    local choice = pick{title = heading, items = items}
    if not choice or choice == state.profile then return end
    if choice == "*" then
      multiple(id, state.profiles)
    elseif choice == "!" then
      verify(id, proc)
      accounts(id, proc, "next", tostring(state.pid), state.profile)
    elseif choice == "+" or choice == "+codex" then
      add(id, proc, choice == "+" and "claude" or "codex")
    elseif state.id and choice:sub(1, 6) ~= "codex:" then
      switch_claude(id, proc, state, choice)
    else
      open_agent(id, proc, state, choice)
    end
  end,
}
rex.bind("shift+cmd+a", "claude_accounts")

rex.action{
  name = "new_codex",
  title = "Launch Codex in a new tab",
  description = "Start the default Codex profile. Use /model to choose a model.",
  run = function(ctx)
    assert(rex.session.new_window{layout = layout(process(ctx.block_id), "codex:default")})
  end,
}
