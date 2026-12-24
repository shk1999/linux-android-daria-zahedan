#!/usr/bin/env python3
"""Fast, lock-free MediaTek Preloader -> FASTBOOT handshake over /dev/ttyACM0."""
import glob
import os
import select
import subprocess
import sys
import termios
import time

PORT = sys.argv[1] if len(sys.argv) > 1 else "/dev/ttyACM0"
TIMEOUT = float(sys.argv[2]) if len(sys.argv) > 2 else 90.0
MAGIC = b"FASTBOOT"


def fastboot_present():
    try:
        out = subprocess.check_output(["fastboot", "devices"], text=True, timeout=2).strip()
        if out:
            return out
    except Exception:
        pass
    for p in glob.glob("/sys/bus/usb/devices/*/idProduct"):
        try:
            d = os.path.dirname(p)
            vid = open(os.path.join(d, "idVendor")).read().strip()
            pid = open(p).read().strip()
            if (vid, pid) in (("0e8d", "201c"), ("18d1", "d00d")):
                return f"USB {vid}:{pid}"
        except Exception:
            pass
    return ""


def configure_tty(fd):
    attrs = termios.tcgetattr(fd)
    attrs[0] = 0
    attrs[1] = 0
    attrs[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
    attrs[3] = 0
    attrs[4] = termios.B115200
    attrs[5] = termios.B115200
    termios.tcsetattr(fd, termios.TCSANOW, attrs)


print(f"Waiting up to {TIMEOUT:.0f}s for {PORT} (MT65xx Preloader)...", flush=True)
deadline = time.time() + TIMEOUT
while time.time() < deadline:
    fb = fastboot_present()
    if fb:
        out = subprocess.check_output(["fastboot", "devices"], text=True).strip() or fb
        print(f"Device in fastboot: {out}", flush=True)
        sys.exit(0)

    if os.path.exists(PORT):
        fd = None
        try:
            fd = os.open(PORT, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
            configure_tty(fd)
            print(f"Opened {PORT}, sending FASTBOOT handshake...", flush=True)
            rx = b""
            t_end = time.time() + 2.5
            while time.time() < t_end:
                try:
                    os.write(fd, MAGIC)
                except OSError:
                    break
                r, _, _ = select.select([fd], [], [], 0.005)
                if r:
                    try:
                        chunk = os.read(fd, 256)
                        if chunk:
                            rx += chunk
                            if b"READY" in rx or b"FASTBOOT" in rx:
                                print(f"Preloader ACK: {rx!r}", flush=True)
                    except OSError:
                        pass
            os.close(fd)
            fd = None
            # Poll fastboot for up to 3.5s without missing next Preloader cycle
            fb_end = time.time() + 3.5
            while time.time() < fb_end:
                fb = fastboot_present()
                if fb:
                    time.sleep(0.5)
                    out = subprocess.check_output(["fastboot", "devices"], text=True).strip() or fb
                    print(f"Device in fastboot: {out}", flush=True)
                    sys.exit(0)
                if os.path.exists(PORT):
                    break
                time.sleep(0.15)
        except PermissionError:
            time.sleep(0.01)
        except OSError:
            time.sleep(0.02)
        finally:
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass
    else:
        time.sleep(0.01)

print("Timed out waiting for fastboot.", flush=True)
sys.exit(1)
