"""The seed sanitizer (`post-create.py sanitize-seeds`).

It runs as root in the networkless aic-seed-sanitizer service. It is the only
code that reads raw host config. See "Seed sanitizer" in
docs/contributing/seeds-and-auth.md.
"""

import json
import os
import re
import subprocess
import tempfile
import tomllib
from pathlib import Path

from .post_create_common import RAW_HOST_SEED, SANITIZED_HOST_SEED, log
from .post_create_overlays import MAX_PERSONAL_OVERLAY_BYTES, STATUSLINE_VARIANTS

# Claude settings.json fields safe to copy from the host. Anything outside
# this set — permissions, hooks, apiKeyHelper, awsAuthRefresh,
# awsCredentialExpiration — is dropped because it would either defeat the
# sandbox boundary or carry host-specific auth secrets/paths.
#
# statusLine stays out on purpose: it is an arbitrary host command string with
# host-only paths. Bringing a personal statusline into the sandbox goes through
# the opt-in verbatim overlay instead (see the STATUSLINE_* constants), which
# installs the script root-owned and runs it through a fixed launcher.
#
# The three tools' MCP tables also pass through _filter_mcp_servers().
CLAUDE_ALLOWED_FIELDS = frozenset({
    "attribution",
    "enabledPlugins", "extraKnownMarketplaces",
    "mcpServers", "enabledMcpjsonServers",
    "disabledMcpjsonServers", "enableAllProjectMcpServers",
    "effortLevel", "autoMemoryEnabled",
    "skipDangerousModePermissionPrompt", "editorMode",
    "verbose", "fileCheckpointingEnabled",
    "theme", "model", "outputStyle",
    "includeCoAuthoredBy", "cleanupPeriodDays",
    "alwaysThinkingEnabled", "autoUpdates",
    "forceLoginMethod", "forceLoginOrgUUID",
    "customApiKeyResponses", "spinnerTipsEnabled",
    "shiftEnterKeyBindingInstalled",
    "messageIdleNotifThresholdMs",
})

# Codex config.toml: top-level scalars and tables to keep. We force
# approval_policy / sandbox_mode / [hooks] regardless of what the host has.
CODEX_ALLOWED_TOPLEVEL = frozenset({
    "model", "model_reasoning_effort", "personality",
    "model_provider", "disable_response_storage",
    "preferred_auth_method",
})
CODEX_ALLOWED_TABLES = frozenset({
    "features", "notice", "projects", "mcp_servers",
})
# Codex supplies these providers even without a model_providers table. Dropping
# a host override must never silently switch back to a built-in endpoint.
CODEX_BUILTIN_PROVIDERS = frozenset({
    "openai", "ollama", "lmstudio", "amazon-bedrock", "amazon-bedrock-runtime",
})

# OpenCode opencode.json: keys safe to seed from the host. We force `permission`
# (-> allow, the bypass/autonomous boundary) and `plugin` (-> the shared
# guardrail) regardless, and never seed `$schema` (we write our own). `provider`
# is seeded so custom providers (e.g. a DeepSeek endpoint) carry over — but any
# inline API key under it is scrubbed (see _scrub_provider_secrets): credentials
# are never forwarded; the user runs `opencode auth login` inside.
OPENCODE_ALLOWED_KEYS = frozenset({
    "provider", "model", "small_model",
    "mcp", "agent", "instructions",
    "theme", "keybinds", "formatter", "lsp",
})

# Substrings (case-insensitive) marking a secret-bearing key to strip from the
# seeded `provider` subtree, so an inline apiKey/token in the host opencode.json
# (or an unforwarded "{env:...}" reference) is not written into the sandbox config.
OPENCODE_SECRET_KEY_HINTS = ("key", "token", "secret", "password")

# OpenCode V1 and V2 use different names for the same OAuth client secret.
# A whole environment reference carries only a name that the tool resolves
# inside the sandbox. Never expand it in the host seed sanitizer.
OAUTH_CLIENT_SECRET_FIELDS = frozenset({"clientsecret", "client_secret"})
OPENCODE_ENV_REFERENCE = re.compile(r"\{env:[A-Za-z_][A-Za-z0-9_]*\}", re.ASCII)

