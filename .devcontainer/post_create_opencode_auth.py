"""Project-only OpenCode 2 adapter for the existing auth.json credential bridge.

OpenCode itself owns the SQLite schema and migrates the project's sessions.
Use its credential API over authenticated loopback as the project user.
Only the networkless auth-sync service sees the global credential store.
"""

import base64
import fcntl
import http.client
import json
import os
import re
import secrets
import signal
import select
import socket
import stat
import subprocess
import tempfile
import time
from pathlib import Path

from .post_create_auth_sync import (
    AUTH_SYNC_MAX_BYTES, OPENCODE_PENDING, OPENCODE_RECEIPT,
    _atomic_write_credential,
    _delete_credential,
    _open_auth_directory,
    _read_credential,
    auth_sync_log,
)
from .post_create_auth_logins import OPENCODE_PROVIDER as PROVIDER, opencode_value as transfer_value, member_digest
from .post_create_common import ENABLED_TOOLS, OPENCODE_DATA_DIR, SESSIONS

AUTH_FILE = "auth.json"
TRACKED_FILE = ".aic-v2-shared-state.json"
CREDENTIAL = re.compile(r"cred_[A-Za-z0-9]{1,128}", re.ASCII)


def legacy_value(value: dict) -> dict:
    if value["type"] == "key":
        return {"type": "api", "key": value["key"]}
    result = {key: value[key] for key in ("type", "refresh", "access", "expires", "methodID")}
    result.update(value.get("metadata", {}))
    return result


