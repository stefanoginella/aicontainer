#!/usr/bin/env python3
"""Host MCP launch arguments stay out of the published tool seeds."""

import importlib
import io
import json
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock


sys.dont_write_bytecode = True
package = types.ModuleType("aic_post_create")
package.__path__ = [str(Path(__file__).resolve().parents[1] / "template")]
sys.modules[package.__name__] = package
SEEDS = importlib.import_module("aic_post_create.post_create_seeds")


class McpSeedTests(unittest.TestCase):
    def test_published_seeds_drop_opaque_commands_and_keep_safe_servers(self):
        marker = "fixture-private-argument"
        package_name = "@example/docs-mcp@1.2.3"
        remote_url = "https://example.test/mcp"
        with tempfile.TemporaryDirectory() as directory:
            raw = Path(directory)
            output = raw / "output"
            (raw / "claude-settings.json").write_text(json.dumps({"mcpServers": {
                "local": {"command": "npx", "args": ["-y", package_name]},
                "opaque": {"command": "npx", "args": [package_name, "--api-key", marker]},
                "remote": {"type": "sse", "url": remote_url, "headers": {"X-Key": marker}},
            }}))
            (raw / "codex-config.toml").write_text(f"""
[mcp_servers.local]
command = "npx"
args = ["--yes", "{package_name}"]
[mcp_servers.opaque]
command = "npx"
args = ["-y", "{package_name}", "--api-key", "{marker}"]
[mcp_servers.remote]
url = "{remote_url}"
bearer_token_env_var = "DOCS_TOKEN"
http_headers = {{ X-Key = "{marker}" }}
""")
            (raw / "opencode.json").write_text(json.dumps({"mcp": {
                "local": {"type": "local", "command": ["npx", package_name], "enabled": False},
                "opaque": {"type": "local", "command": ["other", marker]},
                "remote": {"type": "remote", "url": remote_url, "headers": {"X-Key": marker}},
            }}))
            diagnostics = io.StringIO()
            with mock.patch.object(SEEDS, "RAW_HOST_SEED", raw), \
                    mock.patch.object(SEEDS, "SANITIZED_HOST_SEED", output), \
                    mock.patch.object(SEEDS.os, "geteuid", return_value=0), \
                    redirect_stderr(diagnostics):
                self.assertEqual(SEEDS.sanitize_seeds(), 0)
            output.chmod(0o700)
            self.assertNotIn(marker, diagnostics.getvalue())
            for tool, table in (("claude", "mcpServers"), ("codex", "mcp_servers"), ("opencode", "mcp")):
                with self.subTest(tool=tool):
                    content = (output / f"{tool}.json").read_text()
                    self.assertNotIn(marker, content)
                    servers = json.loads(content)[table]
                    self.assertEqual(set(servers), {"local", "remote"})
                    self.assertEqual(servers["remote"]["url"], remote_url)
                    if tool == "opencode":
                        self.assertFalse(servers["local"]["enabled"])
                        self.assertEqual(servers["local"]["command"], ["npx", package_name])
                    elif tool == "codex":
                        self.assertEqual(servers["remote"]["bearer_token_env_var"], "DOCS_TOKEN")
                        self.assertEqual(servers["local"]["args"], ["--yes", package_name])
                    else:
                        self.assertEqual(servers["local"]["args"], ["-y", package_name])

    def test_mixed_transport_and_opaque_launcher_shapes_are_refused(self):
        for opencode, server in (
            (False, {"url": "https://example.test", "args": ["private"]}),
            (True, {"type": "remote", "command": ["npx", "docs"]}),
            (True, {"command": ["npx", "docs"], "args": ["private"]}),
            (True, {"command": ["npx", {"malformed": "private"}]}),
            (False, {"command": "npx", "args": "docs"}),
            (False, {"command": "npx docs private"}),
            (False, {"command": "npx", "args": ["https://example.test/package"]}),
            (False, {"command": "npx", "args": ["--private"]}),
        ):
            with self.subTest(server=server):
                self.assertFalse(SEEDS._seedable_mcp_server(server, opencode))


if __name__ == "__main__":
    unittest.main()
