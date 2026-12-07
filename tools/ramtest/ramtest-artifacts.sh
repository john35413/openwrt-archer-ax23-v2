#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# EXPERIMENTAL - RAM-test build helper for build-refb-ramtest.sh - research only
#
#   ramtest-artifacts.sh prevent <core>
#   ramtest-artifacts.sh precheck <bindir>
#   ramtest-artifacts.sh postcheck <bindir> <stamp>
#
# The AX23 v2 device recipe (target/linux/qualcommax/image/ipq50xx.mk) sets
#   ARTIFACTS := initramfs-factory.ubi
# whenever CONFIG_TARGET_ROOTFS_INITRAMFS=y, and include/image.mk builds
# ARTIFACTS whatever rootfs filesystems are enabled. That .ubi wraps the
# initramfs kernel for the NAND kernel volume: it is installable, so the RAM
# test must not produce it.
#
# prevent:   remove exactly those two lines from the AX23 v2 recipe, in the
#            disposable build tree only. The original is kept as
#            ipq50xx.mk.pre-ramtest and every run starts again from it. Any
#            other shape of the recipe is refused (nothing is guessed).
# precheck:  before make: refuse if <bindir> already holds an installable
#            image (stale output from an earlier build). Nothing is deleted.
# postcheck: after make: if the prevented AX23 initramfs-factory.ubi appears
#            anyway and is newer than <stamp>, remove that one file and verify
#            it is gone; then refuse if ANY installable image remains under
#            <bindir>. The gate itself is never relaxed.
# Exit: 0 ok, 3 unexpected recipe, 5 installable image present, 6 cleanup failed.
set -eu

# Same pattern as check-refb-ramtest.py part D (a test keeps the two equal).
export INSTALLABLE='(sysupgrade|factory|squashfs|ubifs|\.ubi$|\.ubifs$|\.img$|\.img\.gz$|\.bin$|\.trx$|\.chk$)'
EXPECTED='-tplink_archer-ax23-v2-initramfs-factory.ubi'

installable() { find "$1" -type f 2>/dev/null | awk -F/ '$NF ~ ENVIRON["INSTALLABLE"]' | sort; }

case "${1:-}" in
prevent)
	[ $# = 2 ] || { echo "usage: ramtest-artifacts.sh prevent <core>" >&2; exit 64; }
	mk=$2/target/linux/qualcommax/image/ipq50xx.mk
	[ -f "$mk" ] || { echo "no $mk" >&2; exit 3; }
	[ -f "$mk.pre-ramtest" ] || cp "$mk" "$mk.pre-ramtest"
	new=$mk.ramtest.$$
	awk '
	/^define Device\/tplink_archer-ax23-v2$/ { inb = 1; blocks++ }
	inb && /^[ \t]*ARTIFACTS[ \t]*:?=/ {
		if ($0 ~ /^[ \t]*ARTIFACTS[ \t]*:=[ \t]*initramfs-factory\.ubi[ \t]*$/) { a++; next }
		bad++
	}
	inb && /^[ \t]*ARTIFACT\// {
		if ($0 ~ /^[ \t]*ARTIFACT\/initramfs-factory\.ubi[ \t]*:=/) { b++; next }
		bad++
	}
	inb && /^endef$/ { inb = 0 }
	{ print }
	END { exit !(blocks == 1 && a == 1 && b == 1 && !bad) }
	' "$mk.pre-ramtest" > "$new" || {
		rm -f "$new"
		echo "refused: the AX23 v2 recipe does not have exactly one ARTIFACTS := initramfs-factory.ubi and its ARTIFACT/ rule" >&2
		exit 3
	}
	# exactly two lines removed, nothing else changed
	removed=$(diff "$mk.pre-ramtest" "$new" | grep -c '^<' || true)
	added=$(diff "$mk.pre-ramtest" "$new" | grep -c '^>' || true)
	[ "$removed" = 2 ] && [ "$added" = 0 ] || { rm -f "$new"; echo "refused: unexpected diff" >&2; exit 3; }
	mv "$new" "$mk"
	echo "prevented: AX23 v2 initramfs-factory.ubi artifact removed from $mk (original: $mk.pre-ramtest)"
	;;
precheck)
	[ $# = 2 ] || { echo "usage: ramtest-artifacts.sh precheck <bindir>" >&2; exit 64; }
	stale=$(installable "$2")
	[ -z "$stale" ] || {
		echo "refused: installable images already in $2 (move them out of the tree first; nothing was deleted):" >&2
		echo "$stale" >&2
		exit 5
	}
	echo "precheck: no installable image in $2"
	;;
postcheck)
	[ $# = 3 ] || { echo "usage: ramtest-artifacts.sh postcheck <bindir> <stamp>" >&2; exit 64; }
	[ -f "$3" ] || { echo "no stamp $3" >&2; exit 64; }
	for f in $(find "$2" -type f -name "*$EXPECTED" -newer "$3" 2>/dev/null); do
		echo "warning: prevented artifact appeared anyway, removing: $f"
		rm -f "$f" 2>/dev/null || true
		[ ! -e "$f" ] || { echo "refused: could not remove $f" >&2; exit 6; }
	done
	left=$(installable "$2")
	[ -z "$left" ] || { echo "refused: installable image produced:" >&2; echo "$left" >&2; exit 5; }
	echo "postcheck: no installable image in $2"
	;;
*)
	echo "usage: ramtest-artifacts.sh prevent <core> | precheck <bindir> | postcheck <bindir> <stamp>" >&2
	exit 64
	;;
esac
