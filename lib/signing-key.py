"""Update the sandbox-only signing key. The host CLI sends this code to the
system Python inside the running devcontainer. Private key input stays on stdin.
"""

import fcntl
import os
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path


def update(directory: Path, action: str) -> None:
    os.umask(0o077)
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Every project mounts the same directory. Lock its inode, so two projects
    # cannot generate competing identities or interleave imports and mode changes.
    lock = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with tempfile.TemporaryDirectory(prefix=".aic-signing-", dir=directory) as tmp:
            install(directory, Path(tmp), action)
    finally:
        os.close(lock)


def install(directory: Path, stage: Path, action: str) -> None:
    key = directory / "id_ed25519"
    public = directory / "id_ed25519.pub"
    mode = directory / "mode"
    # Check every destination before replacing the first one.
    targets = (mode,) if action in ("byok", "disabled") else (key, public, mode)
    for target in targets:
        try:
            info = target.lstat()
        except FileNotFoundError:
            continue
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError(f"expected a regular file with one link at {target.name}")

    staged_mode = stage / "mode"
    staged_mode.write_text("byok" if action == "import" else action)
    if action in ("byok", "disabled"):
        staged_mode.replace(mode)
        return

    staged_key = stage / "id_ed25519"
    source = staged_key
    if action == "import":
        with staged_key.open("xb") as out:
            shutil.copyfileobj(sys.stdin.buffer, out)
    elif key.exists():
        key.chmod(0o600)
        source = key
    elif public.exists():
        raise ValueError("the public key has no private key; restore the private key or rotate the pair")
    else:
        subprocess.run(["/usr/bin/ssh-keygen", "-q", "-t", "ed25519", "-N", "",
                        "-C", "aicontainer sandbox signing key", "-f", str(staged_key)],
                       check=True, stdin=subprocess.DEVNULL)

    # The private key is authoritative, including for keys from older releases.
    # An empty passphrase makes encrypted input fail without asking on the TTY.
    result = subprocess.run(["/usr/bin/ssh-keygen", "-y", "-P", "", "-f", str(source)],
                            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)
    if result.returncode or not result.stdout.strip():
        raise ValueError("invalid or encrypted private signing key; supply a valid key with 'aic signing byok'")
    staged_public = stage / "id_ed25519.pub"
    staged_public.write_bytes(result.stdout)
    if action == "import":
        fingerprint = subprocess.check_output(["/usr/bin/ssh-keygen", "-lf", str(staged_public)])
    if source == staged_key:
        # Each rename is atomic. An interruption between renames can leave
        # a missing public file; auto can always derive it from the complete
        # private key. Never leave a public file pointing at the old identity.
        public.unlink(missing_ok=True)
        staged_key.replace(key)
    staged_public.replace(public)
    staged_mode.replace(mode)
    if action == "auto":
        sys.stdout.buffer.write(result.stdout)
    else:
        sys.stderr.buffer.write(fingerprint)


if __name__ == "__main__":
    if sys.argv[1:] not in (["auto"], ["import"], ["byok"], ["disabled"]):
        raise SystemExit("invalid signing action")
    try:
        update(Path.home() / ".config/aic-auth/signing", sys.argv[1])
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"aic: {error}") from None
