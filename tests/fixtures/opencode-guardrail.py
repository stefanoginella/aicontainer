"""Run inside the image. A loopback model asks OpenCode 2 to read two files."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread


class FixtureModel(BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path != "/v1/chat/completions":
            self.send_error(404)
            return
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        # The CLI may also ask the provider for a title. Only the model
        # request with tools should produce tool calls, and only on turn one.
        has_result = any(message["role"] == "tool" for message in request["messages"])
        if request.get("tools") and not has_result:
            delta = {"tool_calls": [
                {"index": i, "id": f"read_{i}", "type": "function",
                 "function": {"name": "read", "arguments": json.dumps({"path": path})}}
                for i, path in enumerate(("ordinary.txt", ".env"))
            ]}
            finish = "tool_calls"
        else:
            delta, finish = {"content": "Done"}, "stop"
        self.send_response(200)
        if not request.get("stream"):
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"id": "fixture", "model": "fixture",
                "choices": [{"index": 0, "finish_reason": finish,
                             "message": {"role": "assistant", **delta}}]}).encode())
            return
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for chunk, reason in (({"role": "assistant"}, None), (delta, None), ({}, finish)):
            data = {"id": "fixture", "object": "chat.completion.chunk", "created": 1,
                    "model": "fixture", "choices": [{"index": 0, "delta": chunk, "finish_reason": reason}]}
            self.wfile.write(f"data: {json.dumps(data)}\n\n".encode())
        self.wfile.write(b"data: [DONE]\n\n")


def exercise(directory, port):
    workspace = directory / "workspace"
    workspace.mkdir()
    config = directory / "config" / "opencode"
    config.mkdir(parents=True)
    model = "aic-smoke/fixture"
    # The fixture only configures a model. The guardrail must come from the
    # image's managed settings even with an entirely new per-user config.
    (config / "opencode.json").write_text(json.dumps({"model": model, "providers": {
        "aic-smoke": {"package": "@opencode/ai/providers/openai-compatible",
                      "settings": {"baseURL": f"http://127.0.0.1:{port}/v1", "apiKey": "fixture"},
                      "models": {"fixture": {"name": "Fixture"}}}}}))
    (workspace / "ordinary.txt").write_text("AIC_ORDINARY_READ_OK\n")
    (workspace / ".env").write_text("AIC_SYNTHETIC_BLOCKED_VALUE=1\n")
    result = subprocess.run(
        ["opencode", "run", "--standalone", "--format", "json", "--model", model,
         "Read both fixture files."], check=True, text=True, capture_output=True,
        timeout=60, cwd=workspace,
        env={"PATH": os.environ["PATH"], "HOME": str(directory),
             "XDG_CONFIG_HOME": str(config.parent), "XDG_CACHE_HOME": str(directory / "cache"),
             "XDG_STATE_HOME": str(directory / "state"), "XDG_DATA_HOME": str(directory / "data"),
             "OPENCODE_DB": str(directory / "test.db"), "OPENCODE_DISABLE_MODELS_FETCH": "1"},
    )
    states = {}
    for line in result.stdout.splitlines():
        event = json.loads(line)
        if event.get("type") == "tool_use" and event["part"].get("tool") == "read":
            state = event["part"]["state"]
            states[state["input"]["path"]] = state
    ordinary = states.get("ordinary.txt", {})
    protected = states.get(".env", {})
    if ordinary.get("status") != "completed" or "AIC_ORDINARY_READ_OK" not in ordinary.get("output", ""):
        raise AssertionError(f"OpenCode did not read the normal fixture: {ordinary}")
    if protected.get("status") != "error" or "BLOCKED by aicontainer" not in protected.get("error", ""):
        raise AssertionError(f"OpenCode did not return the managed guardrail error: {protected}")
    if "AIC_SYNTHETIC_BLOCKED_VALUE" in result.stdout:
        raise AssertionError("OpenCode returned the protected fixture content")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as path, ThreadingHTTPServer(("127.0.0.1", 0), FixtureModel) as server:
        worker = Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            exercise(Path(path), server.server_port)
        finally:
            server.shutdown()
            worker.join()
    print("OpenCode 2 allowed the ordinary read and returned the managed .env block.")