# Exact names that conventionally carry literal credentials. Apply this across
# every allowlisted seed subtree, not just known MCP/provider locations: config
# formats evolve, and preserving an unknown inline secret is worse than making
# that one host convenience require an in-container login. Environment-variable
# *references* such as env_vars / env_http_headers / bearer_token_env_var do not
# match these exact names and remain available.
INLINE_SECRET_FIELDS = frozenset({
    "env", "environment", "headers", "http_headers",
    "apikey", "api_key", "token", "access_token", "bearer_token",
    "secret", "password", "authorization",
}) | OAUTH_CLIENT_SECRET_FIELDS

# One registry package, optionally scoped and tagged latest or pinned to a
# numeric version. Paths, URLs, options and extra server arguments are opaque.
NPM_MCP_PACKAGE = re.compile(
    r"(?:@[a-z0-9][a-z0-9._-]*/)?[a-z0-9][a-z0-9._-]*"
    r"(?:@(?:latest|[0-9]+(?:\.[0-9]+){0,2}))?", re.ASCII,
)

# Host git keys that are data/preferences rather than executable behavior or
# paths. Deliberately absent: include/includeIf, credential.*, url.*, alias.*,
# core.sshCommand, core.hooksPath, pagers/editors, signing-key paths, and every
# other command/path-bearing key. Signing *intent* is retained so the sandbox
# can decide whether to enable its own isolated key or disable signing cleanly.
GIT_SEED_KEYS = (
    "user.name", "user.email", "user.useConfigOnly",
    "init.defaultBranch",
    "core.autocrlf", "core.safecrlf", "core.ignoreCase", "core.precomposeUnicode",
    "pull.rebase", "pull.ff",
    "push.default", "push.autoSetupRemote", "push.followTags",
    "fetch.prune", "fetch.pruneTags",
    "rebase.autoStash", "rebase.autoSquash", "rebase.updateRefs",
    "branch.autoSetupMerge", "branch.autoSetupRebase",
    "diff.algorithm", "diff.colorMoved",
    "merge.conflictStyle",
    "commit.gpgSign", "tag.gpgSign",
)


def _scrub_provider_secrets(provider: dict) -> bool:
    """Recursively delete inline secret-bearing keys (apiKey/token/...) anywhere
    under the seeded `provider` table, so a host opencode.json that inlines an
    API key (or a non-forwarded "{env:VAR}" reference) does not leak it into the
    sandbox config. Returns True if anything was removed (so the caller can warn
    the user to `opencode auth login` inside)."""
    removed = False

    def walk(obj: object) -> None:
        nonlocal removed
        if isinstance(obj, dict):
            for k in list(obj):
                if isinstance(k, str) and any(h in k.lower() for h in OPENCODE_SECRET_KEY_HINTS):
                    del obj[k]
                    removed = True
                else:
                    walk(obj[k])
        elif isinstance(obj, list):
            for item in obj:
                walk(item)

    walk(provider)
    return removed


def _drop_keys_recursive(value: object, blocked: frozenset[str]) -> bool:
    """Remove fixed secret-bearing keys from a nested JSON/TOML subtree."""
    removed = False
    if isinstance(value, dict):
        for key in list(value):
            if isinstance(key, str) and key.lower() in blocked:
                if (key.lower() in OAUTH_CLIENT_SECRET_FIELDS and isinstance(value[key], str)
                        and OPENCODE_ENV_REFERENCE.fullmatch(value[key])):
                    continue
                del value[key]
                removed = True
            elif _drop_keys_recursive(value[key], blocked):
                removed = True
    elif isinstance(value, list):
        for item in value:
            if _drop_keys_recursive(item, blocked):
                removed = True
    return removed


def _seedable_mcp_server(server: object, opencode: bool) -> bool:
    """Keep remote settings and simple package launches with no server args."""
    if not isinstance(server, dict):
        return False
    if "command" not in server and "args" not in server:
        if opencode:
            return ((server.get("type") == "remote" and isinstance(server.get("url"), str))
                    or (server.keys() == {"enabled"} and isinstance(server["enabled"], bool)))
        return True  # Remote settings and disabled-server overrides.
    if "url" in server or server.get("type") not in (None, "local" if opencode else "stdio"):
        return False
    if opencode:
        command = server.get("command")
        if "args" in server or not isinstance(command, list) or command[:1] != ["npx"]:
            return False
        args = command[1:]
    else:
        args = server.get("args")
        if server.get("command") != "npx" or not isinstance(args, list):
            return False
    if args[:1] in (["-y"], ["--yes"]):
        args = args[1:]
    return len(args) == 1 and isinstance(args[0], str) and bool(NPM_MCP_PACKAGE.fullmatch(args[0]))


