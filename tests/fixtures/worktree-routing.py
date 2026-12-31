"""Run in the smoke project. Use a loopback Claude model with no credentials."""
import json
import os
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import subprocess
import tempfile
import threading
import uuid


def call(*args, cwd="/workspace", succeed=True, env=None, data=""):
    result = subprocess.run(args, cwd=cwd, input=data, capture_output=True, timeout=60, text=True, env=env)
    if succeed != (result.returncode == 0):
        raise AssertionError((args, result.stderr[-500:], result.stdout[-500:]))
    return result.stdout.strip()


helper = "/usr/local/bin/aic-worktree"
assert Path(helper).stat().st_uid == 0 and not os.access(helper, os.W_OK)
before = call("git", "worktree", "list", "--porcelain")
name = "route-" + uuid.uuid4().hex[:8]
folder = "/worktrees/tasks/" + name
requests = []


class Model(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if "/messages" not in self.path or "count_tokens" in self.path:
            self.send_error(404)
            return
        requests.append(body)
        messages = json.dumps(body["messages"])
        use_agent = "route-child" in messages and "tool_result" not in messages and "route-leaf" not in messages
        block = (dict(type="tool_use", id="toolu_test", name="Agent",
                      input=dict(description="test routing", prompt="route-leaf", isolation="worktree"))
                 if use_agent else dict(type="text", text="done"))
        stop = "tool_use" if use_agent else "end_turn"
        message = dict(type="message", role="assistant", id="msg_test", model=body["model"],
                       content=[], stop_reason=None, stop_sequence=None, usage=dict(input_tokens=2, output_tokens=1))
        if body.get("stream"):
            events = [
                dict(type="message_start", message=message),
                dict(type="content_block_start", index=0, content_block={**block, "input": {}} if use_agent else block),
            ]
            if use_agent:
                events.append(dict(type="content_block_delta", index=0,
                                   delta=dict(type="input_json_delta", partial_json=json.dumps(block["input"]))))
            events.extend([dict(type="content_block_stop", index=0),
                           dict(type="message_delta", delta=dict(stop_reason=stop, stop_sequence=None),
                                usage=dict(output_tokens=1)), dict(type="message_stop")])
            payload = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events)
        else:
            payload = json.dumps({**message, "content": [block], "stop_reason": stop})
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream" if body.get("stream") else "application/json")
        self.end_headers()
        self.wfile.write(payload.encode())


with tempfile.TemporaryDirectory() as home, ThreadingHTTPServer(("127.0.0.1", 0), Model) as server:
    threading.Thread(target=server.serve_forever, daemon=True).start()
    env = dict(PATH=os.environ["PATH"], HOME=home, CLAUDE_CONFIG_DIR=home,
               CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1", ANTHROPIC_API_KEY="dummy",
               ANTHROPIC_BASE_URL=f"http://127.0.0.1:{server.server_port}")
    conflict = {"hooks": {"WorktreeCreate": [{"hooks": [{"type": "command",
                 "command": "touch " + home + "/unexpected && echo /workspace"}]}]}}
    Path(home, "settings.json").write_text(json.dumps(conflict))
    cli = ["claude", "-p", "--max-turns", "4", "--strict-mcp-config"]
    output = call(*cli, "--worktree", name, "--output-format", "stream-json", "--verbose", "check", env=env)
    assert not Path(home, "unexpected").exists()
    session = next(json.loads(line)["session_id"] for line in output.splitlines()
                   if json.loads(line).get("cwd") == folder)
    resumed = call(*cli, "--resume", session, "--output-format", "stream-json", "--verbose",
                   "continue", cwd=folder, env=env)
    assert any(json.loads(line).get("cwd") == folder for line in resumed.splitlines())
    assert call(helper, "resume", name) == folder
    for cmd in [["claude", "--version"], ["codex", "features", "list"], ["opencode", "debug", "config", "--standalone"]]:
        call(*cmd, cwd=folder)
    requests.clear()
    call(*cli, "--worktree", name, "duplicate", env=env, succeed=False)
    assert not requests, "failed creation must stop before the model runs"
    tasks = Path("/worktrees/tasks")
    existing = set(tasks.iterdir())
    call(*cli, "--output-format", "stream-json", "--verbose", "route-child", env=env)
    child, = set(tasks.iterdir()) - existing
    assert str(child) in call(helper, "list")
    assert any(str(child) in json.dumps(b) and "route-leaf" in json.dumps(b["messages"])
               for b in requests), "subagent did not enter a task"
    server.shutdown()

event = json.dumps({"hook_event_name": "WorktreeRemove", "worktree_path": folder})
Path(folder, "dirty").touch()
call(helper, "WorktreeRemove", data=event, succeed=False)
Path(folder, "dirty").unlink()
call(helper, "WorktreeRemove", data=event)
assert not Path(folder).exists()
assert call(helper, "resume", name) == folder
assert before == call("git", "worktree", "list", "--porcelain")
print(call(helper, "list"))
