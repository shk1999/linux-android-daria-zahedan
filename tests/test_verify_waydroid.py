"""Check the release guard with a real ext4 image and arm64 package."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from scripts.verify_waydroid import EXECUTABLES, FILES, verify_waydroid


@unittest.skipUnless(all(shutil.which(cmd) for cmd in ("mkfs.ext4", "debugfs", "dpkg-deb")),
                     "needs e2fsprogs and dpkg-deb")
class WaydroidTests(unittest.TestCase):
    def test_package_matches_rootfs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            files = root / "pkg"
            for name in FILES:
                path = files / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(name + "\n")
                path.chmod(0o755 if name in EXECUTABLES else 0o644)
            control = files / "DEBIAN/control"
            control.parent.mkdir()
            control.write_text("Package: adaptation-daria-zahedan-configs\nVersion: 1\n"
                               "Architecture: arm64\nMaintainer: Test <test@localhost>\n"
                               "Description: Waydroid test fixture\n")
            subprocess.run(["dpkg-deb", "--root-owner-group", "--build", files, root], check=True)
            image = root / "test.img"

            def build():
                subprocess.run(["mkfs.ext4", "-q", "-F", "-d", files, image, "16M"], check=True)

            build()
            verify_waydroid(image, root)
            (files / EXECUTABLES[0]).chmod(0o644)
            build()
            with self.assertRaisesRegex(ValueError, "executable"):
                verify_waydroid(image, root)
            (files / EXECUTABLES[0]).write_text("changed")
            build()
            with self.assertRaisesRegex(ValueError, "mismatched"):
                verify_waydroid(image, root)
