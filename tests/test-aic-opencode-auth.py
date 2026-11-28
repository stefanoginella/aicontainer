#!/usr/bin/env python3
"""Host contract tests. Pass --native to require the real OpenCode 2 CLI."""
import contextlib
import concurrent.futures
import fcntl
import importlib
import json
import os
import shutil
import shlex
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
package = types.ModuleType("aic_post_create")
package.__path__ = [str(ROOT / "template" if (ROOT / "template").is_dir() else
                        Path("/opt/aic-post-create/aic_post_create"))]
sys.modules["aic_post_create"] = package
adapter = importlib.import_module("aic_post_create.post_create_opencode_auth")
bridge = importlib.import_module("aic_post_create.post_create_auth_sync")

NATIVE = "--native" in sys.argv
if NATIVE:
    sys.argv.remove("--native")
BINARY = shutil.which("opencode")
SESSION = "ses_ddc17e38effeZxs14hqSHZ0Yet"
TRANSCRIPT = "A synthetic conversation kept across the V2 rebuild."


class AdapterTests(unittest.TestCase):
    def test_transferable_values(self):
        oauth = {"type": "oauth", "access": "fake-access", "refresh": "fake-refresh",
                 "expires": 1835898744189, "methodID": "oauth", "accountId": "fixture"}
        for item in (oauth, {"type": "api", "key": "example"}):
            converted = adapter.transfer_value(item, legacy=True)
            self.assertEqual(adapter.legacy_value(converted), item)
        for item in ({"type": "external", "methodID": "command"},
                     {"type": "key", "key": "example", "metadata": {"endpoint": "example"}},
                     {**oauth, "metadata": {"unexpected": "value"}}):
            self.assertIsNone(adapter.transfer_value(item, legacy=False))

    def test_root_never_runs_the_project_native_executable(self):
        with mock.patch.object(os, "geteuid", return_value=0):
            with self.assertRaisesRegex(RuntimeError, "project user"):
                adapter.launch_opencode([])
            with self.assertRaisesRegex(RuntimeError, "project user"):
                adapter.opencode_auth_main(-1)

    def test_independent_changes_merge_and_logout_revokes_older_intents(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            shared = root / "global/opencode"
            shared.mkdir(parents=True, mode=0o700)
            paths = {}
            states = {}
            for name in ("a", "b"):
                data = root / name / "tool-homes/opencode-data"
                data.mkdir(parents=True, mode=0o700)
                states[name] = {}
                paths[name] = data

            def sync(name):
                with mock.patch.object(bridge, "AUTH_SYNC_GLOBAL", shared.parent), \
                     mock.patch.object(bridge, "AUTH_SYNC_PROJECT", root / name):
                    bridge._sync_credential_pair("OpenCode", "opencode", "opencode-data",
                                                 "auth.json", "json", states[name])

            def publish(name, provider, value):
                data = paths[name]
                def read(path):
                    return json.loads(path.read_text()) if path.exists() else {}
                doc = read(data / "auth.json")
                expected = read(data / adapter.OPENCODE_RECEIPT)["global"]
                change = [adapter.member_digest(doc.get(provider)), adapter.member_digest(value)]
                (data / adapter.OPENCODE_PENDING).write_text(json.dumps(
                    {"expected": expected, "changes": {provider: change}}))
                if value:
                    doc[provider] = value
                else:
                    doc.pop(provider)
                if doc:
                    (data / "auth.json").write_text(json.dumps(doc))
                else:
                    (data / "auth.json").unlink()

            sync("a")
            sync("b")
            old_key = {"type": "api", "key": "synthetic-A"}
            new_key = {"type": "api", "key": "synthetic-B"}
            publish("a", "first", old_key)
            publish("b", "second", new_key)
            sync("a")
            sync("b")
            sync("a")
            self.assertEqual(json.loads((shared / "auth.json").read_text()), {"first": old_key, "second": new_key})

            # B goes offline with an unacknowledged refresh for "first"; A logs
            # out from both accounts before B's global bridge restarts.
            publish("b", "first", new_key)
            publish("a", "first", None)
            sync("a")
            publish("a", "second", None)
            sync("a")
            self.assertFalse((shared / "auth.json").exists())
            states["b"].clear()
            sync("b")
            self.assertFalse((paths["b"] / "auth.json").exists())
            self.assertFalse((shared / "auth.json").exists())

    def test_native_launcher_routing(self):
        class Exec(Exception):
            pass

        with mock.patch.object(os, "geteuid", return_value=1000), \
             mock.patch.dict(os.environ, {"OPENCODE_DB": "/home/vscode/.local/share/opencode/opencode.db"}), \
             mock.patch.object(adapter, "ENABLED_TOOLS", {"opencode"}), \
             mock.patch.object(adapter, "_runtime_directory", return_value=Path("/tmp")), \
             mock.patch.object(adapter, "_sync_now") as sync, \
             mock.patch.object(adapter, "_run_auth", return_value=7) as run, \
             mock.patch.object(os, "chdir"), \
             mock.patch.object(os, "execv", side_effect=Exec) as normal, \
             mock.patch.object(os, "execve", side_effect=Exec) as update:
            for args in (["--log-level", "none", "upgrade", "--", "2.4.1"],
                         ["--print-logs", "update"], ["--log-level=none", "upgrade", "--method=curl"]):
                with self.assertRaises(Exec):
                    adapter.launch_opencode(args)
                _binary, passed, env = update.call_args.args
                self.assertIn("aic-tools/opencode", env["HOME"])
                if "--method=curl" in args:
                    self.assertEqual(passed[1:], args)
                else:
                    end = args.index("--") if "--" in args else len(args)
                    self.assertEqual(passed[1:], [*args[:end], "--method", "curl", *args[end:]])
            self.assertEqual(sync.call_count, 0)
            for args in (["--log-level", "none", "auth", "--print-logs", "login", "openai"],
                         ["--standalone", "auth", "--log-level=debug", "logout", "fixture"],
                         ["auth", "switch", "openai", "work"], ["auth", "import", "fixture"]):
                sync.reset_mock()
                self.assertEqual(adapter.launch_opencode(args), 7)
                self.assertEqual(sync.call_count, 2)
                self.assertEqual(run.call_args.args[0][1:], args)
            for args, calls in ((["run", "--", "auth", "login"], 1),
                                (["run", "--", "upgrade", "--server"], 1),
                                (["--prompt", "upgrade", "run", "auth", "switch"], 1),
                                (["auth", "list", "--server=http://localhost:1234"], 0),
                                (["auth", "list", "--help"], 0), (["--", "upgrade"], 1)):
                sync.reset_mock()
                with self.assertRaises(Exec):
                    adapter.launch_opencode(args)
                self.assertEqual(sync.call_count, calls)
                self.assertEqual(normal.call_args.args[1][1:], args)

    def test_auth_launcher_forwards_pid_targeted_signals(self):
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / "ready"
            child_code = ("import os,pathlib,signal,sys; "
                          "pathlib.Path(sys.argv[1]).write_text(str(os.getpid())); signal.pause()")
            for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
                marker.unlink(missing_ok=True)
                cmd = [sys.executable, "-I", __file__, "--test-auth-command", sys.executable,
                       "-I", "-c", child_code, str(marker)]
                proc = subprocess.Popen(cmd, stderr=subprocess.PIPE, start_new_session=True)
                try:
                    for _ in range(100):
                        if marker.exists() and marker.stat().st_size:
                            break
                        time.sleep(.02)
                    self.assertTrue(marker.exists())
                    os.kill(proc.pid, sig)
                    err = proc.communicate(timeout=5)[1]
                    self.assertNotIn(b"post_create_opencode_auth.py", err)
                    self.assertEqual(proc.returncode, 128 + sig)
                    with self.assertRaises(ProcessLookupError):
                        os.kill(int(marker.read_text()), 0)
                finally:
                    if proc.poll() is None:
                        os.killpg(proc.pid, signal.SIGKILL)
                        proc.wait()

    def test_busy_project_does_not_take_global_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "shared/opencode").mkdir(parents=True, mode=0o700)
            local = root / "project/tool-homes/opencode-data"
            local.mkdir(parents=True, mode=0o700)
            fd = adapter._open_auth_directory(local)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX)
                with mock.patch.object(bridge, "AUTH_SYNC_GLOBAL", root / "shared"), \
                     mock.patch.object(bridge, "AUTH_SYNC_PROJECT", root / "project"), \
                     mock.patch.object(bridge, "_open_auth_lock", side_effect=AssertionError):
                    bridge._sync_credential_pair("OpenCode", "opencode", "opencode-data", "auth.json", "json", {})
            finally:
                os.close(fd)


