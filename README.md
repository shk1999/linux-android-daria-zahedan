# Droidian Halium 16 Port — Daria Bond I (`zahedan`) / Volla Quintus (`algiz`)

Updated **Halium 16 / Linux 6.6.138 (GKI v4)** kernel, boot images, and Droidian adaptation packages for the **Daria Bond I (`zahedan`)** / **Volla Phone Quintus (`algiz`)** (MediaTek Dimensity 7050 / `mt6877`).

## Built Artifacts (`out/`)

| File | Description |
| --- | --- |
| `boot.img` (40 MiB) | GKI v4 boot image (`Linux 6.6.138-4k-g0fc93230a1f5-dirty`, OS 16.0.0, patch 2026-07, AVB hash footer) |
| `init_boot.img` (8 MiB) | GKI v4 init_boot with Halium LVM initrd (`/proc/bootconfig` offline `charger` mode detection, MT6877 USB telnet panic hook, AVB hash footer) |
| `vendor_boot.img` (22 MiB) | GKI v4 vendor_boot with `volla-algiz.dtb` (`mt6877`/`zahedan`), 120Hz-preferred `panel-boe-rm692e5-cmd.ko` in vendor ramdisk, recovery ramdisk, and cmdline `bootopt=64S3,32N2,64N2 androidboot.serialconsole=0 systempart=/dev/mapper/system` |
| `modules-6.6.138-daria-zahedan.tar.xz` (16 MiB) | All 447 stripped `.ko` modules (`kernel_device_modules-6.6` w/ 120Hz `panel-boe-rm692e5-cmd.ko`, `conninfra`, `connfem`, `wlan_drv_gen4m_6877`, `wmt_chrdev_wifi_connac2`, `bt_drv_6877`, `fmradio_drv_connac2x`, `gps_drv_dl_v030`, `mali_kbase_mt6877_r49`, `ccci_md_all`, `fpsgo_cus`, `sched_cus`) |
| `Image-6.6.138-daria-zahedan` | Uncompressed arm64 kernel `Image` |
| `Module.symvers` | Kernel symbol table for out-of-tree module builds |
| `adaptation-daria-zahedan_16.0.1_arm64.deb` | Droidian adaptation metapackage |
| `adaptation-daria-zahedan-configs_16.0.1_arm64.deb` | MT6877 Halium 16 configs (`gbinder` ApiLevel 36, AIDL `ofono` `mtk.conf` & `AutoSelectDataSim`, `modules-load.d` order, modprobe blacklists, `bluebinder` `hci_vhci`+binder drop-ins, `ap0` hotspot & torch udev rules, `zahedan-apex-setup` FW/APEX/depmod service, PulseAudio `wait-for-android-apex` drop-in, `zahedan-backlight-guard`, Phosh notch/gsk quirks, feedbackd theme, journald cap, `waydroid-fullscreen` helper) |
| `aidl-halium16-arm64.tar.gz` | Stripped arm64 AIDL `libglibutil 1.0.83`, `libgbinder 1.1.57`, `libgbinder-radio 1.6.7`, `bluebinder 1.0.22`, and patched `ofono-binder-plugin 1.1.44` (`SYSTEM=none`, ISIM UAF skipped) |
| `SHA256SUMS` | SHA-256 checksums for verification |

## Sources & Host Patch

- **GKI Kernel**: `ubports/.../kernel-android-common` branch `android15-6.6-halium` (**6.6.138**)
- **Device & MTK Modules**: `ubports/.../volla-phone-quintus/kernel-volla-mt6877-device-modules` & `kernel-volla-mt6877-modules` branch `halium-16.0`
- **Reference Configs**: `ubports/.../volla-algiz` (`halium-16.0`), `HelloVolla/droid-config-halium-algiz` (`halium-16.0`), `droidian-devices/adaptation-volla-algiz`
- **Toolchain**: Google `clang-r510928` (`main-kernel-build-2024`), `LLVM=1 LLVM_IAS=1`
- **Local patch applied**: Guarded PKCS#11 `ENGINE_*` code in `certs/extract-cert.c` with `OPENSSL_NO_ENGINE` / `OPENSSL_VERSION_NUMBER >= 0x40000000L` for Arch Linux host **OpenSSL 4.1.1**.

## Important Pre-Flash Check

Before flashing, connect your phone in Android (`adb`) and verify it has the **GKI v4 partition layout** (`init_boot_a`, `vendor_boot_a`, kernel 6.x):

