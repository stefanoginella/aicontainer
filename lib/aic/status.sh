# shellcheck shell=bash
# =============================================================================
# lib/aic/status.sh
# =============================================================================
# Read-only reports: aic status, and the trust-boundary summary that aic up and
# aic preflight print.
#
# aic sources this file. It only defines functions.
# =============================================================================

# Best-effort detection of whether the opt-in outbound firewall is currently
# active inside the running container. Echoes on|off|unknown and never fails.
# The firewall is enable-only and does not survive a restart. Only a project
# with .devcontainer/firewall-enable gets it on every start, so "off"/"unknown"
# is the safe (network-open) default.
# `sudo aic-firewall status` is one of the three scoped-sudo scripts, so this
# read is allowed; when enabled the OUTPUT chain shows `policy DROP`. Both
# paths are absolute: the container PATH starts with the vscode-owned
# ~/.local/bin, where an agent could put a `sudo` that prints `policy DROP`.
firewall_live_state () {
  local project template cid devcontainer out
  project="$(project_name)"
  template="$(trusted_compose_template)"
  cid="$(trusted_template_compose -p "$project" -f "$template" ps -q devcontainer 2>/dev/null)" || { echo unknown; return; }
  [ -n "$cid" ] || { echo unknown; return; }
  [ "$(docker inspect -f '{{.State.Running}}' "$cid" 2>/dev/null)" = "true" ] || { echo unknown; return; }
  devcontainer="$(resolve_devcontainer 2>/dev/null)" || { echo unknown; return; }
  out="$(COMPOSE_PROJECT_NAME="$project" AIC_PROJECT_NAME="$(expected_project_name)" "$devcontainer" exec --workspace-folder . /usr/bin/sudo -n /usr/local/bin/aic-firewall status 2>/dev/null)" || { echo unknown; return; }
  if grep -q 'policy DROP' <<<"$out"; then echo on; else echo off; fi
}

# Query the host daemon directly. Only inspect a single running proxy for
# this Compose project. The environment goes to the classifier on stdin.
socket_proxy_live_mode () {
  local project="$1" cid image format mode
  cid="$(docker ps -q --filter "label=com.docker.compose.project=$project" \
    --filter 'label=com.docker.compose.service=socket-proxy' 2>/dev/null)" || { echo unknown; return; }
  [ -n "$cid" ] || { echo stopped; return; }
  [[ "$cid" != *$'\n'* ]] || { echo unknown; return; }
  image="$(awk '/^  socket-proxy:$/ {proxy=1; next} proxy && $1=="image:" {print $2; exit}' "$TEMPLATE_DIR/docker-compose.pull.yml")"
  [ -n "$image" ] || { echo unknown; return; }
  format="{{if and (eq .State.Status \"running\") (eq .Config.Image \"$image\")}}{{json .Config.Env}}{{else}}null{{end}}"
  mode="$(docker inspect --format "$format" "$cid" 2>/dev/null | aic_helper socket-proxy-mode 2>/dev/null)" || mode=unknown
  printf '%s\n' "$mode"
}

# Compare only direct bind mounts from the primary service. Query one running
# container with this checkout's workspace, Compose project and service labels.
print_bind_mounts () {
  local project="$1" configured="$2" cid running
  printf '    Configured devcontainer bind mounts (host -> container):\n'
  printf '%s\n' "${configured:-      unknown (Compose model unavailable)}"
  if ! cid="$(docker ps -q --filter "label=com.docker.compose.project=$project" \
      --filter 'label=com.docker.compose.service=devcontainer' \
      --filter "label=devcontainer.local_folder=$(canonical_root)" 2>/dev/null)"; then
    printf '    Running devcontainer bind mounts: unknown (Docker unavailable).\n'
  elif [ -z "$cid" ]; then
    printf '    No running devcontainer for this checkout.\n'
  elif [[ "$cid" != *$'\n'* ]] && running="$(docker inspect --type container \
      --format '{{if eq .State.Status "running"}}{{json .Mounts}}{{else}}null{{end}}' "$cid" 2>/dev/null \
      | aic_helper bind-mounts running 2>/dev/null)"; then
    if [ "$running" = "$configured" ]; then
      printf '    Running devcontainer bind mounts match the configuration.\n'
    else
      printf '    Running devcontainer bind mounts (host -> container):\n%s\n' "$running"
    fi
  else
    printf '    Running devcontainer bind mounts: unknown (could not inspect one running container).\n'
  fi
}

