local cli = os.getenv("HOME") .. "/.local/bin/claude-switch"
local terminal = "com.superlogical.terminal"
local panel = os.getenv("HOME") .. "/.config/claude-switch/AgentPanel"
local driver = rex.args and rex.args.agent_switch

local function rex_binary()
  local path = assert(io.open(os.getenv("HOME") .. "/.config/claude-switch/.rex-path", "r"))
  local binary = path:read("*l")
  path:close()
  assert(binary and binary:sub(1, 1) == "/" and binary:sub(-4) == "/rex", "Run cs update to restore the Rex path.")
  return binary
end

local function process(id)
  return assert(rex.block.call(terminal, "process", {block_id = id})).foreground
end

local function invoke(argv, input)
  local slow = argv[2] == "_group" or argv[2] == "_view" or argv[2] == "_scopes"
  local result, err = rex.exec(argv, {timeout = slow and 180 or 15, stdin = input})
  if not result then
    if argv[2] == "_group" or argv[2] == "_view" then
      error("Could not confirm the group status. Check cs --status before retrying. " .. (err or ""), 0)
    end
    error(err or "Could not run Agent Switch.", 0)
  end
  if not result.ok then error(result.stderr, 0) end
  return rex.json.decode(result.stdout)
end

local function accounts(id, proc, ...)
  return invoke({cli, "_rex", tostring(proc.pid), id, ...})
end

