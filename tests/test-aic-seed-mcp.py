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
model_provider = "fixture"
[model_providers.fixture]
name = "Fixture"
base_url = "https://fixture.example.test/v1/"
wire_api = "responses"
env_key = "FIXTURE_MODEL_KEY"
[model_providers.unused]
experimental_bearer_token = "{marker}"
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
                        cfg = json.loads(content)
                        self.assertEqual(cfg["model_provider"], "fixture")
                        self.assertEqual(cfg["model_providers"], {"fixture": {
                            "name": "Fixture", "base_url": "https://fixture.example.test/v1/",
                            "wire_api": "responses", "env_key": "FIXTURE_MODEL_KEY",
                        }})
                    else:
                        self.assertEqual(servers["local"]["args"], ["-y", package_name])

    def test_opencode_oauth_publishes_only_whole_sandbox_env_references(self):
        marker = "fixture-private-oauth-value"
        reference = "{env:AIC_FIXTURE_OAUTH}"
        for version, field in (("v1", "clientSecret"), ("v2", "client_secret")):
            with self.subTest(version=version), tempfile.TemporaryDirectory() as directory:
                raw = Path(directory)
                output = raw / "output"
                servers = {}
                for name, value in (("literal", marker), ("referenced", reference),
                                    ("mixed", reference + marker), ("file", "{file:" + marker + "}")):
                    client_id = "clientId" if version == "v1" else "client_id"
                    servers[name] = {"type": "remote", "url": "https://example.test/mcp",
                                     "oauth": {client_id: name + "-public-id", field: value}}
                mcp = servers if version == "v1" else {"servers": servers}
                (raw / "opencode.json").write_text(json.dumps({"mcp": mcp}))
                diagnostics = io.StringIO()
                with mock.patch.object(SEEDS, "RAW_HOST_SEED", raw), \
                        mock.patch.object(SEEDS, "SANITIZED_HOST_SEED", output), \
                        mock.patch.object(SEEDS.os, "geteuid", return_value=0), \
                        mock.patch.dict(SEEDS.os.environ, {"AIC_FIXTURE_OAUTH": marker}), \
                        redirect_stderr(diagnostics):
                    self.assertEqual(SEEDS.sanitize_seeds(), 0)
                output.chmod(0o700)
                published = (output / "opencode.json").read_text()
                self.assertNotIn(marker, published)
                self.assertNotIn(marker, diagnostics.getvalue())
                self.assertIn(reference, published)
                for name in servers:
                    self.assertIn(name + "-public-id", published)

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

    def test_opencode_v2_launchers_are_checked_before_publication(self):
        marker = "fixture-private-launch-arg"
        control = {"type": "local", "command": ["npx", "--yes", "fixture-mcp"],
                   "disabled": True}
        legacy = {"type": "remote", "url": "https://legacy.example.test", "enabled": False}
        opaque = {"type": "local", "command": ["npx", "fixture-mcp", marker], "disabled": True}
        timeout = {"catalog": 30000}
        mcp = {"legacy": legacy, "shadowed": legacy, "timeout": timeout,
               "servers": {"type": control, "shadowed": opaque,
                           "custom": {"type": "local", "command": ["fixture", marker]}}}
        with tempfile.TemporaryDirectory() as directory:
            raw = Path(directory)
            output = raw / "output"
            (raw / "opencode.json").write_text(json.dumps({"mcp": mcp}))
            diagnostics = io.StringIO()
            with mock.patch.object(SEEDS, "RAW_HOST_SEED", raw), \
                    mock.patch.object(SEEDS, "SANITIZED_HOST_SEED", output), \
                    mock.patch.object(SEEDS.os, "geteuid", return_value=0), \
                    redirect_stderr(diagnostics):
                self.assertEqual(SEEDS.sanitize_seeds(), 0)
            output.chmod(0o700)
            published = json.loads((output / "opencode.json").read_text())
            self.assertEqual(published["mcp"], {"legacy": legacy, "timeout": timeout,
                                                "servers": {"type": control}})
            self.assertNotIn(marker, diagnostics.getvalue())

    def test_opencode_v1_server_named_servers_obeys_the_launcher_policy(self):
        for entry, accepted in (
            ({"type": "local", "command": ["npx", "fixture-mcp"]}, True),
            ({"enabled": False}, True),
            ({"type": "local", "command": ["npx", "fixture-mcp", "--extra"]}, False),
        ):
            seed = {"mcp": {"servers": entry}}
            with self.subTest(entry=entry), redirect_stderr(io.StringIO()):
                SEEDS._filter_mcp_servers(seed, "mcp")
                self.assertEqual(seed["mcp"], {"servers": entry} if accepted else {})


