"""Exercise the existing importer with synthetic bytes and stubbed vendor tools."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "kit-tools" / "s3_merge.py"


class ImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.vendor = self.root / "vendor"
        self.vendor.mkdir()
        (self.vendor / "extract_exefs.py").write_text("""
def require(ok, message):
    if not ok:
        raise ValueError(message)
def load_keys(path): return {}
def container_entries(*args): return None, []
def common_tickets(*args): return {}
def nca_inventory(*args): raise ValueError('NCA section out of bounds')
def record_offset(*args): raise AssertionError('not needed')
""")
        (self.vendor / "extract_update_romfs.py").write_text("""
def copy_range(*args): raise AssertionError('not needed')
def hactool_prod_keys(*args): raise AssertionError('not needed')
""")
        (self.vendor / "extract_romfs.py").write_text(
            "def index_romfs(path): return [{'test': True}]\n"
        )
        self.image = self.root / "synthetic input.bin"
        self.image.write_bytes(b"synthetic test data only")
        self.base = self.root / "dummy-base"
        self.base.touch()
        self.output = self.root / "out"
        self.receipt = Path(str(self.image) + ".verify.json")
        self.report = dict(schema=1, backend="LibHac 0.19.0",
                           integrity="ErrorOnInvalid", size=self.image.stat().st_size,
                           sha256=hashlib.sha256(self.image.read_bytes()).hexdigest())
        self.receipt.write_text(json.dumps(self.report))

    def invoke(self, *args, **env):
        values = {k: v for k, v in os.environ.items()
                  if k not in ("KALAMAR_ROMFS_IMPORT", "KALAMAR_ROMFS_IMPORT_SIZE")}
        values.update(env)
        return subprocess.run(
            [sys.executable, "-I", str(SCRIPT), str(self.base), "dummy-update",
             "dummy-keys", "dummy-tool", str(self.output), str(self.vendor), *args],
            env=values, capture_output=True, text=True,
        )

    def explicit(self, **env):
        return self.invoke("--romfs-import", str(self.image), str(self.image.stat().st_size), **env)

    def test_explicit_import_overrides_environment(self):
        result = self.explicit(KALAMAR_ROMFS_IMPORT="missing", KALAMAR_ROMFS_IMPORT_SIZE="0")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.output / "romfs.bin").read_bytes(), self.image.read_bytes())
        self.assertEqual(json.loads((self.output / "index.json").read_text())["romfs_sha256"],
                         self.report["sha256"])

    def test_forced_copy(self):
        result = self.invoke("--romfs-import", str(self.image),
                             str(self.image.stat().st_size), "--copy-import")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("transfer: copy", result.stdout)
        dest = self.output / "romfs.bin"
        self.assertNotEqual(dest.stat().st_ino, self.image.stat().st_ino)
        dest.write_bytes(b"modified destination")
        self.assertEqual(self.image.read_bytes(), b"synthetic test data only")

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux clone API")
    def test_clone_branch_and_io_error(self):
        # Mock only the kernel operation (the CI filesystem may not support
        # FICLONE). Exercise the real staging, hashing and publication logic.
        driver = """
import errno, fcntl, os, runpy, sys
from unittest.mock import patch
mode = sys.argv.pop(1)
sys.argv = sys.argv[1:]
def ioctl(dst, request, src):
    if mode == "io-error":
        raise OSError(errno.EIO, "synthetic I/O failure")
    if mode == "unsupported":
        raise OSError(errno.EXDEV, "synthetic cross-device clone")
    data = os.pread(src, os.fstat(src).st_size, 0)
    if mode == "corrupt":
        data = bytes(len(data))
    os.pwrite(dst, data, 0)
    return 0
with patch.object(fcntl, "FICLONE", 1, create=True), patch.object(fcntl, "ioctl", ioctl):
    runpy.run_path(sys.argv[0], run_name="__main__")
"""
        for mode, code, message in [
            ("clone", 0, "transfer: reflink"),
            ("unsupported", 0, "transfer: copy"),
            ("corrupt", 44, "transfer: reflink"),
            ("io-error", 44, ""),
        ]:
            with self.subTest(mode=mode):
                output = self.root / ("out-" + mode)
                result = subprocess.run(
                    [sys.executable, "-I", "-c", driver, mode, str(SCRIPT),
                     str(self.base), "dummy-update", "dummy-keys", "dummy-tool",
                     str(output), str(self.vendor), "--romfs-import", str(self.image),
                     str(self.image.stat().st_size)],
                    capture_output=True, text=True,
                )
                self.assertEqual(result.returncode, code, result.stderr)
                if message:
                    self.assertIn(message, result.stdout)
                if code == 0:
                    self.assertEqual((output / "romfs.bin").read_bytes(),
                                     self.image.read_bytes())
                else:
                    self.assertFalse(output.exists())

    def test_hash_mismatch_does_not_publish_output(self):
        self.report["sha256"] = "0" * 64
        self.receipt.write_text(json.dumps(self.report))
        result = self.explicit()
        self.assertEqual(result.returncode, 44, result.stderr)
        self.assertFalse(self.output.exists())
        self.assertEqual(list(self.root.glob("update-merge-*")), [])

    def test_missing_receipt(self):
        self.receipt.unlink()
        self.assertEqual(self.explicit().returncode, 44)
        self.assertFalse(self.output.exists())

    def test_legacy_direct_script_environment(self):
        result = self.invoke(KALAMAR_ROMFS_IMPORT=str(self.image),
                             KALAMAR_ROMFS_IMPORT_SIZE=str(self.image.stat().st_size))
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_explicit_standard_ignores_environment_and_reports_bounds(self):
        result = self.invoke("--standard", KALAMAR_ROMFS_IMPORT=str(self.image),
                             KALAMAR_ROMFS_IMPORT_SIZE=str(self.image.stat().st_size))
        self.assertEqual(result.returncode, 45, result.stderr)
        self.assertFalse(self.output.exists())


if __name__ == "__main__":
    unittest.main()
