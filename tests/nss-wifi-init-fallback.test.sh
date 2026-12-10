#!/bin/sh
# Verify the AX23 Wi-Fi NSS experiment cannot reach the NSS init script's
# early host-Wi-Fi fallback, which runs before the post-arm M1 probe gate.
set -eu

here="$(cd -- "$(dirname -- "$0")" && pwd)"
init="${NSS_TEST_INIT:-$here/../package/nss/nss-tools/files/nss-dwmac.init}"
root="$(mktemp -d)"
trap 'rm -rf "$root"' EXIT

# rc.common normally sources this file and calls start_service. For this
# focused test, source its function definitions with only OpenWrt helpers
# stubbed; no service, radio, or system configuration is changed.
sed 's|^\. /lib/functions\.sh$|# host-test stub|' "$init" > "$root/init.sh"
calls="$root/modprobe.calls"
: > "$calls"
export NSS_TEST_CALLS="$calls"

uci() {
	[ "${1:-}" = -q ] && shift
	[ "${1:-}" = get ] || return 1
	case "${2:-}" in
		nss.general.wifi_offload) printf '%s\n' "${NSS_TEST_WIFI_OFFLOAD:-0}" ;;
		nss.general.wifi_activation) printf '%s\n' "${NSS_TEST_WIFI_ACTIVATION:-}" ;;
		*) return 1 ;;
	esac
}
board_name() { printf '%s\n' "${NSS_TEST_BOARD:-tplink,archer-ax23-v2}"; }
logger() { :; }
modprobe() { printf '%s\n' "$*" >> "$NSS_TEST_CALLS"; }
. "$root/init.sh"

fail=0
check() {
	name="$1" want="$2" got="$3"
	if [ "$want" = "$got" ]; then
		printf 'PASS %s\n' "$name"
	else
		printf 'FAIL %s (wanted %s, got %s)\n' "$name" "$want" "$got"
		fail=$((fail + 1))
	fi
}

NSS_TEST_WIFI_OFFLOAD=1 NSS_TEST_WIFI_ACTIVATION=experimental
export NSS_TEST_WIFI_OFFLOAD NSS_TEST_WIFI_ACTIVATION
if wifi_load 0 >/dev/null 2>&1; then rc=0; else rc=$?; fi
check 'armed AX23 host fallback is refused' 1 "$([ "$rc" -ne 0 ] && echo 1 || echo 0)"
check 'armed AX23 does not probe any ath11k module' 0 "$(wc -l < "$calls" | tr -d ' ')"

NSS_TEST_WIFI_OFFLOAD=0 NSS_TEST_WIFI_ACTIVATION=
export NSS_TEST_WIFI_OFFLOAD NSS_TEST_WIFI_ACTIVATION
if wifi_load 0 >/dev/null 2>&1; then rc=0; else rc=$?; fi
check 'unarmed AX23 host fallback remains available' 0 "$rc"
check 'unarmed fallback loads the core and AHB bus driver' 1 "$(grep -c '^ath11k_ahb$' "$calls" || true)"

: > "$calls"
NSS_TEST_BOARD=vendor,other-board NSS_TEST_WIFI_OFFLOAD=1 NSS_TEST_WIFI_ACTIVATION=experimental
export NSS_TEST_BOARD NSS_TEST_WIFI_OFFLOAD NSS_TEST_WIFI_ACTIVATION
if wifi_load 0 >/dev/null 2>&1; then rc=0; else rc=$?; fi
check 'guard remains AX23-scoped for other NSS boards' 0 "$rc"
check 'other-board legacy fallback still reaches the bus driver' 1 "$(grep -c '^ath11k_ahb$' "$calls" || true)"

printf '%d failures\n' "$fail"
[ "$fail" -eq 0 ]
