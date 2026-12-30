#!/bin/bash
# Build the pinned Halium 16 SensorFW packages in a disposable Debian trixie container.
set -euxo pipefail
src=${1:?source directory}
out=${2:?output directory}
version=0.14.8-1+droidian1+git20250414130959.feafda8.next.production+zahedan1
export LC_ALL=C.UTF-8
export DEB_BUILD_OPTIONS="parallel=4 nodocs"
export PKG_CONFIG_LIBDIR=/usr/lib/aarch64-linux-gnu/pkgconfig:/usr/share/pkgconfig:/usr/lib/pkgconfig
export CC=aarch64-linux-gnu-gcc AR=aarch64-linux-gnu-ar STRIP=aarch64-linux-gnu-strip
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

for p in libglibutil libgbinder; do
    cp -a "$src/$p" "$work/$p"
    make -C "$work/$p" -j4 KEEP_SYMBOLS=1 LIBDIR=usr/lib/aarch64-linux-gnu
    make -C "$work/$p" install KEEP_SYMBOLS=1 DESTDIR=/ LIBDIR=usr/lib/aarch64-linux-gnu
    make -C "$work/$p" install-dev KEEP_SYMBOLS=1 DESTDIR=/ LIBDIR=usr/lib/aarch64-linux-gnu
done
cp -a "$src/android-headers" "$work/android-headers"
make -C "$work/android-headers" install PREFIX=/usr
test "$(pkg-config --modversion libgbinder)" = 1.1.57

cp -a "$src/sensorfw" "$work/sensorfw"
cd "$work/sensorfw"
cat > debian/changelog <<CHANGELOG
sensorfw-qt6 ($version) unstable; urgency=medium

  * Backport the Halium 16 AIDL sensor backend.

 -- Daria Bond I Droidian Port <dev@local>  Wed, 30 Dec 2026 16:27:00 +0000
CHANGELOG
printf 'libgbinder 1 libgbinder (>= 1.1.40)\n' > debian/shlibs.local
mkdir -p "$work/bin"
ln -s /usr/bin/aarch64-linux-gnu-qmake6 "$work/bin/qmake6"
export PATH="$work/bin:$PATH" QMAKECONFIG='-spec linux-g++' CXX=aarch64-linux-gnu-g++
test "$(qmake6 -query QT_VERSION)" = 6.8.2
dpkg-architecture -aarm64 -c 'debian/rules build'
dpkg-architecture -aarm64 -c 'debian/rules binary'
mkdir -p "$out"
for p in sensorfw-qt6 libsensorfw-qt6-hybris libsensorfw-qt6-plugins libsensorfw-qt6-configs; do
    cp "$work/${p}_${version}_arm64.deb" "$out/"
done
for p in libsensorfw-qt5-hybris libsensorfw-qt5-plugins; do
    cp "$work/${p}_${version}_all.deb" "$out/"
done