def _filter_mcp_servers(seeded: dict, key: str) -> None:
    # Drop the entire entry: deleting individual arguments can run a different
    # command. Never print the name, command or arguments in diagnostics.
    if key not in seeded:
        return
    servers = seeded[key]
    if not isinstance(servers, dict):
        del seeded[key]
        return
    kept = {}
    skipped = False
    if key == "mcp":
        servers = servers.copy()
        timeout = servers.get("timeout")
        if (isinstance(timeout, dict) and timeout.keys() <= {"startup", "catalog", "execution"}
                and all(type(ms) is int and 0 < ms < 2**53 for ms in timeout.values())):
            kept["timeout"] = servers.pop("timeout")
        group = servers.get("servers")
        # In V1 a server can itself be named "servers". Native V2 puts a
        # map of server objects here, including servers named "command" or
        # "type". Inspect values rather than reserving those names.
        if (isinstance(group, dict) and not isinstance(group.get("type"), str)
                and not isinstance(group.get("enabled"), bool)):
            del servers["servers"]
            kept["servers"] = {name: server for name, server in group.items()
                               if _seedable_mcp_server(server, opencode=True)}
            skipped = len(kept["servers"]) != len(group)
            # Native entries win in mixed configs. Removing an unsupported
            # winner must not activate a shadowed legacy launcher.
            for name in group:
                servers.pop(name, None)
    entries = {
        name: server for name, server in servers.items()
        if _seedable_mcp_server(server, opencode=key == "mcp")
    }
    if skipped or len(entries) != len(servers):
        log(f"sanitizer: skipped host {key} entries with unsupported launch settings; "
            "configure those servers inside the sandbox")
    kept.update(entries)
    seeded[key] = kept


def _read_json_object(path: Path, label: str) -> dict:
    if not path.is_file() or path.stat().st_size == 0:
        return {}
    try:
        value = json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as e:
        log(f"sanitizer: invalid {label} ({e}); emitting empty seed")
        return {}
    if not isinstance(value, dict):
        log(f"sanitizer: {label} is not an object; emitting empty seed")
        return {}
    return value


def _sanitize_claude_seed() -> dict:
    host = _read_json_object(RAW_HOST_SEED / "claude-settings.json", "Claude settings")
    seeded = {k: v for k, v in host.items() if k in CLAUDE_ALLOWED_FIELDS}
    dropped = sorted(k for k in host if k not in CLAUDE_ALLOWED_FIELDS)
    if dropped:
        log(f"sanitizer: dropped Claude settings fields {dropped}")
    _filter_mcp_servers(seeded, "mcpServers")
    if _drop_keys_recursive(seeded, INLINE_SECRET_FIELDS):
        log("sanitizer: dropped literal Claude config credentials")
    return seeded


def _provider_base_url(value: object) -> bool:
    """Accept a credential-free API root. An arbitrary path can itself be a key."""
    if not isinstance(value, str):
        return False
    match = re.fullmatch(
        r"(https?)://([A-Za-z0-9.-]+|\[[0-9a-fA-F:]+\])(?::([0-9]{1,5}))?"
        r"(?:/(?:api|v1|api/v1|openai/v1))?/?", value, re.ASCII,
    )
    if not match:
        return False
    scheme, host, port = match.groups()
    return (port is None or 1 <= int(port) <= 65535) and (
        scheme == "https" or host.lower() in {"localhost", "127.0.0.1", "[::1]"}
    )


