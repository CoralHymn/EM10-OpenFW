#!/usr/bin/env bash
set -euo pipefail

PREFIX="${1:-/opt/mn10300}"
JOBS="${JOBS:-$(nproc)}"
BINUTILS_VERSION="2.45"
GCC_VERSION="14.3.0"
BINUTILS_SHA256="c50c0e7f9cb188980e2cc97e4537626b1672441815587f1eab69d2a1bfbef5d2"
GCC_SHA256="e0dc77297625631ac8e50fa92fffefe899a4eb702592da5c32ef04e2293aca3a"

mkdir -p "$PREFIX"
PREFIX="$(cd "$PREFIX" && pwd)"
GCC="$PREFIX/bin/mn10300-elf-gcc"
SIGNATURE="$PREFIX/.em10-toolchain-signature"
SCRIPT_SHA256="$(sha256sum "$0" | awk '{print $1}')"
EXPECTED_SIGNATURE="$BINUTILS_VERSION $GCC_VERSION $SCRIPT_SHA256"

if [[ -x "$GCC" && -f "$SIGNATURE" ]] && [[ "$(cat "$SIGNATURE")" == "$EXPECTED_SIGNATURE" ]]; then
    echo "工具链缓存命中：$GCC"
    exit 0
fi

WORK="${TMPDIR:-/tmp}/em10-openfw-toolchain"
CACHE="${EM10_SOURCE_CACHE:-$WORK/downloads}"
rm -rf "$WORK"
mkdir -p "$WORK" "$CACHE"

download() {
    local name="$1"
    local url="$2"
    local expected="$3"
    local target="$CACHE/$name"
    if [[ ! -f "$target" ]]; then
        curl --fail --location --retry 3 --output "$target" "$url"
    fi
    echo "$expected  $target" | sha256sum --check --status
}

download "binutils-$BINUTILS_VERSION.tar.xz" \
    "https://ftp.gnu.org/gnu/binutils/binutils-$BINUTILS_VERSION.tar.xz" \
    "$BINUTILS_SHA256"
download "gcc-$GCC_VERSION.tar.xz" \
    "https://ftp.gnu.org/gnu/gcc/gcc-$GCC_VERSION/gcc-$GCC_VERSION.tar.xz" \
    "$GCC_SHA256"

tar -xJf "$CACHE/binutils-$BINUTILS_VERSION.tar.xz" -C "$WORK"
tar -xJf "$CACHE/gcc-$GCC_VERSION.tar.xz" -C "$WORK"

mkdir -p "$WORK/build-binutils"
cd "$WORK/build-binutils"
"$WORK/binutils-$BINUTILS_VERSION/configure" \
    --target=mn10300-elf \
    --prefix="$PREFIX" \
    --disable-nls \
    --disable-werror \
    --disable-gdb \
    --disable-sim \
    --disable-gprofng
make -j"$JOBS"
make install

export PATH="$PREFIX/bin:$PATH"

mkdir -p "$WORK/build-gcc"
cd "$WORK/build-gcc"
"$WORK/gcc-$GCC_VERSION/configure" \
    --target=mn10300-elf \
    --prefix="$PREFIX" \
    --enable-languages=c \
    --disable-shared \
    --enable-static \
    --with-newlib \
    --without-headers \
    --disable-libssp \
    --disable-libstdcxx \
    --disable-nls \
    --disable-multilib \
    --disable-threads
make -j"$JOBS" all-gcc all-target-libgcc
make install-gcc install-target-libgcc

"$GCC" -dumpmachine
"$GCC" --version | head -n 1
"$PREFIX/bin/mn10300-elf-ld" --version | head -n 1
printf '%s\n' "$EXPECTED_SIGNATURE" > "$SIGNATURE"
