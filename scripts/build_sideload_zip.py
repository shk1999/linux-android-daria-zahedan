#!/usr/bin/env python3
"""Build a standalone adb-sideload flashable Droidian zip for Daria Bond I (zahedan)."""

import datetime
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile

ROOT = os.environ.get("ZAHDAN_ROOT", "/home/shayan/w/droidian-quintus")
BASE_ROOTFS = os.environ.get("ZAHDAN_BASE_ROOTFS", os.path.join(ROOT, "images/droidian-zahedan-halium16-rootfs.img"))
OFFICIAL_ZIP = os.environ.get("ZAHDAN_OFFICIAL_ZIP", os.path.join(ROOT, "images/droidian-rootfs-api33-101.20261023.zip"))
LIBHYBRIS_TGZ = os.environ.get("ZAHDAN_LIBHYBRIS_TGZ", os.path.join(ROOT, "out-libhybris.tar.gz"))
AIDL_TGZ = os.environ.get("ZAHDAN_AIDL_TGZ", os.path.join(ROOT, "out/aidl-halium16-arm64.tar.gz"))
ADAPT_DIR = os.environ.get("ZAHDAN_ADAPT_DIR", os.path.join(ROOT, "adaptation-daria-zahedan"))
MODULES_DIR = os.environ.get("ZAHDAN_MODULES_DIR", os.path.join(ROOT, "build-halium16/workdir/tmp/system/lib/modules"))
OUT_BOOT = os.environ.get("ZAHDAN_OUT_BOOT", os.path.join(ROOT, "out/boot.img"))
OUT_INIT_BOOT = os.environ.get("ZAHDAN_OUT_INIT_BOOT", os.path.join(ROOT, "out/init_boot.img"))

MKBOOTIMG = os.environ.get("ZAHDAN_MKBOOTIMG", os.path.join(ROOT, "build-halium16/workdir/downloads/android_system_tools_mkbootimg/mkbootimg.py"))
VENDOR_RAMDISK = os.environ.get("ZAHDAN_VENDOR_RAMDISK", os.path.join(ROOT, "build-halium16/workdir/downloads/ramdisk-vendor_boot.img"))
RECOVERY_RAMDISK = os.environ.get("ZAHDAN_RECOVERY_RAMDISK", os.path.join(ROOT, "build-halium16/workdir/downloads/ramdisk-recovery.img-merged-fragment"))
DTB_PATH = os.environ.get("ZAHDAN_DTB_PATH", os.path.join(ROOT, "build-halium16/volla-algiz.dtb"))

KVER = os.environ.get("ZAHDAN_KVER") or next(
    (d for d in sorted(os.listdir(MODULES_DIR)) if os.path.isdir(os.path.join(MODULES_DIR, d))),
    "6.6.138-4k-g0fc93230a1f5-dirty",
)
OUT_DIR = os.environ.get("ZAHDAN_OUT_DIR", os.path.join(ROOT, "output-droidian"))
RELEASE_DATE = os.environ.get("ZAHDAN_RELEASE_DATE") or datetime.date.today().strftime("%Y%m%d")
OUT_ZIP_NAME = (
    f"droidian-UNOFFICIAL-phosh-phone-zahedan-algiz-api36-arm64-101.{RELEASE_DATE}.zip"
)
OUT_ZIP = os.path.join(OUT_DIR, OUT_ZIP_NAME)


UPDATE_BINARY = r"""#!/system/bin/sh
# Droidian Halium 16 A/B GKI v4 Sideload Installer for Daria Bond I (zahedan) & Volla Phone Quintus (algiz)

export PATH="/system/bin:/bin:/sbin:$PATH"
OUTFD=/proc/self/fd/$2
ZIP="$3"

ui_print() {
  until [ ! "$1" ]; do
    printf "ui_print %s\nui_print\n" "$1" > "$OUTFD"
    shift
  done
}

show_progress() { printf "progress %s %s\n" "$1" "$2" > "$OUTFD"; }

abort() {
  ui_print "$*"
  rm -rf /data/droidian 2>/dev/null || true
  [ "$data_mounted" = "yes" ] && umount /data 2>/dev/null || true
  exit 1
}

show_progress 1.34 0
ui_print " "
ui_print "******************************************************"
ui_print " Droidian Halium 16 — zahedan (Daria) / algiz (Volla)"
ui_print "******************************************************"
ui_print " "

if ! grep -q ' /data ' /proc/mounts; then
  if ! mount /data 2>/dev/null; then
    ud_dev=""
    for d in /dev/block/by-name /dev/block/bootdevice/by-name /dev/block/platform/*/by-name /dev/block/platform/*/*/by-name; do
      [ -e "$d/userdata" ] && { ud_dev="$d/userdata"; break; }
    done
    [ -n "$ud_dev" ] && mount "$ud_dev" /data 2>/dev/null || \
      abort "ERROR: Unable to mount /data. Run 'Factory reset -> Format data/factory reset' in recovery first, then sideload again."
  fi
  data_mounted="yes"
fi

rm -rf /data/droidian
mkdir -p /data/droidian || abort "ERROR: /data is not writable (run Format data/factory reset if /data is encrypted)."
cd /data/droidian || abort "Failed to cd /data/droidian"

ui_print "Extracting busybox..."
unzip -o -d /data/droidian "$ZIP" tools/busybox || abort "Failed to extract tools/busybox"
if [ ! -e /data/droidian/tools/busybox ]; then
  abort "tools/busybox missing after unzip"
fi

chmod -R 755 /data/droidian/tools
bb=/data/droidian/tools/busybox

ui_print "Extracting Droidian rootfs and boot images..."
$bb unzip -o "$ZIP" -x tools/busybox || abort "Unzip failed (check /data free space)."

$bb ash /data/droidian/setup.sh "$2" || abort "Installer setup.sh failed."

rm -rf /data/droidian
[ "$data_mounted" = "yes" ] && umount /data 2>/dev/null || true

ui_print " "
ui_print "Installation complete! Reboot to system."
"""


UPDATER_SCRIPT = "# Droidian Halium 16 Daria Bond I (zahedan)\n"