```sh
adb shell uname -r
adb shell ls -l /dev/block/by-name/ | grep -E "boot|init_boot|vendor_boot|dtbo"
```

- If `init_boot_a` and `vendor_boot_a` **exist**: these GKI v4 images match your layout.
- If they **do NOT exist** (legacy header v2 `boot` + `dtbo` / 4.19 layout): **do not flash** these v4 images; rebuild against Linux `4.19.325` (`kernel-volla-mt6877` `halium-13.0` or `daria-community/kernel_daria_mt6877` `fifteen-qpr2`) for header v2 instead.

## Flashing Boot Images (Fastboot)

Always back up your current `boot_a`, `init_boot_a`, and `vendor_boot_a` first.

```sh
cd out
sha256sum -c SHA256SUMS

fastboot flash boot_a boot.img
fastboot flash init_boot_a init_boot.img
fastboot flash vendor_boot_a vendor_boot.img
```

## Installing Modules & Adaptation on the Droidian Rootfs

Because Droidian's official releases (`101.20261023` / `nightly`) currently publish up to `api33` (and `adaptation-hybris` defines up to `api34`), pair these images with a **Halium 16 `system.img` / vendor container** and a Droidian arm64 rootfs (with `rootfs.img` on userdata or flashed to `system_a`). Inside the mounted rootfs:

```sh
tar -xJf out/modules-6.6.138-daria-zahedan.tar.xz -C /path/to/rootfs/usr/
cp out/adaptation-daria-zahedan*.deb /path/to/rootfs/tmp/
# Inside chroot or booted shell:
dpkg -i /tmp/adaptation-daria-zahedan_16.0.1_arm64.deb \
        /tmp/adaptation-daria-zahedan-configs_16.0.1_arm64.deb
```

## Waydroid Full-Screen Display (1080×2400)

Waydroid's HWC sizes the Android display from the persistent Waydroid sizing
properties and the host compositor's `waydroid.display_scale`:

```text
Android display_width/height = persist.waydroid.width/height × display_scale
360 × 800 × 3.0              = 1080 × 2400
```

Working configuration:

- Host compositor: pristine `phosh` package `/usr/share/phosh/phoc.ini` sets
  `[output:HWCOMPOSER-1] scale = 3` (verified with `dpkg -V phosh`).
- Waydroid Android persistent properties:
  `persist.waydroid.width=360`, `persist.waydroid.height=800`,
  `persist.waydroid.multi_windows=false`.
- A fresh Waydroid session calibrates automatically to
  `waydroid.display_width=1080`, `waydroid.display_height=2400`,
  `waydroid.display_scale=3.000000`, `ro.sf.lcd_density=477`,
  and `wm size` reports `Physical size: 1080x2400`.
- Preserve `waydroid.stub_sensors_hal=1` in `/var/lib/waydroid/waydroid_base.prop`,
  the LMO Mali/MEOW GPU stack + HIDL gralloc4 overlay layers, and the pristine
  `/usr/share/waydroid-extra/images/vendor.img`
  (`md5 9fb70d112b0d6f6e0f408e459a6e2c1f`).

Do not apply runtime monitor-scale changes through Mutter's
`ApplyMonitorsConfig`; changing the scale that way wedged live HWC output
in testing. After a `phosh.service` restart, the old Waydroid session can
remain tracked by the root `waydroid-container.service`, causing
`RuntimeError: Already tracking a session`. The `waydroid-fullscreen` helper
cleanly stops that stale session, relaunches `waydroid show-full-ui` as the
`droidian` desktop user, and verifies the 1080×2400 calibration:

```sh
sudo waydroid-fullscreen status   # inspect Android sizing props, wm size, UI process
sudo waydroid-fullscreen ensure   # no-op if healthy; otherwise clean relaunch
sudo waydroid-fullscreen restart  # force a clean stop + relaunch
```

Source: `adaptation-daria-zahedan/usr/lib/adaptation-daria-zahedan/waydroid-fullscreen.sh`
(installed as `/usr/bin/waydroid-fullscreen`).

## Debugging

If early boot panics or cannot locate the rootfs, the Halium initrd brings up USB networking (`rndis`/`ncm`) on MT6877 (`11201000.usb0`) with DHCP and telnet:

```sh
telnet 192.168.2.15 23
```

## Rebuilding

- Kernel & boot images: `cd build-halium16 && ./build/build.sh -k -b workdir -o out`
- Adaptation source tree: `adaptation-daria-zahedan/` (contains full `debian/` packaging for `dpkg-buildpackage` / Droidian CI).