@unittest.skipUnless(NATIVE, "pass --native to require two real OpenCode databases")
class NativeTests(unittest.TestCase):
    def setUp(self):
        self.assertTrue(BINARY, "OpenCode 2 must be installed for --native")
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.shared = self.root / "global"
        (self.shared / "opencode").mkdir(parents=True, mode=0o700)
        self.states = {"a": {}, "b": {}}
        self.workers = {}
        for name in self.states:
            self.data(name).mkdir(parents=True, mode=0o700)
        self.addCleanup(self.stop_all)

    def data(self, name):
        return self.root / name / "tool-homes" / "opencode-data"

    def sync(self, name):
        with mock.patch.object(bridge, "AUTH_SYNC_PROJECT", self.root / name), \
             mock.patch.object(bridge, "AUTH_SYNC_GLOBAL", self.shared):
            bridge._sync_credential_pair("OpenCode", "opencode", "opencode-data", "auth.json", "json", self.states[name])

    def start(self, name):
        self.sync(name)
        ready = self.root / name / "ready"
        # A managed adapter runs in its own project's network namespace.
        # The host test reserves a temporary loopback port per project.
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        worker = subprocess.Popen([sys.executable, "-I", __file__, "--adapter", str(self.data(name)),
                                   str(ready), BINARY, str(port)], start_new_session=True)
        self.workers[name] = worker
        for _ in range(200):
            if ready.exists():
                return
            self.assertIsNone(worker.poll(), "OpenCode adapter exited before readiness")
            time.sleep(.05)
        self.fail("OpenCode adapter readiness timed out")

    def stop(self, name):
        worker = self.workers.pop(name)
        os.killpg(worker.pid, signal.SIGTERM)
        worker.wait(timeout=10)
        (self.root / name / "ready").unlink(missing_ok=True)

    def stop_all(self):
        for name in list(self.workers):
            self.stop(name)

    def cli(self, name, *args):
        # Never load the developer's host configuration, services, or credentials.
        home = self.root / name
        env = {"HOME": str(home), "PATH": "/bin:/usr/bin",
               "XDG_CONFIG_HOME": str(home / "config"), "XDG_DATA_HOME": str(home / "data"),
               "XDG_CACHE_HOME": str(home / "cache"), "XDG_STATE_HOME": str(home / "state"),
               "OPENCODE_DISABLE_PROJECT_CONFIG": "1", "OPENCODE_DISABLE_MODELS_FETCH": "1",
               "OPENCODE_DISABLE_AUTOUPDATE": "1", "OPENCODE_DB": str(self.data(name) / "opencode.db")}
        return subprocess.check_output([BINARY, *args, "--standalone"], cwd=home, env=env,
                                       stdin=subprocess.DEVNULL, timeout=30)

    def keys(self, name):
        return [item["value"]["key"] for item in json.loads(self.cli(name, "auth", "export"))
                if item["active"] and item["value"]["type"] == "key"]

    def wait(self, check):
        for _ in range(40):
            for name in self.workers:
                self.sync(name)
            if check():
                return
            time.sleep(.15)
        self.fail("OpenCode credential reconciliation timed out")

    def test_singleton_recovers_stale_socket_and_replaces_an_old_executable(self):
        self.sync("a")
        runtime = self.root / "run"
        runtime.mkdir(mode=0o700)
        control = runtime / "control.sock"
        with socket.socket(socket.AF_UNIX) as stale:
            stale.bind(str(control))
        binary = self.root / "opencode"
        launcher_text = "#!/bin/sh\nexec " + shlex.quote(BINARY) + ' "$@"\n'
        binary.write_text(launcher_text)
        binary.chmod(0o755)
        cmd = [sys.executable, "-I", __file__, "--test-worker", str(self.data("a")), str(runtime), str(binary)]

        # The real launcher exits or execs the CLI, and its container init
        # reaps detached workers. This test process lives on: own the actual
        # handles through shutdown and reap both the old and replacement workers.
        native_popen = subprocess.Popen
        workers = []

        def start_worker(*args, **kwargs):
            process = native_popen(*args, **kwargs)
            workers.append(process)
            return process

        with mock.patch.object(adapter.subprocess, "Popen", side_effect=start_worker):
            self.addCleanup(self.reap_workers, workers)
            with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
                runs = [pool.submit(adapter._sync_now, str(binary), runtime, cmd) for _ in range(3)]
                for run in runs:
                    run.result(timeout=25)
            self.assertEqual(len((runtime / "pids").read_text().splitlines()), 1)
            replacement = binary.with_suffix(".updated")
            replacement.write_text(launcher_text)
            replacement.chmod(0o755)
            replacement.replace(binary)
            adapter._sync_now(str(binary), runtime, cmd)
            self.assertEqual(len((runtime / "pids").read_text().splitlines()), 2)

    @staticmethod
    def reap_workers(workers):
        for worker in workers:
            if worker.poll() is None:
                os.killpg(worker.pid, signal.SIGTERM)
            worker.wait(timeout=10)

    def test_migrate_login_refresh_logout_and_stopped_peer(self):
        # Real V1 schema + events, produced by OpenCode 1.19.6, with one
        # no-reply user message. V2 itself performs the database migration.
        fixture = Path(__file__).parent / "fixtures/opencode-v1-session.sql"
        with contextlib.closing(sqlite3.connect(self.data("a") / "opencode.db")) as db:
            db.executescript(fixture.read_text())
        key = "aic-fixture-v1-login"
        path = self.data("a") / "auth.json"
        path.write_text(json.dumps({"openai": {"type": "api", "key": key}}))
        path.chmod(0o600)
        self.start("a")
        self.start("b")
        self.assertEqual(self.keys("a"), [key])
        self.assertEqual(self.keys("b"), [key])
        self.assertIn(TRANSCRIPT, self.cli("a", "session", "export", SESSION).decode())
        self.assertNotIn(SESSION, self.cli("b", "session", "list", "--format", "json").decode())

        # Create an account through a separate real process in A. B observes
        # it in its own database. Change A's active value and check the round trip.
        for value in ("fixture-login", "fixture-refresh"):
            payload = {"integrationID": "aic-fixture", "value": {"type": "key", "key": value}}
            self.cli("a", "api", "POST", "/api/credential", "--data", json.dumps(payload))
            self.wait(lambda: value in self.keys("b"))
        oauth = {"type": "oauth", "methodID": "oauth", "refresh": "synthetic-refresh",
                 "access": "synthetic-before", "expires": 1893456000000}
        created = self.cli("a", "api", "POST", "/api/credential", "--data",
                           json.dumps({"integrationID": "anthropic", "value": oauth}))
        cid = json.loads(created)["data"]["id"]

        def oauth_in_b():
            return [item["value"] for item in json.loads(self.cli("b", "auth", "export"))
                    if item["integrationID"] == "anthropic" and item["active"]]

        self.wait(lambda: oauth_in_b() == [oauth])
        # Simulate the native provider's in-place OAuth refresh of this same
        # account in the disposable database. All production writes go through
        # the official API. The real V2 servers on A and B must observe it.
        self.stop("a")  # Reproduce a stop immediately after the DB commit, before the next poll.
        oauth.update(access="synthetic-after", refresh="synthetic-refresh-after")
        with contextlib.closing(sqlite3.connect(self.data("a") / "opencode.db")) as db:
            cursor = db.execute("UPDATE credential SET value = ? WHERE id = ?",
                                (json.dumps(oauth), cid))
            self.assertEqual(cursor.rowcount, 1)
            db.commit()
        self.start("a")
        self.wait(lambda: oauth_in_b() == [oauth])
        # Unshareable metadata and external auth never enter the shared file.
        inactive = {"integrationID": "private-fixture", "value": {
            "type": "key", "key": "private-key", "metadata": {"endpoint": "project-only"}},
        }
        self.cli("a", "api", "POST", "/api/credential", "--data", json.dumps(inactive))
        barrier = {"integrationID": "published-fixture", "value": {"type": "key", "key": "sync-finished"}}
        self.cli("a", "api", "POST", "/api/credential", "--data", json.dumps(barrier))
        self.wait(lambda: "sync-finished" in self.keys("b"))
        self.assertNotIn("private-fixture", json.loads((self.shared / "opencode/auth.json").read_text()))
        self.assertNotIn("private-key", self.keys("b"))
        self.stop("b")
        self.states["b"].clear()
        self.stop("a")
        # A TUI disconnect commits directly to SQLite; it cannot flush the
        # adapter after Docker has stopped it. Its persisted baseline must be
        # sufficient to propagate this removal when A returns.
        for item in json.loads(self.cli("a", "auth", "export")):
            self.cli("a", "api", "DELETE", "/api/credential/" + item["id"])
        self.start("a")
        self.wait(lambda: not (self.shared / "opencode/auth.json").exists())
        self.start("b")
        self.assertEqual(self.keys("b"), [])
        self.assertFalse((self.shared / "opencode/auth.json").exists())
        self.assertEqual({p.name for p in (self.shared / "opencode").iterdir()},
                         {".aic-auth-sync.lock", ".aic-logout-auth.json"})


if __name__ == "__main__":
    if sys.argv[1:2] == ["--test-auth-command"]:
        raise SystemExit(adapter._run_auth(sys.argv[2:]))
    if sys.argv[1:2] == ["--test-worker"]:
        data, runtime, binary, lock_fd = sys.argv[2:]
        os.fstat(int(lock_fd))
        with (Path(runtime) / "pids").open("a") as pids:
            pids.write(str(os.getpid()) + "\n")
        with socket.socket() as reservation:
            reservation.bind(("127.0.0.1", 0))
            port = reservation.getsockname()[1]
        raise SystemExit(adapter.serve(Path(data), Path(runtime) / "control.sock", binary, port))
    if sys.argv[1:2] == ["--adapter"]:
        raise SystemExit(adapter.serve(Path(sys.argv[2]), Path(sys.argv[3]), sys.argv[4], int(sys.argv[5])))
    unittest.main()