local native = false
local function pick(question)
  if native then
    local result, why = rex.exec({panel}, {timeout = 300, stdin = rex.json.encode(question)})
    if result and result.ok then
      local reply = rex.json.decode(result.stdout)
      if question.selectable and reply.id == "yes" and (type(reply.selected) ~= "table" or #reply.selected == 0) then
        error("No panes selected. Update the picker and try again.", 0)
      end
      if reply.id ~= "" then return reply.id, reply.selected end
      return
    end
    if driver then error(why or "Could not run the native panel. Try Ctrl+\\ in the chat.", 0) end
    native = false
  end
  if question.draft then error("Could not open the editor. No new chat was started.", 0) end
  local compact = {}
  if question.review then
    table.insert(compact, {id = "back", title = "Back to choices"})
    if question.confirm then
      table.insert(compact, {id = "yes", title = question.confirm, subtitle = question.hint})
    end
  end
  for _, row in ipairs(question.items) do
    local item = {id = row.id, title = row.title, subtitle = row.subtitle, detail = row.detail}
    if row.active then
      item.title = "✓  " .. item.title
      item.subtitle = "Active here  ·  " .. item.subtitle
    end
    if row.id == question.selectedID then
      table.insert(compact, 1, item)
    else
      table.insert(compact, item)
    end
  end
  local value, why = rex.ui.pick{title = question.title, items = compact}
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

local function nickname(prompt, placeholder, confirm)
  if driver then
    return pick{title = prompt, placeholder = placeholder, confirm = confirm, items = {{id = "input", title = prompt}}}
  end
  return rex.ui.input{title = prompt, placeholder = placeholder, confirm = confirm}
end

local function add(id, proc, agent)
  local prompt = "Choose a local nickname for " .. agent
  while true do
    local value = nickname(prompt, "Personal or Work Account", "Sign in in a split")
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
          table.insert(blocks, {id = block.block_id, host = block.host_id, tab = index, label = block.label})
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
        table.insert(list, {id = block.id, tab = block.tab, label = block.label, proc = proc})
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
  if not live or live.pid ~= proc.pid or live.cwd ~= proc.cwd then error("The pane changed. Choose again.", 0) end
end

local function switch_claude(id, proc, state, choice, fresh, key)
  if not state.idle then error("Claude is busy. Wait for the prompt and try again.", 0) end
  local selection = {tostring(state.pid), state.id, choice}
  if fresh and state.canStartFresh then table.insert(selection, 1, "fresh") end
  if not fresh and key and state.canCopyOrganization then
    selection = {"copy", key, tostring(state.pid), state.id, choice}
  end
  local result = accounts(id, proc, unpack(selection))
  if result.unmanaged then
    pick{
      title = "This chat started outside the switcher",
      items = {{id = "ok", title = "Type /exit, then cs resume in this pane", subtitle = "Saved for 15 minutes. Future switches happen in place."}},
    }
  end
end

local function fresh_note(state)
  local note = "No saved messages found. Unsent text will be lost."
  if not state.canStartFresh then note = note .. " This older launcher may resume the chat if it saves now." end
  return note
end

local function summary(job, anchor)
  local items = {}
  for i, note in ipairs(job.notes or {}) do
    table.insert(items, {id = "note" .. i, title = note, symbol = "info.circle"})
  end
  for i, row in ipairs(job.rows) do
    local source = title(row.source)
    if anchor and row.channel == anchor then source = "This chat  ·  " .. source end
    table.insert(items, {id = "row" .. i, title = row.place, subtitle = source, detail = row.status,
      pick = row.pick, sessionKey = row.sessionKey, sessionName = row.sessionName, tab = row.tab,
      pane = row.pane, paneName = row.paneName, machine = row.machine})
  end
  return items
end

local function progress(job, remote, server)
  local items = summary(job)
  if #items == 0 then
    pick{title = "No recent group switch", items = {{id = "ok", title = "Close"}}}
    return
  end
  local pending = false
  for _, peer in ipairs(job.peers or {}) do if peer.pending then pending = true end end
  for _, row in ipairs(job.rows) do
    if row.status == "waiting for idle" or row.status == "idle" or row.status == "after /exit" or row.status == "queued"
        or row.status == "waiting for first save" or row.status == "starting fresh" or row.status == "waiting for shell to finish" then
      pending = true
    end
  end
  if pending then
    table.insert(items, {id = "cancel", title = "Cancel pending switches", subtitle = "Leaves switches already sent to Claude alone."})
  end
  table.insert(items, 1, {id = "refresh", title = "Refresh status", subtitle = "You can also run cs --status later."})
  table.insert(items, 1, {id = "ok", title = "Close"})
  local heading = "Switch status  ·  " .. title(job.target)
  if server then heading = heading .. "  ·  " .. server end
  local action = pick{title = heading, items = items}
  if remote and (action == "refresh" or action == "cancel") then
    return progress(remote(action == "refresh" and "status" or "cancel", job.token), remote, server)
  end
  if action == "refresh" then return progress(invoke({cli, "_group", "status", job.token})) end
  if action == "cancel" then return progress(invoke({cli, "_group", "cancel", job.token})) end
end

local function chat_count(n)
  return n .. (n == 1 and " chat" or " chats")
end

local function review_problems(job)
  if job.notes and #job.notes > 0 then return progress(job) end
  for _, row in ipairs(job.rows) do
    if row.status:match("^skipped") or row.status:match("^unconfirmed") then return progress(job) end
  end
end

local function review(plan, name, note, ask, anchor)
  local available = #plan.rows > 0 and plan.available ~= false
  local selectable = native and available and type(plan.rows[1].pick) == "string"
  if native and available then
    for _, row in ipairs(plan.rows) do
      if type(row.pick) ~= "string" and (driver or selectable) then
        error("A Mac has an older picker. Run cs update there before selecting panes.", 0)
      end
    end
  end
  local copy = name:sub(1, 6) ~= "codex:"
  return ask{
    title = available and ("Switch to " .. title(name)) or "No matching chats",
    items = summary(plan, anchor), review = true, selectable = selectable, hint = available and note or nil,
    copyChats = copy, confirm = available and ((copy and "Copy & switch " or "Switch ") .. chat_count(#plan.rows)) or nil,
  }
end

local function verify_chat(id, proc, state)
  verify(id, proc)
  local current = accounts(id, proc, "inspect", proc.name or "")
  if current.id ~= state.id or current.pid ~= state.pid or current.profile ~= state.profile
      or current.agent ~= state.agent then
    error("The chat changed. Choose again.", 0)
  end
  return current
end

local icons = {
  pane = "rectangle", session = "rectangle.split.2x1", rex = "square.stack", connected = "desktopcomputer",
  split = "rectangle.split.2x1", handoff = "doc.on.clipboard", paste = "terminal", manual = "terminal",
}
local function verify_destination(state, name, key)
  for _, profile in ipairs(state.profiles) do
    if profile.name == name and profile.identity and profile.identity ~= (key or "") then
      error("The destination login or organization changed. Reopen Agent Accounts.", 0)
    end
  end
end

local function choose_scope(id, proc, state, name, previous)
  local is_codex = name:sub(1, 6) == "codex:"
  local agent = is_codex and "Codex" or "Claude"
  local current_agent = state.id and "Claude" or (state.agent == "codex" and "Codex" or nil)
  local changing_agent = current_agent and agent ~= current_agent
  local is_claude_switch = state.id and not is_codex
  local same = name == state.profile
  local items, panes = {}, {}
  local function option(key, text, note, detail)
    table.insert(items, {id = key, title = text, subtitle = note, detail = detail, symbol = icons[key]})
  end

  local selected = previous or state.scopes[agent:lower()]
  local ok, plans, hint, blank
  local note = is_codex and "Each pane starts a fresh Codex chat after you type /exit."
    or "Save drafts first. When idle, Claude copies the selected histories and files it read to this account."
  if not changing_agent then
    ok, plans = pcall(invoke, {cli, "_scopes", id, rex.session.view{}.session_id, name})
    if ok then verify_destination(state, name, plans.pane.expected_key) end
    if not same then
      if is_claude_switch then
        local text = "From " .. state.profile .. " to " .. name .. " when idle. Includes files Claude read. Unsent text is lost."
        if state.unmanaged then text = "Prepare a manual switch with /exit and cs resume." end
        blank = ok and not state.unmanaged and plans.pane.rows[1] and plans.pane.rows[1].status == "waiting for first save"
        if blank then text = fresh_note(state) end
        option("pane", blank and "Start fresh in this pane" or "Switch just this chat", text)
      elseif state.can_queue then
        option("pane", "Switch just this pane", "Type /exit when ready. A new Codex chat starts here.")
      elseif proc.name == "zsh" or proc.name == "bash" then
        option("paste", "Paste cs " .. name .. " here", "Check the command at your shell prompt, then press Return.")
      elseif state.agent then
        option("manual", "Type /exit, then cs " .. name, "Start a separate chat from the shell.")
      end
    end
    if ok then
      local pane, session, all = #plans.pane.rows, #plans.session.rows, #plans.rex.rows
      if session > pane and session < all then
        option("session", "Review " .. chat_count(session) .. " in this session", "Other Rex sessions stay as they are.")
      end
      if all > pane then
        local combined = all == session
        local scope = combined and selected == "session" and "session" or "rex"
        if scope == "session" then plans.session.notes = plans.rex.notes end
        local text = combined and "All matching chats are in this Rex session." or "Includes all Rex sessions on this Mac."
        option(scope, "Review " .. chat_count(all) .. " on this Mac", text)
      elseif same and not plans.connected then
        option("back", "Already active here", "No other managed " .. agent .. " chats can switch to this account.")
      elseif current_agent and not plans.connected then
        hint = "No other eligible " .. agent .. " chats"
      end
      if plans.connected then
        option("connected", "Review connected Macs", "Check this Mac and other Rex hosts for matching " .. agent .. " chats.")
      end
      if all <= pane and plans.rex.notes and #plans.rex.notes > 0 then
        option("skipped", "Why are some chats missing?", plans.rex.notes[1])
      end
    else
      option("error", "Group counts unavailable", "Select for details. You can still use this pane.")
    end
  end

  if not same and not is_claude_switch then
    panes = other_panes(id)
    for _, pane in ipairs(panes) do
      if pane.profile == name then
        local label = pane.label and pane.label ~= "" and pane.label ~= "shell" and pane.label:gsub("%c", "") or nil
        option(pane.id, "Go to " .. (label or ("existing " .. agent .. " chat")) .. "  ·  Tab " .. pane.tab,
               pane.proc.cwd, pane.id:sub(-6))
      end
    end
    if changing_agent then
      option("split", "Open " .. agent .. " beside " .. current_agent, "Keep this chat running. Start a separate chat in the same folder.")
      if native then
        option("handoff", "Hand off to " .. agent .. "…", "Review a note for a new chat beside this one.")
      end
      local warning = "New chat. Your " .. current_agent .. " conversation stays with " .. current_agent .. "."
      if state.can_queue then
        option("pane", "Start " .. agent .. " here after /exit", warning)
      else
        option("manual", "Type /exit, then cs " .. name, warning)
      end
    else
      option("split", "Start in a split beside this pane", "Keep this pane running. Start a separate chat.")
    end
  end
  if #items == 0 then return end
  local heading = same and "Switch other chats to " or "Switch to "
  if changing_agent then
    heading = "Open "
    selected = items[1].id
  end
  local action = pick{title = heading .. title(name), items = items, selectedID = selected, hint = hint}
  if action == "back" then return "back" end
  if not action or action == "manual" then return end
  if action == "error" then error(plans, 0) end
  if action == "skipped" then
    pick{title = "Skipped chats", items = summary({rows = {}, notes = plans.rex.notes})}
    return "back"
  end
  if action == "session" or action == "rex" or action == "connected" then
    local plan = action == "connected" and invoke({cli, "_group", "connected", id, name}) or plans[action]
    verify_destination(state, name, plan.expected_key)
    local decision, selected = review(plan, name, note, pick, id)
    if decision == "back" then return choose_scope(id, proc, state, name, action) end
    if #plan.rows == 0 or plan.available == false or decision ~= "yes" then return end
    verify(id, proc)
    local argv = {cli, "_group", action, id, name, plan.stamp}
    if selected then table.insert(argv, "selected") end
    local started = invoke(argv, selected and rex.json.encode(selected) or nil)
    if action == "connected" then
      invoke({cli, "_remember", agent:lower(), action})
      return review_problems(started)
    end
  elseif action == "handoff" and changing_agent and native then
    verify_chat(id, proc, state)
    local draft = invoke({cli, "_draft"}, rex.json.encode({
      cwd = proc.cwd, pid = state.pid or proc.pid, profile = state.profile, id = state.id,
    }))
    local decision = pick{title = "Hand off to " .. title(name), hint = draft.hint,
      draft = draft.text, items = {{id = "cancel", title = "Cancel"}}}
    if decision == "copied" then
      verify_chat(id, proc, state)
      split(id, proc, name)
    end
    return
  elseif action == "pane" then
    verify_chat(id, proc, state)
    local label, detail = "Switch this pane", "New chat after /exit"
    if changing_agent then
      label = "Start " .. agent .. " here after /exit"
      note = "A new chat starts after /exit. Your conversation stays with " .. current_agent .. "."
    elseif blank then
      label, detail, note = "Start fresh", "New chat", fresh_note(state)
    elseif is_claude_switch then
      label, detail = "Copy this chat & switch", "Copy when idle"
      if state.unmanaged then detail = "After /exit and cs resume" end
    end
    local decision = pick{
      title = (changing_agent and "Start " or "Switch to ") .. title(name), review = true, hint = note,
      items = {{id = "row1", title = "This pane", subtitle = "Currently " .. title(state.profile), detail = detail}},
      confirm = label,
    }
    if decision == "back" then return choose_scope(id, proc, state, name, action) end
    if decision ~= "yes" then return end
    local current = verify_chat(id, proc, state)
    if is_claude_switch then
      if blank and not current.idle then error("Claude is busy. Open the picker again.", 0) end
      if current.can_queue and (not current.idle or (not blank and not current.canCopyOrganization and ok)) then
        if not ok then error(plans, 0) end
        local row = plans.pane.rows[1]
        if not row or row.child ~= state.pid or row.chat ~= state.id then error("The chat changed. Choose again.", 0) end
        invoke({cli, "_group", "pane", id, name, plans.pane.stamp})
      else
        switch_claude(id, proc, current, name, blank, ok and plans.pane.expected_key)
      end
    else
      accounts(id, proc, "next", tostring(state.pid), name)
    end
  else
    verify(id, proc)
    if action == "paste" then
      assert(rex.call("block.event", {session_id = rex.session.view{}.session_id, block_id = id,
        event = {type = "paste", payload = {text = "cs " .. name}}}))
    elseif action == "split" then
      split(id, proc, name)
    else
      for _, pane in ipairs(panes) do
        if pane.id == action then
          verify(action, pane.proc)
          if accounts(action, pane.proc, "inspect", pane.proc.name).profile ~= name then
            error("The account changed. Choose again.", 0)
          end
          assert(rex.session.focus_block{block_id = action})
          return
        end
      end
    end
    return
  end
  if not changing_agent then invoke({cli, "_remember", agent:lower(), action}) end
end

-- A Mac runs shortcuts on the viewer. Only the session host may look up the foreground PID.
local function on_host(ctx, op)
  if not ctx.session_id or not ctx.block_id then error("Choose a remote Rex terminal.", 0) end
  local result = assert(rex.exec({rex_binary(), "--autostart=false", "-S", ctx.server,
    "do", "agent_accounts_host", "-s", ctx.session_id, "-b", ctx.block_id, "op=" .. op, "--json"},
    {timeout = 15}))
  if not result.ok then
    error(ctx.server .. " · Check the connection and install Agent Switch on both Macs. " .. result.stderr, 0)
  end
end

rex.action{
  name = "agent_accounts_host",
  title = "Agent Accounts on Host",
  args = {op = "string", request = "string?"},
  run = function(ctx, args)
    if ctx.server or not ctx.session_id or not ctx.block_id then error("Choose a host terminal.", 0) end
    local pane = assert(rex.session.describe_block{block_id = ctx.block_id}).block
    local host = assert(rex.call("server.status")).host_id
    if not host or pane.host_id ~= host then error("Select a pane running on this host.", 0) end
    if args.op == "panel" then
      local request = rex.json.decode(args.request)
      if request.host ~= host then error("The Rex host changed. Open the picker again.", 0) end
      local result = assert(rex.exec({cli, "_panel", ctx.session_id, ctx.block_id},
        {timeout = 100, stdin = args.request}))
      if not result.ok then error("Could not open Agent Switch on this Mac.", 0) end
      local response = rex.json.decode(result.stdout)
      if response.launch then
        local proc = assert(process(ctx.block_id), "Select a running terminal.")
        if tostring(proc.pid) ~= response.launcher then error("The pane changed. Choose again.", 0) end
        split(ctx.block_id, proc, unpack(response.launch))
        return {reply = "{}"}
      end
      return {reply = result.stdout}
    end
    if args.op == "group" then
      local request = rex.json.decode(args.request)
      if request.host ~= host then error("The Rex host changed. Preview again.", 0) end
      local result = assert(rex.exec({cli, "_host"}, {timeout = 40, stdin = args.request}))
      if not result.ok then error("Could not contact Agent Switch on this Mac.", 0) end
      return {reply = result.stdout}
    end
    local proc = assert(process(ctx.block_id), "Select a running terminal.")
    if args.op == "picker" then
      split(ctx.block_id, proc, "_remote", ctx.session_id, ctx.block_id, tostring(proc.pid))
    elseif args.op == "codex" then
      assert(rex.session.new_window{layout = layout(proc, "codex:default")})
    else
      error("Unknown account action.", 0)
    end
    return {ok = true}
  end,
}

local function account_items(state)
  local items = {}
  for _, item in ipairs(state.profiles) do
    local active = item.name == state.profile
    local subtitle = item.name:sub(1, 6) == "codex:" and "OpenAI Codex" or item.email or "Claude Code"
    if item.duplicate and not native then subtitle = subtitle .. "  ·  Same login as " .. item.duplicate end
    table.insert(items, {id = item.name, title = title(item.name), active = active, identity = item.identity,
      provider = item.name:sub(1, 6) == "codex:" and "codex" or "claude",
      subtitle = subtitle, meters = item.meters and #item.meters > 0 and item.meters or nil,
      age = item.age, updatedAt = item.updatedAt, details = item.details, detail = item.usage or "Refresh usage"})
  end
  if state.queued then
    table.insert(items, {id = "!", title = "Cancel switch to " .. title(state.queued), subtitle = "Queued for /exit"})
  end
  local job = state.pending
  if job then
    local item = {id = "@pending", title = "Pending switch to " .. title(job.target),
      subtitle = "Review or cancel pending switches", detail = job.connected and "Connected Macs" or chat_count(job.count)}
    if job.here then
      if not job.waiting then item.title = "Didn't switch to " .. title(job.target) end
      item.subtitle = "This pane  ·  " .. job.here
      item.detail = job.waiting and "Review or cancel" or "Review"
      item.symbol = job.waiting and "clock" or "exclamationmark.triangle"
      table.insert(items, 1, item)
    else
      table.insert(items, item)
    end
  end
  table.insert(items, {id = "+", title = "＋ Add account…"})
  table.insert(items, {id = "@refresh", title = "Refresh usage"})
  return items
end

local function remote_accounts(ctx)
  if not ctx.session_id or not ctx.block_id then error("Choose a remote Rex terminal.", 0) end
  local route = {server = ctx.server, session = ctx.session_id, block = ctx.block_id}
  local function call(request)
    local result = invoke({cli, "_view"}, rex.json.encode({route = route, request = request}))
    if result.error then error(ctx.server .. " · " .. result.error, 0) end
    return result
  end
  local state = call{op = "open"}
  if state.legacy then return on_host(ctx, "picker") end
  route.host = assert(state.host)
  native = true
  local function question(spec)
    spec.title = spec.title .. "  ·  " .. ctx.server
    spec.route = route
    return pick(spec)
  end
  local function status(op, token) return call{op = op, anchor = state.anchor, token = token} end
  local function select_account(name)
    local options = call{op = "options", anchor = state.anchor, target = name}
    if not options.issue then verify_destination(state, name, options.key) end
    if options.issue then
      local fix = question{title = title(name), items = {
        {id = "back", title = options.issue, subtitle = "Back to accounts"},
        {id = "login", title = "Sign in on " .. ctx.server, subtitle = "Opens a terminal split for this profile."},
      }}
      if fix == "login" then call{op = "login", target = name, anchor = state.anchor} end
      return fix
    end
    local items, plans = {}, options.plans
    local count = 0
    for _, scope in ipairs({"pane", "session", "rex"}) do
      local n = #plans[scope].rows
      if n > count then
        local text = scope == "pane" and "Switch just this chat" or ("Review " .. chat_count(n)
          .. (scope == "session" and " in this session" or " on " .. ctx.server))
        if scope == "pane" and plans.pane.rows[1].status == "waiting for first save" then text = "Start fresh in this pane" end
        table.insert(items, {id = scope, title = text, symbol = icons[scope]})
        count = n
      end
    end
    if options.matched then
      table.insert(items, {id = "connected", title = "Review connected Macs", symbol = icons.connected,
        subtitle = "Only Macs with the same verified login can participate."})
    end
    table.insert(items, {id = "split", title = "Start a new chat on " .. ctx.server, symbol = icons.split,
      subtitle = "Open a split and keep the original chat running."})
    if #options.notes > 0 then
      table.insert(items, {id = "skipped", title = "Why are some chats missing?", subtitle = options.notes[1]})
    end
    local selected = state.scopes[name:sub(1, 6) == "codex:" and "codex" or "claude"]
    while true do
      local scope = question{title = title(name), items = items, selectedID = selected,
        hint = not options.matched and "Use on this host only" or nil}
      if not scope or scope == "back" then return scope end
      local request = {op = "switch", scope = scope, target = name, anchor = state.anchor, key = options.key}
      if scope == "split" then
        request.op = "split"
        call(request)
        return
      elseif scope == "skipped" then
        question{title = "Skipped chats", review = true, items = summary({rows = {}, notes = options.notes})}
      else
        selected = scope
        local plan = plans[scope]
        if scope == "connected" then
          request.op = "connected"
          plan = call(request)
        end
        local note = name:sub(1, 6) == "codex:" and "Codex starts fresh after /exit."
          or "Save drafts first. When idle, Claude copies the selected histories and files it read to this account."
        local decision, picks
        if scope == "pane" and plan.rows[1].status == "waiting for first save" then
          request.fresh = true
          decision = question{title = "Start fresh with " .. title(name) .. "?", review = true,
            hint = fresh_note(state), confirm = "Start fresh",
            items = {{id = "row1", title = "This pane", subtitle = title(plan.rows[1].source)}}}
        else
          decision, picks = review(plan, name, note, question)
        end
        if decision ~= "back" then
          if #plan.rows > 0 and decision == "yes" then
            request.stamp = plan.stamp
            request.selected = picks
            if picks and scope ~= "connected" then request.op = "switch_selected" end
            local started = call(request)
            if scope == "connected" then return review_problems(started) end
          end
          return
        end
      end
    end
  end
  local items = account_items(state)
  local choice = question{title = "Agent Accounts", items = items, accounts = true,
    version = state.viewerVersion, hostVersion = state.version or "older", launcherVersion = state.launcherVersion,
    managed = state.managed, autoUpdate = state.autoUpdate,
    refreshing = state.refreshing, selectedID = state.profile}
  if choice == "@pending" then
    progress(status("status", state.pending.token), status, ctx.server)
  elseif choice == "+" then
    local agent = question{title = "Add account", items = {
      {id = "claude", provider = "claude", title = "Claude Code"},
      {id = "codex", provider = "codex", title = "OpenAI Codex"},
    }}
    if agent == "claude" or agent == "codex" then
      local value = nickname("New " .. agent .. " nickname on " .. ctx.server, "Work", "Sign in in a split")
      if value then call{op = "add", agent = agent, nickname = value, anchor = state.anchor} end
    end
  elseif choice == "@refresh" then
    call{op = "meters", force = true}
    return remote_accounts(ctx)
  elseif choice and choice ~= "back" then
    if select_account(choice) == "back" then return remote_accounts(ctx) end
  end
end

local function show_accounts(ctx)
  if ctx.server then return remote_accounts(ctx) end
  local id = ctx.block_id
  if not id then error("Choose a Rex terminal.", 0) end
  local proc = assert(process(id), "Select a running terminal.")
  local state = invoke({cli, "_picker", tostring(proc.pid), id, proc.name or ""})
  native = state.native == true
  local items = account_items(state)
  local choice = pick{title = "Agent Accounts", items = items, accounts = true,
    version = state.version, launcherVersion = state.launcherVersion, managed = state.can_queue, autoUpdate = state.autoUpdate,
    refreshing = state.refreshing, selectedID = state.profile}
  if not choice then return end
  if choice == "@refresh" then
    rex.exec({cli, "--usage"}, {timeout = 90})
  elseif choice == "@pending" then
    progress(invoke({cli, "_group", "status", state.pending.token}))
  elseif choice == "!" then
    verify(id, proc)
    accounts(id, proc, "next", tostring(state.pid), state.profile)
  elseif choice == "+" then
    local agent = pick{title = "Add account in a split", items = {
      {id = "claude", provider = "claude", title = "Claude Code", subtitle = "Shares local history and settings."},
      {id = "codex", provider = "codex", title = "OpenAI Codex", subtitle = "Uses a separate Codex home."},
    }}
    if agent and agent ~= "back" then return add(id, proc, agent) end
  else
    if choose_scope(id, proc, state, choice) ~= "back" then return end
  end
  return show_accounts(ctx)
end

if driver then
  local ok, message = pcall(show_accounts, driver)
  if not ok then
    rex.exec({panel}, {timeout = 300, stdin = rex.json.encode({
      title = "Agent Accounts", problem = tostring(message), items = {{id = "ok", title = "Close"}},
    })})
  end
  return
end

local function launch(ctx)
  if not ctx.block_id or not ctx.session_id then error("Choose a Rex terminal.", 0) end
  local file = io.open(panel, "r")
  if not file then return show_accounts(ctx) end
  file:close()
  -- The native panel can stay open longer than Rex's 30-second action limit.
  local target = {session_id = ctx.session_id, block_id = ctx.block_id, server = ctx.server}
  local argv = {rex_binary(), "--autostart=false", "--timeout", "10m", "do"}
  if not ctx.server then
    for _, arg in ipairs({"-s", ctx.session_id, "-b", ctx.block_id}) do table.insert(argv, arg) end
  end
  table.insert(argv, os.getenv("HOME") .. "/.config/rex/accounts.lua")
  table.insert(argv, "--args")
  table.insert(argv, rex.json.encode({agent_switch = target}))
  assert(rex.exec.start(argv, {detach = true}))
end

rex.action{
  name = "claude_accounts",
  title = "Agent Accounts…",
  description = "Choose an account, then switch here or review a group of chats",
  run = launch,
}
rex.bind("shift+cmd+a", "claude_accounts")

rex.action{
  name = "new_codex",
  title = "Launch Codex in a new tab",
  description = "Start the default Codex profile. Use /model to choose a model.",
  run = function(ctx)
    if ctx.server then return on_host(ctx, "codex") end
    assert(rex.session.new_window{layout = layout(process(ctx.block_id), "codex:default")})
  end,
}
