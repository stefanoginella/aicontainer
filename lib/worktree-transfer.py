"""Run in a disposable, offline container. Only the reader sees task storage."""
import os
from pathlib import Path
import re
import subprocess
import sys

LIMIT = 64 * 1024 * 1024
ENV = dict(HOME="/nonexistent", PATH="/usr/bin:/bin", GIT_CONFIG_GLOBAL="/dev/null",
           GIT_CONFIG_NOSYSTEM="1", GIT_NO_REPLACE_OBJECTS="1", GIT_NO_LAZY_FETCH="1",
           GIT_TERMINAL_PROMPT="0", GIT_ALLOW_PROTOCOL="", GIT_OPTIONAL_LOCKS="0", LC_ALL="C")


def require(ok):
    if not ok:
        raise ValueError("invalid or incomplete worktree transfer")


def git(*args, data=None):
    return subprocess.run(["/usr/bin/git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false",
                           "-c", "gc.auto=0", "-c", "maintenance.auto=false", *args], check=True,
                          input=data, env=ENV, stdout=subprocess.PIPE).stdout


def reader(name):
    os.chdir("/worktrees/repo.git")
    ref = "refs/heads/task/" + name
    tip = git("show-ref", "--hash", "--verify", ref).strip()
    bundle = git("bundle", "create", "--version=2", "-", ref)
    require(bundle.startswith(b"# v2 git bundle\n" + tip + b" " + ref.encode() + b"\n\nPACK"))
    require(tip == git("show-ref", "--hash", "--verify", ref).strip())
    sys.stdout.buffer.write(bundle)


def show(data):
    # Quote all controls, non-ASCII bytes and backslashes, including commit text.
    for line in data.split(b"\n"):
        print("    " + ascii(line)[2:-1])


def changes(parent, commit):
    options = ["diff", "--no-ext-diff", "--no-textconv", "--no-renames",
               "--ignore-submodules=none", "--no-color", parent, commit]
    stats = git(*options, "--numstat", "-z", "--")
    paths = set()
    for entry in stats.split(b"\0"):
        if not entry:
            continue
        added, _, path = entry.split(b"\t", 2)
        paths.add(path)
        # Any path can contain executable input, including a file without a suffix.
        show((b"BINARY " if added == b"-" else b"") + b"Check for executable code: " + path)
    show(git(*options, "--patch", "--summary", "--full-index", "--"))
    return paths


def review(base, tip):
    print(f"Base {base}\nTip {tip}")
    incoming = git("rev-list", "--topo-order", "--reverse", base + ".." + tip).decode().splitlines()
    changed = set()
    repeated = set()
    for commit in incoming:
        print("Commit", commit)
        show(git("cat-file", "commit", commit))
        parents = git("rev-parse", commit + "^@").decode().splitlines()
        require(parents)
        for parent in parents:
            print("Compared with parent", parent)
            paths = changes(parent, commit)
            repeated.update(paths & changed)
            changed.update(paths)
    print("Final diff", base, tip)
    final = changes(base, tip)
    for path in sorted(changed - final):
        show(b"INTERMEDIATE ONLY (removed or reverted): " + path)
    for path in sorted(repeated & final):
        show(b"CHECK INTERMEDIATE VERSIONS: " + path)
    print("End of review", tip)


def verify(mode, base):
    bundle = sys.stdin.buffer.read(LIMIT + 1)
    require(len(bundle) <= LIMIT)
    header, pack = bundle.split(b"\n\n", 1)
    match = re.fullmatch(rb"# v2 git bundle\n([a-f0-9]{40}) refs/heads/task/[A-Za-z0-9][A-Za-z0-9_-]{0,63}", header)
    require(match and pack.startswith(b"PACK"))
    tip = match[1].decode()
    os.mkdir("verify", 0o700)
    os.chdir("verify")
    git("init", "--bare", "--template=", "-q", ".")
    Path("task.bundle").write_bytes(bundle)
    git("bundle", "verify", "task.bundle")
    indexed = git("index-pack", "--strict", "--stdin", data=pack)
    require(re.fullmatch(rb"pack\t[0-9a-f]{40}\n", indexed))
    require(git("cat-file", "-t", tip) == b"commit\n" and git("cat-file", "-t", base) == b"commit\n")
    git("fsck", "--full", "--strict", "--no-reflogs", tip)
    git("merge-base", "--is-ancestor", base, tip)
    require(not git("rev-list", "--max-parents=0", base + ".." + tip))
    if mode == "review":
        review(base, tip)
    elif mode == "transfer":
        # Repack reachable objects only. Never copy the reader's pack to the host.
        sys.stdout.buffer.write(git("pack-objects", "--stdout", "--revs", "--no-reuse-object",
                                    data=f"{tip}\n^{base}\n".encode()))


if __name__ == "__main__":
    action, arg = sys.argv[1:]
    if action == "read":
        reader(arg)
    else:
        verify(action, arg)