SETUP_SH = r"""#!/system/bin/sh
export PATH="/data/droidian/tools:/system/bin:/bin:/sbin:$PATH"
OUTFD=/proc/self/fd/$1

ui_print() { printf "ui_print %s\nui_print\n" "$1" > "$OUTFD"; }
error() { ui_print "ERROR: $*"; exit 1; }

get_slot() {
  slot=""
  if command -v getprop >/dev/null 2>&1; then
    slot=$(getprop ro.boot.slot_suffix 2>/dev/null | tr -d '\r\n')
  fi
  if [ -z "$slot" ] && [ -f /proc/bootconfig ]; then
    slot=$(grep -oE 'androidboot\.slot_suffix[[:space:]]*=[[:space:]]*"_[ab]"' /proc/bootconfig | sed -E 's/.*"(.*)"/\1/' | tail -n 1)
  fi
  if [ -z "$slot" ]; then
    slot=$(grep -oE 'androidboot\.slot_suffix=_[ab]' /proc/cmdline | sed 's/.*=//' | tail -n 1)
  fi
  echo "$slot"
}

find_part() {
  name="$1"
  for d in /dev/block/by-name /dev/block/bootdevice/by-name /dev/block/platform/*/by-name /dev/block/platform/*/*/by-name; do
    if [ -e "$d/$name" ]; then
      echo "$d/$name"
      return 0
    fi
  done
  return 1
}

SLOT=$(get_slot)
ui_print "Detected active slot: ${SLOT:-non-A/B}"

for pair in "boot:boot.img" "init_boot:init_boot.img" "vendor_boot:vendor_boot.img"; do
  part_base=${pair%%:*}
  img_name=${pair##*:}
  img_file="/data/droidian/boot_imgs/$img_name"
  [ -f "$img_file" ] || error "Missing $img_file"
  part_path=$(find_part "${part_base}${SLOT}") || error "Partition ${part_base}${SLOT} not found!"
  ui_print "Flashing ${img_name} -> ${part_path}..."
  dd if="$img_file" of="$part_path" bs=4096 || error "Failed writing ${part_base}${SLOT}"
done
sync

ui_print "Installing rootfs.img to /data/rootfs.img..."
rm -f /data/rootfs.img
mv /data/droidian/data/rootfs.img /data/rootfs.img || error "Failed moving rootfs.img to /data"

rm -rf /r
mkdir -p /r
full_resize=1
if mount -o ro /data/rootfs.img /r 2>/dev/null; then
  [ -f /r/.no_full_resize ] && full_resize=0
  umount /r
fi

if command -v e2fsck >/dev/null 2>&1 && command -v resize2fs >/dev/null 2>&1; then
  ui_print "Checking and resizing rootfs.img..."
  e2fsck -fy /data/rootfs.img
  rc=$?
  [ "$rc" -le 1 ] || error "e2fsck failed with rc=$rc"

  if [ "$full_resize" = "1" ]; then
    CUR_KB=$(( $(stat -c %s /data/rootfs.img) / 1024 ))
    DF_LINE=$( (df -Pk /data 2>/dev/null || df -k /data 2>/dev/null) | awk 'NR>1 && NF>=5 && $(NF-4) ~ /^[0-9]+$/ {print $(NF-4) " " $(NF-3); exit}')
    TOTAL_KB=${DF_LINE%% *}
    USED_KB=${DF_LINE##* }
    ROOTFS_ALLOC_KB=$(du -k /data/rootfs.img | awk '{print $1}')
    OTHER_USED_KB=$((USED_KB - ROOTFS_ALLOC_KB))
    [ "$OTHER_USED_KB" -lt 0 ] && OTHER_USED_KB=0
    # Leave ~5 GiB headroom on userdata so rootfs.img never triggers ENOSPC on /userdata
    RESERVE_KB=5242880
    TARGET_KB=$((TOTAL_KB - OTHER_USED_KB - RESERVE_KB))
    if [ -n "$TOTAL_KB" ] && [ "$TARGET_KB" -gt $((CUR_KB + 65536)) ]; then
      ui_print "Resizing /data/rootfs.img to fill userdata..."
      resize2fs -f /data/rootfs.img "${TARGET_KB}K" || ui_print "Note: resize2fs skipped"
    elif [ -n "$TOTAL_KB" ] && [ "$TARGET_KB" -gt "$CUR_KB" ]; then
      ui_print "Resizing /data/rootfs.img to fit userdata..."
      resize2fs /data/rootfs.img "${TARGET_KB}K" || ui_print "Note: resize2fs skipped"
    else
      ui_print "Keeping rootfs.img at current size (userdata too small for full resize)"
    fi
  else
    ui_print "Resizing /data/rootfs.img to 8G..."
    resize2fs -f /data/rootfs.img 8G || ui_print "Note: resize2fs skipped"
  fi
else
  ui_print "Note: e2fsck/resize2fs not in recovery; rootfs.img keeps its shipped size (no first-boot resize)."
fi

ln -sf /halium-system/var/lib/lxc/android/android-rootfs.img /data/android-rootfs.img || true
sync
ui_print "Droidian rootfs and boot partitions installed."
"""


def debugfs_exists_map(rootfs_img: str) -> set[str]:
    return {"/"}