# Print the trust boundary for the current project: what the agent can read,
# write, and reach. Folded into `aic up` (mode=up reports network OPEN without
# .devcontainer/firewall-enable, since a freshly (re)created container then
# never has the opt-in firewall applied; with the marker it live-detects) and
# exposed standalone as `aic preflight` (live-detects the firewall state).
# The protections are real but otherwise invisible — this makes them auditable.
# See docs/user/security.md "What crosses the boundary" for the canonical table.
print_boundary_summary () {
  local mode="${1:-preflight}" project net declared=0
  project="$(project_name)"
  [ -f .devcontainer/firewall-enable ] && declared=1
  if [ "$mode" = "up" ] && [ "$declared" -eq 0 ]; then net="open"; else net="$(firewall_live_state)"; fi

  local b r y dim rst
  if [ -t 1 ]; then
    b=$'\033[1m'; r=$'\033[31m'; y=$'\033[33m'; dim=$'\033[2m'; rst=$'\033[0m'
  else
    b=""; r=""; y=""; dim=""; rst=""
  fi

  printf "\n%saic: trust boundary for project '%s'%s\n\n" "$b" "$project" "$rst"

  printf "  %sFilesystem%s\n" "$b" "$rst"
  print_bind_mounts "$project" "${2:-}"
  printf "    %s! host Git here can still run agent-written files%s: submodules, nested repos, hook scripts kept in the repo\n" "$y" "$rst"

  printf "\n  %sSecrets%s\n" "$b" "$rst"
  printf "    .env* reads/writes blocked by the PreToolUse hook (fires even in bypass mode)\n"
  printf "    %syour project's own .env still lives in /workspace: the hook gates the agent, not the file%s\n" "$dim" "$rst"
  printf "    tool login: only four validated JSON credential files and gh/npm login entries cross projects via a networkless sidecar\n"
  printf "    Git credentials: log in inside a fresh CLI-only container.\n"
  printf "    VS Code attachment can forward your SSH agent, use host HTTPS Git credentials, and copy raw host Git config.\n"
  printf "    To keep editor credential sharing off, use a fresh container only with 'aic shell' or 'aic run'.\n"

  # Report the signing mode of the managed Git config.
  local sg_st sg_mode sg_key sg_host
  sg_st="$(signing_state 2>/dev/null)" || sg_st="mode= key=0"
  sg_mode="${sg_st#mode=}"; sg_mode="${sg_mode%% key=*}"
  sg_key="${sg_st##*key=}"
  sg_host="$(git config --global --get commit.gpgsign 2>/dev/null || true)"
  if [ "$sg_mode" = "disabled" ]; then
    printf "    commit signing: disabled in sandbox (via 'aic signing')\n"
  elif [ "$sg_key" = "1" ]; then
    printf "    commit signing: sandbox ssh key (register its pubkey on GitHub to verify)\n"
  elif [ "$sg_host" = "true" ]; then
    printf "    %s! commit signing: host signs; sandbox signing key missing%s — commits unsigned; run 'aic signing'\n" "$y" "$rst"
  fi

  printf "\n  %sSessions%s\n" "$b" "$rst"
  local worktree_id
  worktree_id="$(aic_helper worktrees status "$project" "" "")" || worktree_id=unknown
  printf '    private worktrees -> volume %s_aic-worktrees (ID %s)\n' "$project" "${worktree_id:-unassigned}"
  if docker volume inspect "${project}_aic-sessions" >/dev/null 2>&1; then
    printf "    full tool homes -> volume %s_aic-sessions  (project-only; survives rebuild)\n" "$project"
  else
    printf "    full tool homes -> volume %s_aic-sessions  (created on first 'aic up')\n" "$project"
  fi
  printf "    shared globally: tool login JSON, gh/npm auth, signing key, shell history\n"

  local configured applied
  configured="$(read_compose_docker_mode)"
  applied="$(socket_proxy_live_mode "$project")"
  printf "\n  %sDocker daemon%s\n" "$b" "$rst"
  case "$configured" in
    rw) printf "    %sconfigured mode: rw%s (grants control of the host Docker daemon, including container creation)\n" "$r" "$rst" ;;
    ro) printf "    %sconfigured mode: ro%s (grants access to host container metadata, logs, and files)\n" "$y" "$rst" ;;
    none) printf "    configured mode: none (enables only ping and version)\n" ;;
    *) printf "    configured mode: invalid\n" ;;
  esac
  case "$applied" in
    rw)
      printf "    %s! running socket-proxy flags: rw%s (host container reads, creates, and builds enabled)\n" "$r" "$rst"
      printf "      The agent can create sibling containers on the host daemon, outside the firewall.\n"
      ;;
    ro)
      printf "    %s! running socket-proxy flags: ro%s (host container metadata, logs, and files readable)\n" "$y" "$rst"
      ;;
    none)
      printf "    running socket-proxy flags: none (managed object reads and writes disabled)\n"
      ;;
    stopped) printf "    no running socket-proxy for this project\n" ;;
    *) printf "    %s! running socket-proxy mode unknown%s\n" "$y" "$rst" ;;
  esac
  case "$configured:$applied" in
    none:none) printf "    %senable only if needed: --docker-read (inspect) or --docker (read-write)%s\n" "$dim" "$rst" ;;
    ro:ro|rw:rw) printf "    disable with 'aic sync --no-docker' then 'aic rebuild'\n" ;;
    invalid:*|:*) printf "    invalid managed proxy toggle set — run 'aic sync --no-docker' then 'aic rebuild'\n" ;;
    *:rw|*:ro|*:none) printf "    %s! configured mode pending 'aic rebuild'%s\n" "$y" "$rst" ;;
  esac

  printf "\n  %sNetwork%s\n" "$b" "$rst"
  printf "    %scloud metadata and link-local block: unverified by this report%s\n" "$dim" "$rst"
  if [ "$declared" -eq 1 ]; then
    printf "    .devcontainer/firewall-enable requires the allowlist on every start. Startup stops if installation fails.\n"
  else
    printf "    Startup tries to install the block. If it fails, startup warns and continues.\n"
  fi
  case "$net" in
    on)
      printf "    %s* firewall ENABLED%s  (default DROP + curated allowlist active)\n" "$b" "$rst"
      ;;
    unknown)
      printf "    %s! full outbound by default%s: internet and your LAN\n" "$y" "$rst"
      printf "    %s(live firewall state unknown)%s\n" "$dim" "$rst"
      printf "    lock down:  aic shell  ->  sudo aic-firewall enable\n"
      ;;
    *)
      printf "    %s! FULL OUTBOUND%s: reaches the internet and your LAN\n" "$r" "$rst"
      printf "    lock down per-project:  aic shell  ->  sudo aic-firewall enable\n"
      printf "    or on every start:      touch .devcontainer/firewall-enable && aic rebuild\n"
      ;;
  esac

  if [ -f .devcontainer/docker-compose.override.yml ] || [ -f .devcontainer/firewall-allowlist ] \
      || [ -f .devcontainer/firewall-presets ]; then
    printf "\n  %sProject overrides%s\n" "$b" "$rst"
    if [ -f .devcontainer/docker-compose.override.yml ]; then
      printf "    %s! docker-compose.override.yml present%s: may add mounts/env/hosts; review it.\n" "$y" "$rst"
    fi
    if [ -f .devcontainer/firewall-allowlist ]; then
      local fwcount; fwcount="$(grep -cvE '^[[:space:]]*(#|$)' .devcontainer/firewall-allowlist 2>/dev/null)" || fwcount=0
      printf "    firewall-allowlist present (%s domains): applied when you enable the firewall.\n" "$fwcount"
    fi
    if [ -f .devcontainer/firewall-presets ]; then
      local presets
      presets="$(sed -e 's/#.*//' -e 's/[[:space:]]//g' -e '/^$/d' .devcontainer/firewall-presets 2>/dev/null \
        | LC_ALL=C tr -cd 'a-z0-9-\n' | paste -sd ' ' -)" || presets=""
      printf "    firewall-presets present (%s): applied when the firewall is enabled.\n" "${presets:-none}"
    fi
  fi

  printf "\n  %sFull model:%s docs/user/security.md (\"What crosses the boundary\", \"Threat model\").\n\n" "$dim" "$rst"
}

