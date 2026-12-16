-- Run from the repository root with rex config check tests/picker.lua.
local accounts = assert(loadfile("accounts.lua"))
local action, state, questions, responses
local stub = {
  bind = function() end,
  action = function(spec)
    if spec.name == "claude_accounts" then action = spec.run end
  end,
  block = { call = function() return {foreground = {pid = 42}} end },
  exec = function(argv)
    assert(argv[2] == "_rex" and argv[3] == "42" and argv[4] == "test-pane")
    assert(#argv == 4, "inspecting the picker must not switch accounts")
    return {ok = true, stdout = rex.json.encode(state)}
  end,
  json = rex.json,
  ui = { pick = function(question)
    assert(not question.multiple)
    table.insert(questions, question)
    return table.remove(responses, 1), "cancelled"
  end },
}
setfenv(accounts, setmetatable({rex = stub}, {__index = _G}))
accounts()

local function open(active, choice)
  state = {
    profiles = {{name = "default", email = "first@example.org"}, {name = "personal", email = "second@example.org"}},
    profile = active, id = active and "chat", idle = true,
  }
  questions, responses = {}, {choice}
  action({block_id = "test-pane"})
  local items = questions[1].items
  assert(#items == 3 and items[3].id == "+")
  for i, profile in ipairs(state.profiles) do
    local row = items[i]
    assert(row.id == profile.name and row.subtitle == profile.email)
    if row.id == active then
      assert(row.title == "☑︎  " .. row.id .. "  ·  Active" and not row.detail)
    else
      assert(row.title == "☐  " .. row.id)
      assert(row.detail == (active and "Switch" or "New tab"))
    end
  end
end

open("default", "default")
assert(#questions == 1)
open("personal", "default")
assert(#questions == 2 and questions[2].title == "Continue this chat as default?")
open(nil, nil)
assert(#questions == 1)