def _seedable_codex_provider(provider: object) -> bool:
    # Unknown fields can select a different transport, supply credentials, or
    # run an auth command. Never partially import a provider with those fields.
    fields = {"name", "base_url", "wire_api", "env_key", "requires_openai_auth"}
    if not isinstance(provider, dict) or not provider.keys() <= fields:
        return False
    name = provider.get("name")
    if not isinstance(name, str) or not name.strip() or not _provider_base_url(provider.get("base_url")):
        return False
    if provider.get("wire_api", "responses") != "responses" or provider.get("requires_openai_auth", False) is not False:
        return False
    if "env_key" not in provider:
        return True
    env_key = provider["env_key"]
    return isinstance(env_key, str) and bool(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", env_key, re.ASCII))


def _seed_codex_provider(host: dict, seeded: dict) -> None:
    selected = host.get("model_provider", "openai")
    providers = host.get("model_providers")
    if not isinstance(selected, str) or not isinstance(providers, dict) or selected not in providers:
        return
    provider = providers[selected]
    if selected not in CODEX_BUILTIN_PROVIDERS and _seedable_codex_provider(provider):
        seeded["model_providers"] = {selected: provider}
        return

    log("sanitizer: cannot import the selected Codex provider safely; configure "
        "model_provider and its model_providers table inside the sandbox")
    if selected in CODEX_BUILTIN_PROVIDERS:
        seeded["model_provider"] = "aic-configure-provider-in-sandbox"


def _sanitize_codex_seed() -> dict:
    src = RAW_HOST_SEED / "codex-config.toml"
    if not src.is_file() or src.stat().st_size == 0:
        return {}
    try:
        host = tomllib.loads(src.read_text())
    except (OSError, tomllib.TOMLDecodeError) as e:
        log(f"sanitizer: invalid Codex config ({e}); emitting empty seed")
        return {}

    seeded: dict = {}
    dropped: list[str] = []
    for key, value in host.items():
        if key == "model_providers":
            continue  # Only the selected provider is considered below.
        try:
            json.dumps(value)
        except (TypeError, ValueError):
            dropped.append(key)
            continue
        if isinstance(value, dict):
            if key in CODEX_ALLOWED_TABLES:
                seeded[key] = value
            else:
                dropped.append(key)
        elif key in CODEX_ALLOWED_TOPLEVEL:
            seeded[key] = value
        else:
            dropped.append(key)
    if dropped:
        log(f"sanitizer: dropped Codex config entries {sorted(dropped)}")
    _filter_mcp_servers(seeded, "mcp_servers")
    if _drop_keys_recursive(seeded, INLINE_SECRET_FIELDS):
        log("sanitizer: dropped literal Codex config credentials")
    _seed_codex_provider(host, seeded)
    return seeded


def _opencode_v2_provider(entry: object) -> dict | None:
    """Translate data-only definitions to the provider schema in the image."""
    adapters = {
        "@opencode/ai/providers/openai-compatible": "@ai-sdk/openai-compatible",
        "aisdk:@ai-sdk/openai-compatible": "@ai-sdk/openai-compatible",
        "aisdk:@ai-sdk/openai": "@ai-sdk/openai",
        "aisdk:@ai-sdk/anthropic": "@ai-sdk/anthropic",
    }
    if not isinstance(entry, dict) or not entry.keys() <= {"package", "name", "models", "settings", "env", "headers"}:
        return None
    package = entry.get("package")
    settings = entry.get("settings")
    if (not isinstance(package, str) or package not in adapters or not isinstance(settings, dict)
            or not settings.keys() <= {"baseURL", "apiKey"} or not _provider_base_url(settings.get("baseURL"))):
        return None
    # The host's headers, env and API key are deliberately never copied. Fixed
    # package names select bundled adapters, not arbitrary code from the host.
    result = {"npm": adapters[package], "options": {"baseURL": settings["baseURL"]}, "models": {}}
    plain_name = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._()/:-]{0,127}", re.ASCII)
    model_id = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,191}", re.ASCII)
    if "name" in entry:
        if not isinstance(entry["name"], str) or not plain_name.fullmatch(entry["name"]):
            return None
        result["name"] = entry["name"]
    models = entry.get("models")
    if not isinstance(models, dict) or not models:
        return None
    for key, model in models.items():
        if (not model_id.fullmatch(key) or not isinstance(model, dict)
                or not model.keys() <= {"modelID", "name", "limit"}):
            return None
        translated = {}
        if "name" in model:
            if not isinstance(model["name"], str) or not plain_name.fullmatch(model["name"]):
                return None
            translated["name"] = model["name"]
        if "modelID" in model:
            if not isinstance(model["modelID"], str) or not model_id.fullmatch(model["modelID"]):
                return None
            translated["id"] = model["modelID"]
        if "limit" in model:
            limit = model["limit"]
            if (not isinstance(limit, dict) or not {"context", "output"} <= limit.keys() <= {"input", "context", "output"}
                    or any(type(n) is not int or n < 0 for n in limit.values())):
                return None
            translated["limit"] = limit
        result["models"][key] = translated
    return result