class CredentialAPI:
    def __init__(self, port: int, password: str):
        self.port = port
        self.authorization = "Basic " + base64.b64encode(("opencode:" + password).encode()).decode()

    def request(self, method: str, path: str, data: dict | None = None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.request(method, "/api/credential" + path, json.dumps(data) if data else None,
                         {"Authorization": self.authorization, "Content-Type": "application/json"})
            response = conn.getresponse()
            if not 200 <= response.status < 300:
                # Server errors can contain credential values. Never log the body.
                raise RuntimeError(f"OpenCode credential API returned HTTP {response.status}")
            raw = response.read(AUTH_SYNC_MAX_BYTES + 1)
            if len(raw) > AUTH_SYNC_MAX_BYTES:
                raise ValueError("oversized OpenCode credential API response")
            return json.loads(raw)["data"] if raw else None
        finally:
            conn.close()

    def accounts(self) -> dict:
        items = self.request("GET", "")
        if not isinstance(items, list):
            raise ValueError("unexpected credential response")
        result = {}
        for item in items:
            provider, cid = item["integrationID"], item["id"]
            if (isinstance(provider, str) and PROVIDER.fullmatch(provider) and not provider.startswith("mcp_")
                    and isinstance(cid, str) and CREDENTIAL.fullmatch(cid)):
                result.setdefault(provider, {})[cid] = item
        return result

    def apply(self, provider: str, value: dict | None, accounts: dict, tracked: str | None):
        """Reuse matching accounts. Retire only the account previously shared."""
        selected = None
        if value is not None:
            for cid, item in accounts.items():
                if transfer_value(item["value"], legacy=False) == value:
                    selected = cid
                    if item["active"]:
                        break
            if selected is None:
                created = self.request("POST", "", {"integrationID": provider, "value": value,
                                                   "label": "aicontainer", "activate": True})
                selected = created["id"]
                if not isinstance(selected, str) or not CREDENTIAL.fullmatch(selected):
                    raise ValueError("unexpected credential identifier")
            elif not accounts[selected]["active"]:
                self.request("POST", f"/{selected}/activate")
        if tracked and tracked != selected and tracked in accounts:
            self.request("DELETE", f"/{tracked}")
        return selected


def _read_object(fd: int, name: str) -> dict:
    state = _read_credential(fd, name, "project OpenCode " + name)
    if state.kind == "absent":
        return {}
    if state.kind != "valid":
        raise ValueError("invalid project OpenCode credential file")
    return json.loads(state.payload)


def _active(accounts: dict) -> dict:
    active = {}
    for provider, records in accounts.items():
        for cid, item in records.items():
            if item["active"]:
                active[provider] = (cid, transfer_value(item["value"], legacy=False))
    return active


def reconcile(fd: int, api: CredentialAPI, previous):
    # The other owner of auth.json is the networkless global bridge. Serialize
    # our read/merge/rename with its updates via the mounted directory inode.
    fcntl.flock(fd, fcntl.LOCK_EX)
    try:
        document = _read_object(fd, AUTH_FILE)
        original = document.copy()
        shared = {key: transfer_value(val, legacy=True) for key, val in document.items()
                  if PROVIDER.fullmatch(key) and not key.startswith("mcp_")}
        accounts = api.accounts()
        active = _active(accounts)
        # Persist hashes of both sides. A TUI login/logout or OAuth rotation
        # may commit in SQLite just before Docker stops, between two polls.
        # On return, publish that change only if the shared side did not change.
        baseline = _read_object(fd, TRACKED_FILE) if previous is None else previous
        tracked = baseline.get("tracked", {}).copy()
        last_shared = baseline.get("shared", {})
        last_active = baseline.get("active", {})
        receipt = _read_object(fd, OPENCODE_RECEIPT)
        if not isinstance(receipt.get("global"), list) or len(receipt["global"]) != 2:
            raise ValueError("waiting for OpenCode credential bridge acknowledgement")
        new_logout = receipt["global"][0] == "logout" and receipt["global"] != baseline.get("global")
        if not all(PROVIDER.fullmatch(key) and isinstance(cid, str) and CREDENTIAL.fullmatch(cid)
                   for key, cid in tracked.items()):
            raise ValueError("invalid project OpenCode account tracking file")
        applied = set()
        for provider in sorted(shared.keys() | active.keys() | tracked.keys() | last_shared.keys()):
            remote = shared.get(provider)
            local = active.get(provider)
            if provider in shared and remote is None:
                continue  # V1-only entry: leave it intact and never execute it.
            if not baseline or new_logout or member_digest(remote) != last_shared.get(provider):
                # On restart the global bridge has already reconciled auth.json,
                # including logouts that occurred while this project was down.
                # Never publish stale DB credentials over that decision.
                cid = api.apply(provider, remote, accounts.get(provider, {}), tracked.get(provider))
                applied.add(provider)
                if cid is None:
                    tracked.pop(provider, None)
                else:
                    tracked[provider] = cid
            elif ([local[0], member_digest(local[1])] if local else None) != last_active.get(provider):
                if local and local[1] is not None:
                    document[provider] = legacy_value(local[1])
                    shared[provider] = local[1]
                    tracked[provider] = local[0]
                elif provider in tracked and tracked[provider] not in accounts.get(provider, {}):
                    document.pop(provider, None)
                    shared.pop(provider, None)
                    tracked.pop(provider)
        if document != original:
            payload = json.dumps(document, sort_keys=True).encode()
            if len(payload) > AUTH_SYNC_MAX_BYTES:
                raise ValueError("oversized OpenCode auth.json")
            pending = _read_object(fd, OPENCODE_PENDING)
            changes = pending.get("changes", {})
            for key in original.keys() | document.keys():
                if original.get(key) != document.get(key):
                    before = changes[key][0] if key in changes else member_digest(original.get(key))
                    changes[key] = [before, member_digest(document.get(key))]
            intent = json.dumps({"expected": pending.get("expected", receipt["global"]),
                                 "changes": changes}, sort_keys=True).encode()
            if len(intent) > AUTH_SYNC_MAX_BYTES:
                raise ValueError("oversized OpenCode credential change set")
            _atomic_write_credential(fd, OPENCODE_PENDING, intent)
            if document:
                _atomic_write_credential(fd, AUTH_FILE, payload)
            else:
                _delete_credential(fd, AUTH_FILE, "project OpenCode auth.json")
        # Only re-fetch if a remote update could change the DB, including the
        # active account OpenCode chooses after deleting an account.
        if applied:
            after = _active(api.accounts())
            for provider in applied:
                if provider in after:
                    active[provider] = after[provider]
                else:
                    active.pop(provider, None)
        snapshot = {
            "tracked": tracked,
            "shared": {key: member_digest(value) for key, value in shared.items() if value is not None},
            "active": {key: [cid, member_digest(value)] for key, (cid, value) in active.items()},
            "global": receipt["global"],
        }
        if snapshot != baseline:
            encoded = json.dumps(snapshot, sort_keys=True).encode()
            if len(encoded) > AUTH_SYNC_MAX_BYTES:
                raise ValueError("oversized OpenCode credential checkpoint")
            _atomic_write_credential(fd, TRACKED_FILE, encoded)
        return snapshot
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)


