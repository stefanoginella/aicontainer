# Private Git tasks

Use a private worktree to test a commit or run parallel tasks. A worktree
is a separate working folder with its own Git index. Run `aic up` and
`aic shell` as usual. For an existing installation, update aic, run
`aic sync`, review the changes and run `aic rebuild`. Update a project
image based on an older release first.

**Private refers to storage.** Tasks share the container, credentials,
network ports and file permissions. Each agent can edit other tasks and
the host checkout at `/workspace`. See [Security](security.md#threat-model).

## Inside the container

`/usr/local/bin/aic-worktree` prints only the task path on successful
`add` and `resume`. Diagnostics go to standard error. Stop if either
the helper or the directory change fails.

```bash
check=$(aic-worktree add check --detach) || exit 1
(
  cd "$check" || exit 1
  # Install dependencies and run the tests here.
) || exit 1
aic-worktree remove check

fix=$(aic-worktree add fix) || exit 1
cd "$fix" || exit 1
# Edit, test and commit here.
cd /workspace || exit 1
aic-worktree list
aic-worktree remove fix
```

- A new task starts at the latest commit in `/workspace`. Use
  `add fix --from COMMIT_ID` for another full commit ID. Check the ID
  and counts on standard error. Staged, unstaged, untracked and ignored
  files stay in the main checkout. To test local edits, use `/workspace`
  or commit first.
- Omit the name to generate one. Use up to 64 letters, digits, hyphens
  and underscores. Start with a letter or digit.
- The first request creates a bare repository at `/worktrees/repo.git`.
  It stores Git history without a working folder. The helper copies
  history locally. It does not copy remotes, hooks or repository settings.
  Use complete SHA-1 history. Shallow or partial clones, submodules and
  Git Large File Storage content are unsupported.
- Named tasks use `task/NAME` and `refs/aic/bases/NAME`.
  `aic-worktree list` shows the name, base, tip and active path or
  inactive state. `aic-worktree resume fix` returns the active path or
  opens the saved branch at its tip.
- During a rebase, use `aic-worktree list` to find the task. Use
  `aic-worktree resume fix` to return to it. Finish or abort the rebase
  before removal.
- If creation stops after Git creates the task, `list` shows
  `incomplete`. Run `aic-worktree resume fix` to check the Git records
  and restore the missing base marker. This keeps your edits.
- `aic-worktree fetch` copies the current workspace commit to
  `refs/aic/workspace`. It leaves task branches unchanged. Inside a task,
  run `git diff refs/aic/workspace` to compare. Run
  `git merge refs/aic/workspace` only if you intend to merge.
- Use separate ports for parallel tests. Run container setup only on the
  main checkout. `aic run`, signing and project startup still use
  `/workspace`.
- Removal refuses dirty, untracked or locked work. Inspect ignored files
  first. Use `aic-worktree remove fix --discard-ignored` to delete them.
  Save a detached commit with `git branch keep-result` before removal.
  Removal releases a detached name. It keeps a named branch.
- To delete an inactive branch and base, run `aic-worktree drop fix`.
  For unmerged work, check the tip and use
  `aic-worktree drop fix --tip COMMIT_ID`.

Claude Code routes worktree requests through managed create and remove
hooks. This includes `claude --worktree NAME` and isolated subagents.
Claude loads managed hooks only. Check `aic-worktree list` after a
subagent or interrupted session. Cleanup can be skipped. For Codex and
OpenCode, change to the returned directory and start the tool there.
Never retry a failed request in the main checkout.

Do not run plain `git worktree add` from `/workspace`. It creates host
records for paths that may exist only inside the container. The helper
warns about extra records. It never repairs or prunes them.

## Review and import on the host

Confirm the starting commit independently. An agent can edit host branches.
Replace `BASE_ID` and `COMMIT_ID` with full commit IDs.

```bash
aic worktree review fix --base BASE_ID
# Inspect every commit and the final diff. Wait for all tasks to finish.
aic down
aic worktree import COMMIT_ID review/fix
aic up
```

Review reads the volume while the stack runs. It saves a fixed copy of
the branch history outside the project. Check every parent of a merge,
intermediate changes and executable paths. Inspect binary content
separately. Review escapes control characters. Wait for the end of the
report and a successful exit. Review and transfer each have a 64 MiB
limit. The isolated Git processes have 90 seconds per step.

Only the user decides when to stop the stack. Import checks the saved
copy again and creates a new host branch. It leaves the working files,
index, current commit and existing branches in place. It deletes the
review copy after success. Merge separately when ready. If import fails,
check the stack, the base and the destination. Use a conventional host
repository without alternate storage or linked worktrees.
Point `HEAD` directly at a branch or commit. Import refuses an indirect
branch reference.

## Recovery and deletion

The project volume survives `down`, `up` and `rebuild`. It is external
to Compose. Back it up before Docker cleanup. Keep the host records and
review copies under `$XDG_STATE_HOME/aicontainer/worktrees` (by default
`~/.local/state/aicontainer/worktrees`) outside agent mounts. Do not copy
them to a different project. Use the original Docker daemon.

- Use `aic status` or `aic preflight` for the volume name and ID.
  Run `aic worktree list` from any directory to find recorded volumes.
- Keep `.git/hooks/.aic-checkout` in place. It identifies the checkout
  across restarts. If a host command stops unexpectedly, retry it.
  aic checks the process and discards abandoned locks. It never resumes
  a deletion on its own.
- If the checkout moved or changed identity, use
  `aic worktree recover ID`. The recovery shell mounts the verified
  volume read-only at `/worktrees` with no network or host checkout.
  For example, inspect `git --git-dir=repo.git branch`. To save files,
  pipe a command into recovery and redirect its output on the host.
  Treat all output as untrusted.
- If storage was lost, check your backups first. Only
  `aic worktree reset ID` clears the record and reviews for a missing
  volume. It refuses an existing volume. If host records are missing,
  restore them from backup. aic never adopts a volume by name.
- `aic destroy --yes` stops before teardown when task data exists.
  This includes saved history after all task folders are removed.
  Use `aic destroy --discard-worktrees` and confirm only when you want
  to delete all private work and reviews. For scripts, add
  `--discard-worktrees` to `--yes` only for intentional deletion.
  If task data changes during teardown, aic keeps the volume.
  Check the data before you retry.