class CodexProviderTests(unittest.TestCase):
    def test_unsupported_selected_provider_stays_unconfigured(self):
        marker = "fixture-private-value"
        provider = {"name": "Fixture", "base_url": "https://fixture.example.test/v1"}
        for changes in (
            {"auth": {"command": marker}}, {"http_headers": {"Authorization": marker}},
            {"experimental_bearer_token": marker}, {"query_params": {"key": marker}},
            {"env_key": "invalid=" + marker}, {"requires_openai_auth": True},
            {"base_url": "https://user:" + marker + "@example.test/v1"},
            {"base_url": "https://example.test/v1?key=" + marker},
            {"base_url": "https://example.test/v1#" + marker},
            {"base_url": "https://example.test/" + marker},
        ):
            with self.subTest(fields=list(changes)):
                seeded = {"model_provider": "fixture"}
                diagnostics = io.StringIO()
                with redirect_stderr(diagnostics):
                    SEEDS._seed_codex_provider({
                        "model_provider": "fixture", "model_providers": {"fixture": provider | changes},
                    }, seeded)
                self.assertEqual(seeded, {"model_provider": "fixture"})
                self.assertIn("configure model_provider", diagnostics.getvalue())
                self.assertNotIn(marker, diagnostics.getvalue())

    def test_builtins_and_an_implicit_builtin_override(self):
        for selected in SEEDS.CODEX_BUILTIN_PROVIDERS:
            seeded = {"model_provider": selected}
            SEEDS._seed_codex_provider(seeded.copy(), seeded)
            self.assertEqual(seeded, {"model_provider": selected})
        seeded = {}
        host = {"model_providers": {"openai": {"http_headers": {"Authorization": "fixture"}}}}
        with redirect_stderr(io.StringIO()):
            SEEDS._seed_codex_provider(host, seeded)
        self.assertEqual(seeded, {"model_provider": "aic-configure-provider-in-sandbox"})