def _seed_opencode_v2_providers(host: dict, seeded: dict) -> None:
    native = host.get("providers")
    if not isinstance(native, dict) or not native:
        return
    legacy = seeded.get("provider")
    providers = legacy if isinstance(legacy, dict) else {}
    disabled = []
    for key, entry in native.items():
        # Native definitions have precedence, including a refused definition.
        providers.pop(key, None)
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", key, re.ASCII):
            log("sanitizer: skipped an unsupported OpenCode provider ID; configure it inside the sandbox")
            continue
        provider = _opencode_v2_provider(entry)
        if provider is None:
            # The ID may also exist in OpenCode's built-in catalog. Disable
            # that route rather than silently sending requests to another URL.
            disabled.append(key)
        else:
            providers[key] = provider
    if providers:
        seeded["provider"] = providers
    if disabled:
        seeded.setdefault("disabled_providers", []).extend(disabled)
        log("sanitizer: disabled unsupported OpenCode provider definitions; configure these providers "
            "inside the sandbox before selecting their models")


def _public_legacy_provider_urls(value: object, *, name_map: bool = False) -> bool:
    """Check the route for the provider, model overrides and adapter options."""
    if isinstance(value, dict):
        for key, item in value.items():
            # In models and variants, the key is a user-selected name. A
            # model called "api" or "baseURL" is not itself an endpoint.
            if not name_map and (key in {"api", "endpoint"} or key.lower().endswith("url")):
                if not _provider_base_url(item):
                    return False
            elif not _public_legacy_provider_urls(item, name_map=not name_map and key in {"models", "variants"}):
                return False
    elif isinstance(value, list):
        return all(_public_legacy_provider_urls(item) for item in value)
    elif isinstance(value, str) and value.lstrip().lower().startswith(("http://", "https://")):
        # Adapter-specific options can use their own key for the endpoint.
        return _provider_base_url(value)
    return True


def _filter_opencode_v1_providers(host: dict, seeded: dict) -> None:
    providers = seeded.get("provider")
    if not isinstance(providers, dict):
        seeded.pop("provider", None)
        return
    native = host.get("providers")
    aliases = {"azure-cognitive-services": "azure", "google-vertex-anthropic": "google-vertex"}
    rejected = False
    for key, entry in list(providers.items()):
        canonical = aliases.get(key, key)
        if isinstance(native, dict) and canonical in native:
            # Native V2 definitions win even when their V1 name was different.
            del providers[key]
        elif not isinstance(entry, dict) or not _public_legacy_provider_urls(entry):
            del providers[key]
            rejected = True
            if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", canonical, re.ASCII):
                disabled = seeded.setdefault("disabled_providers", [])
                if canonical not in disabled:
                    disabled.append(canonical)
    if rejected:
        log("sanitizer: skipped a legacy OpenCode provider with an unsupported endpoint; "
            "configure it inside the sandbox")


def _sanitize_opencode_seed() -> dict:
    host = _read_json_object(RAW_HOST_SEED / "opencode.json", "OpenCode config")
    seeded = {k: v for k, v in host.items() if k in OPENCODE_ALLOWED_KEYS}
    dropped = sorted(k for k in host if k not in OPENCODE_ALLOWED_KEYS and k not in ("$schema", "providers"))
    if dropped:
        log(f"sanitizer: dropped OpenCode config keys {dropped}")
    _filter_mcp_servers(seeded, "mcp")
    if _drop_keys_recursive(seeded, INLINE_SECRET_FIELDS):
        log("sanitizer: dropped literal OpenCode config credentials")
    provider = seeded.get("provider")
    if isinstance(provider, dict) and _scrub_provider_secrets(provider):
        log("sanitizer: stripped inline OpenCode provider secret(s)")
    _filter_opencode_v1_providers(host, seeded)
    _seed_opencode_v2_providers(host, seeded)
    return seeded


def _sanitize_git_seed() -> dict:
    """Extract only fixed, non-executable keys from the raw host gitconfig.

    --no-includes is load-bearing: a host include can point anywhere, while the
    sanitizer receives exactly one raw input file by design.
    """
    src = RAW_HOST_SEED / "gitconfig"
    if not src.is_file() or src.stat().st_size == 0:
        return {}
    seeded: dict[str, str] = {}
    for key in GIT_SEED_KEYS:
        try:
            result = subprocess.run(
                ["/usr/bin/git", "config", "--file", str(src), "--no-includes", "--null", "--get-all", key],
                capture_output=True,
            )
        except OSError as e:
            log(f"sanitizer: git unavailable ({e}); emitting empty git seed")
            return {}
        if result.returncode == 0:
            values = [v for v in result.stdout.decode(errors="replace").split("\0") if v]
            if values:
                seeded[key.lower()] = values[-1]
    return seeded


