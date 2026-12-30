"""Compare Waydroid adaptation files in the staged rootfs and the release deb."""
from pathlib import Path
import re
import subprocess
import tempfile


EXECUTABLES = (
    "usr/bin/zahedan-waydroid-mali",
    "usr/lib/adaptation-daria-zahedan/zahedan-waydroid-fix.sh",
    "usr/lib/adaptation-daria-zahedan/waydroid-fullscreen.sh",
)
FILES = EXECUTABLES + (
    "usr/lib/adaptation-daria-zahedan/zahedan_mali.py",
    "usr/lib/systemd/system/waydroid-container.service.d/90-zahedan-waydroid.conf",
    "usr/share/zahedan-waydroid-mali/host.sha256",
    "usr/share/zahedan-waydroid-mali/vendor.sha256",
    "usr/share/zahedan-waydroid-mali/zahedan_graphics.xml",
)


def verify_waydroid(image, package_dir):
    packages = list(Path(package_dir).glob("adaptation-daria-zahedan-configs_*_arm64.deb"))
    if len(packages) != 1:
        raise ValueError(f"Expected one arm64 adaptation configs package, found {packages}")

    def debugfs(command):
        return subprocess.check_output(
            ["debugfs", "-R", command, image], stderr=subprocess.PIPE
        )

    with tempfile.TemporaryDirectory() as temp:
        subprocess.run(["dpkg-deb", "-x", packages[0], temp], check=True)
        for name in FILES:
            path = Path(temp) / name
            if not path.is_file() or not path.stat().st_size:
                raise ValueError(f"Missing {name} in {packages[0].name}. Use adaptation 16.0.3 or later.")
            if debugfs(f"cat /{name}") != path.read_bytes():
                raise ValueError(f"Missing or mismatched Waydroid file in rootfs: {name}")
            if name in EXECUTABLES:
                mode = re.search(rb"Mode:\s+([0-7]+)", debugfs(f"stat /{name}"))
                if not mode or not (int(mode[1], 8) & path.stat().st_mode & 0o001):
                    raise ValueError(f"Waydroid helper must be executable: {name}")
    print(f"Checked {len(FILES)} Waydroid files against {packages[0].name}")