def build_overlay(ov_dir: str, rootfs_img: str) -> None:
    os.makedirs(ov_dir, exist_ok=True)
    # 1. Extract libhybris (preserve Droidian libhybris-hwcomposerwindow.so* for wlroots HWCNativeWindowSetBufferCount) & AIDL tarballs
    subprocess.check_call(["tar", "-xzf", LIBHYBRIS_TGZ, "--exclude=*libhybris-hwcomposerwindow*", "-C", ov_dir])
    subprocess.check_call(["tar", "-xzf", AIDL_TGZ, "-C", ov_dir])

    # 2. Copy kernel modules + updates symlinks + host depmod
    mod_dst = os.path.join(ov_dir, "usr/lib/modules", KVER)
    os.makedirs(os.path.dirname(mod_dst), exist_ok=True)
    shutil.copytree(os.path.join(MODULES_DIR, KVER), mod_dst, symlinks=True)
    upd_dir = os.path.join(mod_dst, "updates")
    os.makedirs(upd_dir, exist_ok=True)
    os.symlink(
        "../extra/vendor/mediatek/kernel_modules/connectivity/wlan/core/gen4m/build/connac2x/6877/wlan_drv_gen4m_6877.ko",
        os.path.join(upd_dir, "wlan_drv_gen4m_6877.ko"),
    )
    os.symlink(
        "../extra/vendor/mediatek/kernel_modules/connectivity/wlan/adaptor/build/connac2x/wmt_chrdev_wifi_connac2.ko",
        os.path.join(upd_dir, "wmt_chrdev_wifi_connac2.ko"),
    )
    with tempfile.TemporaryDirectory() as dep_tmp:
        os.symlink(os.path.join(ov_dir, "usr/lib"), os.path.join(dep_tmp, "lib"))
        subprocess.check_call(["depmod", "-a", "-b", dep_tmp, KVER])

    # 3. Copy latest adaptation-daria-zahedan configs & systemd links
    shutil.copytree(os.path.join(ADAPT_DIR, "etc"), os.path.join(ov_dir, "etc"), symlinks=True, dirs_exist_ok=True)
    shutil.copytree(os.path.join(ADAPT_DIR, "usr"), os.path.join(ov_dir, "usr"), symlinks=True, dirs_exist_ok=True)

    # Replace the misleading "UNCONFIGURED FSTAB" stub. Root (/dev/loop0 from
    # /userdata/rootfs.img) and /userdata are mounted by the Halium initramfs,
    # and their sizes are expanded automatically to use the available storage.
    fstab_dst = os.path.join(ov_dir, "etc/fstab")
    with open(fstab_dst, "w") as f:
        f.write(
            "# Droidian Halium 16 (zahedan)\n"
            "# Root (/dev/loop0 from /userdata/rootfs.img) and /userdata are mounted by\n"
            "# the Halium initramfs before systemd starts; their sizes are expanded\n"
            "# automatically to use the available storage.\n"
            "tmpfs /dev/shm tmpfs rw,nosuid,nodev,mode=1777 0 0\n"
        )
    sys_dir = os.path.join(ov_dir, "usr/lib/systemd/system")
    wants_dir = os.path.join(sys_dir, "multi-user.target.wants")
    os.makedirs(wants_dir, exist_ok=True)
    shutil.copy2(
        os.path.join(ADAPT_DIR, "debian/adaptation-daria-zahedan-configs.droidian-device-hacks.service"),
        os.path.join(sys_dir, "droidian-device-hacks.service"),
    )
    hacks_link = os.path.join(wants_dir, "droidian-device-hacks.service")
    if os.path.lexists(hacks_link):
        os.unlink(hacks_link)
    os.symlink("../droidian-device-hacks.service", hacks_link)

    bt_bin_dir = os.path.join(ov_dir, "usr/bin/droid")
    os.makedirs(bt_bin_dir, exist_ok=True)
    bt_link = os.path.join(bt_bin_dir, "droid-get-bt-address.sh")
    if os.path.lexists(bt_link):
        os.unlink(bt_link)
    os.symlink("/usr/lib/adaptation-daria-zahedan/droid-get-bt-address.sh", bt_link)
    wf_link = os.path.join(ov_dir, "usr/bin/waydroid-fullscreen")
    if os.path.lexists(wf_link):
        os.unlink(wf_link)
    os.symlink("/usr/lib/adaptation-daria-zahedan/waydroid-fullscreen.sh", wf_link)

    # 4. Fix /usr/bin/droidian-boot-wlan.sh for simultaneous STA+AP (ap0)
    wlan_sh = os.path.join(ov_dir, "usr/bin/droidian-boot-wlan.sh")
    with open(wlan_sh, "w") as f:
        f.write(
            "#!/bin/sh\n\n"
            "[ -e /sys/kernel/boot_wlan/boot_wlan ] && echo 1 > /sys/kernel/boot_wlan/boot_wlan\n"
            "[ -e /dev/wlan ] && echo ON > /dev/wlan\n"
            "if [ -e /dev/wmtWifi ]; then\n"
            "    sleep 3\n"
            "    echo A > /dev/wmtWifi\n"
            "fi\n"
            "exit 0\n"
        )
    os.chmod(wlan_sh, 0o755)

    # 5. Patch /usr/lib/ofono2mm/main.py second-slot bug (props -> mprops) and active-SIM-first Modem/0 ordering
    res = subprocess.run(
        ["debugfs", "-R", "cat /usr/lib/ofono2mm/main.py", rootfs_img],
        capture_output=True, text=True, check=True,
    )
    ofono2mm_py = res.stdout
    assert "export_new_modem(path, props)" in ofono2mm_py, "Expected bug string missing in ofono2mm/main.py"
    ofono2mm_py = ofono2mm_py.replace("import asyncio", "import asyncio\nimport os, signal", 1)
    ofono2mm_py = ofono2mm_py.replace("export_new_modem(path, props)", "export_new_modem(path, mprops)")
    ofono2mm_py = ofono2mm_py.replace(
        "self.mm_modem_objects = []\n        self.loop.create_task(self.check_ofono_presence())",
        "self.mm_modem_objects = []\n        self.i = 0\n        self.exported_paths = set()\n        self.export_lock = asyncio.Lock()\n        self.loop.create_task(self.check_ofono_presence())",
    )
    ofono2mm_py = ofono2mm_py.replace("self.mm_modem_intefaces = []", "self.mm_modem_interfaces = []\n        self.exported_paths = set()")
    sim_helper = (
        "    async def _modem_has_sim(self, path, mprops):\n"
        "        try:\n"
        "            ifaces = mprops.get(\"Interfaces\", None)\n"
        "            if ifaces and \"org.ofono.SimManager\" not in ifaces.value:\n"
        "                return False\n"
        "            sim = self.ofono_client[\"ofono_modem\"][path][\"org.ofono.SimManager\"]\n"
        "            sprops = await sim.call_get_properties()\n"
        "            pres = sprops.get(\"Present\", None)\n"
        "            return bool(pres and pres.value)\n"
        "        except Exception:\n"
        "            return False\n\n"
        "    async def _sort_modems_sim_first(self, modems):\n"
        "        scored = []\n"
        "        for idx, m in enumerate(modems):\n"
        "            has_sim = await self._modem_has_sim(m[0], m[1])\n"
        "            scored.append((0 if has_sim else 1, idx, m, has_sim))\n"
        "        scored.sort(key=lambda t: (t[0], t[1]))\n"
        "        return [t[2] for t in scored], any(t[3] for t in scored)\n\n"
        "    async def _watch_sim_order(self):\n"
        "        for _ in range(15):\n"
        "            await asyncio.sleep(2)\n"
        "            try:\n"
        "                if len(self.mm_modem_interfaces) >= 2:\n"
        "                    m0 = self.mm_modem_interfaces[0]\n"
        "                    m0_sim = m0.ofono_interface_props.get(\"org.ofono.SimManager\", {}).get(\"Present\", None)\n"
        "                    if not bool(m0_sim and m0_sim.value):\n"
        "                        for m in self.mm_modem_interfaces[1:]:\n"
        "                            ms = m.ofono_interface_props.get(\"org.ofono.SimManager\", {}).get(\"Present\", None)\n"
        "                            if ms and ms.value:\n"
        "                                os.kill(os.getpid(), signal.SIGABRT)\n"
        "                                return\n"
        "                    else:\n"
        "                        return\n"
        "            except Exception:\n"
        "                pass\n\n"
    )
    ofono2mm_py = ofono2mm_py.replace(
        "        if not has_bus and len(self.mm_modem_objects) != 0:",
        "        self.loop.create_task(self._watch_sim_order())\n        if not has_bus and len(self.mm_modem_objects) != 0:",
        1,
    )
    ofono2mm_py = ofono2mm_py.replace(
        "    @async_locked\n    async def find_ofono_modems(self):",
        sim_helper + "    @async_locked\n    async def find_ofono_modems(self):",
        1,
    )
    old_get_modems = (
        "        self.ofono_modem_list = False\n"
        "        while not self.ofono_modem_list:\n"
        "            try:\n"
        "                self.ofono_modem_list = [\n"
        "                    x\n"
        "                    for x in await self.ofono_manager_interface.call_get_modems()\n"
        "                    if x[0].startswith(\"/ril_\") or x[0].startswith(\"/phonesim\") # FIXME\n"
        "                ]\n"
        "            except DBusError:\n"
        "                pass"
    )
    new_get_modems = (
        "        self.ofono_modem_list = False\n"
        "        has_active_sim = False\n"
        "        waited = 0.0\n"
        "        while not self.ofono_modem_list or (not has_active_sim and waited < 8.0):\n"
        "            try:\n"
        "                raw = [\n"
        "                    x\n"
        "                    for x in await self.ofono_manager_interface.call_get_modems()\n"
        "                    if x[0].startswith(\"/ril_\") or x[0].startswith(\"/phonesim\") # FIXME\n"
        "                ]\n"
        "                if raw:\n"
        "                    self.ofono_modem_list, has_active_sim = await self._sort_modems_sim_first(raw)\n"
        "                    if has_active_sim and (len(self.ofono_modem_list) >= 2 or waited >= 2.5):\n"
        "                        break\n"
        "            except DBusError:\n"
        "                pass\n"
        "            await asyncio.sleep(0.5)\n"
        "            waited += 0.5"
    )
    assert old_get_modems in ofono2mm_py, "get_modems loop missing in ofono2mm/main.py"
    ofono2mm_py = ofono2mm_py.replace(old_get_modems, new_get_modems, 1)
    old_added = (
        "    def ofono_modem_added(self, path, mprops):\n"
        "        try:\n"
        "            self.loop.create_task(self.export_new_modem(path, mprops))\n"
        "        except Exception as e:\n"
        "            pass"
    )
    new_added = (
        "    async def _handle_modem_added(self, path, mprops):\n"
        "        if self.mm_modem_interfaces:\n"
        "            m0 = self.mm_modem_interfaces[0]\n"
        "            m0_sim = m0.ofono_interface_props.get(\"org.ofono.SimManager\", {}).get(\"Present\", None)\n"
        "            if not bool(m0_sim and m0_sim.value) and await self._modem_has_sim(path, mprops):\n"
        "                os.kill(os.getpid(), signal.SIGABRT)\n"
        "                return\n"
        "        await self.export_new_modem(path, mprops)\n\n"
        "    def ofono_modem_added(self, path, mprops):\n"
        "        try:\n"
        "            self.loop.create_task(self._handle_modem_added(path, mprops))\n"
        "        except Exception as e:\n"
        "            pass"
    )
    assert old_added in ofono2mm_py, "ofono_modem_added missing in ofono2mm/main.py"
    ofono2mm_py = ofono2mm_py.replace(old_added, new_added, 1)
    ofono2mm_py = ofono2mm_py.replace(
        "    async def export_new_modem(self, path, mprops):",
        "    async def export_new_modem(self, path, mprops):\n        async with self.export_lock:\n            if path in self.exported_paths:\n                return\n            self.exported_paths.add(path)\n            await self._export_new_modem_locked(path, mprops)\n\n    async def _export_new_modem_locked(self, path, mprops):",
    )
    ofono2mm_dst = os.path.join(ov_dir, "usr/lib/ofono2mm/main.py")
    os.makedirs(os.path.dirname(ofono2mm_dst), exist_ok=True)
    with open(ofono2mm_dst, "w") as f:
        f.write(ofono2mm_py)
    os.chmod(ofono2mm_dst, 0o755)

    # 5a-2. Patch ofono2mm/mm_bearer.py (IPv4 Netmask -> prefix and existing Settings sync)
    res_bearer = subprocess.run(
        ["debugfs", "-R", "cat /usr/lib/ofono2mm/ofono2mm/mm_bearer.py", rootfs_img],
        capture_output=True, text=True, check=True,
    )
    mm_bearer_py = res_bearer.stdout
    if "import ipaddress" not in mm_bearer_py:
        mm_bearer_py = mm_bearer_py.replace("import asyncio", "import asyncio\nimport ipaddress", 1)
    apply_helper = (
        "    def _apply_ofono_settings(self, sdict):\n"
        "        if \"Interface\" in sdict:\n"
        "            self.props[\"Interface\"] = sdict[\"Interface\"]\n"
        "            self.emit_properties_changed({\"Interface\": sdict[\"Interface\"].value})\n"
        "            if [sdict[\"Interface\"].value, 2] not in self.mm_modem.props[\"Ports\"].value:\n"
        "                self.mm_modem.props[\"Ports\"].value.append([sdict[\"Interface\"].value, ModemManagerPortType.AT])\n"
        "        if \"Method\" in sdict:\n"
        "            if sdict[\"Method\"].value == \"static\":\n"
        "                self.props[\"Ip4Config\"].value[\"method\"] = Variant(\"u\", 2)\n"
        "            elif sdict[\"Method\"].value == \"dhcp\":\n"
        "                self.props[\"Ip4Config\"].value[\"method\"] = Variant(\"u\", 3)\n"
        "        if \"Address\" in sdict:\n"
        "            self.props[\"Ip4Config\"].value[\"address\"] = sdict[\"Address\"]\n"
        "        if \"Netmask\" in sdict:\n"
        "            try:\n"
        "                self.props[\"Ip4Config\"].value[\"prefix\"] = Variant(\"u\", ipaddress.IPv4Network(f\"0.0.0.0/{sdict['Netmask'].value}\").prefixlen)\n"
        "            except Exception:\n"
        "                pass\n"
        "        if \"DomainNameServers\" in sdict:\n"
        "            for i in range(0, min(3, len(sdict[\"DomainNameServers\"].value))):\n"
        "                self.props[\"Ip4Config\"].value[\"dns\" + str(i + 1)] = Variant(\"s\", sdict[\"DomainNameServers\"].value[i])\n"
        "        if \"Gateway\" in sdict:\n"
        "            self.props[\"Ip4Config\"].value[\"gateway\"] = sdict[\"Gateway\"]\n"
        "        self.emit_properties_changed({\"Ip4Config\": self.props[\"Ip4Config\"].value})\n\n"
    )
    if "def _apply_ofono_settings" not in mm_bearer_py:
        mm_bearer_py = mm_bearer_py.replace("    async def set_props(self):", apply_helper + "    async def set_props(self):", 1)
    net_tgt = "            if 'Address' in value.value:\n                self.props['Ip4Config'].value['address'] = value.value['Address']"
    net_rep = (
        "            if 'Address' in value.value:\n"
        "                self.props['Ip4Config'].value['address'] = value.value['Address']\n"
        "            if 'Netmask' in value.value:\n"
        "                try:\n"
        "                    self.props['Ip4Config'].value['prefix'] = Variant('u', ipaddress.IPv4Network(f\"0.0.0.0/{value.value['Netmask'].value}\").prefixlen)\n"
        "                except Exception:\n"
        "                    pass"
    )
    if "'prefix'" not in mm_bearer_py and net_tgt in mm_bearer_py:
        mm_bearer_py = mm_bearer_py.replace(net_tgt, net_rep, 1)
    tgt_set = "            self.props['Properties'].value['apn'] = Variant('s', chosen_apn if chosen_apn != '' else '')"
    rep_set = (
        "            if chosen_ctx_path:\n"
        "                for ctx in contexts:\n"
        "                    if ctx[0] == chosen_ctx_path:\n"
        "                        act = ctx[1].get('Active', Variant('b', False)).value\n"
        "                        st = ctx[1].get('Settings', Variant('a{sv}', {})).value\n"
        "                        if act and st:\n"
        "                            self.props['Connected'] = Variant('b', True)\n"
        "                            self._apply_ofono_settings(st)\n"
        "                        break\n"
        "            self.props['Properties'].value['apn'] = Variant('s', chosen_apn if chosen_apn != '' else '')"
    )
    if "chosen_ctx_path:" not in mm_bearer_py and tgt_set in mm_bearer_py:
        mm_bearer_py = mm_bearer_py.replace(tgt_set, rep_set, 1)
    tgt_conn = "        await ofono_ctx_interface.call_set_property(\"Active\", Variant('b', True))"
    rep_conn = (
        "        await ofono_ctx_interface.call_set_property(\"Active\", Variant('b', True))\n"
        "        try:\n"
        "            ctx_props = await ofono_ctx_interface.call_get_properties()\n"
        "            if ctx_props.get('Settings') and ctx_props['Settings'].value:\n"
        "                self._apply_ofono_settings(ctx_props['Settings'].value)\n"
        "        except Exception:\n"
        "            pass"
    )
    if "ctx_props = await ofono_ctx_interface.call_get_properties()" not in mm_bearer_py and tgt_conn in mm_bearer_py:
        mm_bearer_py = mm_bearer_py.replace(tgt_conn, rep_conn, 1)
    mm_bearer_dst = os.path.join(ov_dir, "usr/lib/ofono2mm/ofono2mm/mm_bearer.py")
    os.makedirs(os.path.dirname(mm_bearer_dst), exist_ok=True)
    with open(mm_bearer_dst, "w") as f:
        f.write(mm_bearer_py)

    # 5b. Patch ofono2mm/mm_modem_3gpp.py (dtx-cycle -> drx-cycle) and mm_modem.py (auto-Online)
    res_3gpp = subprocess.run(
        ["debugfs", "-R", "cat /usr/lib/ofono2mm/ofono2mm/mm_modem_3gpp.py", rootfs_img],
        capture_output=True, text=True, check=True,
    )
    mm_3gpp_py = res_3gpp.stdout.replace("'dtx-cycle'", "'drx-cycle'")
    mm_3gpp_dst = os.path.join(ov_dir, "usr/lib/ofono2mm/ofono2mm/mm_modem_3gpp.py")
    os.makedirs(os.path.dirname(mm_3gpp_dst), exist_ok=True)
    with open(mm_3gpp_dst, "w") as f:
        f.write(mm_3gpp_py)

    res_modem = subprocess.run(
        ["debugfs", "-R", "cat /usr/lib/ofono2mm/ofono2mm/mm_modem.py", rootfs_img],
        capture_output=True, text=True, check=True,
    )
    mm_modem_py = res_modem.stdout
    if "self._auto_online_tried" not in mm_modem_py:
        mm_modem_py = mm_modem_py.replace(
            "self.bearers = {}",
            "self.bearers = {}\n        self._auto_online_tried = False",
        )
        online_tgt = "        if not self.ofono_props['Online'].value:\n            self.props['State'] = Variant('i', ModemManagerState.DISABLED)\n            return"
        online_rep = (
            "        if not self.ofono_props['Online'].value:\n"
            "            self.props['State'] = Variant('i', ModemManagerState.DISABLED)\n"
            "            if not self._auto_online_tried:\n"
            "                self._auto_online_tried = True\n"
            "                self.loop.create_task(self.ofono_modem.call_set_property('Online', Variant('b', True)))\n"
            "            return"
        )
        assert online_tgt in mm_modem_py, "Online target missing in mm_modem.py"
        mm_modem_py = mm_modem_py.replace(online_tgt, online_rep, 1)
    if "async def _sync_ofono_props(self):" not in mm_modem_py:
        if "import os\n" not in mm_modem_py:
            mm_modem_py = mm_modem_py.replace("import asyncio\n", "import os\nimport asyncio\n", 1)
        sync_tgt = "    async def init_ofono_interfaces(self):\n        for iface in self.ofono_props['Interfaces'].value:\n            await self.add_ofono_interface(iface)\n\n        await self.check_ofono_contexts()"
        sync_rep = (
            "    async def _sync_ofono_props(self):\n"
            "        try:\n"
            "            self.ofono_props = await self.ofono_modem.call_get_properties()\n"
            "            for iface in self.ofono_props.get('Interfaces', Variant('as', [])).value:\n"
            "                if iface not in self.ofono_interfaces:\n"
            "                    await self.add_ofono_interface(iface)\n"
            "            for iface in ('org.ofono.SimManager', 'org.ofono.NetworkRegistration', 'org.ofono.RadioSettings'):\n"
            "                if iface in self.ofono_interfaces:\n"
            "                    try:\n"
            "                        self.ofono_interface_props[iface] = await self.ofono_interfaces[iface].call_get_properties()\n"
            "                    except Exception:\n"
            "                        pass\n"
            "            if 'org.ofono.RadioSettings' in self.ofono_interfaces and not os.path.exists('/var/lib/ofono/.zahedan_rat_nr'):\n"
            "                rs = self.ofono_interface_props.get('org.ofono.RadioSettings', {})\n"
            "                avail = rs.get('AvailableTechnologies', Variant('as', [])).value\n"
            "                pref = rs.get('TechnologyPreference', Variant('s', '')).value\n"
            "                if 'nr' in avail and pref in ('', 'umts'):\n"
            "                    try:\n"
            "                        await self.ofono_interfaces['org.ofono.RadioSettings'].call_set_property('TechnologyPreference', Variant('s', 'nr'))\n"
            "                        with open('/var/lib/ofono/.zahedan_rat_nr', 'w') as mf:\n"
            "                            mf.write('nr\\n')\n"
            "                        self.ofono_interface_props['org.ofono.RadioSettings'] = await self.ofono_interfaces['org.ofono.RadioSettings'].call_get_properties()\n"
            "                    except Exception:\n"
            "                        pass\n"
            "            self.set_props()\n"
            "            if self.mm_modem3gpp_interface:\n"
            "                self.mm_modem3gpp_interface.ofono_interface_props = self.ofono_interface_props.copy()\n"
            "                self.mm_modem3gpp_interface.set_props()\n"
            "            if self.mm_sim_interface:\n"
            "                self.mm_sim_interface.ofono_interface_props = self.ofono_interface_props.copy()\n"
            "                self.mm_sim_interface.set_props()\n"
            "        except Exception:\n"
            "            pass\n\n"
            "    async def _startup_resync(self):\n"
            "        for _ in range(10):\n"
            "            await asyncio.sleep(2)\n"
            "            await self._sync_ofono_props()\n"
            "            if self.props['State'].value in (ModemManagerState.REGISTERED, ModemManagerState.CONNECTED, ModemManagerState.FAILED):\n"
            "                break\n\n"
            "    async def init_ofono_interfaces(self):\n"
            "        for iface in self.ofono_props['Interfaces'].value:\n"
            "            await self.add_ofono_interface(iface)\n\n"
            "        await self.check_ofono_contexts()\n"
            "        self.loop.create_task(self._startup_resync())"
        )
        assert sync_tgt in mm_modem_py, "init_ofono_interfaces target missing in mm_modem.py"
        mm_modem_py = mm_modem_py.replace(sync_tgt, sync_rep, 1)
        ch_tgt = "    def ofono_changed(self, name, varval):\n        self.ofono_props[name] = varval\n        if name == \"Interfaces\":"
        ch_rep = (
            "    def ofono_changed(self, name, varval):\n"
            "        self.ofono_props[name] = varval\n"
            "        if name in (\"Interfaces\", \"Powered\", \"Online\"):\n"
            "            self.loop.create_task(self._sync_ofono_props())\n"
            "        if name == \"Interfaces\":"
        )
        assert ch_tgt in mm_modem_py, "ofono_changed target missing in mm_modem.py"
        mm_modem_py = mm_modem_py.replace(ch_tgt, ch_rep, 1)
    mm_modem_dst = os.path.join(ov_dir, "usr/lib/ofono2mm/ofono2mm/mm_modem.py")
    os.makedirs(os.path.dirname(mm_modem_dst), exist_ok=True)
    with open(mm_modem_dst, "w") as f:
        f.write(mm_modem_py)

    # 5c. Stage offline openssh-server + apparmor debs for first-boot dpkg -i
    pkgcache_src = os.path.join(ROOT, "out-debs", "pkgcache")
    if os.path.isdir(pkgcache_src):
        pkgcache_dst = os.path.join(ov_dir, "usr/lib/zahedan-pkgcache")
        os.makedirs(pkgcache_dst, exist_ok=True)
        for fn in os.listdir(pkgcache_src):
            if fn.endswith(".deb"):
                shutil.copy2(os.path.join(pkgcache_src, fn), os.path.join(pkgcache_dst, fn))

    # 5b. Include optional TCP debug shell (port 2323) only when ZAHDAN_DBG_SHELL=1
    if os.environ.get("ZAHDAN_DBG_SHELL") == "1":
        dbg_dst = os.path.join(ov_dir, "usr/local/sbin/dbg-shell.py")
        os.makedirs(os.path.dirname(dbg_dst), exist_ok=True)
        with open(dbg_dst, "w") as f:
            f.write(
                '#!/usr/bin/env python3\n'
                '"""Minimal resilient multi-threaded TCP command server for live Droidian debugging."""\n'
                'import socket, subprocess, threading, traceback\n'
                'HOST = "0.0.0.0"\n'
                'PORT = 2323\n'
                'def handle(conn):\n'
                '    try:\n'
                '        conn.settimeout(10)\n'
                '        buf = b""\n'
                '        while b"\\n__END_CMD__\\n" not in buf:\n'
                '            d = conn.recv(65536)\n'
                '            if not d: return\n'
                '            buf += d\n'
                '            if len(buf) > 1024 * 1024: break\n'
                '        cmd = buf.split(b"\\n__END_CMD__\\n", 1)[0].decode("utf-8", "replace")\n'
                '        p = subprocess.run(["/bin/bash", "-c", cmd], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=90)\n'
                '        conn.sendall(p.stdout + f"\\n__EXIT_RC__={p.returncode}\\n".encode())\n'
                '    except subprocess.TimeoutExpired as e:\n'
                '        try: conn.sendall((e.stdout or b"") + b"\\n__EXIT_RC__=TIMEOUT\\n")\n'
                '        except Exception: pass\n'
                '    except Exception:\n'
                '        try: conn.sendall(traceback.format_exc().encode())\n'
                '        except Exception: pass\n'
                '    finally:\n'
                '        try: conn.close()\n'
                '        except Exception: pass\n'
                'srv = socket.socket()\n'
                'srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)\n'
                'srv.bind((HOST, PORT))\n'
                'srv.listen(16)\n'
                'while True:\n'
                '    c, _ = srv.accept()\n'
                '    threading.Thread(target=handle, args=(c,), daemon=True).start()\n'
            )
        os.chmod(dbg_dst, 0o755)
        dbg_svc = os.path.join(sys_dir, "dbg-shell.service")
        with open(dbg_svc, "w") as f:
            f.write(
                "[Unit]\n"
                "Description=Live Droidian TCP debug shell\n"
                "After=local-fs.target\n\n"
                "[Service]\n"
                "Type=simple\n"
                "ExecStart=/usr/bin/python3 /usr/local/sbin/dbg-shell.py\n"
                "Restart=always\n"
                "RestartSec=2\n\n"
                "[Install]\n"
                "WantedBy=multi-user.target\n"
            )
        os.chmod(dbg_svc, 0o644)
        os.symlink("../dbg-shell.service", os.path.join(wants_dir, "dbg-shell.service"))

    # 6. Patch /usr/sbin/mtp-configfs for MT6877 GKI 6.6 (mode=3 peripheral + ncm.usb0 fallback)
    res_mtp = subprocess.run(
        ["debugfs", "-R", "cat /usr/sbin/mtp-configfs", rootfs_img],
        capture_output=True, text=True, check=True,
    )
    mtp_sh = res_mtp.stdout
    rndis_block = '''        mkdir -p $GADGETDIR/functions/rndis.usb0
        mkdir -p $GADGETDIR/functions/rndis_bam.rndis
        mkdir -p $GADGETDIR/strings/0x409

        printf "0x0FCE" > $GADGETDIR/idVendor
        printf "0x7169" > $GADGETDIR/idProduct
        printf "$SERIALNUMBER" > $GADGETDIR/strings/0x409/serialnumber
        printf "$MANUFACTURER" > $GADGETDIR/strings/0x409/manufacturer
        printf "$PRODUCT" > $GADGETDIR/strings/0x409/product

        mkdir -p $GADGETDIR/configs/$CONFIGNAME/strings/0x409

        if [ "$IS_EXYNOS" = "true" ]; then
            printf "Conf 1" > $GADGETDIR/configs/c.1/strings/0x409/configuration
            printf "0x3f" > $GADGETDIR/configs/c.1/MaxPower
        else
            printf "$USBMODE" > $GADGETDIR/configs/$CONFIGNAME/strings/0x409/configuration
        fi

        ln -s $GADGETDIR/functions/rndis.usb0 $GADGETDIR/configs/$CONFIGNAME
        ln -s $GADGETDIR/functions/rndis_bam.rndis $GADGETDIR/configs/$CONFIGNAME
        ln -s $GADGETDIR/functions/rndis.0 $GADGETDIR/configs/$CONFIGNAME/rndis.0

        if [ "$IS_EXYNOS" = "true" ]; then
            printf "0" > $ANDROID_USB/enable
            printf "0x6863" > $GADGETDIR/idProduct
            printf "0x04E8" > $GADGETDIR/idVendor
            printf "rndis" > $ANDROID_USB/functions
            printf "0" > $GADGETDIR/bDeviceClass
            printf "$CONTROLLER" > $GADGETDIR/UDC
            printf "1" > $ANDROID_USB/enable
        else
            printf "$CONTROLLER" > $GADGETDIR/UDC
        fi'''
    ncm_block = '''        for _u in $CONFIGDIR/*/UDC; do
            [ -f "$_u" ] && [ -n "$(cat "$_u" 2>/dev/null)" ] && printf "" > "$_u" 2>/dev/null || true
        done
        [ -w /sys/class/udc/$CONTROLLER/device/mode ] && echo 1 > /sys/class/udc/$CONTROLLER/device/mode || true
        mkdir -p $GADGETDIR/strings/0x409 $GADGETDIR/configs/$CONFIGNAME/strings/0x409
        if mkdir -p $GADGETDIR/functions/rndis.usb0 2>/dev/null; then
            printf "0x0FCE" > $GADGETDIR/idVendor
            printf "0x7169" > $GADGETDIR/idProduct
            printf "$USBMODE" > $GADGETDIR/configs/$CONFIGNAME/strings/0x409/configuration
            ln -sf $GADGETDIR/functions/rndis.usb0 $GADGETDIR/configs/$CONFIGNAME/
            mkdir -p $GADGETDIR/functions/rndis_bam.rndis 2>/dev/null && ln -sf $GADGETDIR/functions/rndis_bam.rndis $GADGETDIR/configs/$CONFIGNAME/ 2>/dev/null || true
        else
            mkdir -p $GADGETDIR/functions/ncm.usb0
            printf "0x18d1" > $GADGETDIR/idVendor
            printf "0xd001" > $GADGETDIR/idProduct
            printf "ncm" > $GADGETDIR/configs/$CONFIGNAME/strings/0x409/configuration
            ln -sf $GADGETDIR/functions/ncm.usb0 $GADGETDIR/configs/$CONFIGNAME/
        fi
        printf "$SERIALNUMBER" > $GADGETDIR/strings/0x409/serialnumber
        printf "$MANUFACTURER" > $GADGETDIR/strings/0x409/manufacturer
        printf "$PRODUCT" > $GADGETDIR/strings/0x409/product
        printf "$CONTROLLER" > $GADGETDIR/UDC
        sleep 1'''
    assert rndis_block in mtp_sh, "Expected rndis block not found in mtp-configfs"
    mtp_sh = mtp_sh.replace(rndis_block, ncm_block)
    old_dhcp = '''    if grep usb0 /proc/net/dev >/dev/null
    then
       RNDIS_DEVICE=usb0
    else
       RNDIS_DEVICE=rndis0
    fi

    ifconfig $RNDIS_DEVICE 10.15.19.82 netmask 255.255.255.0

    mkdir -p /run/hybris-usb
    touch /run/hybris-usb/dhcpd4.lease

    echo "Configured for $USBMODE"

    dhcpd -f -4 -q -cf /etc/hybris-usb/dhcpd.conf -pf /run/hybris-usb/dhcpd4.pid -lf /run/hybris-usb/dhcpd4.lease $RNDIS_DEVICE'''
    new_dhcp = '''    for _d in usb0 ncm0 rndis0; do
       if grep -q "^[[:space:]]*${_d}:" /proc/net/dev; then
           RNDIS_DEVICE=$_d
           break
       fi
    done
    [ -z "$RNDIS_DEVICE" ] && RNDIS_DEVICE=usb0

    ifconfig $RNDIS_DEVICE 10.15.19.82 netmask 255.255.255.0 up

    mkdir -p /run/hybris-usb
    touch /run/hybris-usb/dhcpd4.lease

    echo "Configured for $USBMODE on $RNDIS_DEVICE"

    if command -v dhcpd >/dev/null 2>&1 && [ -f /etc/hybris-usb/dhcpd.conf ]; then
       dhcpd -f -4 -q -cf /etc/hybris-usb/dhcpd.conf -pf /run/hybris-usb/dhcpd4.pid -lf /run/hybris-usb/dhcpd4.lease $RNDIS_DEVICE
    elif [ -x /usr/sbin/dnsmasq ]; then
       pkill -f "dnsmasq.*--interface=$RNDIS_DEVICE" 2>/dev/null || true
       /usr/sbin/dnsmasq --interface=$RNDIS_DEVICE --bind-interfaces --port=0 --dhcp-range=10.15.19.100,10.15.19.120,12h --dhcp-leasefile=/run/hybris-usb/dhcpd4.lease --pid-file=/run/hybris-usb/dhcpd4.pid
    fi'''
    assert old_dhcp in mtp_sh, "Expected dhcpd block not found in mtp-configfs"
    mtp_sh = mtp_sh.replace(old_dhcp, new_dhcp)
    mtp_sh = mtp_sh.replace(
        "CONTROLLER=$(getprop sys.usb.controller)",
        'export HYBRIS_LD_LIBRARY_PATH="/android/system/lib64/bootstrap:/android/apex/com.android.runtime/lib64/bionic:/android/system/lib64"\n'
        'CONTROLLER=$(getprop sys.usb.controller 2>/dev/null)\n'
        '[ -z "$CONTROLLER" ] && CONTROLLER=$(ls /sys/class/udc 2>/dev/null | grep -v dummy | head -n 1)',
    )
    mtp_dst = os.path.join(ov_dir, "usr/sbin/mtp-configfs")
    os.makedirs(os.path.dirname(mtp_dst), exist_ok=True)
    with open(mtp_dst, "w") as f:
        f.write(mtp_sh)
    os.chmod(mtp_dst, 0o755)

    # 7. Patch /usr/lib/lxc-android/lxc-android-notify to include /android/system/lib64/bootstrap for Halium 16 bionic libc.so
    res_notify = subprocess.run(
        ["debugfs", "-R", "cat /usr/lib/lxc-android/lxc-android-notify", rootfs_img],
        capture_output=True, text=True, check=True,
    )
    notify_sh = res_notify.stdout
    old_hpath = 'HYBRIS_LD_LIBRARY_PATH="/android/system/apex/com.android.runtime/'
    new_hpath = 'HYBRIS_LD_LIBRARY_PATH="/android/system/lib64/bootstrap:/android/apex/com.android.runtime/${LIBDIR}/bionic:/android/system/apex/com.android.runtime/'
    if old_hpath in notify_sh and "/android/system/lib64/bootstrap:" not in notify_sh:
        notify_sh = notify_sh.replace(old_hpath, new_hpath)
    notify_dst = os.path.join(ov_dir, "usr/lib/lxc-android/lxc-android-notify")
    os.makedirs(os.path.dirname(notify_dst), exist_ok=True)
    with open(notify_dst, "w") as f:
        f.write(notify_sh)
    os.chmod(notify_dst, 0o755)

    # Normalize executables in adaptation-daria-zahedan
    for exe in (
        "device-hacks",
        "droid-get-bt-address.sh",
        "zahedan-apex-setup.sh",
        "zahedan-backlight-guard.py",
        "wait-for-android-apex.sh",
        "phoc-scale-persist.py",
        "set-phoc-scale.sh",
        "waydroid-fullscreen.sh",
    ):
        p_exe = os.path.join(ov_dir, "usr/lib/adaptation-daria-zahedan", exe)
        if os.path.exists(p_exe):
            os.chmod(p_exe, 0o755)


