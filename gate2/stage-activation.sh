#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
set -eu

# Create an offline overlay in a new directory. No init or autoload is installed.
[ "$#" -eq 2 ] || { echo "usage: $0 external-module-tree new-overlay-dir" >&2; exit 2; }
src="$1"
dest="$2"
gate="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
mkdir -- "$dest"
install -D -m 0755 "$gate/ax23-nss-arm" "$dest/usr/sbin/ax23-nss-arm"
for rel in glue/qca-dwmac-nss.ko drv/qca-nss-drv.ko \
	clients/vlan/qca-nss-vlan.ko clients/pppoe/qca-nss-pppoe.ko \
	dsa/qca-dsa-nss.ko ecm/ecm.ko; do
	install -D -m 0644 "$src/$rel" "$dest/usr/lib/ax23-nss/${rel##*/}"
done