def _binary_version(binary: str) -> tuple:
    info = os.stat(binary)
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def serve(data: Path, control: Path, binary: str, port: int) -> int:
    """Serve local synchronization requests and reconcile changes between calls."""
    fd = _open_auth_directory(data)
    version = _binary_version(binary)
    cookie = ("R " + ":".join(map(str, version)) + "\n").encode()
    try:
        with tempfile.TemporaryDirectory(prefix="aic-opencode-", dir="/tmp") as home:
            # Native V1-to-V2 migration looks for auth and storage under
            # XDG_DATA_HOME/opencode. Keep every configuration and cache path
            # outside the project, including the native server's working dir.
            xdg_data = Path(home, "data")
            xdg_data.mkdir()
            (xdg_data / "opencode").symlink_to(data, target_is_directory=True)
            password = secrets.token_urlsafe(32)
            env = {
                "HOME": home, "PATH": "/usr/bin:/bin", "XDG_CONFIG_HOME": home,
                "XDG_DATA_HOME": str(xdg_data), "XDG_STATE_HOME": home, "XDG_CACHE_HOME": home,
                "OPENCODE_DB": str(data / "opencode.db"), "OPENCODE_DISABLE_PROJECT_CONFIG": "1",
                "OPENCODE_DISABLE_MODELS_FETCH": "1", "OPENCODE_DISABLE_AUTOUPDATE": "1",
                "OPENCODE_SERVER_PASSWORD": password, "OPENCODE_SERVER_USERNAME": "opencode",
            }
            api = CredentialAPI(port, password)
            with subprocess.Popen([binary, "serve", "--hostname", "127.0.0.1", "--port", str(port),
                                   "--log-level", "none"], cwd=home, env=env, stdin=subprocess.DEVNULL,
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) as server, \
                    socket.socket(socket.AF_UNIX) as listener:
                try:
                    previous = None
                    listening = False
                    deadline = time.monotonic() + 120
                    # The singleton lock is held before stale sockets are removed.
                    control.unlink(missing_ok=True)
                    while server.poll() is None and _binary_version(binary) == version:
                        try:
                            if previous is None and not _read_object(fd, OPENCODE_RECEIPT):
                                raise RuntimeError("waiting for the networkless bridge")
                            previous = reconcile(fd, api, previous)
                            if not listening:
                                listener.bind(str(control))
                                listener.listen(16)
                                listening = True
                            deadline = time.monotonic() + 30
                        except (OSError, RuntimeError, ValueError, KeyError, TypeError, http.client.HTTPException):
                            if time.monotonic() >= deadline:
                                raise RuntimeError("OpenCode credential reconciliation failed") from None
                            time.sleep(.2)
                            continue
                        if select.select([listener], [], [], 1)[0]:
                            with listener.accept()[0] as client:
                                try:
                                    # The caller can just have completed a native
                                    # login. Observe its commit before replying.
                                    previous = reconcile(fd, api, previous)
                                    pending = _read_credential(fd, OPENCODE_PENDING, "OpenCode sync intent")
                                    if _binary_version(binary) == version and pending.kind == "absent":
                                        client.sendall(cookie)
                                    else:
                                        client.sendall(b"W\n")
                                except (OSError, RuntimeError, ValueError, KeyError, TypeError, http.client.HTTPException):
                                    pass  # The launcher retries to its deadline.
                    return 0 if _binary_version(binary) != version else 1
                finally:
                    control.unlink(missing_ok=True)
                    server.terminate()
    finally:
        os.close(fd)


def _runtime_directory() -> Path:
    directory = Path("/tmp") / f"aic-opencode-auth-{os.getuid()}"
    directory.mkdir(mode=0o700, exist_ok=True)
    info = directory.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise OSError("unsafe OpenCode adapter runtime directory")
    return directory


