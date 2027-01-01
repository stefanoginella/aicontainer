# Changelog

All notable changes to this project are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

> Maintainers: add notes under **[Unreleased]** as you go. At release time,
> rename that heading to the new version with today's date and add a compare
> link at the bottom. A release is **blocked** unless this file has a matching
> `## [X.Y.Z]` section — see docs/contributing/releasing.md. Entry style lives
> in the same page, under "CHANGELOG entry style".

## [Unreleased]

## [0.17.0] - 2027-01-01

### Added

- **Run Git tasks in a private project volume.** Use `aic-worktree`
  inside the container. Run `aic sync` and `aic rebuild` to upgrade.
- **Review and import a task on the host.** Use `aic worktree review`
  and `aic worktree import` to create a new branch.

### Changed

- **Breaking: `aic destroy --yes` preserves nonempty task storage.**
  Add `--discard-worktrees` only to scripts that must delete private
  source and reviews.
- **Breaking: Claude Code uses managed hooks only.** Move required custom
  hook steps to explicit commands. Worktree requests use private storage.
- **The image includes fzf 0.77.0.**
- **The image includes uv 0.13.17.**
- **Zsh highlights reserved words correctly after variable assignments.**
- **The image includes git-delta 0.26.3.**

### Fixed

- **Worktree review completion accepts a commit after `--base`.**
- **Checkout names can end in `_aic-worktrees`.**
- **Private tasks stay available after a filesystem remount.**
- **A reused process ID no longer blocks worktree commands.**
- **Worktree commands recover abandoned locks.**
- **You can list and resume tasks during a rebase.**
- **`aic-worktree resume` can finish interrupted task creation.**

### Security

- **Import refuses indirect references to the current branch.**
- **Worktree import checks the saved files and Git objects again.**
- **Validation reports other host access when a private mount conflicts.**
- **The image build uses the updated Node.js release keys.** It accepts
  Marco Ippolito’s new key and no longer accepts his retired key.

## [0.16.3] - 2026-12-31

### Changed

- **The image uses updated builds of uv and Powerlevel10k.** (Dockerfile)

### Fixed

- **Network reports flag unverified cloud metadata protection.** `aic preflight`
  and `aic up` explain what happens if the firewall rules fail to install.
- **`aic sync` preserves tool and shell choices across editor changes.** It
  reads only `containerEnv`, as do `aic status` and `aic shell`.

### Security

- **Project name checks refuse linked or changing files.** If the root
  `.env` is a symbolic link, use `aic up` for the managed project name.
- **Trust checks stop if a file changes during a read.** Existing approvals
  still work for unchanged configurations.
- **Release updates refuse linked documents.** The release script replaces
  each document only after it checks the original file again.
- **Every pull request runs ShellCheck.** This includes changes to the
  installer and Git hooks that skip the image build.
- **CodeQL runs extended checks.** The merge rule for `main` blocks new
  high and critical security alerts in pull requests.
- **Only a `v*` tag can publish to npm or push a version image.** The release
  jobs run in a GitHub environment that admits only `v*` tag refs, and the npm
  trusted publisher names that environment. Pushes to `main` still refresh
  GHCR `:latest`. (release workflow)
- **CI audits the workflows with actionlint and zizmor.** Every pull request
  runs both tools, pinned by checksum, and must pass them. (workflows)
- **A new `SECURITY.md` tells how to report a vulnerability.** It also lists
  what is in scope and what to include in a report.

## [0.16.2] - 2026-12-01

### Changed

- **Bundled delta updated to 0.23.0.** The image installs git-delta 0.23.0,
  pinned by checksum for amd64 and arm64. (Dockerfile)

- **Dev Container CLI dependency updated to 0.91.** The npm package now
  installs `@devcontainers/cli` ^0.91.0. (package.json)

## [0.16.1] - 2026-11-29

### Fixed

