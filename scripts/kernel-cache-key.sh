#!/usr/bin/env bash
# Fingerprint the repository-local inputs used to build the cached kernel,
# modules, and boot images. Use the same key in both producing workflows.
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
find deviceinfo kernel-modules.list volla-algiz.dtb \
    ramdisk-overlay vendor-ramdisk-overlay scripts/kernel-cache-key.sh \
    -type f -print0 \
    | LC_ALL=C sort -z \
    | xargs -0 sha256sum \
    | sha256sum \
    | awk '{print $1}'
