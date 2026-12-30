"""Regression tests for the CI kernel cache fingerprint."""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


REPO = Path(__file__).resolve().parents[1]
INPUTS = (
    "deviceinfo",
    "kernel-modules.list",
    "volla-algiz.dtb",
    "ramdisk-overlay",
    "vendor-ramdisk-overlay",
    "scripts/kernel-cache-key.sh",
)


class KernelCacheKeyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for name in INPUTS:
            src = REPO / name
            dst = self.root / name
            if src.is_dir():
                shutil.copytree(src, dst)
            else:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)

    def key(self):
        return subprocess.check_output(
            ["bash", str(self.root / "scripts/kernel-cache-key.sh")],
            cwd=REPO, text=True,
        ).strip()

    def test_key_is_stable(self):
        key = self.key()
        self.assertRegex(key, r"^[0-9a-f]{64}$")
        self.assertEqual(key, self.key())

    def test_all_build_inputs_invalidate_cache(self):
        before = self.key()
        for name in (
            "deviceinfo",
            "kernel-modules.list",
            "volla-algiz.dtb",
            "ramdisk-overlay/scripts/halium",
            "vendor-ramdisk-overlay/lib/modules/modules.load",
            "vendor-ramdisk-overlay/lib/modules/modules.load.recovery",
        ):
            with self.subTest(name=name):
                target = self.root / name
                original = target.read_bytes()
                target.write_bytes(original + b"\nchanged\n")
                self.assertNotEqual(before, self.key())
                target.write_bytes(original)
                self.assertEqual(before, self.key())

    def test_unrelated_file_does_not_invalidate_cache(self):
        before = self.key()
        (self.root / "README.md").write_text("unrelated docs")
        self.assertEqual(before, self.key())

    def test_missing_input_fails_closed(self):
        (self.root / "volla-algiz.dtb").unlink()
        with self.assertRaises(subprocess.CalledProcessError):
            self.key()


if __name__ == "__main__":
    unittest.main()
