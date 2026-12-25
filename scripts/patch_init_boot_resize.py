#!/usr/bin/env python3
"""Patch an init_boot image so the Halium initramfs auto-grows /userdata/rootfs.img.

This keeps storage sizing automatic on any userdata size (including 256GB phones)
without requiring the recovery environment to provide e2fsck/resize2fs.
"""

import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.environ.get("ZAHDAN_ROOT", "/home/shayan/w/droidian-quintus")
UNPACK_BOOTIMG = os.environ.get(
    "ZAHDAN_UNPACK_BOOTIMG",
    os.path.join(ROOT, "build-halium16/workdir/downloads/android_system_tools_mkbootimg/unpack_bootimg.py"),
)
MKBOOTIMG = os.environ.get(
    "ZAHDAN_MKBOOTIMG",
    os.path.join(ROOT, "build-halium16/workdir/downloads/android_system_tools_mkbootimg/mkbootimg.py"),
)
AVBTOOL = os.environ.get(
    "ZAHDAN_AVBTOOL",
    os.path.join(ROOT, "build-halium16/workdir/downloads/avb/avbtool.py"),
)
INIT_BOOT_SIZE = str(8 * 1024 * 1024)

RESIZE_FUNCTION = r'''
resize_rootfs_image_if_needed() {
	# Grow /userdata/rootfs.img (and its ext4 filesystem) to use the available
	# space on userdata automatically, keeping ~5 GiB headroom on userdata.
	# Runs before the image is mounted, so offline e2fsck/resize2fs can be used.

	img=$1
	[ -f "$img" ] || return 0

	# Honor .no_full_resize inside the rootfs image (developer opt-out).
	mkdir -p /tmp/rootfs-check
	if mount -o loop,ro "$img" /tmp/rootfs-check 2>/dev/null; then
		if [ -f /tmp/rootfs-check/.no_full_resize ]; then
			umount /tmp/rootfs-check
			tell_kmsg "rootfs image has .no_full_resize, skipping auto-resize"
			return 0
		fi
		umount /tmp/rootfs-check
	fi

	# Query userdata filesystem total/used (1k blocks) and rootfs file usage.
	df_line=$(df -Pk /tmpmnt 2>/dev/null | awk 'NR==2 {print $2 " " $3}')
	total_kb=${df_line%% *}
	used_kb=${df_line##* }
	cur_kb=$(( $(wc -c < "$img") / 1024 ))
	rootfs_alloc_kb=$(du -k "$img" | awk '{print $1}')
	other_used_kb=$((used_kb - rootfs_alloc_kb))
	[ "$other_used_kb" -lt 0 ] && other_used_kb=0

	# Keep ~5 GiB headroom on userdata for Android data and future updates.
	reserve_kb=5242880
	if [ -z "$total_kb" ] || [ "$total_kb" -le "$reserve_kb" ]; then
		tell_kmsg "could not determine usable userdata size for rootfs auto-resize"
		return 0
	fi
	target_kb=$((total_kb - other_used_kb - reserve_kb))

	# Only grow when we can add at least ~64 MiB to avoid pointless work.
	if [ "$target_kb" -le $((cur_kb + 65536)) ]; then
		tell_kmsg "rootfs image already sized for userdata (${cur_kb} KiB, target ${target_kb} KiB)"
		return 0
	fi

	tell_kmsg "growing rootfs image from ${cur_kb} KiB to ${target_kb} KiB to use available userdata"
	e2fsck -fy "$img" >/dev/null 2>&1
	rc=$?
	if [ "$rc" -gt 1 ]; then
		tell_kmsg "e2fsck failed on rootfs image (rc=$rc), skipping auto-resize"
		return 0
	fi
	if resize2fs -f "$img" "${target_kb}K" >/dev/null 2>&1; then
		tell_kmsg "resized rootfs image and filesystem to fill userdata"
	else
		tell_kmsg "WARNING: resize2fs failed on rootfs image"
	fi
}

'''

CALL_BLOCK = (
    "\tidentify_file_layout\n"
    "\n"
    "\t# Auto-expand /userdata/rootfs.img to fill available userdata space on every boot.\n"
    "\t[ -f /tmpmnt/rootfs.img ] && resize_rootfs_image_if_needed /tmpmnt/rootfs.img\n"
)


def patch_halium(script: str) -> str:
    if "resize_rootfs_image_if_needed()" in script:
        return script
    anchor = "identify_file_layout() {\n"
    assert anchor in script, "identify_file_layout function not found"
    script = script.replace(anchor, RESIZE_FUNCTION.lstrip("\n") + "\n" + anchor, 1)
    call_anchor = "\tidentify_file_layout\n"
    assert call_anchor in script, "identify_file_layout call not found"
    script = script.replace(call_anchor, CALL_BLOCK, 1)
    return script


def main() -> None:
    img = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "out/init_boot.img")
    with tempfile.TemporaryDirectory() as td:
        unpacked = os.path.join(td, "unpacked")
        subprocess.check_call(
            ["python3", UNPACK_BOOTIMG, "--boot_img", img, "--out", unpacked],
            stdout=subprocess.DEVNULL,
        )
        ramdisk = os.path.join(unpacked, "ramdisk")
        root = os.path.join(td, "root")
        os.makedirs(root)
        with open(ramdisk, "rb") as rf:
            gunzip = subprocess.Popen(["gzip", "-dc"], stdin=rf, stdout=subprocess.PIPE)
            cpio = subprocess.Popen(
                ["cpio", "-id"],
                stdin=gunzip.stdout,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                cwd=root,
            )
            gunzip.stdout.close()
            cpio.wait()
            gunzip.wait()
            # gzip may get SIGPIPE if cpio stops at the archive trailer.
            assert cpio.returncode == 0 and gunzip.returncode in (0, -13)
        halium_path = os.path.join(root, "scripts/halium")
        with open(halium_path) as f:
            original = f.read()
        patched = patch_halium(original)
        if patched == original:
            print(f"{img}: already patched")
            return
        with open(halium_path, "w") as f:
            f.write(patched)

        new_ramdisk = os.path.join(td, "ramdisk-new")
        with open(new_ramdisk, "wb") as out:
            p1 = subprocess.Popen(
                "find . | cpio -o -H newc --owner=0:0",
                shell=True,
                cwd=root,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
            p2 = subprocess.Popen(
                ["gzip", "-9"], stdin=p1.stdout, stdout=out
            )
            p1.stdout.close()
            p1.wait()
            p2.wait()
            assert p1.returncode == 0 and p2.returncode == 0

        new_img = os.path.join(td, "init_boot-new.img")
        subprocess.check_call(
            [
                "python3",
                MKBOOTIMG,
                "--ramdisk",
                new_ramdisk,
                "--header_version",
                "4",
                "-o",
                new_img,
            ]
        )
        subprocess.check_call(
            [
                "python3",
                AVBTOOL,
                "add_hash_footer",
                "--image",
                new_img,
                "--partition_name",
                "init_boot",
                "--partition_size",
                INIT_BOOT_SIZE,
            ],
            stdout=subprocess.DEVNULL,
        )
        if os.path.abspath(img) == os.path.abspath(os.path.join(ROOT, "out/init_boot.img")):
            # Keep a pristine image alongside it for reproducibility.
            backup = img + ".orig"
            if not os.path.exists(backup):
                shutil.copy2(img, backup)
        shutil.copy2(new_img, img)
        print(f"Patched {img} with boot-time rootfs auto-resize")


if __name__ == "__main__":
    main()