class OpenCodeProviderSeedTests(unittest.TestCase):
    def seed(self, config):
        messages = io.StringIO()
        with tempfile.TemporaryDirectory() as directory:
            raw = Path(directory)
            (raw / "opencode.json").write_text(json.dumps(config))
            with mock.patch.object(SEEDS, "RAW_HOST_SEED", raw), redirect_stderr(messages):
                return SEEDS._sanitize_opencode_seed(), messages.getvalue()

    def test_legacy_endpoints_are_checked_before_the_deselected_tools_seed_is_published(self):
        marker = "fixture-private-legacy-endpoint"
        safe_url = "http://[::1]:3100/api/v1/"
        unsafe = "https://models.example.test/v1?credential=" + marker
        valid = {"api": safe_url, "options": {"timeout": 500},
                 "models": {"api": {"provider": {"api": safe_url}, "options": {"baseURL": safe_url},
                                    "variants": {"baseURL": {"reasoningEffort": "high"}}}}}
        for entry in (
            {"api": unsafe}, {"options": {"baseURL": "https://models.example.test/" + marker}},
            {"options": {"enterpriseUrl": "https://user:" + marker + "@models.example.test"}},
            {"models": {"a": {"provider": {"api": unsafe}}}},
            {"models": {"a": {"options": {"baseURL": "https://models.example.test/#" + marker}}}},
            {"models": {"a": {"variants": {"small": {"baseURL": "{env:" + marker + "}"}}}}},
            {"options": {"regionalServers": [{"address": unsafe}]}},
        ):
            with self.subTest(fields=list(entry)), tempfile.TemporaryDirectory() as directory:
                raw = Path(directory)
                output = raw / "output"
                (raw / "opencode.json").write_text(json.dumps({
                    "model": "openai/a", "provider": {"openai": entry, "working": valid},
                }))
                messages = io.StringIO()
                with mock.patch.object(SEEDS, "RAW_HOST_SEED", raw), \
                        mock.patch.object(SEEDS, "SANITIZED_HOST_SEED", output), \
                        mock.patch.object(SEEDS.os, "geteuid", return_value=0), \
                        mock.patch.dict(SEEDS.os.environ, {"AIC_TOOLS": "codex"}), redirect_stderr(messages):
                    self.assertEqual(SEEDS.sanitize_seeds(), 0)
                output.chmod(0o700)
                published = (output / "opencode.json").read_text()
                self.assertNotIn(marker, published + messages.getvalue())
                self.assertEqual(json.loads(published), {
                    "model": "openai/a", "provider": {"working": valid}, "disabled_providers": ["openai"],
                })

    def test_native_alias_wins_over_a_rejected_legacy_endpoint(self):
        native = {"package": "aisdk:@ai-sdk/openai", "models": {"a": {}},
                  "settings": {"baseURL": "https://models.example.test/v1"}}
        legacy = {"azure-cognitive-services": {"options": {"baseURL": "https://example.test/opaque"}}}
        seeded, _ = self.seed({"provider": legacy, "providers": {"azure": native}})
        self.assertNotIn("disabled_providers", seeded)
        self.assertNotIn("azure-cognitive-services", seeded.get("provider", {}))
        self.assertEqual(seeded["provider"]["azure"], {
            "npm": "@ai-sdk/openai", "models": {"a": {}},
            "options": {"baseURL": "https://models.example.test/v1"},
        })
        seeded, _ = self.seed({"provider": legacy})
        self.assertEqual(seeded["disabled_providers"], ["azure"])

    def test_native_providers_keep_explicit_route_and_models(self):
        url = "https://models.example.test/v1"
        marker = "fixture-private-provider-value"
        definition = {
            "name": "Local models", "package": "@opencode/ai/providers/openai-compatible",
            "settings": {"baseURL": url, "apiKey": marker},
            "headers": {"X-Key": marker}, "env": [marker],
            "models": {"alias": {"name": "Chat model", "modelID": "upstream/chat-2",
                                 "limit": {"context": 4096, "output": 512}}},
        }
        config = {"model": "acme/alias", "small_model": "acme/alias",
                  "provider": {"legacy": {"name": "Legacy"}, "acme": {"api": "https://old.example.test"}},
                  "providers": {"acme": definition}}
        for package in ("@opencode/ai/providers/openai-compatible", "aisdk:@ai-sdk/openai-compatible"):
            with self.subTest(package=package):
                definition["package"] = package
                seeded, messages = self.seed(config)
                self.assertEqual(seeded["model"], config["model"])
                self.assertEqual(seeded["small_model"], config["small_model"])
                self.assertEqual(seeded["provider"]["legacy"], {"name": "Legacy"})
                self.assertEqual(seeded["provider"]["acme"], {
                    "name": "Local models", "npm": "@ai-sdk/openai-compatible", "options": {"baseURL": url},
                    "models": {"alias": {"id": "upstream/chat-2", "name": "Chat model",
                                         "limit": {"context": 4096, "output": 512}}},
                })
                self.assertNotIn(marker, json.dumps(seeded) + messages)

    def test_unsupported_native_override_disables_its_legacy_or_builtin_route(self):
        marker = "fixture-private-provider-value"
        base = {"package": "aisdk:@ai-sdk/openai", "models": {"alias": {}},
                "settings": {"baseURL": "https://models.example.test/v1"}}
        for change in ({"package": marker}, {"settings": {"baseURL": f"https://models.example.test/v1?{marker}"}},
                       {"canonical": marker}, {"models": {"alias": {"body": {"opaque": marker}}}},
                       {"settings": {"baseURL": base["settings"]["baseURL"], "unknown-field": marker}}):
            with self.subTest(change=change):
                config = {"model": "openai/alias", "provider": {"openai": {"name": "Legacy"}},
                          "providers": {"openai": {**base, **change}}}
                seeded, messages = self.seed(config)
                self.assertEqual(seeded["model"], config["model"])
                self.assertNotIn("openai", seeded.get("provider", {}))
                self.assertEqual(seeded["disabled_providers"], ["openai"])
                self.assertIn("configure these providers inside the sandbox", messages)
                self.assertNotIn(marker, json.dumps(seeded) + messages)


if __name__ == "__main__":
    unittest.main()
