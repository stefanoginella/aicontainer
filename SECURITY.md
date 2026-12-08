# Security policy

aicontainer is a sandbox for AI tools that run in bypass / auto-approve mode.
Most of its code is a security boundary. The
[threat model](docs/user/security.md) tells what the sandbox protects and what
it does not protect.

## Supported versions

Only the latest release gets fixes. Before you report, update the CLI and the
image: run `npm update -g aicontainer`, then `aic sync` and `aic rebuild` in
the project ([Updating](docs/user/updating.md#update-aicontainer)). If the
project still uses OpenCode 1, first do the backup steps in
[Upgrade an existing OpenCode 1 project](docs/user/updating.md#upgrade-an-existing-opencode-1-project).

## Report a vulnerability

Report it privately through
[GitHub private vulnerability reporting](https://github.com/stefanoginella/aicontainer/security/advisories/new).
Do not open a public issue, discussion, or pull request for it.

Include:

- the output of `aic version` and `aic doctor`,
- your host OS and container runtime (for example Docker Desktop, OrbStack,
  Colima, or Docker Engine), with its version,
- the steps, or the files of a minimal project, that show the problem.

Leave out real secrets and personal data. An invented value shows the problem
equally well.

This is a personal project. You get an acknowledgment in the advisory within
72 hours. The fix ships in a release with a `### Security` entry in the
[changelog](CHANGELOG.md), and the advisory gives credit to you if you agree.

## Scope

In scope:

- A way for code in the container to get around a protection that the
  threat model lists under "Sandboxed": for example, to write to the host
  outside the project directory, change `.devcontainer/` or the Git control
  files, get Docker access that the project did not opt into, reach the cloud
  metadata address, or keep code that survives a rebuild.
- A repository file that makes `aic` or the generated `initializeCommand` run
  code on the host, or start a container with weaker settings, without a
  finding from `aic validate` or an `aic trust` approval.
- The `aic` CLI and the files that `aic init` and `aic sync` write.
- The image (`template/Dockerfile`), the firewall, the hooks, the seed
  sanitizer, and the privileged helpers.
- The release pipeline: the GHCR images, the npm package, and the GitHub
  workflows that publish them.

Out of scope:

- The items under "Not sandboxed (unless you opt in)" in the threat model,
  and the access that an opt-in grants (for example `aic init --docker`, the
  allowlist turned off, or a project override that you approved).
- Vulnerabilities in Claude Code, Codex, OpenCode, Docker, the Dev Containers
  CLI, or VS Code themselves. Report those to their maintainers.
- A finding that needs root on the host, or write access to this repository.
