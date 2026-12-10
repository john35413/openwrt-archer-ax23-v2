#!/usr/bin/env bash
set -euo pipefail

tree=${1:?usage: verify-built-artifacts.sh LINUX_BUILD_TREE}
config="$tree/.config"
test -s "$tree/arch/arm64/boot/Image"
test -s "$tree/vmlinux"
test -s "$tree/Module.symvers"
test -s "$tree/modules.order"

for setting in \
	CONFIG_NET_DSA=y \
	CONFIG_NET_DSA_REALTEK=y \
	CONFIG_NET_DSA_REALTEK_MDIO=y \
	CONFIG_NET_DSA_REALTEK_RTL8365MB=y \
	CONFIG_NET_DSA_TAG_RTL8_4=y \
	CONFIG_REALTEK_PHY=y \
	CONFIG_REGMAP=y; do
	grep -Fxq "$setting" "$config" || { echo "FAIL missing resolved $setting"; exit 1; }
done
grep -Fxq '# CONFIG_NET_DSA_REALTEK_SMI is not set' "$config" || {
	echo 'FAIL SMI must be disabled for the AX23 MDIO topology'
	exit 1
}

nm_bin=${NM:-nm}
command -v "$nm_bin" >/dev/null 2>&1 || { echo "FAIL nm command not found: $nm_bin"; exit 1; }
for symbol in realtek_mdio_probe rtl8365mb_get_family rtl8365mb_8021q_rcv rtl8365mb_init; do
	"$nm_bin" -an "$tree/vmlinux" | awk -v sym="$symbol" '$NF == sym { found=1 } END { exit !found }' || {
		echo "FAIL expected built-in symbol missing: $symbol"
		exit 1
	}
done
"$nm_bin" -an "$tree/vmlinux" | awk '$NF ~ /^__initcall__kmod_rtl8365mb.*rtl8365mb_init6$/ { found=1 } END { exit !found }' || {
	echo 'FAIL expected built-in RTL8365MB initcall missing'
	exit 1
}

if find "$tree/drivers/net/dsa/realtek" "$tree/net/dsa" -maxdepth 2 -name '*.ko' -type f 2>/dev/null | grep -Eq 'realtek|rtl8365|tag_rtl8_4'; then
	echo 'FAIL stale or unexpected Realtek module output found'
	exit 1
fi
if grep -E 'drivers/net/dsa/realtek/.*\.ko|net/dsa/tag_.*\.ko' "$tree/modules.order"; then
	echo 'FAIL Realtek module entry found in modules.order'
	exit 1
fi

sha256sum "$tree/arch/arm64/boot/Image" "$tree/vmlinux" "$tree/Module.symvers" "$config"
echo 'REALTEK_MDIO_BUILTIN_ARTIFACT=PASS'