def apply_overlay_to_rootfs(ov_dir: str, rootfs_img: str) -> None:
    created_dirs = {"/"}
    cmds = []

    # Cache top-level & subtree dir checks using a batch debugfs call
    def dir_exists(remote_dir: str) -> bool:
        proc = subprocess.run(
            ["debugfs", "-R", f"stat {remote_dir}", rootfs_img],
            capture_output=True, text=True,
        )
        return proc.returncode == 0 and "Type: directory" in proc.stdout

    def ensure_dir(remote_dir: str) -> None:
        remote_dir = remote_dir.rstrip("/")
        if not remote_dir or remote_dir in created_dirs:
            return
        cur = ""
        for part in remote_dir.split("/"):
            if not part:
                continue
            cur += "/" + part
            if cur not in created_dirs:
                if not dir_exists(cur):
                    cmds.append(f"mkdir {cur}")
                created_dirs.add(cur)

    for cur, dirs, files in os.walk(ov_dir):
        dirs.sort()
        files.sort()
        rel = os.path.relpath(cur, ov_dir)
        remote_dir = "/" if rel == "." else "/" + rel
        ensure_dir(remote_dir)
        for fn in files:
            lp = os.path.join(cur, fn)
            rp = "/" + fn if rel == "." else f"{remote_dir}/{fn}"
            if os.path.islink(lp):
                cmds.append(f"rm {rp}")
                cmds.append(f"symlink {rp} {os.readlink(lp)}")
            else:
                st = os.lstat(lp)
                if rel.startswith("etc/sudoers.d"):
                    mode = 0o100440
                else:
                    mode = 0o100755 if (st.st_mode & stat.S_IXUSR) else 0o100644
                cmds.append(f"rm {rp}")
                cmds.append(f"write {lp} {rp}")
                cmds.append(f"set_inode_field {rp} mode 0{mode:o}")
                cmds.append(f"set_inode_field {rp} uid 0")
                cmds.append(f"set_inode_field {rp} gid 0")

    # Ensure .writable_image and clean apt binary caches if present
    cmds.append("rm /var/cache/apt/pkgcache.bin")
    cmds.append("rm /var/cache/apt/srcpkgcache.bin")

    with tempfile.NamedTemporaryFile("w", delete=False) as tf:
        tf.write("\n".join(cmds) + "\n")
        cmd_file = tf.name

    try:
        print(f"Applying {len(cmds)} debugfs operations to {rootfs_img}...")
        proc = subprocess.run(["debugfs", "-w", "-f", cmd_file, rootfs_img], capture_output=True, text=True)
        errs = [l for l in proc.stderr.splitlines() if "File not found by ext2_lookup" not in l and l.strip()]
        if errs:
            print("debugfs notices (first 20):")
            for l in errs[:20]:
                print(" ", l)
            fatal = [l for l in errs if any(k in l.lower() for k in ("allocate", "no space", "error", "corrupt", "unable"))]
            if fatal:
                raise RuntimeError(f"Fatal debugfs errors: {fatal[:5]}")
        if proc.returncode != 0:
            raise RuntimeError(f"debugfs failed with rc={proc.returncode}")
    finally:
        os.unlink(cmd_file)

    print("Running e2fsck on updated rootfs.img...")
    rc = subprocess.call(["e2fsck", "-fy", rootfs_img])
    assert rc in (0, 1), f"e2fsck failed with rc={rc}"
    subprocess.check_call(["e2fsck", "-fn", rootfs_img])