status_volume_state () {
  local name="$1"
  if ! docker volume inspect "$name" >/dev/null 2>&1; then
    printf 'absent'
  elif docker_volume_metadata_is_safe "$name"; then
    printf 'present'
  else
    printf 'UNSAFE metadata'
  fi
}

# aic status [--json]. --json reports the same reads as one JSON object
# (lib/aic/json.sh); the reads do not change.
cmd_status () {
  if [ "$#" -eq 0 ]; then
    cmd_status_run
  elif [ "$#" -eq 1 ] && [ "$1" = --json ]; then
    json_run status "" cmd_status_run
  else
    usage_die "usage: aic status [--json]"
  fi
}

cmd_status_run () {
  require_in_project
  local project mode tools shell docker_mode docker_raw relay_mode relay_raw relay_applied=""
  local image_state
  local consent="n/a" cli_version pinned image_summary
  local daemon=0 cid="" auth_cid="" runtime_state="unavailable" running_image=""
  local worktree_id auth_state sessions_state bridge_state="unknown (Docker unavailable)" bridge_health=""
  local host_socket="unavailable" host_runtime="" bind_source="" runtime_identity
  project="$(project_name)"
  mode="pull"; [ -f .devcontainer/Dockerfile ] && mode="build"
  tools="$(read_aic_tools)"; [ -n "$tools" ] || tools="claude-code,codex,opencode"
  shell="$(read_aic_shell)"; [ -n "$shell" ] || shell="$DEFAULT_SHELL"
  runtime_identity="$(runtime_user_id)"
  if host_socket="$(resolve_docker_socket 2>/dev/null)"; then
    host_runtime="$(docker_runtime_kind "$host_socket")"
    bind_source="$(docker_socket_bind_source "$host_socket" "$host_runtime")"
  else
    host_socket="unavailable"
  fi
  docker_mode="$(read_compose_docker_mode)"
  docker_raw="$docker_mode"
  case "$docker_mode" in
    none) docker_mode="none (ping/version only)" ;;
    ro) docker_consent_matches ro && consent="present" || consent="missing"; docker_mode="read-only (consent: $consent)" ;;
    rw) docker_consent_matches rw && consent="present" || consent="missing"; docker_mode="read-write (consent: $consent)" ;;
    *) docker_mode="invalid — run aic sync --no-docker" ;;
  esac
  relay_raw="$(status_relay_mode 2>/dev/null)" || relay_raw=invalid

  cli_version="$(read_aic_version)"
  pinned="$(read_pinned_compose_version)"
  if [ "$mode" = "build" ]; then
    image_state="build"
    image_summary="local build (CLI v$cli_version)"
  elif [ -z "$pinned" ]; then
    image_state="unrecognized"
    image_summary="unrecognized pull image (CLI v$cli_version; run aic sync)"
  elif [ "$pinned" = "$cli_version" ]; then
    image_state="match"
    image_summary="pinned v$pinned (matches CLI)"
  else
    image_state="drift"
    image_summary="pinned v$pinned (CLI v$cli_version; run aic sync && aic rebuild)"
  fi

  if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
    daemon=1
    # Capture, then take the first line: in `docker ps | head -n1`, head can
    # exit before docker ends, and pipefail then drops the container id.
    cid="$(docker ps -aq \
      --filter "label=com.docker.compose.project=$project" \
      --filter 'label=com.docker.compose.service=devcontainer' 2>/dev/null)" || cid=""
    cid=${cid%%$'\n'*}
    if [ -n "$cid" ]; then
      runtime_state="$(docker inspect --format '{{.State.Status}}' "$cid" 2>/dev/null)" || runtime_state="unknown"
      running_image="$(docker inspect --format '{{.Config.Image}}' "$cid" 2>/dev/null)" || running_image=""
      # Only an exact 1 enables the hook. A legacy container with no variable
      # gets the same disabled default as the hook. The fixed format emits
      # only the result, never other values from the container environment.
      relay_applied="$(docker inspect --format '{{ $mode := 0 }}{{range .Config.Env}}{{if eq . "AIC_STATUS_RELAY=1"}}{{ $mode = 1 }}{{end}}{{end}}{{ $mode }}' "$cid" 2>/dev/null)" || relay_applied=""
    else
      runtime_state="not created"
    fi
    auth_cid="$(docker ps -aq \
      --filter "label=com.docker.compose.project=$project" \
      --filter 'label=com.docker.compose.service=aic-auth-sync' 2>/dev/null)" || auth_cid=""
    auth_cid=${auth_cid%%$'\n'*}
    if [ -z "$auth_cid" ]; then
      bridge_state="not created"
    else
      bridge_state="$(docker inspect --format '{{.State.Status}}' "$auth_cid" 2>/dev/null)" || bridge_state="unknown"
      bridge_health="$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{end}}' "$auth_cid" 2>/dev/null)" || bridge_health=""
      case "$bridge_health" in
        healthy) bridge_state="healthy" ;;
        starting) bridge_state="starting" ;;
        unhealthy) bridge_state="UNHEALTHY" ;;
      esac
    fi
    auth_state="$(status_volume_state aic-auth-global)"
    sessions_state="$(status_volume_state "${project}_aic-sessions")"
  else
    auth_state="unknown (Docker unavailable)"
    sessions_state="unknown (Docker unavailable)"
  fi

  worktree_id="$(aic_helper worktrees status "$project" "" "")" || worktree_id=unknown
  if json_mode; then
    status_json_fields
    return 0
  fi
  case "$relay_raw:$relay_applied" in
    1:1) relay_mode="enabled (host.docker.internal:8787)" ;;
    0:0) relay_mode=disabled ;;
    1:0) relay_mode="enabled on host; pending aic rebuild" ;;
    0:1) relay_mode="disabled on host; pending aic rebuild" ;;
    1:*) relay_mode="enabled on host; container setting unavailable" ;;
    0:*) relay_mode="disabled on host; container setting unavailable" ;;
    invalid:1) relay_mode="invalid host marker; enabled in container" ;;
    invalid:0) relay_mode="invalid host marker; disabled in container" ;;
    *) relay_mode="invalid host marker; container setting unavailable" ;;
  esac
  printf 'aic status\n'
  printf '  project:  %s\n' "$project"
  printf '  mode:     %s; tools: %s; shell: %s\n' "$mode" "$tools" "$shell"
  printf '  Docker:   %s\n' "$docker_mode"
  printf '  relay:    %s\n' "$relay_mode"
  printf '  host:     socket %s' "$host_socket"
  [ -n "$host_runtime" ] && printf ' (%s; mounts bind %s)' "$host_runtime" "$bind_source"
  printf '; runtime uid:gid %s\n' "$runtime_identity"
  printf '  image:    %s\n' "$image_summary"
  printf '  runtime:  %s' "$runtime_state"
  [ -n "$running_image" ] && printf ' (%s)' "$running_image"
  printf '\n'
  printf '  auth:     credential bridge %s\n' "$bridge_state"
  printf '  worktrees: %s_aic-worktrees (ID %s)\n' "$project" "${worktree_id:-unassigned}"
  printf '  volumes:  auth %s; project sessions %s\n' "$auth_state" "$sessions_state"
  [ "$daemon" = "1" ] || printf '  hint:     start Docker to inspect runtime and volume state\n'
}

