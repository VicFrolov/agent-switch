-- Exercise the actual action under rex config check without touching live panes.
local accounts = assert(loadfile("accounts.lua"))
local action, state, questions, responses, command, focused, split, paste, stale
local scopes = {claude = "pane", codex = "pane"}
local here, other = "block:current", "block:elsewhere"
local terminal = "com.superlogical.terminal"
local stub = {
  bind = function() end,
  action = function(spec)
    if spec.name == "claude_accounts" then action = spec.run end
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
  },
  call = function(method, args)
    assert(method == "block.event" and args.block_id == here and args.event.type == "paste")
    paste = args.event.payload.text
    return true
  end,
  exec = function(argv, opts)
    local data = state
    if argv[2] == "_picker" then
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
      local row = {place = "Test", source = "default", status = "waiting for idle", child = 9, chat = "chat"}
      data = {pane = {rows = {row}, stamp = "preview"}, session = {rows = {row, row}, stamp = "preview"},
              rex = {rows = {row, row, row}, stamp = "preview"}}
    elseif argv[2] == "_panes" then
      local list = rex.json.decode(opts.stdin)
      assert(#list == 1 and list[1].block == other and list[1].pid == 7)
      data = {[other] = "personal"}
    elseif argv[2] == "_group" then
      if argv[3] == "cancel" then assert(argv[4] == "group-token") end
      if argv[3] ~= "status" and argv[3] ~= "cancel" then
        assert((argv[3] == "session" or argv[3] == "pane") and argv[4] == here and argv[5] == "personal")
      end
      data = {stamp = "preview", token = "group-token", target = "personal", rows = {
        {place = "Test", source = "default", status = "waiting for idle"},
      }}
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
setfenv(accounts, setmetatable({rex = stub}, {__index = _G}))
accounts()

local function open(initial, ...)
  state = initial
  state.profiles = {{name = "default", usage = "5h 70% used"}, {name = "personal"}, {name = "codex:default"}, {name = "codex:team"}}
  questions, responses = {}, {...}
  command, focused, split, paste = nil, nil, nil, nil
  action({block_id = here})
  local count = 0
  for _, row in ipairs(questions[1].items) do
    assert(row.id ~= "settings" and row.id ~= "*" and row.id ~= "+codex")
    if row.id == "default" then assert(row.detail == "5h 70% used") end
    if row.title:find("✓", 1, true) then
      count = count + 1
      assert(row.id == state.profile and row.subtitle:find("Active here"))
    end
    if not state.profile then assert(not row.title:find("☐", 1, true)) end
  end
  assert(count == (state.profile and 1 or 0))
  assert(#responses == 0)
end

local claude = {profile = "default", id = "chat", idle = true, pid = 9, can_queue = true}
local codex = {profile = "codex:default", agent = "codex", pid = 9, can_queue = true}
open(claude, "default")
assert(not command and not split)
open(claude, "personal")
assert(not command)
open(claude, "personal", "pane")
assert(command[5] == "9" and command[6] == "chat" and command[7] == "personal" and not split)
open(claude, "codex:default")
assert(#questions[2].items == 2 and questions[2].items[1].id == "split")
assert(questions[2].items[2].subtitle:find("stays with Claude"))
open(claude, "codex:default", "pane")
assert(command[5] == "next" and command[7] == "codex:default" and not split)
open(codex, "codex:team", "pane")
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
open(claude, "personal", "session", "no")
assert(questions[2].items[1].id == "pane")
assert(questions[2].items[2].detail == "2 chats" and questions[2].items[3].detail == "3 chats")
assert(not command and not split and not paste)
open(claude, "personal", "session", "yes")
assert(command[6] == "preview" and not split and not paste)
claude.idle = false
open(claude, "personal", "pane")
assert(command[3] == "pane" and command[6] == "preview")
claude.idle = true
assert(scopes.claude == "pane")
open(claude, "personal", "session", "no")
assert(scopes.claude == "pane")
open(claude, "personal", "session", "yes")
assert(scopes.claude == "session" and scopes.codex == "pane")
open(claude, "personal")
assert(questions[2].items[1].id == "session")
open(claude, "codex:default", "pane")
assert(scopes.claude == "session" and scopes.codex == "pane")
open(codex, "codex:team")
assert(questions[2].items[1].id == "pane")
claude.pending = {count = 1, target = "personal"}
open(claude, "@pending", "refresh", "cancel", "ok")
assert(command[3] == "cancel" and command[4] == "group-token")
stale = true
local ok, reason = pcall(open, claude, "personal", "pane")
assert(not ok and reason:find("pane changed") and not command and scopes.claude == "session")
