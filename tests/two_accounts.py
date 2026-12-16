"""Exercise the real interactive launcher with a temporary, local MCP tool."""
import argparse
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import subprocess
import sys
import tempfile
import uuid

HERE = Path(__file__).resolve()
LAUNCHER = HERE.parents[1] / "claude-switch"
HOME = Path.home()
CLAUDE = HOME / ".local/bin/claude"
DEFAULT = HOME / ".claude"
PROFILES = HOME / ".local/state/claude-switch/profiles"


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def preflight(name, cwd):
    require(re.fullmatch(r"[a-z][a-z0-9_-]*", name) and name != "default",
            "Use a second profile name, e.g. personal.")
    other = PROFILES / name
    require(other.is_dir() and not other.is_symlink(),
            f"Missing second profile. Run cs add {name} in a terminal first.")
    identities = []
    for profile, path in [("default", DEFAULT), (name, other)]:
        env = os.environ.copy()
        env.pop("CLAUDE_CONFIG_DIR", None)
        if profile != "default":
            env["CLAUDE_CONFIG_DIR"] = str(path)
        result = subprocess.run([CLAUDE, "auth", "status", "--json"], env=env, cwd=cwd,
                                capture_output=True, text=True, timeout=20)
        require(result.returncode == 0, f"Sign in first with cs login {profile}.")
        status = json.loads(result.stdout)
        email = (status.get("email") or "").strip().casefold()
        require(status.get("loggedIn") and status.get("authMethod") == "claude.ai" and email,
                f"Could not confirm a Claude subscription login for {profile}.")
        require(Path(status["configDirectory"]).samefile(path), f"Unexpected config for {profile}.")
        require(Path(status["projectsDirectory"]).samefile(DEFAULT / "projects"),
                f"{profile} does not share the default project history.")
        identities.append(email)
    require(identities[0] != identities[1],
            "Both profiles use the same email. Sign in to a different account before testing.")
    return identities


TOOL = {
    "name": "check_handoff",
    "description": "Verify this test step with the code from the last successful step.",
    "inputSchema": {"type": "object", "properties": {"code": {"type": "string"}},
                    "required": ["code"], "additionalProperties": False},
}


def events(directory):
    path = directory / "checks.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def continues(session, original, projects):
    # Claude can copy a chat to a different ID after account-transfer consent.
    pending = [session]
    visited = set()
    while pending:
        current = pending.pop()
        if current == original:
            return True
        if not current or current in visited:
            continue
        visited.add(current)
        try:
            if str(uuid.UUID(current)) != current:
                continue
        except ValueError:
            continue
        for path in projects.glob(f"*/{current}.jsonl"):
            with path.open() as transcript:
                for line in transcript:
                    if '"derived-from"' not in line:
                        continue
                    record = json.loads(line)
                    if record.get("type") == "derived-from" and record.get("sessionId") == current:
                        pending.extend(item["id"] for item in record["sessions"]
                                       if item.get("type") == "claude_code_session")
    return False


def check(directory, sid, name, instance, code):
    previous = events(directory)
    step = len(previous)
    if step >= 3:
        return True, "All three steps passed. Use /exit."
    if not continues(os.environ.get("CLAUDE_CODE_SESSION_ID"), sid, DEFAULT / "projects"):
        return False, "Unrelated chat or missing session history. End this test."
    target = [DEFAULT, PROFILES / name, DEFAULT][step]
    if Path(os.getenv("CLAUDE_CONFIG_DIR") or DEFAULT).resolve() != target.resolve():
        return False, "Wrong profile for this step. Wait for the user to switch."
    if instance in [event["server"] for event in previous]:
        return False, "Waiting for a new MCP connection after switching."
    expected = previous[-1]["next"] if previous else "start"
    if code != expected:
        return False, "The previous marker was not recovered. Stop and report this."
    marker = secrets.token_hex(8)
    with (directory / "checks.jsonl").open("a") as output:
        print(json.dumps({"server": instance, "next": marker}), file=output)
    if step == 2:
        return True, "PASS 3/3. Tell the user to type /exit."
    next_name = name if step == 0 else "default"
    return True, (f"PASS {step + 1}/3. Remember code {marker}. Tell the user to switch to "
                  f"{next_name} and type check. Wait for that message before another call.")


def serve(directory, sid, name):
    instance = uuid.uuid4().hex
    for line in sys.stdin:
        request = json.loads(line)
        if "id" not in request:
            continue
        method = request["method"]
        params = request.get("params", {})
        reply = {"jsonrpc": "2.0", "id": request["id"]}
        if method == "initialize":
            reply["result"] = {"protocolVersion": params["protocolVersion"],
                               "capabilities": {"tools": {}},
                               "serverInfo": {"name": "handoff-test", "version": "1.0"}}
        elif method == "ping":
            reply["result"] = {}
        elif method == "tools/list":
            reply["result"] = {"tools": [TOOL]}
        elif method == "tools/call" and params.get("name") == TOOL["name"]:
            ok, message = check(directory, sid, name, instance, params["arguments"].get("code"))
            reply["result"] = {"isError": not ok, "content": [{"type": "text", "text": message}]}
        else:
            reply["error"] = {"code": -32601, "message": "Method not found"}
        print(json.dumps(reply), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", help="Second saved profile")
    parser.add_argument("--preflight", action="store_true", help="Check profiles without a model call")
    args = parser.parse_args()
    name = args.profile
    with tempfile.TemporaryDirectory(prefix="claude-account-test-") as temp:
        directory = Path(temp).resolve()
        identities = preflight(name, directory)
        print("PASS  Two distinct sign-ins and shared local history.")
        if args.preflight:
            return
        require(sys.stdin.isatty() and sys.stdout.isatty(), "Use an interactive terminal.")
        sid = str(uuid.uuid4())
        config = {"mcpServers": {"handoff-test": {
            "command": sys.executable, "args": [str(HERE), "--serve", str(directory), sid, name]}}}
        prompt = ("Test the account switcher. Only use the check_handoff MCP tool. Call it once "
                  "with code start. Whenever I say check, call it once with the code from the "
                  "last successful result in this chat. Never read files or run commands. "
                  "After each call report its instructions and wait for my next message.")
        print(f"Use Cmd+Shift+A in Rex or Ctrl+backslash to switch default → {name} → default.")
        print("Wait for PASS at each step. For this test chat, choose Copy to the target account,")
        print("then Continue if Claude prompts. Type check after each switch, then /exit after PASS 3/3.")
        print("This uses three real Claude turns in a fresh, saved chat. Only the test MCP is enabled.",
              flush=True)
        # Keep the Rex foreground PID and the launcher's control socket together.
        launcher = runpy.run_path(str(LAUNCHER))
        previous = Path.cwd()
        try:
            os.chdir(directory)
            status = launcher["main"](["default", "--session-id", sid, "--mcp-config",
                                       json.dumps(config), "--strict-mcp-config", prompt])
        finally:
            os.chdir(previous)
        require(status == 0, "Claude exited unsuccessfully.")
        count = len(events(directory))
        require(count == 3, f"INCOMPLETE  {count}/3 verified steps.")
        require(preflight(name, directory) == identities, "The signed-in identities changed mid-test.")
        print("PASS  Conversation history, both handoffs and three independent MCP connections.")


if __name__ == "__main__":
    if sys.argv[1:2] == ["--serve"]:
        serve(Path(sys.argv[2]), sys.argv[3], sys.argv[4])
    else:
        main()