def _sync_now(binary: str, directory: Path, command: list[str]) -> None:
    """Reach a live worker for this executable, or start exactly one."""
    control = directory / "control.sock"
    lock = os.open(directory / "worker.lock", os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        info = os.fstat(lock)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_nlink != 1:
            raise OSError("unsafe OpenCode adapter lock")
        deadline = time.monotonic() + 125
        worker = None
        while time.monotonic() < deadline:
            try:
                with socket.socket(socket.AF_UNIX) as conn:
                    conn.settimeout(5)
                    conn.connect(str(control))
                    with conn.makefile("rb") as message:
                        reply = message.readline(160)
                    cookie = ("R " + ":".join(map(str, _binary_version(binary))) + "\n").encode()
                    if reply == cookie:
                        return
            except (FileNotFoundError, ConnectionRefusedError, ConnectionResetError, TimeoutError):
                pass
            if worker is None:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    pass  # Another launcher won startup or the worker is alive.
                else:
                    worker = subprocess.Popen(
                        [*command, str(lock)],
                        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                        cwd="/", start_new_session=True, pass_fds=(lock,),
                    )
            elif worker.poll() is not None:
                raise RuntimeError("OpenCode credential adapter exited")
            time.sleep(.1)
        raise RuntimeError("timed out waiting for OpenCode credentials; check the aic-auth-sync service")
    finally:
        os.close(lock)


def opencode_auth_main(lock_fd: int) -> int:
    from .post_create_common import OPENCODE_BINARY

    def stop(_signum, _frame):
        raise SystemExit(0)

    if os.geteuid() == 0:
        raise RuntimeError("run the OpenCode credential adapter as the project user")
    signal.signal(signal.SIGTERM, stop)
    # Confirm the caller passed the live singleton lock for this container.
    directory = _runtime_directory()
    info = os.fstat(lock_fd)
    if not stat.S_ISREG(info.st_mode) or not os.path.samestat(info, (directory / "worker.lock").lstat()):
        raise RuntimeError("invalid OpenCode adapter lock")
    fcntl.flock(lock_fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    return serve(OPENCODE_DATA_DIR, directory / "control.sock", str(OPENCODE_BINARY), port)


def _command_line(args: list[str]) -> tuple[list[str], set[str]]:
    """Read the command, its first positional, and flags before the literal --."""
    words = []
    flags = set()
    values = {"--log-level", "--completions", "--server", "--prompt", "--session", "-s",
              "--method", "-m"}
    iterator = iter(args)
    for arg in iterator:
        if arg == "--":
            break
        if arg.startswith("-"):
            flag, equals, _ = arg.partition("=")
            flags.add(flag)
            if flag in values and not equals:
                next(iterator, None)
        elif len(words) < 2:
            words.append(arg)
    return words, flags


def _run_auth(command: list[str]) -> int:
    # Preserve the terminal's foreground process group for interactive login.
    # A supervisor can also send a signal to the launcher PID alone.
    child = None
    pending = []

    def forward(signum, _frame):
        if child is None:
            pending.append(signum)
        else:
            child.send_signal(signum)

    saved = {sig: signal.signal(sig, forward) for sig in (signal.SIGINT, signal.SIGHUP, signal.SIGTERM)}
    try:
        with subprocess.Popen(command) as child:
            for sig in pending:
                child.send_signal(sig)
            status = child.wait()
    finally:
        for sig, handler in saved.items():
            signal.signal(sig, handler)
    return status if status >= 0 else 128 - status


def launch_opencode(args: list[str]) -> int:
    from .post_create_common import OPENCODE_BINARY, OPENCODE_RUNTIME_HOME, opencode_update_environment

    binary = str(OPENCODE_BINARY)
    if os.geteuid() == 0:
        raise RuntimeError("run OpenCode as the project user")
    words, flags = _command_line(args)
    if words[:1] in (["upgrade"], ["update"]):
        os.chdir(OPENCODE_RUNTIME_HOME)
        if not flags.intersection(("--method", "-m")):
            end = args.index("--") if "--" in args else len(args)
            args = [*args[:end], "--method", "curl", *args[end:]]
        os.execve(binary, [binary, *args], opencode_update_environment(dict(os.environ)))
    db = os.environ.get("OPENCODE_DB")
    standard_db = "/home/vscode/.local/share/opencode/opencode.db"
    # A command pointed at another database/server owns its own credentials.
    # A standalone image without the project volume has no aic auth bridge.
    managed = ("opencode" in ENABLED_TOOLS and
               (db in (standard_db, str(OPENCODE_DATA_DIR / "opencode.db"))
                or (db is None and os.path.ismount(SESSIONS))))
    informational = flags.intersection(("-h", "--help", "-v", "--version", "--completions"))
    remote = "--server" in flags
    if managed and not informational and not remote:
        runtime = _runtime_directory()
        command = ["/usr/bin/python3", "-I", "/opt/post-create.py", "opencode-auth"]
        _sync_now(binary, runtime, command)
        if len(words) == 2 and words[0] == "auth" and words[1] in ("login", "logout", "import", "switch"):
            rc = _run_auth([binary, *args])
            _sync_now(binary, runtime, command)
            return rc
    os.execv(binary, [binary, *args])
    return 1
