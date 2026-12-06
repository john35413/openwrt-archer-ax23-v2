#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Compile one board DTS to a DTB and back to text with the kernel's own dtc,
# the way the kernel build does (cpp, then dtc). Research only: no image.
#
#   compile-dtb.sh <linux-src> <openwrt-dts-dir> <dts> <outprefix> [extra-include-dir]
set -eu
K=$1 OD=$2 DTS=$3 OUT=$4 EXTRA=${5:-}
inc="-I $K/arch/arm64/boot/dts/qcom -I $K/include -I $K/scripts/dtc/include-prefixes -I $OD"
[ -n "$EXTRA" ] && inc="-I $EXTRA $inc"
cpp -nostdinc -undef -D__DTS__ -x assembler-with-cpp $inc -o "$OUT.pp.dts" "$DTS"
"$K/scripts/dtc/dtc" -q -I dts -O dtb -b 0 -i "$(dirname "$DTS")" -o "$OUT.dtb" "$OUT.pp.dts"
"$K/scripts/dtc/dtc" -q -I dtb -O dts -o "$OUT.dts" "$OUT.dtb"
"$K/scripts/dtc/dtc" -I dts -O dtb -o /dev/null "$OUT.pp.dts" 2> "$OUT.dtc-warnings.txt" || true