- **Release checks can start the native rootless Docker workspace test.**
  The v0.16.0 release stopped before publication. Before upgrading from
  v0.15.0, follow the [v0.16.0 migration notes](https://github.com/stefanoginella/aicontainer/blob/v0.16.0/CHANGELOG.md#0160---2026-11-28).

## [0.16.0] - 2026-11-28

### Changed

- **Breaking: the sandbox now runs OpenCode 2.** Back up the project's
  sessions volume before migrating and port any personal V1 plugins. OpenCode
  still checks for updates on every container create and rebuild.
- **Breaking: the host CLI requires Node.js 20 or later.**
  Upgrade Node.js before installing aicontainer.
- **Breaking: OpenCode no longer imports literal MCP OAuth client secrets.**
  Configure the credential inside the sandbox. Rotate any host secret that
  an earlier version copied into a project.

### Fixed

- **Doctor warns about workspace permissions on native rootless Docker.**
  Use a rootful Docker context for a standard user-owned Linux checkout.
- **Preflight shows writable host mounts from project overrides.**
- **Redirected input selects the default tools and shell during init.**
- **Invalid tool lists stop init and sync before files change.**
- **Preflight reports the running proxy's Docker access settings.** It shows
  when a configuration change still needs a rebuild.
- **A fresh clone keeps its approval on first start.** `aic trust`
  creates the missing runtime file before it records the approval.
- **Codex imports supported custom model providers.** It keeps the selected
  provider and its endpoint. An unsupported definition gives setup guidance.
- **OpenCode imports supported providers from version 2 host settings.**
  Custom models for those providers remain available inside the sandbox.
- **Base-image updates select the final stage of a multi-stage Dockerfile.**
  `aic sync --bump-base` preserves separate builder pins.
- **The Playwright recipe starts with a valid Dockerfile instruction.**

### Security

- **The security report explains VS Code credential sharing.**
  Use a fresh CLI-only container when host credentials must stay isolated.
- **Legacy OpenCode providers use the same endpoint checks as native providers.**
  Configure a rejected endpoint inside the sandbox. Rotate a credential
  embedded in a provider URL that an earlier version imported.
- **OpenCode 2 host MCP launchers get the same checks as OpenCode 1.**
  Configure servers with custom commands or extra arguments inside the sandbox.
- **A failed tool settings reset skips that tool's update.**

## [0.15.0] - 2026-11-28

### Changed

- **Breaking: Docker Engine 26 and API 1.45 are the minimum for startup.**
  Upgrade an older daemon and remove any lower `DOCKER_API_VERSION` pin.
  The sandbox uses volume subpaths to isolate credentials. (host CLI)
- **Breaking: the sanitizer skips host MCP servers with custom launch commands
  or extra arguments.** These arguments can contain host credentials. Set up
  the server inside the sandbox. See [MCP servers](docs/user/multi-project.md#mcp-servers).
- **The image includes Node.js 26.13.1** and refreshed Ubuntu 24.04 base,
  uv, and Powerlevel10k revisions.

### Fixed

- **A failed signing-key import preserves the shared key.** `aic signing auto`
  reports an error for an unreadable private key. (host CLI)
- **`aic destroy` reports incomplete cleanup.** A retained project volume
  gives exit code 1. (host CLI)
- **`aic status` reports the relay setting of the project container.**
  Running `aic sync` alone no longer reports a relay change as applied. (host CLI)
- **The local-build guide explains how to supply the base image** for a
  project Dockerfile. (docs)

### Security

- **The default cloud metadata and link-local block runs on every container
  start.** Restarting an existing container restores the baseline rules.
- **A stopped project's credential bridge honors logout when it returns.**
  Its old local login can no longer restore a credential that another
  updated bridge removed.

## [0.14.3] - 2026-11-20

### Added

- **Any AI agent can now set up aicontainer in a project.** Point Claude
  Code, Codex, OpenCode, or another agent on your host at
  `docs/user/agent-setup.md`. The npm package now ships the user guide, so
  the agent follows the docs of your installed version. (docs)

### Removed

- **The Claude Code plugin is gone; use the agent setup page.** Remove it
  with `/plugin uninstall aicontainer@aicontainer` and
  `/plugin marketplace remove aicontainer`. (Claude Code plugin)

## [0.14.2] - 2026-11-16

### Fixed

- **`aic status` no longer reports an existing container as "not created".**
  With two or more containers for a project service, `aic status` could
  report the container or the credential bridge as missing. (aic)

### Security

- **The firewall now refuses a large allowlist that holds an internal address.**
  On a large allowlist set, the check for the host gateway and the managed
  service addresses could miss a match, and the firewall then allowed that
  address. (aic-firewall)

## [0.14.1] - 2026-11-15

### Fixed

- **This release publishes the 0.14.0 changes; 0.14.0 was not published.**
  The release workflow misread npm's "version not found" answer and stopped
  before it published 0.14.0. Read the 0.14.0 notes below before you upgrade:
  every project needs `aic sync` once. (release workflow)

## [0.14.0] - 2026-11-15

### Changed

- **Breaking: every project needs `aic sync` once, with the new managed Compose file.**
  This aic refuses the project files of an older aic, also in pull mode
  without a build, and an older aic refuses the new files. Run `aic sync` one
  time and commit the result, and give the whole team this aic version. Then
  run `aic trust` again if the project has a trusted build. (aic, template)

- **A devcontainer build now refuses a `pull_policy` that pulls a present image.**
  `always`, `build`, `daily`, `weekly`, and `every_*` would replace the image
  that aic builds with a registry image. Remove the key, or use `missing`.
  (validator)

### Fixed

- **A project Dockerfile and `aic init --build` work again on Docker Compose 5.**
  aic now builds the devcontainer image itself, so the Dev Containers CLI no
  longer asks buildx bake for a file entitlement. (aic, template)

## [0.13.0] - 2026-11-11

### Changed

- **The image now ships Node 26 LTS instead of Node 24.** The default
  `node`, `npm`, and `npx` come from the newest signed 26.x release. To keep
  Node 24 in a project, pin it in `.nvmrc`. (Dockerfile)

- **Refreshed bundled tools and base image.** fzf 0.75.0, uv 0.13, and
  current Ubuntu 24.04 base-image and powerlevel10k digests. (Dockerfile)

- **Dev Container CLI dependency updated to 0.90.** The npm package now
  installs `@devcontainers/cli` ^0.90.0. (package.json)

### Fixed

- **`Cmd+C` and `Cmd+V` work in Claude Code in the VS Code terminal.** The
  template sent all shortcuts to the terminal, and Claude Code consumed the
  `Cmd` keys. Run `aic sync` and `aic rebuild` to get the fix. (template)

- **Troubleshooting now covers a Chromium start failure on `libglib-2.0.so.0`.**
  The entry links to the Playwright recipe, which puts the browser and its
  libraries in `Dockerfile.project`. (docs)

## [0.12.1] - 2026-10-14

### Fixed

- **The agent-status relay works with the firewall on.** `aic-firewall` read
  the relay mode from the environment of PID 1, which root cannot read without
  `SYS_PTRACE`, so it never added the TCP-8787 rule. It now reads the mode from
  the generated `.devcontainer/.env` on the read-only mount. (aic-firewall)

- **A firewalled container no longer waits about 90 s for the AI-tool
  refresh.** With `firewall-enable`, Claude Code and Codex keep the baked
  version: their updates need `downloads.claude.ai` and `releases.openai.com`,
  which the allowlist does not hold. OpenCode still upgrades. (post-create.py)

- **The managed `.devcontainer/README.md` no longer suggests `lefthook
  install` in the container.** The container mounts `.git/hooks` read-only; the
  README now links to "Git hooks on the host". (template)

### Security

- **Root processes in the container no longer search agent-writable
  directories.** The image `PATH` starts with `~/.local/bin`, and Docker gives
  it to root processes too. A root login or interactive shell now gets a PATH
  with only system directories, so its startup no longer runs an `id`,
  `mesg`, or `dircolors` that an agent put there. (Dockerfile, .zshrc,
  post-create.py, aic-lock-user-config)

- **A root shell no longer writes its history to the shared history
  volume.** That volume is vscode-owned, so an agent symlink there made root
  write to any file. Root history now stays in `/root`. (Dockerfile, .zshrc)

- **A direct start refuses `AIC_DOCKER_SOCKET`, `AIC_RUNTIME_USER`, and
  `AIC_STATUS_*` in the environment.** Each one wins over the host value in
  `.devcontainer/.env`, so an editor that inherits one could mount another
  socket or change the relay consent. `aic up` and `aic rebuild` no longer
  pass them to Dev Containers. (aic)

- **`aic status` calls sudo and the firewall helper by absolute path.** An
  agent could put a `sudo` in `~/.local/bin` that reported the firewall as on.
  Post-create calls its sudo helpers by absolute path too. (aic,
  post-create.py)

## [0.12.0] - 2026-10-14

### Added

- **`aic doctor`, `aic up`, and `aic rebuild` warn when host Git can run code
  that the agent changes.** The new doctor check `git-hooks` warns when
  `core.hooksPath`, a hook symlink, or the program of `core.fsmonitor` or
  `core.sshCommand` is in the worktree. aic checks only where these files are,
  never what they do, and it never runs a hook. The warning never stops a
  start. See "Git hooks on the host" in the security guide. (aic)

- **`doctor`, `status`, `validate`, and `version` take `--json`.** Each prints
  one JSON object with a `schema` version on stdout; checks, findings, and
  exit codes stay the same. `aic version` now refuses arguments other than
  `--json`. (aic)

- **A committed `.devcontainer/firewall-enable` turns the firewall on at every
  start.** You no longer run `sudo aic-firewall enable` after each start. If
  the firewall cannot be enabled, the container stops. (aic-firewall,
  docker-compose.yml, devcontainer.json, post-create.py)

- **Opt-in allowlist presets for crates.io, Go, RubyGems, Packagist, Maven
  Central, Node.js, and Semgrep.** List preset names in
  `.devcontainer/firewall-presets`; the hosts are fixed in the image, and the
  default allowlist does not change. (aic-firewall, validate.mjs)

- **A stability contract tells tools what stays the same across releases.**
  It lists the stable commands, flags, exit codes, JSON ids, control files,
  and in-container paths, and the 0.x release and breaking-change policy. A
  test keeps it equal to the code. (docs)

- **A stack reference lists the project-owned files for each stack.** It gives
  copy-ready snippets for Node.js, Python, Go, Rust, Ruby, PHP, Java, and C and
  C++, in a fixed structure that tools can read. The `/aicontainer:setup`
  plugin now reads it. (docs, Claude Code plugin)

### Changed

- **Breaking: a usage error now exits 2, not 1.** An unknown command, flag, or
  argument, or a missing or bad value, gives exit code 2; a refusal or a
  blocker still gives 1. If a script reads exit code 1 as "bad call", read 2
  instead. (aic)

- **Breaking: every command refuses arguments that it does not take.** Before,
  `down`, `upgrade`, `preflight`, `help`, and `shell` ignored them, and
  `aic shell` gave them to the shell; use `aic run CMD ...` to run a command.
  The command of `aic run` must come first and must not start with `-`. (aic)

- **Breaking: `aic up` and `aic rebuild` pass options to `devcontainer up` only
  after `--`, and only the log options.** Other options, such as `--mount`,
  `--remote-env`, or `--override-config`, could weaken the sandbox and are now
  refused. Write `aic up -- --log-level debug` instead of
  `aic up --log-level debug`. (aic)

- **`aic destroy` without `--yes` and a terminal says how to confirm.** It
  still removes nothing and exits 1; the message now says to pass `--yes`.
  (aic)

- **Git in the container now shows shared `.claude/` and `.codex/` files.**
  The global ignore list of the image ignored both directories, so
  `.claude/settings.json`, `.claude/skills/`, `.codex/config.toml`, and the
  agent's changes to them did not show in `git status`. Of the agent files, it
  now ignores only `.claude/settings.local.json`,
  `.claude/agent-memory-local/`, `.claude/worktrees/`, and `CLAUDE.local.md`.
  Review these files before you commit them, or before you run an AI tool on
  the host: they can hold hooks.
  (Dockerfile)

### Fixed

- **`sudo aic-firewall enable` works in the devcontainer again.** It failed
  with "Can't open socket to ipset", because its rules needed `NET_RAW`, which
  the container drops. The rules no longer need it. `enable` also pins each
  allowlist name to its allowed addresses in `/etc/hosts`: a CDN host such as
  `index.crates.io` or `pypi.org` gives other addresses to other resolvers,
  and a later lookup timed out on an address that the rules block.
  (aic-firewall)

- **`firewall-allowlist` refuses the host gateway and the managed services.**
  `host.docker.internal`, other `*.internal` and `localhost` names,
  `socket-proxy`, the other managed service names, and any entry that resolves
  to the host gateway or a managed service now stop the enable. Before, such
  an entry got the all-port allowlist rule. (aic-firewall)

## [0.11.0] - 2026-10-13

### Changed

- **The committed Compose file no longer holds a path hash.** Its top-level
  name is now a fixed line that reads `AIC_PROJECT_NAME` from the gitignored
  `.devcontainer/.env`, so a teammate's `aic sync` does not change it. Run
  `aic sync` one time and commit the result; until then, every start refuses
  the old line. (aic, docker-compose.yml)

- **A direct start refuses `AIC_PROJECT_NAME`, `COMPOSE_ENV_FILES`, and
  `COMPOSE_DISABLE_ENV_FILE` in the environment.** Each one could replace the
  project name that `.devcontainer/.env` holds. A Git-tracked
  `.devcontainer/.env` is now a finding too. (aic)

- **`docker-compose.override.yml` can no longer set the Compose project
  name.** The project name is managed; validation refuses a top-level `name:`
  in the override in any spelling. (aic, validate.mjs)

### Fixed

- **`git push` over HTTPS to GitHub now works with your container `gh` login.**
  The managed Git config now sets the `gh` credential helper for `github.com`
  and `gist.github.com`. Other hosts still get no helper. (post-create.py,
  aic-lock-user-config)

- **Hooks, MCP servers, and `docker exec` now find `node` without a shell.**
  The default Node of fnm (`node`, `npm`, `npx`) is now the last entry on the
  image `PATH`. A shell in the container still uses the `.nvmrc` version
  first. (Dockerfile)

- **`aic validate` passes in CI and in clones at other paths.** It no longer
  needs a sync first, and it does not write `.devcontainer/.env`. (aic)

- **`aic doctor` no longer runs host Git when the Git control paths are
  unsafe.** It ran `git rev-parse` before it checked them, so a planted
  `.git/commondir` made host Git read the config of another directory.
  (aic)

## [0.10.0] - 2026-10-12

### Security

- **Planted Claude rules no longer survive a rebuild.** Each create empties
  `~/.claude/rules/`; a link there or inside it is removed, never followed.
  (post-create.py)

- **Planted Claude MCP servers no longer survive a rebuild.** Each create
  removes MCP servers, MCP approvals, and `env` from Claude's state file and
  keeps onboarding and trust. Auto memory (`MEMORY.md`) is kept by design.
  (post-create.py)

- **`aic-firewall enable` now cuts connections opened before it.** An outbound
  session started earlier to a host off the allowlist kept running. Replies to
  sessions that started from outside still pass. (aic-firewall)

- **Deleting a host overlay file now removes it from the sandbox.** A
  `~/.config/aicontainer/` `rc.zsh`, `p10k.zsh`, or `statusline.*` that you
  delete, empty, or that is rejected no longer stays installed after
  `aic rebuild`. (post-create.py)

- **An override can no longer widen a managed mount.** Validation now compares
  each mount's full spec, so replacing a managed mount without its
  `volume.subpath` (the whole global auth volume) or with other bind options
  needs `aic trust`. (aic)

- **Image builds now fail on a failed or changed download.** Tools are pinned
  by sha256, apt keys by fingerprint, the zsh theme and plugins by upstream
  commit, and Node must be a release signed by a pinned Node releaser key.
  The Claude, Codex, and OpenCode installers still float. (Dockerfile)

- **An agent can no longer plant code in the next human shell.** oh-my-zsh,
  powerlevel10k, the plugins, and fnm are now root-owned, and shell startup
  ignores `~/.bash_aliases`, writable caches, and tools earlier in PATH.
  (Dockerfile, .zshrc)

- **Project code from a cloned repository now needs `aic trust` before it
  runs.** `post-create.project.sh`, `shell-rc.zsh`, `p10k.zsh`, `statusline.*`,
  and VS Code extensions or settings in `devcontainer.json` beyond aic's own ran
  with open network and the tool logins before any prompt. Any edit asks again.
  (aic)

- **Profile-gated Compose services no longer bypass validation.** Validation
  now resolves every Compose profile, so a service hidden behind `profiles:` is
  checked before startup. (aic)

- **`devcontainer.json` now accepts only the keys aic generates.** Keys such
  as `runServices`, which starts extra Compose services, fail validation until
  `aic sync`. (aic)

- **Compose lifecycle hooks now need `aic trust`.** A `post_start`, `pre_stop`,
  or `develop.watch` `exec` hook can run commands as privileged root, on the
  devcontainer or on any added service. (aic)

- **Unreviewed Compose keys now need `aic trust`.** Keys the validator does not
  check, such as `cgroup_parent`, network logging drivers, or reserved
  `devcontainer.*` labels, no longer pass silently. (aic)

- **Project builds on added services now need `aic trust`.** A build tagged like
  the shared aicontainer image is refused, because it would replace the image
  the sandbox helpers and other projects run. (aic)

- **`devcontainer.json` comments can no longer hide keys from validation.** A
  bare carriage return ended a comment for Dev Containers but not for aic; such
  files are now rejected. (aic)

- **A repository-root `.env` can no longer move a project's Compose stack.**
  Dev Containers preferred its `COMPOSE_PROJECT_NAME` (or an exported one) to
  the path-unique name, so checkouts could share containers and session
  volumes. `aic up`/`rebuild`/`shell`/`run` now pass the managed name, and a
  direct VS Code start that would use another name is refused. (aic)

- **The agent can no longer redirect host Git to its own config and hooks.**
  `.git/commondir` and `.git/config.worktree` are now read-only in the
  container, and aic creates them before startup. A planted `commondir` is
  refused. (aic, docker-compose)

- **The agent can no longer replace `.git` from inside the container.**
  Renaming `.git` and creating a new one bypassed the read-only `.git/config`
  and hooks; `.git` is now a mount point that cannot be moved. Review
  `.git/config` and `.git/config.worktree` once in checkouts where an agent
  could have been compromised. (docker-compose)

- **Symlinked `.git` control paths are refused.** A symlinked `.git`,
  `.git/config`, or `.git/hooks` mounted a host file from outside the checkout
  into the container, while validation reported it valid. (aic)

- **One project can no longer plant `gh` or npm settings in another.** `gh` and
  npm config is now per-project; only login tokens are shared, so `gh auth
  login` and `npm login` still work once for all projects. Old shared settings
  (aliases, pager, `registry`, `script-shell`, …) are not carried over.
  (docker-compose, Dockerfile, post-create.py)

- **Planted agent instructions no longer survive a rebuild.** A symlink, hard
  link, or directory at `CLAUDE.md`, `AGENTS.md`, or a tool config file kept a
  previous session's text or stopped setup half-way. Codex
  `AGENTS.override.md` and OpenCode `opencode.jsonc`/`config.json` in the tool
  home are now removed on each create. (post-create.py)

- **VS Code opens a terminal only after container setup is done.** Before,
  an agent could start before the managed instructions and config were reset.
  Run `aic sync` once per project. (devcontainer.json)

### Changed

- **The documentation moved to a `docs/` user guide.** The README is now a
  short overview with a quick start; the full user guide and the contributor
  guide are in `docs/`. (README.md, docs/)

- **Container setup no longer waits for the AI-tool updates one by one.**
  Claude Code, Codex, and OpenCode now update at the same time, after the Git
  identity and settings are installed. (post-create.py)

- **Container starts no longer re-own every file in the session volumes.**
  Only files with the wrong owner change, so a long transcript history no
  longer slows each start. (aic)

- **A validator error is now a clear validation failure.** It used to stop
  `aic` with a bare Node error, and the legacy `check-drift` warning skipped
  it. The validator now ships in the package as `lib/validate.mjs`. (aic)

- **The README says the `.env` hook is best-effort, not a boundary.**
  Obfuscated names, globs, interpreter one-liners, symlinks, and a `Grep`
  `glob` filter get around it; keep secrets out of `/workspace`. (README)

- **The README says the agent can read the sandbox signing key.** Every
  project mounts the same key, so a copy registered on GitHub signs "Verified"
  commits from anywhere. It also covers rotating the key. (README)

- **The README lists what the network allowlist does not stop.** Open DNS,
  uploads to allowed hosts, resolved-once IP addresses, and work done before
  `enable`. (README)

- **The README names host services as reachable by default.** On Docker
  Desktop and OrbStack, `host.docker.internal` reaches services bound to
  `127.0.0.1`; the allowlist leaves only the status-relay port. (README)

- **`aic up` and VS Code starts now require a `.git` directory.** Without
  one, Docker created root-owned placeholder directories in its place. `aic
  init` only warns, so `git init` can follow it. (aic)

- **The README lists what host Git can still run from an agent's changes.**
  Submodules, nested repositories, and hook scripts kept in the repository
  (husky, lefthook, pre-commit) run files the agent can write. (README)

- **Every command that starts or validates a project refuses a remote Docker
  context.** `aic init`, `sync`, and `doctor` already did; `up`, `rebuild`,
  `shell`, `run`, `signing`, `validate`, and VS Code starts printed an error and
  went on. (aic)

- **CI runs one shared smoke suite for both workflows.** `rebuild.yml` and
  `release.yml` now call `smoke.yml`, so a runtime assertion is written
  once instead of twice. (workflows)

- **Build mode gets new managed `post_create_*.py` files after `aic sync`.**
  The container setup code moved from `post-create.py` into modules next to
  it. Do not edit them; the trust digest of an approved project changes once.
  (post-create.py, aic)

### Fixed

- **A `p10k.zsh` overlay no longer shows a `mkdir` error at the first prompt.**
  A `p10k configure` config turns on instant prompt, which needs a writable
  cache. The shell caches stay root-owned, so the managed zsh startup now turns
  instant prompt off. (.zshrc)

- **A project now keeps one identity whatever letter case you type in its path.**
  On macOS, typing `~/projects/app` for the folder `~/Projects/App` gave a
  different project name than VS Code, so validation failed and the session
  history looked gone. An affected project moves its history to the new volume
  once on `aic sync`, and the old stack is stopped. (aic)

- **A too-old Docker Compose now gets a clear upgrade message.** aic needs
  Compose 2.35+; `aic doctor` accepted 2.24+, and validation then failed with
  an `aic sync` hint that could not help. (aic)

- **VS Code Reopen now finds aic behind Volta, asdf, and mise shims.** The
  initializer checked the CLI by reading its file, which a shim hides, so it
  reported a current CLI as too old. Run `aic sync` to get the fix in an
  existing project. (devcontainer.json, aic)

- **Personal `rc.zsh` aliases now win over oh-my-zsh, as documented.** The
  image loaded oh-my-zsh after the personal overlay, so its aliases replaced
  yours. (.zshrc)

- **zsh no longer forces `TERM=xterm`.** It sets `TERM` only when it is
  empty, so a terminal's own value (such as `xterm-256color`) stays. (.zshrc)

- **A build-mode `aic trust` approval no longer depends on the host `TZ`.**
  Approving in a terminal that exports `TZ`, then reopening from a GUI editor
  without it, no longer reports the configuration as untrusted. (aic)

- **VS Code Reopen no longer waits on a trust prompt.** The initializer now
  refuses untrusted configuration and names `aic trust`. Before, it could ask
  for approval on a terminal that nobody saw. (aic)

- **Projects start again on Docker Desktop, Colima, and Rancher Desktop.**
  The managed socket mounts used the context's host path, which a daemon in a
  VM cannot mount. They now mount the VM daemon's `/var/run/docker.sock`
  (rootful Lima too); `aic doctor` and `aic status` show the detected runtime.
  (aic)

- **`DOCKER_HOST` now wins over `DOCKER_CONTEXT`, as in the Docker CLI.**
  Before, aic could inspect one daemon while Compose started the project on
  another. (aic)

- **A package built with npm 12 now runs `aic init` and `aic sync`.** npm 12
  leaves the template `.gitignore` out of the package, which made both commands
  fail. The template now ships it as `gitignore`. (aic, package.json)

- **bash, zsh, and fish completions now offer the same commands and flags.**
  bash now completes `-y` for `aic destroy`, and all three shells use the same
  descriptions. `aic signing` and `aic completion` offer their choices only for
  the first argument. (aic)

- **`aic version` and `aic upgrade` no longer fail offline.** When the update
  check could not reach the npm registry, or the host had neither `curl` nor
  `npm`, `aic version` exited 1, and `aic upgrade` stopped before it upgraded.
  (aic)

- **`aic sync` no longer copies stray files from `template/hooks/`.** In a
  git-checkout install, a test run's `__pycache__` there was copied into the
  project's `.devcontainer/hooks/`. aic now copies only the managed hook files,
  and an extra entry in `.devcontainer/hooks/` fails validation until
  `aic sync`. (aic, Dockerfile)

## [0.9.1] - 2026-10-05

### Changed

- **Install the Claude Code plugin straight from this repository.** The
  marketplace is back at the repo root: `/plugin marketplace add
  stefanoginella/aicontainer`, then `/plugin install aicontainer@aicontainer`.

- **Refreshed bundled tools and base image.** fzf 0.74.4 and delta 0.20.1,
  plus current uv 0.12 and Ubuntu 24.04 base-image digests. (template/Dockerfile)

- **Dev Container CLI dependency updated to 0.89.** The npm package now
  installs `@devcontainers/cli` ^0.89.0. (package.json)

## [0.9.0] - 2026-08-24

### Added

- **Relay Claude and Codex lifecycle status to a host dashboard.** An opt-in,
  metadata-only managed hook posts working/waiting/end events to a fixed local
  endpoint; prompt content, tool inputs, paths, transcripts, and credentials
  never enter the payload. One host marker at
  `~/.config/aicontainer/status-relay` enables it for every project, `aic
  status` shows whether it is applied yet, and the strict firewall opens only
  that host port — silently skipping the rule, never the allowlist, when the
  host publishes no gateway name.

## [0.8.1] - 2026-08-24

### Changed

- **Docker socket proxy updated to v0.5.0.** The digest-pinned
  `tecnativa/docker-socket-proxy` image that fronts the host socket moves to
  v0.5.0 (newer HAProxy base). No change to the endpoint allowlist.

- **Refreshed bundled tools and base image.** uv 0.12 and fzf 0.74.3, plus a
  current Ubuntu 24.04 base-image digest. (template/Dockerfile)

### Fixed

- **Releases are marked "Latest" again on GitHub and GHCR.** The release
  workflow read npm's `latest` dist-tag back seconds after publishing it, and
  npm's CDN-cached read path still reported the previous version — so every
  release since 0.6.0 left the badge and the floating `:latest` alias behind.
  The tag the run published with is now authoritative (`release.yml`).

## [0.8.0] - 2026-07-31

### Added

- **Bring your own Claude Code statusline into the sandbox.** Drop
  `statusline.{sh,mjs,js,py}` in `~/.config/aicontainer/` (all projects) or
  `.devcontainer/` (one project) and `aic rebuild`. The script is installed
  root-owned and run by a fixed managed launcher; your host `statusLine` command
  string is still never seeded. Copied verbatim — keep secrets out of it.

### Changed

- **`aicontainer:setup` now walks you through porting your host config.** The
  skill has a dedicated step covering what is seeded automatically, what is
  deliberately dropped, and how to opt into the shell/prompt/statusline
  overlays — with an assisted, reviewed draft rather than a silent copy.

## [0.7.1] - 2026-07-31

### Fixed

- **The `Dockerfile.project` recipe no longer clobbers the shared base image.**
  Compose names a build's output after the service's `image:`, which the managed
  Compose file resolves to `ghcr.io/stefanoginella/aicontainer:vX.Y.Z` — so the
  documented override now sets a project-specific tag, and says plainly that
  `aic rebuild`, not `aic up`, is what runs the build.

## [0.7.0] - 2026-07-22

### Added

- **Bring your own zsh prompt and aliases into the sandbox.** New opt-in
  project-owned `.devcontainer/shell-rc.zsh` and `p10k.zsh` (or a host
  `~/.config/aicontainer/{rc,p10k}.zsh` seed) are installed root-owned and
  sourced after the managed baseline, so a personal prompt wins while shell
  startup stays root-managed. Copied verbatim — keep secrets out of them.

### Changed

- **The gitconfig installer now covers the personal shell overlay too.** The
  `aic-lock-gitconfig` privileged helper is renamed `aic-lock-user-config` and
  installs a fixed table of root-owned config files (the validated gitconfig
  plus the optional verbatim shell overlay); the sudoers grant is renamed to
  match.

## [0.6.1] - 2026-07-20

### Fixed

- **`aic signing status` no longer reports "unsigned" when a key exists.** The
  host-side probe now keeps `DAC_READ_SEARCH`, so it can read the vscode-owned
  `0700` signing directory instead of always reporting no key; the boot
  "commits unsigned" warning is fixed the same way (aic).

## [0.6.0] - 2026-07-13

### Added

- **Local rootless Docker contexts work without extra flags.** aic discovers
  the selected Unix socket and regenerates a gitignored host-only environment
  file, while remote Docker contexts still fail closed.
- **Host readiness can be checked before startup.** `aic doctor` reports
  prerequisites and project wiring as concise `OK`/`WARN`/`FAIL` results.
- **Project state is visible without mutation.** `aic status` summarizes the
  project identity, modes, image/runtime, credential-bridge health, and
  managed volumes.
- **Resolved validation is available for CI.** `aic validate` applies the full
  gate noninteractively without prompting or recording trust.
- **aic startup validates resolved project config before handoff.** CLI starts
  check managed files plus the fully merged Compose model; the generated VS
  Code initializer repeats the gate before Compose creation.
- **Reviewed host access can be trusted without repository state.** `aic trust`
  records approval for the exact relevant config hash outside the checkout;
  changes automatically invalidate it.
- **Unsafe access can be approved for one run.** `--allow-unsafe` carries an
  exact configuration hash through `up`/`rebuild` without persisting approval;
  unbounded build contexts require this per-run review.
- **Docker inspection is now a separate opt-in mode.** `--docker-read` enables
  host object list/inspect APIs without writes, while `--docker` remains the
  explicit read-write choice and `--no-docker` revokes either.
- **Shell completions cover every aic command.** `aic completion` emits
  ready-to-install Bash, Zsh, or fish completions for commands and flags.

### Changed

- **Docker object access is off by default.** The proxy exposes only ping and
  version until the host user explicitly consents, hiding unrelated container,
  image, network, volume, log, and file metadata.
- **Projects receive path-unique runtime identities.** Compose resources and
  session volumes include a canonical-path hash; existing transcript data is
  migrated automatically without another login.
- **The shared session root has a tool-neutral name.** Container state now lives
  below `~/.aic-sessions`; legacy `.claude-sessions` data is carried forward.
- **Host preferences pass through an isolated sanitizer.** A fixed networkless
  service sees the raw Git/tool files and gives the agent only root-owned,
  allowlisted JSON output.
- **Tool homes are isolated while logins remain reusable.** Credentials sync
  through a fixed networkless helper, while config, instructions, plugins,
  prompt history, and transcripts stay in each project's volume.
- **Git config is installed behind a root boundary.** Only fixed safe host
  preferences survive parsing, and the validated result is created once as
  `root:root 0444` with executable/path-bearing keys refused.
- **Shell startup ignores writable home profiles.** Zsh, Bash, and fish launch
  from root-managed system config, preventing next-session persistence without
  importing host rc code.
- **AI safety policy uses managed system precedence.** Claude, Codex, and
  OpenCode autonomous settings plus the shared guardrail cannot be disabled by
  user-level tool config.
- **Container creation no longer resolves Python dependencies.** Post-create,
  seed sanitization, and credential sync use system Python plus a hash-pinned
  baked TOML writer, improving offline startup and removing a pre-policy fetch.
- **Weekly images refresh their base layers reliably.** Scheduled/manual image
  builds pull current bases and bypass stale caches while pinned release tags
  remain reproducible.
- **Package metadata now names all supported agents.** The npm description and
  keywords include OpenCode.
- **Packed artifacts exclude development debris.** Python caches/bytecode and
  operating-system metadata no longer enter the npm tarball.

### Fixed

- **Codex refresh follows its supported unattended path.** Rebuilds rerun the
  official standalone installer instead of relying on installation-method
  detection that can reject a valid standalone release.
- **Fresh projects initialize isolated customization roots.** Claude and Codex
  skill, command, rule, prompt, and plugin directories exist before first use
  and remain confined to the path-unique project volume.
- **Large changelogs no longer block valid release tags.** The local pre-push
  mirror avoids a `pipefail`/SIGPIPE false negative after finding an early
  matching version section.
- **Compose validation works across supported host versions.** Managed Docker
  socket mounts retain raw interpolation inspection on Compose 2.38.x instead
  of failing before the security gate can evaluate project overrides.
- **Sync does not inherit unconsented Docker access.** Repository-only proxy
  modes reset to `none`; users who need Docker opt in once and record host
  consent explicitly.
- **VS Code selects a compatible host CLI.** Direct editor starts skip old
  aic installs that lack managed initialization, scan every supported
  Node-manager fallback, and print an actionable upgrade command when needed.
- **Same-named checkouts no longer share containers or transcripts.** Legacy
  cleanup requires an exact owned primary, permits only fixed unlabeled
  sidecars, and never removes arbitrary orphans. Transcript import verifies the
  actual session mount and absence of a conflicting owner; ambiguity is
  preserved rather than guessed.
- **Symlinked control paths are rejected.** Host-side init/sync refuses links or
  special files at managed and project-owned control inputs instead of
  following them outside the repository.
- **Managed template replacement is atomic.** Files and hooks are staged beside
  their destination before rename.
- **Mode switches remove stale managed artifacts.** Switching to pull mode
  removes every build-only file so later syncs cannot flip modes accidentally.
- **VS Code settings cannot escape their merge point.** Project settings are
  parsed and re-serialized as strict JSON; invalid input and managed-key
  collisions are warned and skipped.
- **Non-interactive destroy requires explicit confirmation.** `aic destroy`
  now needs `--yes` when no terminal is present instead of treating closed
  input as permission to delete history.
- **Release retries preserve immutable artifacts.** Reruns reuse verified
  version images and matching npm publications, advancing `:latest` only from
  the current npm release to prevent accidental overwrite or rollback.
- **Legacy image recovery cannot widen an unknown artifact.** Unannotated GHCR
  versions require a matching immutable npm tarball and are never promoted to
  `:latest`.

### Security

- **Seeded config no longer carries literal credentials.** Inline provider and
  MCP environment/header secrets are stripped recursively across Claude,
  Codex, and OpenCode.
- **Cross-project prompt persistence is blocked.** Auto-loaded memory, skills,
  commands, rules, prompts, plugins, histories, and transcripts are scoped to
  the path-unique project rather than the reusable credential store.
- **Privileged volume ownership verifies daemon metadata.** The fixed helper
  accepts only canonical mountpoints backed by ordinary option-free Docker
  named volumes and rejects binds, symlinks, nesting, and custom drivers.
- **The runtime drops unnecessary Linux capabilities.** The devcontainer starts
  from `cap_drop: ALL`; `NET_RAW` remains absent and only fixed helper/firewall
  capabilities return.
- **Raw Docker access is hidden from the agent.** The fixed helper socket sits
  behind a root-only directory that `vscode` cannot traverse.
- **The Docker proxy image is digest-pinned.** Its verified multi-architecture
  digest prevents a mutable dependency from replacing the raw-socket holder.
- **Metadata blocking covers IPv4 and IPv6 providers.** Always-on drops include
  IPv4/IPv6 link-local plus AWS and Alibaba metadata endpoints, independent of
  the optional full allowlist.
- **Firewall refreshes stay fail-closed.** IPv4/IPv6 rules are built off-path
  and switched atomically; failed or prohibited DNS resolution leaves the
  active restrictive policy untouched.
- **CI publishing uses narrower credentials.** Checkout credentials are not
  persisted and package-write permission exists only in the publishing job.
- **Registry publication is serialized across workflows.** Release and
  security-refresh GHCR jobs share a non-cancelling lock, closing mutable-tag
  check-then-publish races without changing their workflow cancellation rules.
- **Managed path normalization cannot hide host aliases.** Build contexts,
  workspace/control binds, project volumes, and networks are verified against
  the canonical checkout before installation-specific paths are normalized.
- **Unmanaged Dev Container startup hooks are rejected.** Features and
  lifecycle commands fail validation before aic hands configuration off.
- **Compose startup behavior cannot be replaced silently.** Command,
  entrypoint, healthcheck, and related service changes require review.
- **Managed Python ignores environment module injection.** Post-create,
  sanitization, and credential sync run isolated from `PYTHONPATH`/`PYTHONHOME`.
- **Host variables cannot be forwarded silently.** Active Compose interpolation
  or bare environment/build-arg pass-through requires exact-config trust without
  exposing the resolved value; literals and escaped templates remain prompt-free.
- **Managed startup environment cannot be shadowed silently.** Overrides of
  tool homes, shell/Git startup, loader paths, or the Docker proxy endpoint now
  require explicit review before creation.
- **Validation output cannot inject terminal controls.** Repository-controlled
  names, paths, and values are rendered safely in host-side findings.

## [0.5.0] - 2026-07-06

### Changed

- **Docker socket write access is now off by default.** The bundled
  socket-proxy ships read-only (`POST`/`BUILD` blocked), so an in-container
  agent can no longer `docker run --privileged -v /:/host` to escape or spawn
  firewall-dodging sibling containers. Opt in per project with `aic init
  --docker` (or `aic sync --docker`); `--no-docker` reverts.

### Added

- **Cloud metadata / link-local egress is blocked on every container create.**
  `post-create` drops `169.254.0.0/16` (including the `169.254.169.254` cloud
  metadata endpoint) via `aic-firewall block-metadata`, independent of the
  opt-in allowlist — closing the cloud-credential-theft path by default.
- **`aic up` / `aic rebuild` scan project-owned override files before starting.**
  Flags host-access grants (`privileged`, `cap_add`, host mounts, the Docker
  socket, a non-aicontainer `Dockerfile.project` base) that ride along in an
  untrusted repo; prompts on a TTY. Silence with `AIC_NO_OVERRIDE_SCAN=1`.
- **The devcontainer runs with `pids_limit: 4096`.** A fork-bomb / runaway-agent
  backstop so it can't exhaust host PIDs; raise it (or add `mem_limit` / `cpus`)
  in `docker-compose.override.yml`.
- **`aic preflight` reports the Docker socket state.** The trust-boundary
  summary now shows whether the socket-proxy is read-only or read-write and
  notes the always-on metadata block.

## [0.4.3] - 2026-06-30

### Changed

- **Devcontainer name flipped back to the `<folder>-aicontainer` suffix.** Was
  `aicontainer-<folder>`; leads each label with the project name so it reads
  first in VS Code's remote indicator. Re-derived on every `aic init`/`aic sync`
  and not hand-editable.

## [0.4.2] - 2026-06-09

### Added

- **Starting the container from VS Code now runs the image/CLI drift check too.**
  "Reopen/Rebuild in Container" drives `devcontainer up` directly (never the
  `aic` CLI), so the warning previously only appeared on `aic up`/`shell`/`rebuild`;
  it's now wired into the devcontainer's `initializeCommand` and logged to the
  Dev Containers output channel. Best-effort and never blocks the container from
  starting.

## [0.4.1] - 2026-06-09

### Added

- **`aic up` / `aic shell` / `aic rebuild` warn when the pinned image lags your `aic`.**
  An offline check compares the `:vX.Y.Z` pinned in `docker-compose.yml` against
  the installed CLI and points at `aic sync && aic rebuild` to reconcile; on
  `rebuild` it fires before the pull, so you can abort and re-pin first.
  (Build-mode projects have no pin and are not checked.)
- **`aic version` / `aic upgrade` flag a newer published `aicontainer`.** Queried
  from npm (the upgrade source of truth), cached for 24h, fail-silent, and
  skipped in CI. Silence both notifications with `AIC_NO_UPDATE_CHECK=1`.

## [0.4.0] - 2026-06-09

### Added

- **OpenCode joins Claude Code and Codex as a first-class tool.** Baked into the
  image and auto-updated on every `aic rebuild`, with persistent login,
  per-project transcripts, and the shared `.env`/`curl|sh` guardrail wired in as
  an OpenCode plugin. Host `~/.config/opencode/opencode.json` provider/model
  definitions are seeded read-only (inline API keys stripped — log in inside with
  `opencode auth login`); it's on by default, or choose it with
  `aic init --with …,opencode`. (aic, template/)

## [0.3.1] - 2026-06-09

### Changed

- **Refreshed bundled tools and base image.** uv 0.11, fzf 0.73.1, and
  git-delta 0.19.2, plus a current Ubuntu 24.04 base-image digest.
  (template/Dockerfile)

## [0.3.0] - 2026-06-03

### Added

- **Per-project VS Code extensions survive `aic sync`.** A project-owned
  `.devcontainer/vscode-extensions` (one `publisher.name` id per line) is merged
  into `customizations.vscode.extensions` on every init/sync; invalid lines are
  warned about and skipped. (aic, template/devcontainer.json)
- **Per-project VS Code settings survive `aic sync`.** A project-owned
  `.devcontainer/vscode-settings.json` object is merged into
  `customizations.vscode.settings`. README adds Python and TypeScript editor +
  agent-LSP recipes. (aic, README.md)
- **`.devcontainer/README.md` explains what to edit and what not to.** Shipped
  into every project (both modes) to steer humans and AI agents away from
  hand-editing the sync-overwritten `devcontainer.json` toward the project-owned
  files. (template/README.md, aic)

## [0.2.3] - 2026-06-03

### Added

- **`post-create.py` warns loudly when no git identity is configured.** The
  sandbox inherits `user.name`/`user.email` from the read-only host
  `~/.gitconfig`; if that was empty/broken at build time, `git commit` failed
  mid-session with a cryptic "Author identity unknown" and couldn't be fixed
  from inside. Container creation now flags it last with the host-side fix.
  (post-create.py)

## [0.2.2] - 2026-06-01

### Added

- **Agents are told the read-only git internals are by design.** `post-create.py`
  writes a managed note into `~/.claude/CLAUDE.md` and `~/.codex/AGENTS.md` so a
  tool stops burning tokens "fixing" the expected `git config … Device or resource
  busy` failure (and blocked `.git/hooks` installs). (post-create.py)

## [0.2.1] - 2026-06-01

### Changed

- **`aic rebuild` now refreshes Claude Code and Codex to the latest release.** The
  two CLIs self-update on every container create (both pull and build mode) via
  `post-create.py`; the pinned image only fixes the baseline. Fail-soft when
  offline; set `AIC_FREEZE_TOOLS=1` to keep the baked versions. (post-create.py)
- **Codex now installs via OpenAI's official standalone installer, not npm.**
  Mirrors Claude's native installer and enables `codex update`. Codex is no longer
  subject to the `NPM_CONFIG_MIN_RELEASE_AGE` npm quarantine (still in force for
  npx-based MCPs). (Dockerfile)

## [0.2.0] - 2026-05-31

### Added

- **`aic signing` sets up commit signing inside the sandbox.** Your host's
  signing key is never forwarded, so `aic signing auto` mints a sandbox-only
  SSH signing key (`--register` adds its pubkey to GitHub via `gh`), `byok`
  installs one you provide, and `disable` turns signing off. The choice persists
  in the `aic-auth-global` volume and applies on the next `aic rebuild`.

### Fixed

- **A signing host no longer hits failing commits inside the sandbox.** When the
  host signs commits but no sandbox key is configured, signing is turned off
  in-container with a notice — so `git commit` doesn't die with "Couldn't find
  key in agent"; run `aic signing` to enable real signing instead.

## [0.1.4] - 2026-05-30

### Fixed

- **`post-create.project.sh` no longer inherits a leaked `VIRTUAL_ENV`.** The
  env `uv run` activates for post-create itself (and its `PATH` entry) is
  stripped before the project hook runs, ending the `uv sync`/`uv run` mismatch
  warning.

## [0.1.3] - 2026-05-27

### Changed

- **`aic sync` now offers to fix a stale `Dockerfile.project` base
  interactively.** The drift warning prints in yellow and, on a TTY, prompts
  `[Y/n]` to bump the `FROM` tag in place; declining or running
  non-interactively leaves the file untouched and points at `aic sync
  --bump-base`.

## [0.1.2] - 2026-05-27

### Security

- **PreToolUse hook now also guards the `Grep` and `Glob` tools.** A `Grep` with
  `output_mode=content` aimed at `.env` could previously dump the file without
  the `.env` block firing, since the hook wasn't invoked for those tools.
- **`.env`-read detection in Bash now handles quotes and globs.** Treating quote
  and glob characters as filename boundaries closes bypasses like `cat ".env"`,
  `cat .env*`, and `cat *.env`.
- **`curl|sh` detection now catches wrappers, extra pipes, and substitutions.**
  It covers interposed wrappers (`| sudo bash`, `| xargs`), intermediate pipes
  (`| tee … | sh`), more shells (`dash`, `ash`, `ksh`), and command/process
  substitution (`bash -c "$(curl …)"`, `. <(curl …)`).
- **Login-shell rc files are now root-locked.** `~/.zshrc`, `~/.bashrc`, and the
  fish config shipped writable by `vscode`, letting a tool session plant a
  payload that runs on the next `aic shell`. They're now locked to `root:root
  0444` (their `.local` includes stay user-writable); pick up the change with
  `aic sync`, then rebuild.
- **The PreToolUse guardrail now actually runs for Codex.** It was wired in
  `~/.codex/config.toml` with the wrong schema and as a non-managed hook (left
  untrusted, skipped in autonomous mode); it's now a managed hook in
  `/etc/codex/requirements.toml` matching `Bash`, so the `.env`-read and
  `curl|sh` checks apply to Codex too.

### Changed

- **PreToolUse hook parses its event JSON in a single `jq` pass.** Replaces 2–3
  `jq` forks plus a `basename` fork on every tool call; no behavior change, with
  NUL-separated fields preserving multi-line command text.

### Fixed

- **`aic down`, `aic destroy`, and `aic preflight` now target the right Compose
  project.** `project_name()` produced `<folder>_` instead of the
  `<folder>_devcontainer` stack that `devcontainer up` creates, so `aic down`
  left the container running and `aic destroy` reported success while leaving it
  (and its transcript volume) intact.
- **`rebuild.yml` no longer skips compose-template changes.** Its `paths:`
  filter referenced a nonexistent `template/docker-compose.yml`, so edits to
  `docker-compose.{pull,build}.yml` never triggered the rebuild or PR smoke
  tests; it now globs `template/**`.
- **`sudo aic-firewall enable` no longer drops the firewall open while
  re-applying.** It used to flush rules to `policy ACCEPT` and re-resolve the
  allowlist wide-open (a transient 0-IP resolution left it fully open); it now
  resolves into a staging ipset and swaps it in without ever setting `policy
  ACCEPT`, so re-enabling can only strengthen, never weaken.

## [0.1.1] - 2026-05-26

### Fixed

- **No more spurious Compose volume warnings with multiple projects on one
  host.** The two host-global volumes are now declared `external: true` so
  Compose adopts them by name instead of claiming per-project ownership, and
  `initializeCommand` creates `aic-shell-history` (external volumes aren't
  auto-created). Existing volumes and their contents are reused — run `aic sync`
  to pick up the change.

## [0.1.0] - 2026-05-26

### Added

- **`aic preflight`: prints the project's trust boundary in one screen.** Shows
  what the agent can read (RW/RO mounts), what's blocked (`.env`, host
  credentials, SSH), where transcripts persist, and whether outbound network is
  open or firewalled (live-detected when running). The same read-only summary
  now prints at the end of `aic up` with a loud "full outbound by default"
  warning.

### Changed

- **`aic destroy` now confirms before deleting.** It prints the per-project
  session volume and its on-disk size, notes the removal is irreversible (`aic
  down` keeps history), and prompts `[y/N]`. Non-interactive callers still
  proceed; `--yes` / `-y` skips the prompt.
- **README: clearer boundary and session-survival docs.** Adds a "What crosses
  the boundary" at-a-glance table, an explicit session-survival guarantee in
  "Multi-project model", and a FAQ on how the sandbox relates to Claude Code's
  auto mode.

## [0.0.11] - 2026-05-25

### Changed

- **Devcontainer name flipped to the `aicontainer-<folder>` prefix.** Was
  `<folder>-aicontainer`; the prefix sorts all aicontainer devcontainers
  together in VS Code's remote indicator. Re-derived on every `aic init`/`aic
  sync` and not hand-editable.

## [0.0.10] - 2026-05-25

### Changed

- **README: explain Codex approval / `bwrap` prompts in the VS Code extension.**
  Two causes — the sidebar's built-in *Full access* preset (fix: pick **Custom
  (config.toml)**) and an upstream bug where review mode / sub-agents fall back
  to `workspace-write`
  ([openai/codex#15305](https://github.com/openai/codex/issues/15305)) — both
  safe to allow. Also warns against "fixing" bwrap by granting `SYS_ADMIN` /
  userns.

### Fixed

- **Claude `/resume` and Codex history now persist in every project, not just
  the first.** Session symlinks in the shared `aic-auth-global` volume pointed
  into a per-project target that `link()` failed to create after the first
  project, leaving a dangling symlink and unwritten transcripts. `link()` now
  creates the target whenever it's missing, healing existing containers on the
  next `aic rebuild`.
- **Claude's prompt history (up-arrow recall) is now scoped per project.** It
  lived in the shared `aic-auth-global` volume, and since every container's cwd
  is `/workspace`, recall bled across all aicontainer projects; it's now
  symlinked into the per-project `aic-sessions` volume.

## [0.0.9] - 2026-05-25

### Added

- **`aic sync --bump-base`: re-pin a stale `Dockerfile.project` base tag.** When
  `Dockerfile.project` pins an explicit `FROM …:vX.Y.Z`, it rewrites the tag to
  the installed aic version; plain `aic sync` now warns on the drift. Catches a
  `docker-compose.override.yml` `build:` block silently running a stale base
  after `npm update -g aicontainer`.

### Fixed

- **semgrep's login token now persists across rebuilds.** Pointing semgrep at
  `~/.config/aic-auth/semgrep/settings.yml` via `SEMGREP_SETTINGS_FILE` replaces
  a leaf-file symlink that semgrep's atomic-rename writes clobbered, which had
  left the token on the throwaway container rootfs.

## [0.0.8] - 2026-05-25

### Added

- **Project-owned `post-create.project.sh` hook.** Drop a script at
  `.devcontainer/post-create.project.sh` to run your own steps (`lefthook
  install`, `npm ci`, …) on every container creation. Runs last as `vscode` in
  `/workspace`, is opt-in by presence, survives `aic sync`, and a non-zero exit
  is logged without failing creation.

### Changed

- **Devcontainer named `<folder>-aicontainer` instead of static `aicontainer`.**
  Each project gets a distinct label in VS Code's remote indicator, re-derived
  on every run and not hand-editable.

### Fixed

- **`aic sync` now exits `0` on success.** It previously returned its last
  check's status, exiting `1` when a project had no
  `docker-compose.override.yml` despite a clean sync.

## [0.0.7] - 2026-05-25

### Added

- **Project-owned `chown-paths` for named-volume ownership.** List mountpoints
  (one per line) in `.devcontainer/chown-paths` to have them re-owned to
  `vscode` on creation, fixing the `root:root` named-volume problem. Read-only
  inside the container and survives `aic sync`.

### Changed

- **CI: bump GitHub Actions to Node 24 majors.**

## [0.0.6] - 2026-05-25

### Added

- **Auto-wire `docker-compose.override.yml` into `dockerComposeFile`.** The
  sync-safe home for per-project env, mounts, and `extra_hosts`, opt-in by
  presence and surviving `aic sync`.
- **README: Playwright recipe for browser tests and automation.**

## [0.0.5] - 2026-05-22

### Added

- **`aic version` (also `--version`, `-v`).**

### Fixed

- **Bundled image bumped to v0.0.4; `NPM_CONFIG_MIN_RELEASE_AGE` set to 1 day.**

## [0.0.4] - 2026-05-22

### Added

- **Dogfood `.devcontainer/` at the repo root.** aicontainer is now developed
  inside aicontainer.

### Changed

- **Reduce `NPM_CONFIG_MIN_RELEASE_AGE` from 1440 to 1 day** so npx-based MCPs
  stay installable inside the container.
- **CI: run the release workflow on Node 24** and drop the npm upgrade step.
- **README: refresh badges** — add npm/release, make the license badge dynamic,
  drop the downloads badge.

## [0.0.3] - 2026-05-22

### Changed

- **CI publishes to npm via Trusted Publishers (OIDC).** No `NPM_TOKEN` secret
  needed.

## [0.0.2] - 2026-05-22

### Changed

- **CI: publish to npm via OIDC Trusted Publishers**, dropping `NODE_AUTH_TOKEN`.

## [0.0.1] - 2026-05-22

### Added

- **Initial release: a sandboxed devcontainer for Claude Code and Codex.** Runs
  them in bypass / auto-approve mode.

[Unreleased]: https://github.com/stefanoginella/aicontainer/compare/v0.17.0...HEAD
[0.17.0]: https://github.com/stefanoginella/aicontainer/compare/v0.16.3...v0.17.0
[0.16.3]: https://github.com/stefanoginella/aicontainer/compare/v0.16.2...v0.16.3
[0.16.2]: https://github.com/stefanoginella/aicontainer/compare/v0.16.1...v0.16.2
[0.16.1]: https://github.com/stefanoginella/aicontainer/compare/v0.16.0...v0.16.1
[0.16.0]: https://github.com/stefanoginella/aicontainer/compare/v0.15.0...v0.16.0
[0.15.0]: https://github.com/stefanoginella/aicontainer/compare/v0.14.3...v0.15.0
[0.14.3]: https://github.com/stefanoginella/aicontainer/compare/v0.14.2...v0.14.3
[0.14.2]: https://github.com/stefanoginella/aicontainer/compare/v0.14.1...v0.14.2
[0.14.1]: https://github.com/stefanoginella/aicontainer/compare/v0.14.0...v0.14.1
[0.14.0]: https://github.com/stefanoginella/aicontainer/compare/v0.13.0...v0.14.0
[0.13.0]: https://github.com/stefanoginella/aicontainer/compare/v0.12.1...v0.13.0
[0.12.1]: https://github.com/stefanoginella/aicontainer/compare/v0.12.0...v0.12.1
[0.12.0]: https://github.com/stefanoginella/aicontainer/compare/v0.11.0...v0.12.0
[0.11.0]: https://github.com/stefanoginella/aicontainer/compare/v0.10.0...v0.11.0
[0.10.0]: https://github.com/stefanoginella/aicontainer/compare/v0.9.1...v0.10.0
[0.9.1]: https://github.com/stefanoginella/aicontainer/compare/v0.9.0...v0.9.1
[0.9.0]: https://github.com/stefanoginella/aicontainer/compare/v0.8.1...v0.9.0
[0.8.1]: https://github.com/stefanoginella/aicontainer/compare/v0.8.0...v0.8.1
[0.8.0]: https://github.com/stefanoginella/aicontainer/compare/v0.7.1...v0.8.0
[0.7.1]: https://github.com/stefanoginella/aicontainer/compare/v0.7.0...v0.7.1
[0.7.0]: https://github.com/stefanoginella/aicontainer/compare/v0.6.1...v0.7.0
[0.6.1]: https://github.com/stefanoginella/aicontainer/compare/v0.6.0...v0.6.1
[0.6.0]: https://github.com/stefanoginella/aicontainer/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/stefanoginella/aicontainer/compare/v0.4.3...v0.5.0
[0.4.3]: https://github.com/stefanoginella/aicontainer/compare/v0.4.2...v0.4.3
[0.4.2]: https://github.com/stefanoginella/aicontainer/compare/v0.4.1...v0.4.2
[0.4.1]: https://github.com/stefanoginella/aicontainer/compare/v0.4.0...v0.4.1
[0.4.0]: https://github.com/stefanoginella/aicontainer/compare/v0.3.1...v0.4.0
[0.3.1]: https://github.com/stefanoginella/aicontainer/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/stefanoginella/aicontainer/compare/v0.2.3...v0.3.0
[0.2.3]: https://github.com/stefanoginella/aicontainer/compare/v0.2.2...v0.2.3
[0.2.2]: https://github.com/stefanoginella/aicontainer/compare/v0.2.1...v0.2.2
[0.2.1]: https://github.com/stefanoginella/aicontainer/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/stefanoginella/aicontainer/compare/v0.1.4...v0.2.0
[0.1.4]: https://github.com/stefanoginella/aicontainer/compare/v0.1.3...v0.1.4
[0.1.3]: https://github.com/stefanoginella/aicontainer/compare/v0.1.2...v0.1.3
[0.1.2]: https://github.com/stefanoginella/aicontainer/compare/v0.1.1...v0.1.2
[0.1.1]: https://github.com/stefanoginella/aicontainer/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/stefanoginella/aicontainer/compare/v0.0.11...v0.1.0
[0.0.11]: https://github.com/stefanoginella/aicontainer/compare/v0.0.10...v0.0.11
[0.0.10]: https://github.com/stefanoginella/aicontainer/compare/v0.0.9...v0.0.10
[0.0.9]: https://github.com/stefanoginella/aicontainer/compare/v0.0.8...v0.0.9
[0.0.8]: https://github.com/stefanoginella/aicontainer/compare/v0.0.7...v0.0.8
[0.0.7]: https://github.com/stefanoginella/aicontainer/compare/v0.0.6...v0.0.7
[0.0.6]: https://github.com/stefanoginella/aicontainer/compare/v0.0.5...v0.0.6
[0.0.5]: https://github.com/stefanoginella/aicontainer/compare/v0.0.4...v0.0.5
[0.0.4]: https://github.com/stefanoginella/aicontainer/compare/v0.0.3...v0.0.4
[0.0.3]: https://github.com/stefanoginella/aicontainer/compare/v0.0.2...v0.0.3
[0.0.2]: https://github.com/stefanoginella/aicontainer/compare/v0.0.1...v0.0.2
[0.0.1]: https://github.com/stefanoginella/aicontainer/releases/tag/v0.0.1
