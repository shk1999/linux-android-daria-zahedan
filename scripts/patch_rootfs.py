import os
import subprocess
import sys

ROOT = os.environ.get("ZAHDAN_ROOT", "/home/shayan/w/droidian-quintus")
ROOTFS = os.environ.get("ZAHDAN_BASE_ROOTFS", os.path.join(ROOT, "images/droidian-zahedan-halium16-rootfs.img"))
HALIUM16_ANDROID_IMG = os.environ.get("ZAHDAN_HALIUM16_ANDROID_IMG", os.path.join(ROOT, "images/halium16/system/var/lib/lxc/android/android-rootfs.img"))
MODULES_DIR = os.environ.get("ZAHDAN_MODULES_DIR", os.path.join(ROOT, "build-halium16/workdir/tmp/system/lib/modules"))
ADAPT_DIR = os.environ.get("ZAHDAN_ADAPT_DIR", os.path.join(ROOT, "adaptation-daria-zahedan"))
TMP_DIR = os.environ.get("ZAHDAN_PATCH_TMP", os.path.join(ROOT, "images/patch_tmp"))

os.makedirs(TMP_DIR, exist_ok=True)

def read_from_img(path):
    res = subprocess.run(
        ["debugfs", "-R", f"cat {path}", ROOTFS],
        capture_output=True, text=True, check=True
    )
    return res.stdout

def existing_dirs():
    seen = set(["/"])
    return seen

cmds = []
created_dirs = set(["/"])

def dir_exists(remote_dir):
    res = subprocess.run(
        ["debugfs", "-R", f"stat {remote_dir}", ROOTFS],
        capture_output=True, text=True
    )
    return res.returncode == 0 and "Type: directory" in res.stdout

def ensure_dir(remote_dir):
    remote_dir = remote_dir.rstrip("/")
    if not remote_dir or remote_dir in created_dirs:
        return
    parts = remote_dir.split("/")
    cur = ""
    for p in parts:
        if not p:
            continue
        cur += "/" + p
        if cur not in created_dirs:
            if not dir_exists(cur):
                cmds.append(f"mkdir {cur}")
            created_dirs.add(cur)

def write_file(local_path, remote_path, mode=0o100644):
    parent = os.path.dirname(remote_path)
    ensure_dir(parent)
    cmds.append(f"rm {remote_path}")
    cmds.append(f"write {local_path} {remote_path}")
    cmds.append(f"set_inode_field {remote_path} mode 0{mode:o}")
    cmds.append(f"set_inode_field {remote_path} uid 0")
    cmds.append(f"set_inode_field {remote_path} gid 0")

def write_symlink(remote_path, target):
    parent = os.path.dirname(remote_path)
    ensure_dir(parent)
    cmds.append(f"rm {remote_path}")
    cmds.append(f"symlink {remote_path} {target}")

# 1. Replace android-rootfs.img with Halium 16.0 (Android 16 / SDK 36.1)
print("Queueing Halium 16 android-rootfs.img...")
write_file(HALIUM16_ANDROID_IMG, "/var/lib/lxc/android/android-rootfs.img", 0o100644)

# 2. Override gbinder ApiLevel to 36
gbinder_36 = os.path.join(TMP_DIR, "gbinder-36.conf")
with open(gbinder_36, "w") as f:
    f.write("[General]\nApiLevel=36\n")
write_file(gbinder_36, "/etc/gbinder.d/13-android-t.conf", 0o100644)
write_file(gbinder_36, "/etc/gbinder.conf", 0o100644)

# 3. Patch /usr/sbin/mount-android.sh so it checks /dev/mapper/vendor* and /dev/mapper/vendor_dlkm*
mount_sh = read_from_img("/usr/sbin/mount-android.sh")
old_vendor = 'vendor_images="/userdata/vendor.img /var/lib/lxc/android/vendor.img /dev/disk/by-partlabel/vendor${ab_slot_suffix} /dev/disk/by-partlabel/vendor_a /dev/disk/by-partlabel/vendor_b /dev/mapper/dynpart-vendor /dev/mapper/dynpart-vendor${ab_slot_suffix} /dev/mapper/dynpart-vendor_a /dev/mapper/dynpart-vendor_b"'
new_vendor = 'vendor_images="/userdata/vendor.img /var/lib/lxc/android/vendor.img /dev/disk/by-partlabel/vendor${ab_slot_suffix} /dev/disk/by-partlabel/vendor_a /dev/disk/by-partlabel/vendor_b /dev/mapper/vendor${ab_slot_suffix} /dev/mapper/vendor_a /dev/mapper/vendor_b /dev/mapper/dynpart-vendor /dev/mapper/dynpart-vendor${ab_slot_suffix} /dev/mapper/dynpart-vendor_a /dev/mapper/dynpart-vendor_b"'
old_vdlkm = 'vendor_dlkm_images="/dev/mapper/dynpart-vendor_dlkm /dev/mapper/dynpart-vendor_dlkm${ab_slot_suffix} /dev/mapper/dynpart-vendor_dlkm_a /dev/mapper/dynpart-vendor_dlkm_b"'
new_vdlkm = 'vendor_dlkm_images="/dev/mapper/vendor_dlkm${ab_slot_suffix} /dev/mapper/vendor_dlkm_a /dev/mapper/vendor_dlkm_b /dev/mapper/dynpart-vendor_dlkm /dev/mapper/dynpart-vendor_dlkm${ab_slot_suffix} /dev/mapper/dynpart-vendor_dlkm_a /dev/mapper/dynpart-vendor_dlkm_b"'
if old_vendor in mount_sh:
    mount_sh = mount_sh.replace(old_vendor, new_vendor)