def build_sideload_vendor_boot(dst_img: str) -> None:
    subprocess.check_call([
        "python3", MKBOOTIMG,
        "--ramdisk_type", "platform", "--ramdisk_name", "", "--vendor_ramdisk_fragment", VENDOR_RAMDISK,
        "--ramdisk_type", "recovery", "--ramdisk_name", "recovery", "--vendor_ramdisk_fragment", RECOVERY_RAMDISK,
        "--dtb", DTB_PATH,
        "--vendor_cmdline", "bootopt=64S3,32N2,64N2 androidboot.serialconsole=0",
        "--header_version", "4",
        "--vendor_boot", dst_img,
        "--base", "0x0",
        "--kernel_offset", "0x40080000",
        "--ramdisk_offset", "0x51100000",
        "--tags_offset", "0x47c80000",
        "--pagesize", "4096",
        "--dtb_offset", "0x47c80000",
    ])


def main() -> None:
    os.makedirs(OUT_DIR, exist_ok=True)
    staging = os.path.join(OUT_DIR, "staging")
    if os.path.exists(staging):
        shutil.rmtree(staging)

    os.makedirs(os.path.join(staging, "META-INF/com/google/android"), exist_ok=True)
    os.makedirs(os.path.join(staging, "tools"), exist_ok=True)
    os.makedirs(os.path.join(staging, "data"), exist_ok=True)
    os.makedirs(os.path.join(staging, "boot_imgs"), exist_ok=True)

    rootfs_dst = os.path.join(staging, "data/rootfs.img")
    print(f"Copying {BASE_ROOTFS} -> {rootfs_dst}...")
    subprocess.check_call(["cp", "--sparse=auto", BASE_ROOTFS, rootfs_dst])

    with tempfile.TemporaryDirectory() as ov_dir:
        build_overlay(ov_dir, rootfs_dst)
        apply_overlay_to_rootfs(ov_dir, rootfs_dst)

    if os.environ.get("ZAHDAN_ADAPT_DEBS"):
        from verify_waydroid import verify_waydroid
        verify_waydroid(rootfs_dst, os.environ["ZAHDAN_ADAPT_DEBS"])

    print("Building sideload vendor_boot.img (userdata /data/rootfs.img cmdline + 120Hz panel)...")
    shutil.copy2(OUT_BOOT, os.path.join(staging, "boot_imgs/boot.img"))
    shutil.copy2(OUT_INIT_BOOT, os.path.join(staging, "boot_imgs/init_boot.img"))
    build_sideload_vendor_boot(os.path.join(staging, "boot_imgs/vendor_boot.img"))

    with zipfile.ZipFile(OFFICIAL_ZIP, "r") as zf:
        with open(os.path.join(staging, "tools/busybox"), "wb") as bf:
            bf.write(zf.read("tools/busybox"))
    os.chmod(os.path.join(staging, "tools/busybox"), 0o755)

    for rel, content, mode in [
        ("META-INF/com/google/android/update-binary", UPDATE_BINARY, 0o755),
        ("META-INF/com/google/android/updater-script", UPDATER_SCRIPT, 0o644),
        ("setup.sh", SETUP_SH, 0o755),
    ]:
        p = os.path.join(staging, rel)
        with open(p, "w") as f:
            f.write(content)
        os.chmod(p, mode)

    if os.path.exists(OUT_ZIP):
        os.unlink(OUT_ZIP)
    print(f"Packing {OUT_ZIP} (this takes ~1-2 min for 4.5GB image)...")
    subprocess.check_call(["zip", "-4", "-r", OUT_ZIP, "."], cwd=staging)

    shutil.rmtree(staging)

    readme_name = f"README-TESTERS-{RELEASE_DATE}.txt"
    sums_name = f"SHA256SUMS-{RELEASE_DATE}"
    readme_testers = os.path.join(OUT_DIR, readme_name)
    with open(readme_testers, "w") as f:
        f.write(
            "Droidian Halium 16 (Linux 6.6.138) — Daria Bond I (zahedan) / Volla Phone Quintus (algiz)\n"
            "==========================================================================================\n\n"
            f"Release: {RELEASE_DATE}\n"
            f"Included inside {OUT_ZIP_NAME}:\n"
            "- boot.img (Linux 6.6.138 GKI v4 kernel)\n"
            "- init_boot.img (Halium LVM initrd w/ offline charger mode detection)\n"
            "- vendor_boot.img (volla-algiz DTB, 120Hz preferred panel module, userdata rootfs cmdline)\n"
            "- data/rootfs.img (Droidian Halium 16 arm64 rootfs w/ Android 16 libhybris, AIDL bluebinder + ofono-binder-plugin, all 447 modules, USB NCM/DHCP, and latest adaptation-daria-zahedan-configs/device-hacks)\n\n"
            "Tester Install Instructions (adb sideload):\n"
            "1. Boot into custom/LineageOS recovery on Daria Bond I (zahedan) or Volla Phone Quintus (algiz).\n"
            "2. Run Factory Reset / Format Data so /data is unencrypted.\n"
            "3. Choose Apply Update -> Apply from ADB.\n"
            "4. On host PC run:\n"
            f"     adb sideload {OUT_ZIP_NAME}\n"
            "5. Reboot system now.\n\n"
            "Notes:\n"
            "- First boot takes ~30-45 seconds.\n"
            "- Storage: the userdata filesystem auto-expands to fill the partition on boot (resize_userdata_if_needed); /data/rootfs.img is sized once at install (above) and not resized on boot.\n"
            "- Hotspot: MTK gen4m uses ap0 alongside wlan0 (nmcli dev wifi hotspot ifname ap0 ...).\n"
            "- Night Light is currently unsupported (wlroots hwcomposer backend exposes gamma_size=0).\n"
        )

    subprocess.check_call(
        f"sha256sum {OUT_ZIP_NAME} {readme_name} > {sums_name}",
        shell=True, cwd=OUT_DIR,
    )
    print("DONE:", OUT_ZIP)


if __name__ == "__main__":
    main()