# Record the values of cmd_status_run as JSON fields. It reads the locals of
# cmd_status_run (bash dynamic scope), so call it only from there. Each text
# value maps to one fixed token; the paths and names are strings.
status_json_fields () {
  local tool rest="$tools," tools_json="" sep=""
  # Split on commas without word splitting or globbing: the value comes from
  # devcontainer.json.
  while [ -n "$rest" ]; do
    tool="${rest%%,*}"
    rest="${rest#*,}"
    [ -n "$tool" ] || continue
    tools_json="$tools_json$sep$(json_string "$tool")"
    sep=","
  done
  json_field_string project "$project"
  json_field_string mode "$mode"
  json_field tools "[$tools_json]"
  json_field_string shell "$shell"
  case "$docker_raw" in none|ro|rw) ;; *) docker_raw=invalid ;; esac
  json_field_string docker "$docker_raw"
  case "$docker_raw" in ro|rw) json_field_string docker_consent "$consent" ;; *) json_field docker_consent null ;; esac
  case "$relay_raw" in 1) relay_raw=enabled ;; 0) relay_raw=disabled ;; *) relay_raw=invalid ;; esac
  json_field_string relay "$relay_raw"
  case "$relay_applied" in 1) relay_applied=enabled ;; 0) relay_applied=disabled ;; *) relay_applied="" ;; esac
  json_field_string relay_applied "$relay_applied"
  [ "$host_socket" != unavailable ] || host_socket=""
  json_field_string socket "$host_socket"
  json_field_string runtime_kind "$host_runtime"
  json_field_string bind_source "$bind_source"
  json_field_string runtime_uid_gid "$runtime_identity"
  json_field_string cli_version "$cli_version"
  json_field_string image "$image_state"
  json_field_string image_pinned "$pinned"
  if [ "$daemon" = 1 ]; then json_field docker_available true; else json_field docker_available false; fi
  json_field_string container "$(status_json_token "$runtime_state")"
  json_field_string container_image "$running_image"
  json_field_string auth_bridge "$(status_json_token "$bridge_state")"
  json_field_string auth_volume "$(status_json_token "$auth_state")"
  json_field_string worktree_volume "${project}_aic-worktrees"
  json_field_string worktree_id "$worktree_id"
  json_field_string sessions_volume "$(status_json_token "$sessions_state")"
}

# Map a text state of cmd_status_run to its JSON token: lower case, and one
# fixed word for each text with spaces.
status_json_token () {
  case "$1" in
    "not created") printf 'not-created' ;;
    "UNSAFE metadata") printf 'unsafe' ;;
    "unknown (Docker unavailable)") printf 'unavailable' ;;
    *) printf '%s' "$1" | tr '[:upper:]' '[:lower:]' ;;
  esac
}