else:
    assert new_vendor in mount_sh, "vendor_images pattern not found in mount-android.sh"
if old_vdlkm in mount_sh:
    mount_sh = mount_sh.replace(old_vdlkm, new_vdlkm)
else:
    assert new_vdlkm in mount_sh, "vendor_dlkm_images pattern not found in mount-android.sh"
mount_sh_path = os.path.join(TMP_DIR, "mount-android.sh")
with open(mount_sh_path, "w") as f:
    f.write(mount_sh)
write_file(mount_sh_path, "/usr/sbin/mount-android.sh", 0o100755)

# 4. Copy all adaptation-daria-zahedan files (/etc and /usr)
print("Queueing adaptation-daria-zahedan files...")
for top in ("etc", "usr"):
    base = os.path.join(ADAPT_DIR, top)
    for root, dirs, files in os.walk(base):
        dirs.sort()
        files.sort()
        rel_dir = os.path.relpath(root, ADAPT_DIR)
        ensure_dir("/" + rel_dir)
        for fn in files:
            lp = os.path.join(root, fn)
            rp = "/" + os.path.join(rel_dir, fn)
            if os.path.islink(lp):
                write_symlink(rp, os.readlink(lp))
            else:
                st = os.lstat(lp)
                if rel_dir.startswith("etc/sudoers.d"):
                    mode = 0o100440
                else:
                    mode = 0o100755 if (st.st_mode & 0o111) else 0o100644
                write_file(lp, rp, mode)

# 5. Add systemd service + enable symlink + bt helper symlink
svc_src = os.path.join(ADAPT_DIR, "debian/adaptation-daria-zahedan-configs.droidian-device-hacks.service")
write_file(svc_src, "/usr/lib/systemd/system/droidian-device-hacks.service", 0o100644)
write_symlink("/usr/lib/systemd/system/multi-user.target.wants/droidian-device-hacks.service", "../droidian-device-hacks.service")
write_symlink("/usr/bin/droid/droid-get-bt-address.sh", "/usr/lib/adaptation-daria-zahedan/droid-get-bt-address.sh")

# 6. Install all 447 stripped Linux 6.6.138 kernel modules + depmod tables into /usr/lib/modules/
print("Queueing Linux 6.6.138 kernel modules...")
mod_count = 0
for root, dirs, files in os.walk(MODULES_DIR):
    dirs.sort()
    files.sort()
    rel_dir = os.path.relpath(root, MODULES_DIR)
    if rel_dir == ".":
        remote_dir = "/usr/lib/modules"
    else:
        remote_dir = "/usr/lib/modules/" + rel_dir
    ensure_dir(remote_dir)
    for fn in files:
        lp = os.path.join(root, fn)
        rp = remote_dir + "/" + fn
        if os.path.islink(lp):
            write_symlink(rp, os.readlink(lp))
        else:
            write_file(lp, rp, 0o100644)
            if fn.endswith(".ko"):
                mod_count += 1

print(f"Total kernel modules queued: {mod_count}")
cmd_file = os.path.join(TMP_DIR, "debugfs_cmds.txt")
with open(cmd_file, "w") as f:
    f.write("\n".join(cmds) + "\n")

print(f"Applying {len(cmds)} debugfs commands to {ROOTFS}...")
proc = subprocess.run(["debugfs", "-w", "-f", cmd_file, ROOTFS], capture_output=True, text=True)
# Filter noisy "rm: File not found" lines (expected when writing new files)
err_lines = [l for l in proc.stderr.splitlines() if "File not found by ext2_lookup" not in l and l.strip()]
if err_lines:
    print("debugfs notices/errors (first 30):")
    for l in err_lines[:30]:
        print(" ", l)
    fatal = [l for l in err_lines if any(k in l.lower() for k in ("allocate", "no space", "error", "corrupt", "unable"))]
    if fatal:
        print("Fatal debugfs errors detected!", file=sys.stderr)
        sys.exit(1)
print("debugfs exit code:", proc.returncode)
if proc.returncode != 0:
    sys.exit(proc.returncode)
print("Done!")
