#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# EXPERIMENTAL - DTS CANDIDATE ONLY - NOT BOOT TESTED - NOT FLASHABLE
#
#   make-candidate.sh <ax23-dts> <ref> <outdir> [a|b]
#     a (default): AX23-address-preserving layout (0001 only)
#     b:           reference layout variant (0001, then 0002)
#     ax23-dts: target/linux/qualcommax/dts/ipq5018-archer-ax23-v2.dts as committed
#               (LF line endings; sha256-checked)
#
# Writes, into <outdir> only (never into an OpenWrt tree):
#   ipq5018-qcn6122-wcss-sec.dtsi       reference ipq5018-qcn6122.dtsi, verbatim
#   ipq5018-archer-ax23-v2.dts          AX23 DTS + 0001-ax23-dts-wcss-sec-candidate.patch
# Both inputs are pinned by sha256.
set -eu

ax23dts=$(realpath "$1")
ref=$(realpath "$2")
out=$3
here=$(dirname "$(realpath "$0")")
mkdir -p "$out"

test "$(git -C "$ref" rev-parse HEAD)" = 13b4ecfdaf944be08f4bc467b88ef5744e155f4d
echo "0c2cc129c56cf7aa204e7602f822e7a1011714ae6ea86660d6b9613aae054006  $ref/target/linux/qualcommax/dts/ipq5018-qcn6122.dtsi" | sha256sum -c -
cp "$ref/target/linux/qualcommax/dts/ipq5018-qcn6122.dtsi" "$out/ipq5018-qcn6122-wcss-sec.dtsi"

cp "$ax23dts" "$out/ipq5018-archer-ax23-v2.dts"
echo "e7a59e653f137d49203619f001a24d65d580909b71096c4a983fc3de1b761291  $out/ipq5018-archer-ax23-v2.dts" | sha256sum -c -
patch -d "$out" -p1 --no-backup-if-mismatch < "$here/0001-ax23-dts-wcss-sec-candidate.patch"
case "${4:-a}" in
a) ;;
b) patch -d "$out" -p1 --no-backup-if-mismatch < "$here/0002-ax23-dts-variant-b-reference-layout.patch" ;;
*) echo "unknown variant ${4}" >&2; exit 2 ;;
esac
printf '%s\n' "DTS candidate written to $out (research only; not an image)."
