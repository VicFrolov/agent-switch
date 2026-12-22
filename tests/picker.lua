-- Exercise the actual action under rex config check without touching live panes.
local accounts = assert(loadfile("accounts.lua"))
local action, host_action, new_codex, state, questions, responses, command, focused, split, paste, stale
local scopes = {claude = "pane", codex = "pane"}
local here, other = "block:current", "block:elsewhere"
local terminal = "com.superlogical.terminal"
local stub = {
  bind = function() end,
  action = function(spec)
    if spec.name == "claude_accounts" then action = spec.run end
    if spec.name == "agent_accounts_host" then host_action = spec.run end
    if spec.name == "new_codex" then new_codex = spec.run end
  end,
  block = {call = function(creator, method, args)
    assert(creator == terminal and method == "process")
    if args.block_id == other then return {foreground = {pid = 7, name = "Python"}} end
    assert(args.block_id == here)
    local pid = stale and #questions > 0 and 43 or 42
    return {foreground = {pid = pid, name = state.process or "Python", cwd = "/tmp"}}
  end},
  layout = {block = function(spec) return spec end},
  session = {
    view = function()
      return {session_id = "session", windows = {{layers = {{blocks = {
        {block_id = here, creator_name = terminal, host_id = "local"},
        {block_id = other, creator_name = terminal, host_id = "local"},
        {block_id = "remote", creator_name = terminal, host_id = "elsewhere"},
      }}}}}}
    end,
    focus_block = function(args) focused = args.block_id return true end,
    new_split = function(args) split = args return true end,
    new_window = function(args) split = args return true end,
  },
  call = function(method, args)
    assert(method == "block.event" and args.block_id == here and args.event.type == "paste")
    paste = args.event.payload.text
    return true
  end,
  exec = function(argv, opts)
    local data = state
    if argv[1]:find("AgentPanel", 1, true) then
      local question = rex.json.decode(opts.stdin)
      table.insert(questions, question)
      local answer = table.remove(responses, 1) or ""
      if question.draft then
        assert(question.draft == "Review me" and (answer == "" or answer == "copied"))
        if state.editorFailure then return {ok = false} end
      elseif question.review then
        assert(answer == "" or answer == "back" or (answer == "yes" and question.confirm))
        for _, item in ipairs(question.items) do
          assert(item.id:match("^row") or item.id:match("^note"))
        end
      elseif answer ~= "" then
        local found = false
        for _, item in ipairs(question.items) do if item.id == answer then found = true end end
        assert(found, "Missing native choice " .. answer)
      end
      data = {id = answer}
      if question.selectable and answer == "yes" then
        assert(question.items[2].sessionName == "Tools")
        data.selected = state.selected
      end
    elseif argv[2] == "_draft" then
      local source = rex.json.decode(opts.stdin)
      assert(source.cwd == "/tmp" and source.profile == state.profile and source.pid == 9)
      assert(source.id == state.id and not argv[3])
      data = {text = "Review me", hint = "Review before copying"}
    elseif argv[2] == "_picker" then
      assert(argv[3] == "42" and argv[4] == here)
      data.scopes = scopes
    elseif argv[2] == "_remember" then
      assert(command, "Must dispatch successfully before remembering")
      scopes[argv[3]] = argv[4]
      data = {}
    elseif argv[2] == "_scopes" then
      assert(not (state.id and argv[5]:sub(1, 6) == "codex:"))
      assert(not (state.agent == "codex" and argv[5]:sub(1, 6) ~= "codex:"))
      assert(argv[3] == here and argv[4] == "session")
      local row = {place = "Test", channel = here, source = "default", status = "waiting for idle", child = 9, chat = "chat"}
      if state.blank then row.status = "waiting for first save" end
      data = {pane = {rows = {row}, stamp = "preview", expected_key = "verified"}, session = {rows = {row, row}, stamp = "preview"},
              rex = {rows = {row, row, row}, stamp = "preview"}}
      data.connected = state.connected
      if state.selected then
        data.rex.rows = {
          {source = "default", place = "Pane A", pick = "a", sessionName = "App"},
          {source = "default", place = "Pane B", pick = "b", sessionName = "Tools"},
        }
      end
      if state.onlySession then data.rex.rows = data.session.rows end
      if state.onlyOther then data.session.rows = data.pane.rows end
      if state.onlyPane then
        data.session.rows = data.pane.rows
        data.rex.rows = data.pane.rows
      end
    elseif argv[2] == "_panes" then
      local list = rex.json.decode(opts.stdin)
      assert(#list == 1 and list[1].block == other and list[1].pid == 7)
      data = {[other] = "personal"}
    elseif argv[2] == "_group" then
      if state.selected then
        assert(argv[7] == "selected")
        local picks = rex.json.decode(opts.stdin)
        assert(#picks == 1 and picks[1] == "b")
      end
      if argv[3] == "cancel" then assert(argv[4] == "group-token") end
      if argv[3] ~= "status" and argv[3] ~= "cancel" then
        assert((argv[3] == "session" or argv[3] == "rex" or argv[3] == "pane" or argv[3] == "connected") and argv[4] == here and argv[5] == "personal")
      end
      data = {stamp = "preview", token = "group-token", target = "personal", rows = {
        {place = "Test", source = "default", status = "waiting for idle"},
      }}
      if argv[3] == "connected" then
        data.notes = {"Offline Mac · Offline"}
        data.available = not state.noPeers
      end
      if argv[6] or argv[3] == "cancel" then command = argv end
    elseif argv[2] == "_nickname" then
      assert(argv[3] == "codex" and opts.stdin == "Team")
      data = {name = "codex:team"}
    else
      assert(argv[2] == "_rex")
      if argv[4] == other then
        assert(argv[3] == "7" and argv[5] == "inspect")
        data = {profile = "personal"}
      else
        assert(argv[3] == "42" and argv[4] == here)
        if argv[5] ~= "inspect" then command = argv end
      end
    end
    return {ok = true, stdout = rex.json.encode(data)}
  end,
  json = rex.json,
  ui = {
    pick = function(question)
      table.insert(questions, question)
      local answer = table.remove(responses, 1)
      if answer then
        for _, row in ipairs(question.items) do if row.id == answer then return answer end end
        error("Missing choice " .. answer)
      end
      return nil, "cancelled"
    end,
    input = function() return "Team" end,
  },
}
local recordedRex = "/test/rex"
local file = {read = function() return recordedRex end, close = function() end}
local installed = false
setfenv(accounts, setmetatable({rex = stub, io = {open = function(path)
  if installed or not path:find("AgentPanel", 1, true) then return file end
end}}, {__index = _G}))
accounts()

local function open(initial, ...)
  state = initial
  state.profiles = {{name = "default", usage = "5h 70% used", duplicate = initial.duplicate}, {name = "personal"}, {name = "codex:default"}, {name = "codex:team"}}
  state.profiles[2].identity = initial.displayed
  state.profiles[1].updatedAt = 1774440000
  questions, responses = {}, {...}
  command, focused, split, paste = nil, nil, nil, nil
  action({session_id = "session", block_id = here})
  local count = 0
  for _, row in ipairs(questions[1].items) do
    assert(row.id ~= "settings" and row.id ~= "*" and row.id ~= "+codex")
    if row.id == "default" then
      assert(row.detail == "5h 70% used")
      if initial.native then assert(row.updatedAt == 1774440000) end
    end
    if initial.native and row.id == "personal" then assert(row.identity == initial.displayed) end
    if row.active then
      count = count + 1
      assert(row.id == state.profile and row.provider and not row.subtitle:find("Active here"))
    elseif row.title:find("✓", 1, true) then
      count = count + 1
      assert(row.id == state.profile and row.subtitle:find("Active here"))
    end
    if not state.profile then assert(not row.title:find("☐", 1, true)) end
  end
  assert(count == (state.profile and 1 or 0))
  assert(#responses == 0)
end

local claude = {profile = "default", id = "chat", idle = true, pid = 9, can_queue = true, canCopyOrganization = true}
local codex = {profile = "codex:default", agent = "codex", pid = 9, can_queue = true}
claude.duplicate = "personal"
open(claude, "default")
assert(questions[1].items[1].subtitle:find("Same login as personal"))
claude.duplicate = nil
assert(not command and not split)
open(claude, "personal")
assert(not command)
open(claude, "personal", "pane")
assert(not command and questions[3].items[1].id == "back" and questions[3].items[2].title == "Copy this chat & switch")
open(claude, "personal", "pane", "back")
assert(not command and questions[4].items[1].id == "pane")
open(claude, "personal", "pane", "yes")
assert(questions[3].items[2].subtitle:find("files"))
assert(questions[3].items[3].subtitle:find("Claude  ·  default"))
assert(command[5] == "copy" and command[6] == "verified" and command[7] == "9" and command[8] == "chat" and command[9] == "personal" and not split)
claude.displayed = "prior-login"
local matched, issue = pcall(open, claude, "personal", "pane")
assert(not matched and issue:find("organization changed") and not command)
claude.displayed = nil
claude.canCopyOrganization = nil
open(claude, "personal", "pane", "yes")
assert(command[3] == "pane" and command[6] == "preview")
claude.canCopyOrganization = true
open(claude, "codex:default")
assert(#questions[2].items == 2 and questions[2].items[1].id == "split")
assert(questions[2].items[2].subtitle:find("stays with Claude"))
open(claude, "codex:default", "pane", "yes")
assert(questions[3].items[2].title == "Start Codex here after /exit")
assert(command[5] == "next" and command[7] == "codex:default" and not split)
open(codex, "codex:team", "pane", "yes")
assert(questions[3].items[2].title == "Switch this pane")
assert(command[7] == "codex:team")
open(codex, "personal", other)
assert(questions[2].items[1].id == other and #questions[2].items == 3)
assert(focused == other and not command and not split)
open({process = "codex", agent = "codex"}, "personal", "manual")
assert(not command and not split and not paste)
open({process = "zsh"}, "personal", "paste")
assert(paste == "cs personal" and not split)
open({process = "zsh"}, "codex:default", "split")
assert(split.anchor_id == here and split.focus and split.layout.options.command[6] == "codex:default")
open(codex, "+", "codex")
assert(split.layout.options.command[6] == "add" and split.layout.options.command[7] == "codex:team")
codex.queued = "personal"
open(codex, "!")
assert(command[7] == "codex:default")
open(claude, "personal", "session", "back")
assert(questions[2].items[1].title == "Switch just this chat")
assert(questions[2].items[1].subtitle:find("From default to personal"))
assert(questions[2].items[2].title == "Review 2 chats in this session")
assert(questions[2].items[3].title == "Review 3 chats on this Mac")
assert(questions[3].items[1].title == "Back to choices" and questions[3].items[2].title == "Copy & switch 2 chats")
assert(questions[4].items[1].id == "session")
assert(not command and not split and not paste)
open(claude, "personal", "session", "yes")
assert(command[6] == "preview" and not split and not paste)
claude.idle = false
open(claude, "personal", "pane")
assert(not command and questions[3].items[2].title == "Copy this chat & switch")
open(claude, "personal", "pane", "yes")
assert(command[3] == "pane" and command[6] == "preview")
claude.idle = true
assert(scopes.claude == "pane")
open(claude, "personal", "session")
assert(scopes.claude == "pane")
open(claude, "personal", "session", "yes")
assert(scopes.claude == "session" and scopes.codex == "pane")
open(claude, "personal")
assert(questions[2].items[1].id == "session" and not questions[2].items[1].title:find("✓", 1, true))
open(claude, "codex:default", "pane", "yes")
assert(scopes.claude == "session" and scopes.codex == "pane")
open(codex, "codex:team")
assert(questions[2].items[1].id == "pane")
claude.pending = {count = 1, target = "personal"}
open(claude, "@pending", "refresh", "cancel", "ok")
assert(command[3] == "cancel" and command[4] == "group-token")
claude.native, codex.native = true, true
open(codex, "codex:team", "pane")
assert(not command and questions[3].review and questions[3].confirm == "Switch this pane")
open(codex, "codex:team", "pane", "yes")
assert(command[7] == "codex:team")
claude.pending = {count = 0, target = "personal", here = "skipped · no saved messages", waiting = false}
open(claude)
assert(questions[1].selectedID == "default" and questions[1].items[1].title:find("Didn't switch"))
assert(questions[1].items[1].subtitle:find("no saved messages"))
claude.pending = {count = 1, target = "personal", here = "waiting for shell to finish", waiting = true}
open(claude)
assert(questions[1].items[1].title:find("Pending") and questions[1].items[1].subtitle:find("shell"))
claude.pending = nil
claude.blank = true
claude.canStartFresh = true
open(claude, "personal")
assert(questions[2].items[1].title == "Start fresh in this pane" and not command)
open(claude, "personal", "pane")
assert(not command and questions[3].confirm == "Start fresh" and questions[3].hint:find("No saved messages"))
open(claude, "personal", "pane", "yes")
assert(command[5] == "fresh" and command[6] == "9" and command[7] == "chat" and command[8] == "personal")
claude.blank = nil
scopes.claude = "session"
claude.onlySession = true
open(claude, "personal", "session", "")
assert(questions[2].selectedID == "session" and #questions[2].items == 2)
assert(questions[2].items[2].title == "Review 2 chats on this Mac")
assert(questions[3].review and questions[3].copyChats and questions[3].confirm == "Copy & switch 2 chats")
assert(questions[3].hint:find("Save drafts") and #questions[3].items == 2)
assert(questions[3].items[1].subtitle:find("This chat"))
assert(not command and not split and scopes.claude == "session")
scopes.claude = "rex"
open(claude, "personal", "rex", "yes")
assert(questions[2].selectedID == "rex" and #questions[2].items == 2)
assert(command[3] == "rex" and command[6] == "preview" and scopes.claude == "rex")
claude.onlySession = nil
claude.selected = {"b"}
open(claude, "personal", "rex", "yes")
assert(command[7] == "selected" and questions[3].selectable)
claude.selected = {}
assert(not pcall(open, claude, "personal", "rex", "yes") and not command)
claude.selected = nil
claude.onlyOther = true
open(claude, "personal")
assert(#questions[2].items == 2 and questions[2].items[2].title == "Review 3 chats on this Mac")
claude.onlyOther = nil
scopes.claude = "session"
claude.onlyPane = true
open(claude, "personal")
assert(#questions[2].items == 1 and questions[2].items[1].id == "pane" and questions[2].hint)
assert(not command and not split)
claude.onlyPane = nil
open(codex, "codex:team")
assert(questions[2].items[1].title == "Switch just this pane")
open(claude, "codex:default", "handoff")
for _, row in ipairs(questions[2].items) do assert(not row.title:find("Review ")) end
assert(not command and not split and not paste and #questions == 3)
assert(questions[2].selectedID == "split" and questions[2].items[2].id == "handoff")
open(claude, "codex:default", "handoff", "copied")
assert(split.anchor_id == here and split.layout.options.command[6] == "codex:default")
assert(not command and not paste and not split.layout.options.command[7])
open(codex, "personal", "handoff", "copied")
assert(split.layout.options.command[6] == "personal" and not command and not paste)
assert(scopes.claude == "session" and scopes.codex == "pane")
open(claude, "personal")
for _, row in ipairs(questions[2].items) do assert(row.id ~= "handoff") end
claude.connected = true
open(claude, "personal", "connected", "back")
assert(not command and not split and questions[3].items[1].title:find("Offline"))
assert(questions[3].review and questions[3].confirm == "Copy & switch 1 chat")
assert(questions[4].selectedID == "connected" and scopes.claude == "session")
claude.noPeers = true
open(claude, "personal", "connected", "back")
assert(not command and questions[3].review and not questions[3].confirm and #questions == 4)
claude.noPeers = nil
open(claude, "personal", "connected", "yes", "ok")
assert(command[3] == "connected" and command[6] == "preview" and scopes.claude == "connected")
claude.connected = nil
scopes.claude = "session"
claude.editorFailure = true
local opened, message = pcall(open, claude, "codex:default", "handoff", "copied")
assert(not opened and message:find("editor") and not split and not command and not paste)
claude.editorFailure = nil
stale = true
assert(not pcall(open, claude, "codex:default", "handoff") and not command and not split)
claude.native = false
local ok, reason = pcall(open, claude, "personal", "pane")
assert(not ok and reason:find("pane changed") and not command and scopes.claude == "session")

-- The client forwards only Rex IDs and an operation to the explicit session host.
local remote = {server = "host", session_id = "session", block_id = here}
local original_call = stub.block.call
stale = false
stub.block.call = function() error("The viewer tried to read a remote PID.") end
stub.exec = function(argv)
  if argv[2] == "_view" then return {ok = true, stdout = '{"legacy":true}'} end
  assert(argv[1] == "/test/rex" and argv[2] == "--autostart=false" and argv[3] == "-S" and argv[4] == "host")
  assert(argv[5] == "do" and argv[6] == "agent_accounts_host")
  assert(argv[7] == "-s" and argv[8] == "session" and argv[9] == "-b" and argv[10] == here)
  assert(#argv == 12 and argv[12] == "--json")
  command = argv[11]
  return {ok = true}
end
action(remote)
assert(command == "op=picker")
new_codex(remote)
assert(command == "op=codex")
assert(not pcall(action, {server = "host"}))
stub.exec = function() return {ok = false, stderr = "unreachable"} end
local result, err = pcall(action, remote)
assert(not result and err:find("unreachable"))

-- The host resolves the launcher and the working directory, then opens its own picker.
local target = {session_id = "session", block_id = here}
stub.call = function(method) assert(method == "server.status") return {host_id = "host"} end
stub.session.describe_block = function(args)
  assert(args.block_id == here)
  return {block = {host_id = "other"}}
end
assert(not pcall(host_action, target, {op = "picker"}))
assert(not pcall(host_action, remote, {op = "picker"}))
stub.session.describe_block = function() return {block = {host_id = "host"}} end
stub.block.call = original_call
host_action(target, {op = "picker"})
assert(split.anchor_id == here and split.focus and split.layout.options.cwd == "/tmp")
local argv = split.layout.options.command
assert(argv[5] == os.getenv("HOME") .. "/.local/bin/claude-switch")
assert(argv[6] == "_remote" and argv[7] == "session" and argv[8] == here and argv[9] == "42")
host_action(target, {op = "codex"})
assert(split.layout.options.command[6] == "codex:default")
assert(not pcall(host_action, target, {op = "other"}))

stub.exec = function(argv, opts)
  assert(argv[2] == "_host" and not argv[3])
  assert(rex.json.decode(opts.stdin).op == "preview")
  return {ok = true, stdout = "response"}
end
assert(host_action(target, {op = "group", request = '{"op":"preview","host":"host"}'}).reply == "response")
assert(not pcall(host_action, target, {op = "group", request = '{"op":"preview","host":"other"}'}))

-- A remote picker renders on the viewer. Only the host can act on a chat.
local sent, response, approved, displayed = {}, {"work", "pane", "yes"}, false, "verified"
split = nil
stub.exec = function(argv, opts)
  local input = rex.json.decode(opts.stdin)
  if argv[1]:find("AgentPanel", 1, true) then
    assert(input.route.server == "host" and input.route.host == "server-id" and input.title:find("host"))
    assert(not split)
    if input.review then approved = true end
    return {ok = true, stdout = rex.json.encode({id = table.remove(response, 1) or ""})}
  end
  assert(argv[2] == "_view")
  local request = input.request
  table.insert(sent, request.op)
  local data
  if request.op == "open" then
    data = {host = "server-id", anchor = "pane", profile = "default", profiles = {{name="work",identity=displayed}}, scopes = {}}
  elseif request.op == "options" then
    assert(input.route.host == "server-id" and request.anchor == "pane" and request.target == "work")
    local plan = {stamp = "checked", rows = {{source = "default", place = "Pane", status = "idle"}}}
    data = {key = "verified", matched = false, plans = {pane = plan, session = plan, rex = plan}, notes = {}}
  else
    assert(approved and request.op == "switch" and request.stamp == "checked" and request.key == "verified")
    data = {rows = {}}
  end
  return {ok = true, stdout = rex.json.encode(data)}
end
action(remote)
assert(table.concat(sent, ",") == "open,options,switch" and not split)
sent, response, approved = {}, {"work", "pane", ""}, false
action(remote)
assert(table.concat(sent, ",") == "open,options" and not split)
sent, response, displayed = {}, {"work", "pane", "yes"}, "prior-login"
local matchedRemote, failure = pcall(action, remote)
assert(not matchedRemote and failure:find("organization changed") and table.concat(sent, ",") == "open,options")

-- A native picker runs outside the shortcut deadline. The remote target is data for the viewer.
installed = true
local detached
stub.exec = {start = function(argv, options)
  assert(options.detach and argv[1] == "/test/rex" and argv[2] == "--autostart=false")
  assert(argv[#argv - 2]:find("/.config/rex/accounts.lua", 1, true) and argv[#argv - 1] == "--args")
  detached = argv
  return {}
end}
action(target)
assert(detached[6] == "-s" and detached[7] == "session" and detached[8] == "-b" and detached[9] == here)
local localTarget = rex.json.decode(detached[#detached]).agent_switch
assert(not localTarget.server and localTarget.block_id == here and localTarget.session_id == "session")
action(remote)
assert(#detached == 8)
local remoteTarget = rex.json.decode(detached[#detached]).agent_switch
assert(remoteTarget.server == "host" and remoteTarget.block_id == here and remoteTarget.session_id == "session")
assert(not pcall(action, {session_id = "session"}))

recordedRex = "bin/rex"
detached = nil
local started, pathError = pcall(action, target)
assert(not started and not detached and pathError:find("restore the Rex path"))
