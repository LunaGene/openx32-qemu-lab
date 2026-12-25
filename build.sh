#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# From the project root. Requires an empty build directory, except for tarballs.
set -eu
src=$(pwd)
jobs=${JOBS:-4}
mkdir -p build
cd build
out=$(pwd)
if test -e qemu || test -e barebox; then
    echo "Use a fresh build directory. To rerun tests use python3 test.py." >&2
    exit 1
fi
fetch() {
    if ! test -f "$1"; then
        curl --fail --location --proto '=https' --output "$1.part" "$2"
        mv "$1.part" "$1"
    fi
    echo "$3  $1" | sha256sum -c -
}
fetch qemu.tar.xz https://download.qemu.org/qemu-11.2.0.tar.xz \
    baae6eac4a6dbeffaff194e23f0fe7f72514480071bb2d0f0e9b70c3b4aaded5
fetch barebox.tar.gz https://codeload.github.com/OpenMixerProject/barebox/tar.gz/617b42fc8ccf08004742ce1dc1f54522dbd447f8 \
    8f033e886e1584eccc6273fdf0c96b021dcbad61412858a8b8811658bfeabd9e
mkdir qemu barebox arm bb
tar -xf qemu.tar.xz -C qemu --strip-components=1
tar -xf barebox.tar.gz -C barebox --strip-components=1
patch -d qemu -p1 --fuzz=0 < "$src/compact.patch"
cp "$src/compact.mak" qemu/configs/devices/arm-softmmu/
(
    cd arm
    ../qemu/configure --target-list=arm-softmmu \
        --without-default-features --without-default-devices --with-devices-arm=compact \
        --enable-tcg --enable-fdt=system --enable-pixman \
        --disable-werror --disable-rust --disable-download --disable-docs \
        --disable-guest-agent --disable-tools --disable-debug-info --extra-cflags=-O1
    ninja -j "$jobs" qemu-system-arm
)
cp barebox/config_openx32_new bb/.config
export ARCH=arm CROSS_COMPILE=arm-none-eabi-
make -C barebox O="$out/bb" olddefconfig
make -C barebox O="$out/bb" -j "$jobs"
echo "Build complete. Run python3 test.py in the project root."
