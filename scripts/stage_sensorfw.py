#!/usr/bin/env python3
"""Stage only the SensorFW packages compatible with the tested Droidian base."""
import pathlib
import shutil
import subprocess
import sys
import tarfile
import tempfile

BASE = "0.14.8-1+droidian1+git20250414130959.feafda8.next.production"
VERSION = BASE + "+zahedan1"
PACKAGES = {
    "sensorfw-qt6": "arm64",
    "libsensorfw-qt6-hybris": "arm64",
    "libsensorfw-qt6-plugins": "arm64",
    "libsensorfw-qt6-configs": "arm64",
    "libsensorfw-qt5-hybris": "all",
    "libsensorfw-qt5-plugins": "all",
}


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def check_output(*args):
    return subprocess.check_output(args, text=True).strip()


def installed_packages(status):
    packages = {}
    for paragraph in status.split("\n\n"):
        fields = dict(
            line.split(": ", 1) for line in paragraph.splitlines()
            if not line.startswith((" ", "\t")) and ": " in line
        )
        if fields.get("Status") == "install ok installed":
            packages[fields["Package"]] = fields["Version"]
    return packages


def main(rootfs, aidl, source, cache, adaptation):
    status = check_output("debugfs", "-R", "cat /var/lib/dpkg/status", rootfs)
    packages = installed_packages(status)
    for name in PACKAGES:
        require(packages.get(name) == BASE, f"Unsupported rootfs SensorFW version: {name}")
    require(packages.get("libqt6core6t64", "").startswith("6.8.2+"),
            "SensorFW requires the tested Qt 6.8.2 base")
    helper = pathlib.Path(adaptation) / "usr/lib/adaptation-daria-zahedan/wait-for-sensors.sh"
    dropin = pathlib.Path(adaptation) / "etc/systemd/system/sensorfwd.service.d/20-zahedan-wait-retry.conf"
    require(helper.is_file() and helper.stat().st_mode & 0o111 and dropin.is_file(),
            "Merge the adaptation sensor startup fix before building this image")
    with tarfile.open(aidl, "r:gz") as archive, tempfile.TemporaryDirectory() as tmp:
        members = {m.name.removeprefix("./"): m for m in archive.getmembers()}
        lib = members.get("usr/lib/aarch64-linux-gnu/libgbinder.so.1.1.57")
        require(lib is not None and lib.isfile(), "Expected Halium 16 libgbinder 1.1.57 overlay")
        for name, link in (
            ("libgbinder.so.1", "libgbinder.so.1.1"),
            ("libgbinder.so.1.1", "libgbinder.so.1.1.57"),
            ("libglibutil.so.1", "libglibutil.so.1.0"),
            ("libglibutil.so.1.0", "libglibutil.so.1.0.83"),
        ):
            member = members.get("usr/lib/aarch64-linux-gnu/" + name)
            require(member is not None and member.issym() and member.linkname == link,
                    f"Unexpected AIDL overlay link: {name}")
        glib = members.get("usr/lib/aarch64-linux-gnu/libglibutil.so.1.0.83")
        require(glib is not None and glib.isfile(), "Expected libglibutil 1.0.83 overlay")
        target = pathlib.Path(tmp) / "libgbinder.so"
        with archive.extractfile(lib) as src, target.open("wb") as dst:
            shutil.copyfileobj(src, dst)
        require("AArch64" in check_output("readelf", "-h", target), "Invalid libgbinder architecture")
        require("gbinder_local_object_set_stability" in check_output("readelf", "-Ws", target),
                "libgbinder lacks the AIDL stability API")

    source, cache = pathlib.Path(source), pathlib.Path(cache)
    expected = {f"{p}_{VERSION}_{arch}.deb": (p, arch) for p, arch in PACKAGES.items()}
    require({p.name for p in source.glob("*.deb")} == set(expected), "Unexpected SensorFW package set")
    for filename, (name, arch) in expected.items():
        path = source / filename
        for field, value in (("Package", name), ("Architecture", arch), ("Version", VERSION)):
            require(check_output("dpkg-deb", "-f", path, field) == value, f"Invalid {field}: {path}")
    for path in cache.glob("*.deb"):
        name = check_output("dpkg-deb", "-f", path, "Package")
        require(name not in PACKAGES and name not in {"libgbinder", "libglibutil"},
                f"Conflicting SensorFW cache package: {path}")
    cache.mkdir(parents=True, exist_ok=True)
    for filename in expected:
        shutil.copy2(source / filename, cache / filename)
        print(f"Staged {filename}")


if __name__ == "__main__":
    if len(sys.argv) != 6:
        raise SystemExit("Usage: stage_sensorfw.py ROOTFS AIDL_TAR DEBS PKGCACHE ADAPTATION")
    main(*sys.argv[1:])
