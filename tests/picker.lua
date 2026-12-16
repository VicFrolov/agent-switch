-- Exercise the actual action under rex config check without touching live panes.
local accounts = assert(loadfile("accounts.lua"))
local action, state, questions, responses, command, focused, split, paste, stale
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
    if argv[2] == "_panes" then
      local list = rex.json.decode(opts.stdin)
      assert(#list == 1 and list[1].block == other and list[1].pid == 7)
      data = {[other] = "personal"}
    elseif argv[2] == "_group" then
      if argv[3] == "cancel" then assert(argv[4] == "group-token") end
      if argv[3] ~= "status" and argv[3] ~= "cancel" then
        assert(argv[3] == "session" and argv[4] == here and argv[5] == "personal")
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
  state.profiles = {{name = "default"}, {name = "personal"}, {name = "codex:default"}, {name = "codex:team"}}
  questions, responses = {}, {...}
  command, focused, split, paste = nil, nil, nil, nil
  action({block_id = here})
  local count = 0
  for _, row in ipairs(questions[1].items) do
    if row.title:find("☑", 1, true) then
      count = count + 1
      assert(row.id == state.profile and row.detail == "Active")
    end
    if not state.profile then assert(not row.title:find("☐", 1, true)) end
  end
  assert(count == (state.profile and 1 or 0))
  assert(#responses == 0)
end

local claude = {profile = "default", id = "chat", idle = true, pid = 9, can_queue = true}
local codex = {profile = "codex:default", agent = "codex", pid = 9, can_queue = true}
open(claude, "default")
assert(#questions == 1 and not command and not split)
open(claude, "personal", "no")
assert(not command)
open(claude, "personal", "yes")
assert(command[5] == "9" and command[6] == "chat" and command[7] == "personal" and not split)
open(claude, "codex:default", "next")
assert(command[5] == "next" and command[7] == "codex:default" and not split)
open(codex, "codex:team", "next")
assert(command[7] == "codex:team")
open(codex, "personal", other)
assert(focused == other and not command and not split)
open({process = "codex", agent = "codex"}, "personal", "manual")
assert(not command and not split and not paste)
open({process = "zsh"}, "personal", "paste")
assert(paste == "cs personal" and not split)
open({process = "zsh"}, "codex:default", "split")
assert(split.anchor_id == here and split.focus and split.layout.options.command[6] == "codex:default")
open(codex, "+codex")
assert(split.layout.options.command[6] == "add" and split.layout.options.command[7] == "codex:team")
codex.queued = "personal"
open(codex, "!")
assert(command[7] == "codex:default")
open(claude, "*", "session", "personal", "no")
assert(not command and not split and not paste)
open(claude, "*", "session", "personal", "yes", "ok")
assert(command[6] == "preview" and not split and not paste)
open(claude, "*", "status", "refresh", "cancel", "ok")
assert(command[3] == "cancel" and command[4] == "group-token")
stale = true
local ok, reason = pcall(open, claude, "personal", "yes")
assert(not ok and reason:find("pane changed") and not command)