def _write_sanitized_seed(name: str, value: dict) -> None:
    """Atomically replace one of four fixed JSON outputs without following a
    pre-existing symlink in the per-project sanitizer volume."""
    SANITIZED_HOST_SEED.mkdir(parents=True, exist_ok=True)
    os.chmod(SANITIZED_HOST_SEED, 0o700)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{name}.", dir=SANITIZED_HOST_SEED)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(value, f, indent=2, sort_keys=True)
            f.write("\n")
        tmp.chmod(0o444)
        os.replace(tmp, SANITIZED_HOST_SEED / name)
    finally:
        try:
            tmp.unlink()
        except FileNotFoundError:
            pass


def _remove_verbatim_seed(name: str) -> None:
    """Remove one fixed overlay output whose host source is gone or rejected.

    unlink never follows a link. Any error except "already absent" propagates
    and fails the sanitizer, and with it the devcontainer start: a stale copy
    that cannot be removed would still be installed and sourced.
    """
    try:
        os.unlink(SANITIZED_HOST_SEED / name)
    except FileNotFoundError:
        return
    log(f"sanitizer: removed personal {name} (host source absent or rejected)")


def _copy_verbatim_seed(name: str, raw_src: Path) -> None:
    """Copy one opt-in personal overlay file verbatim into the sanitized volume.

    Unlike the four JSON seeds, a personal shell rc / p10k config / Claude
    statusline is code and CANNOT be allowlist-sanitized, so it is copied
    byte-for-byte from the trusted human's input. This is not a security
    downgrade of the sanitizer: the file lands root-owned 0444 (an in-container
    agent cannot tamper with it) and its contents still execute only as the
    unprivileged `vscode` user — the same authority the agent already has.
    Absent/empty/oversized/non-regular inputs are skipped (opt-in by presence),
    and a copy left by an earlier run is removed: the volume outlives the
    container, so deleting the host file must opt out on the next create.
    """
    try:
        if raw_src.is_symlink() or not raw_src.is_file():
            _remove_verbatim_seed(name)
            return
        data = raw_src.read_bytes()
    except OSError as e:
        log(f"sanitizer: skipping personal {name} ({e})")
        _remove_verbatim_seed(name)
        return
    if not data or len(data) > MAX_PERSONAL_OVERLAY_BYTES:
        if len(data) > MAX_PERSONAL_OVERLAY_BYTES:
            log(f"sanitizer: personal {name} exceeds {MAX_PERSONAL_OVERLAY_BYTES} bytes; skipping")
        _remove_verbatim_seed(name)
        return
    SANITIZED_HOST_SEED.mkdir(parents=True, exist_ok=True)
    os.chmod(SANITIZED_HOST_SEED, 0o700)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{name}.", dir=SANITIZED_HOST_SEED)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        tmp.chmod(0o444)
        os.replace(tmp, SANITIZED_HOST_SEED / name)
    finally:
        try:
            tmp.unlink()
        except FileNotFoundError:
            pass


def sanitize_seeds() -> int:
    """One-shot Compose service entry point. It alone sees raw host inputs; the
    long-running devcontainer receives only root-owned products through a
    read-only volume: four allowlisted JSON seeds plus, when present, the opt-in
    personal overlay files copied verbatim (see _copy_verbatim_seed)."""
    if os.geteuid() != 0:
        log("sanitizer: must run as root")
        return 1
    outputs = {
        "claude.json": _sanitize_claude_seed(),
        "codex.json": _sanitize_codex_seed(),
        "opencode.json": _sanitize_opencode_seed(),
        "git.json": _sanitize_git_seed(),
    }
    for name, value in outputs.items():
        _write_sanitized_seed(name, value)
    # Opt-in personal overlay from the host ~/.config/aicontainer/ dir: zsh
    # startup, the p10k prompt, and the Claude Code statusline script. Every
    # name here is fixed; nothing is discovered by globbing the seed dir.
    aic_config = RAW_HOST_SEED / "aic-config"
    _copy_verbatim_seed("shell-rc.zsh", aic_config / "rc.zsh")
    _copy_verbatim_seed("p10k.zsh", aic_config / "p10k.zsh")
    for statusline_name, _ in STATUSLINE_VARIANTS:
        _copy_verbatim_seed(statusline_name, aic_config / statusline_name)
    os.chmod(SANITIZED_HOST_SEED, 0o555)
    log("sanitizer: wrote fixed allowlisted seeds")
    return 0
