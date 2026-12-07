## What and why

<!-- What does this change, and why? Link the issue: "Closes #123". -->

## Checklist

<!-- Rules: CONTRIBUTING.md and AGENTS.md. Remove the lines that do not apply. -->

- [ ] The title is a Conventional Commit (`fix(scope): ...`). It becomes the squash commit.
- [ ] I read the contributor guide page for each area that I changed.
- [ ] Tests: I added or extended a test. I did not weaken a test in `tests/` or `smoke.yml`.
- [ ] `CHANGELOG.md` has a bullet under `## [Unreleased]` for a user-facing change.
- [ ] `docs/user/` is up to date for a change that users can see.
- [ ] `docs/user/stability.md` is up to date for a change to a command, flag, exit code, `--json` member, control file, in-container path, or public variable.
- [ ] I changed `template/`, not `.devcontainer/`.

## Security

<!-- Does this change a file in the security review list of AGENTS.md, or give the agent more access to the host, the network, or Docker? If yes, say what and why. -->
