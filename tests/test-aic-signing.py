"""Exercise the CLI signing actions against disposable keys without Docker."""

import importlib.util
import io
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
RUN_ACTION = """
set -euo pipefail
. "$AIC_HOME/lib/aic/signing.sh"
die() { echo "$*" >&2; exit 1; }
devcontainer() {
    [[ "$1 $2 $3" == "exec --workspace-folder ." ]] || exit 91
    shift 3
    [[ "$1" == /usr/bin/python3 ]] || exit 92
    "$@"
}
case "$1" in
    auto) signing_do_auto devcontainer 0 ;;
    byok) signing_do_byok devcontainer ;;
    disable) signing_do_disable devcontainer ;;
esac
"""


class SigningTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.directory = self.home / ".config/aic-auth/signing"
        self.private = self.directory / "id_ed25519"
        self.public = self.directory / "id_ed25519.pub"
        self.mode = self.directory / "mode"
        self.env = {"HOME": str(self.home), "AIC_HOME": str(ROOT), "PATH": os.defpath}

    def action(self, name, data=b"", success=True):
        result = subprocess.run(["bash", "-c", RUN_ACTION, "_", name], env=self.env,
                                input=data, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0 if success else 1, result.stderr)
        return result.stdout

    def fixture_key(self, name, passphrase=""):
        key = self.home / name
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", passphrase,
                        "-C", name, "-f", str(key)], check=True, env=self.env)
        return key

    def test_bad_import_preserves_working_key_and_mode(self):
        self.action("auto")
        self.action("disable")
        paths = (self.private, self.public, self.mode)
        original = [p.read_bytes() for p in paths]
        encrypted = self.fixture_key("encrypted", "test-passphrase").read_bytes()
        for bad in (b"", b"malformed", original[1], encrypted):
            with self.subTest(input_size=len(bad)):
                self.action("byok", bad, success=False)
                self.assertEqual([p.read_bytes() for p in paths], original)
                self.assertEqual(set(self.directory.iterdir()), set(paths))

    def test_valid_import_and_auto_repair_keep_the_identity(self):
        self.action("auto")
        replacement = self.fixture_key("replacement")
        self.action("byok", replacement.read_bytes())
        self.assertEqual(self.private.read_bytes(), replacement.read_bytes())
        self.assertEqual(stat.S_IMODE(self.private.stat().st_mode), 0o600)
        expected = subprocess.check_output(["ssh-keygen", "-y", "-P", "", "-f", str(replacement)])
        self.assertEqual(self.public.read_bytes(), expected)
        self.assertEqual(self.mode.read_text(), "byok")
        for damage in ("stale", "absent"):
            if damage == "stale":
                self.public.write_bytes(b"wrong public key")
            else:
                self.public.unlink()
            self.assertIn(expected.strip(), self.action("auto"))
            self.assertEqual(self.public.read_bytes(), expected)
            self.assertEqual(self.private.read_bytes(), replacement.read_bytes())

    def test_auto_refuses_damaged_or_missing_private_key_with_public_key(self):
        self.action("auto")
        self.action("disable")
        public = self.public.read_bytes()
        self.private.write_bytes(b"damaged")
        self.action("auto", success=False)
        self.assertEqual(self.private.read_bytes(), b"damaged")
        self.private.unlink()
        self.action("auto", success=False)
        self.assertFalse(self.private.exists())
        self.assertEqual(self.public.read_bytes(), public)
        self.assertEqual(self.mode.read_text(), "disabled")

    def test_auto_recovers_public_copy_after_interrupted_publication(self):
        spec = importlib.util.spec_from_file_location("aic_signing", ROOT / "lib/signing-key.py")
        writer = importlib.util.module_from_spec(spec)
        # -I ignores PYTHONDONTWRITEBYTECODE. The helper ships as source.
        with patch.object(sys, "dont_write_bytecode", True):
            spec.loader.exec_module(writer)
        self.action("auto")
        replacement = self.fixture_key("replacement")
        replace = Path.replace

        def interrupt(source, target):
            if target == self.public:
                raise InterruptedError("interrupted publication")
            return replace(source, target)

        previous_umask = os.umask(0o077)
        try:
            with io.TextIOWrapper(io.BytesIO(replacement.read_bytes())) as stdin:
                with patch.object(Path, "replace", interrupt), patch.object(sys, "stdin", stdin):
                    with self.assertRaises(InterruptedError):
                        writer.update(self.directory, "import")
        finally:
            os.umask(previous_umask)
        self.assertFalse(self.public.exists())
        self.assertEqual(self.private.read_bytes(), replacement.read_bytes())
        expected = subprocess.check_output(["ssh-keygen", "-y", "-f", str(replacement)])
        self.assertIn(expected.strip(), self.action("auto"))
        self.assertEqual(self.public.read_bytes(), expected)

    def test_concurrent_auto_selects_one_identity(self):
        processes = [subprocess.Popen(["bash", "-c", RUN_ACTION, "_", "auto"], env=self.env,
                                      stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE) for _ in range(4)]
        for proc in processes:
            output, err = proc.communicate(timeout=10)
            self.assertEqual(proc.returncode, 0, err)
            self.assertIn(self.public.read_bytes().strip(), output)


if __name__ == "__main__":
    unittest.main()
