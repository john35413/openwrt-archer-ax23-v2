#!/bin/sh
# Compile-only Wi-Fi NSS source overlay. Never changes the AX23 runtime default.
set -eu

core=$(realpath "$1")
ref=$(realpath "$2")
test "$(git -C "$core" rev-parse HEAD)" = 98b1185d039344553aaf8270d0661cfad4f0a54d
test "$(git -C "$ref" rev-parse HEAD)" = 13b4ecfdaf944be08f4bc467b88ef5744e155f4d
dst="$core/package/kernel/mac80211"
src="$ref/package/kernel/mac80211"
test -f "$dst/Makefile" && test -f "$src/Makefile"
test ! -e "$dst/patches/nss" && test ! -e "$dst/patches/nss-extra"

# The reference uses the same backports 7.2 source and carries the NSS
# build conditionals plus peer, Q6 recovery and 256 MiB ring/pool patches.
cp "$src/Makefile" "$dst/Makefile"
cp "$src/ath.mk" "$dst/ath.mk"
cp -R "$src/patches/nss" "$dst/patches/nss"
cp -R "$src/patches/nss-extra" "$dst/patches/nss-extra"
printf '%s\n' 'Staged pinned Wi-Fi NSS source for compile-only testing.'
printf '%s\n' 'The AX23 DTS still disables Wi-Fi NSS and wifi_offload remains 0.'
