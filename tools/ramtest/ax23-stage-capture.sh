#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Passive, stage-aware AX23/AX21 RAM-test evidence collector.
# It never starts/stops services, loads modules, changes UCI, writes flash,
# changes radio state, or stores evidence on the router. Capture stdout on the
# operator PC. AX23_STAGE_ROOT exists only for isolated host fixtures.

set -u
ROOT=${AX23_STAGE_ROOT:-}
ROOT=${ROOT%/}
FAILS=0
UNKNOWNS=0
NOTES=0

p() { printf '%s%s' "$ROOT" "$1"; }
pass() { echo "PASS: $*"; }
fail() { echo "FAIL: $*"; FAILS=$((FAILS + 1)); }
unknown() { echo "UNKNOWN: $*"; UNKNOWNS=$((UNKNOWNS + 1)); }
note() { echo "NOT APPLICABLE: $*"; NOTES=$((NOTES + 1)); }
need() { [ -r "$(p "$1")" ]; }
readval() { cat "$(p "$1")" 2>/dev/null; }

status_result() {
	if [ "$FAILS" -gt 0 ]; then
		echo "STAGE RESULT: FAIL (stop; do not proceed)"
		exit 1
	fi
	if [ "$UNKNOWNS" -gt 0 ]; then
		echo "STAGE RESULT: UNKNOWN (gate not satisfied; do not proceed)"
		exit 2
	fi
	echo "STAGE RESULT: PASS"
	exit 0
}

usage() {
	cat <<'EOF'
Usage: ax23-stage-capture.sh A|B|C|D|E|F|G|H|I|J [before|after]

Set AX23_TEST_IMAGE_SHA256 and AX23_HARDWARE_REVISION on the operator PC.
Stages E-H also require the directly captured M1 values copied into
AX23_M1_KIB, AX23_M1_IMAGE_SHA256, AX23_M1_HARDWARE_REVISION, and
AX23_M1_CAPTURED_UTC. Stage I additionally requires the corresponding M2
values. No stage is automatically advanced or activated.
EOF
}

if [ "$#" -lt 1 ] || [ "$#" -gt 2 ]; then usage >&2; exit 64; fi
STAGE=$(printf '%s' "$1" | tr '[:lower:]' '[:upper:]')
PHASE=${2:-snapshot}
case "$STAGE" in A|B|C|D|E|F|G|H|I|J) ;; *) usage >&2; exit 64 ;; esac
case "$PHASE" in snapshot|before|after) ;; *) usage >&2; exit 64 ;; esac

case "$PHASE" in
	snapshot) ;;
	before|after) ;;
esac
TS=$(date -u '+%Y-%m-%dT%H:%M:%SZ' 2>/dev/null || echo unknown)
BOARD=$(readval /tmp/sysinfo/board_name | tr -cd 'A-Za-z0-9,._-')
RELEASE=$(sed -n 's/^DISTRIB_REVISION="\([^"]*\)"/\1/p' "$(p /etc/openwrt_release)" 2>/dev/null | tr -cd 'A-Za-z0-9._+-')
echo "AX23 staged diagnostic: stage=$STAGE phase=$PHASE utc=$TS"
echo "identity: board=${BOARD:-UNKNOWN} revision=${RELEASE:-UNKNOWN} hardware=${AX23_HARDWARE_REVISION:-UNKNOWN}"

IMAGE_SHA=$(printf '%s' "${AX23_TEST_IMAGE_SHA256:-}" | tr '[:upper:]' '[:lower:]')
case "$IMAGE_SHA" in
	''|*[!0-9a-f]*) unknown "supply AX23_TEST_IMAGE_SHA256 from the tested artifact manifest" ;;
	*) [ "${#IMAGE_SHA}" -eq 64 ] && pass "image SHA-256 recorded: $IMAGE_SHA" || unknown "image SHA-256 must contain 64 hex digits" ;;
esac
[ -n "${AX23_HARDWARE_REVISION:-}" ] && pass "hardware revision recorded" || unknown "record the physical hardware revision/family without serial or MAC data"

module_loaded() {
	grep -q "^$1 " "$(p /proc/modules)" 2>/dev/null
}
cfg_get() {
	if [ -x "$(p /sbin/uci)" ]; then
		"$(p /sbin/uci)" -q get "$1" 2>/dev/null
	elif command -v uci >/dev/null 2>&1; then
		uci -q get "$1" 2>/dev/null
	else
		return 127
	fi
}
run_nss_status() {
	if [ -x "$(p /usr/sbin/nss-status)" ]; then
		"$(p /usr/sbin/nss-status)" 2>&1
	elif command -v nss-status >/dev/null 2>&1; then
		nss-status 2>&1
	else
		return 127
	fi
}
safe_nss_summary() {
	# Print only aggregate fields; never dump raw debugfs, addresses, SSIDs or
	# user-defined network names into an attached support log.
	printf '%s\n' "$1" | grep -E '^(NSS offload status:|  firmware:|  ECM:|  modules:|  verdict:|  Wi-Fi:|               no wifili|    \([^)]*not offloaded)' \
		| sed -E 's/([0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}/xx:xx:xx:xx:xx:xx/g; s/[0-9]{1,3}(\.[0-9]{1,3}){3}/x.x.x.x/g'
}
wireless_module_absent() {
	if module_loaded ath11k || module_loaded ath11k_ahb || module_loaded ath11k_pci; then
		return 1
	fi
	return 0
}
full_wired_gate() {
	local out pbuf manual
	manual=$(cfg_get nss.general.manual_activation) || { unknown "cannot read Stage 4a manual-activation state"; manual=''; }
	[ "$manual" = 0 ] && pass "manual gate explicitly cleared in volatile UCI for this test boot" || fail "manual gate must be explicitly 0 for wired NSS start (got ${manual:-unset})"
	if ! out=$(run_nss_status); then
		fail "nss-status unavailable; full NSS/ECM plane cannot be verified"
		return
	fi
	safe_nss_summary "$out"
	printf '%s\n' "$out" | grep -q '^NSS offload status: active$' || fail "NSS firmware plane is not active"
	printf '%s\n' "$out" | grep -Eq '^  firmware:.*12\.2' || fail "firmware identity is not verified as NSS 12.2"
	printf '%s\n' "$out" | grep -Eq '^  firmware:.*heartbeat [1-9][0-9]* pkts/s' || fail "NSS heartbeat is absent or zero"
	printf '%s\n' "$out" | grep -Eq '^  ECM: +loaded=1,' || fail "ECM is not loaded"
	printf '%s\n' "$out" | grep -Eq '^  verdict: +OFFLOAD ACTIVE$' || fail "nss-status does not report OFFLOAD ACTIVE"
	printf '%s\n' "$out" | grep -q '^  DSA nodes:' || fail "VLAN/DSA NSS nodes are not visible; verify NSS start followed by network restart"
	pbuf=$(readval /proc/sys/dev/nss/n2hcfg/extra_pbuf_core0)
	case "$pbuf" in
		''|*[!0-9]*) unknown "extra_pbuf_core0 unavailable; pbuf initialization is not proven" ;;
		0) fail "extra_pbuf_core0 is zero; pbuf pool initialization is incomplete" ;;
		*) pass "extra_pbuf_core0=$pbuf" ;;
	esac
}
flow_ownership_gate() {
	local sw hw out nftbin
	sw=$(cfg_get firewall.@defaults[0].flow_offloading) || { unknown "cannot read software flow-offload UCI setting"; sw=''; }
	hw=$(cfg_get firewall.@defaults[0].flow_offloading_hw) || { unknown "cannot read hardware flow-offload UCI setting"; hw=''; }
	[ "$sw" = 0 ] && pass "software flow offload explicitly disabled" || fail "software flow offload must be explicitly 0 (got ${sw:-unset})"
	[ "$hw" = 0 ] && pass "hardware flow offload explicitly disabled" || fail "hardware flow offload must be explicitly 0 (got ${hw:-unset})"
	if [ -x "$(p /usr/sbin/nft)" ]; then nftbin=$(p /usr/sbin/nft)
	elif command -v nft >/dev/null 2>&1; then nftbin=$(command -v nft)
	else unknown "nft utility unavailable; active flowtable state is unknown"; return
	fi
	out=$($nftbin list flowtables 2>&1) || { unknown "nft flowtable query failed"; return; }
	if printf '%s\n' "$out" | grep -Eq '^[[:space:]]*flowtable[[:space:]]'; then
		fail "an nft flowtable exists; ECM/flowtable ownership is not exclusive"
	else
		pass "no nft flowtable currently exists (direct administrative nft changes remain outside this snapshot)"
	fi
}
read_mem_kib() {
	awk '/^MemAvailable:/ {print $2; exit}' "$(p /proc/meminfo)" 2>/dev/null
}
metadata_match_m1() {
	local m1sha m1hw
	case "${AX23_M1_KIB:-}" in ''|*[!0-9]*) unknown "provide directly measured AX23_M1_KIB from Stage D"; return 1;; esac
	[ "$AX23_M1_KIB" -ge 37888 ] || { fail "recorded M1 is below the unchanged 37 MiB gate"; return 1; }
	m1sha=$(printf '%s' "${AX23_M1_IMAGE_SHA256:-}" | tr '[:upper:]' '[:lower:]')
	[ "$m1sha" = "$IMAGE_SHA" ] || { fail "M1 image SHA does not match this running image"; return 1; }
	m1hw=${AX23_M1_HARDWARE_REVISION:-}
	[ -n "$m1hw" ] && [ "$m1hw" = "${AX23_HARDWARE_REVISION:-}" ] || { fail "M1 hardware revision does not match this device"; return 1; }
	[ -n "${AX23_M1_CAPTURED_UTC:-}" ] || { unknown "record M1 capture UTC timestamp"; return 1; }
	pass "direct M1 record matches image and hardware; M1=${AX23_M1_KIB} kB at ${AX23_M1_CAPTURED_UTC}"
}
ath11k_param() {
	readval "/sys/module/ath11k/parameters/$1" | tr -d '\r\n'
}
phy_count() {
	local n=0 f
	for f in "$(p /sys/class/ieee80211)"/phy*; do [ -d "$f" ] && n=$((n + 1)); done
	echo "$n"
}

case "$STAGE" in
A)
	root_type=$(awk '$2=="/" {t=$3} END {print t}' "$(p /proc/mounts)" 2>/dev/null)
	case "$root_type" in rootfs|tmpfs|ramfs) pass "root filesystem is RAM ($root_type)";; *) fail "root filesystem is not a recognized RAM root ($root_type)";; esac
	need /proc/device-tree/ax23,ram-test-read-only && pass "RAM-test DT marker present" || fail "RAM-test read-only DT marker missing"
	[ ! -e "$(p /etc/uci-defaults/zz-stage4a-manual)" ] && pass "Stage 4a UCI-default script completed and was removed" || fail "Stage 4a UCI-default script is still pending; fail-closed manual gate must remain"
	count=0; writable=0
	for d in "$(p /sys/class/mtd)"/mtd[0-9]*; do
		[ -r "$d/flags" ] || continue
		count=$((count + 1)); flags=$(cat "$d/flags" 2>/dev/null)
		case "$flags" in 0x*|[0-9]*) ;; *) unknown "unreadable MTD flags for $(basename "$d")"; continue;; esac
		if [ $((flags & 0x400)) -ne 0 ]; then writable=$((writable + 1)); fi
	done
	[ "$count" -eq 16 ] && pass "exactly 16 MTD partitions enumerated" || fail "expected 16 MTD partitions, found $count"
	[ "$writable" -eq 0 ] && pass "all enumerated MTD partitions are kernel-marked read-only" || fail "$writable MTD partitions remain kernel-marked writable"
	ubi=0
	for d in "$(p /sys/class/ubi)"/ubi[0-9]*; do [ -d "$d" ] && ubi=$((ubi + 1)); done
	[ "$ubi" -eq 0 ] && pass "no UBI device attached" || fail "$ubi UBI device(s) attached; stop, Linux protection does not prove stock bootloader behavior"
	wireless_module_absent && pass "ath11k modules not loaded at initial read-only stage" || fail "ath11k already loaded; initial baseline is no longer valid"
	[ "$(cfg_get nss.general.manual_activation 2>/dev/null || true)" = 1 ] && pass "manual NSS activation gate configured" || fail "manual NSS activation gate is not 1"
	[ "$(cfg_get nss.general.wifi_offload 2>/dev/null || true)" = 0 ] && pass "Wi-Fi NSS configured disabled" || fail "wifi_offload is not explicitly 0"
	echo "NOTE: Linux MTD read-only flags do not verify stock bootloader TFTP/RAM behavior or persistent environment writes."
	;;
B)
	echo "operator prerequisite (separate volatile action; console access required):"
	echo "  uci -q set nss.general.manual_activation='0'   # do not commit"
	echo "  /etc/init.d/nss start                        # NSS DSA takeover may interrupt Ethernet"
	echo "  /etc/init.d/network restart                 # rebuild VLAN/DSA interfaces after takeover"
	echo "Run those commands only after Stage A PASS and with a recovery console. This tool runs none of them."
	full_wired_gate
	echo "NOTE: network-restart history is not inferable; active VLAN/DSA nodes and ECM are the current-state evidence."
	;;
C)
	full_wired_gate
	flow_ownership_gate
	echo "NOTE: direct administrative nft changes can race after this snapshot; do not change firewall/flowtable state during the experiment."
	;;
D)
	full_wired_gate
	flow_ownership_gate
	wireless_module_absent && pass "ath11k, ath11k_ahb and ath11k_pci are not loaded; valid pre-ath11k M1 stage" || fail "ath11k module is already loaded; this is not M1"
	[ "$(cfg_get nss.general.wifi_offload 2>/dev/null || true)" = 0 ] && pass "wifi_offload remains disabled for M1" || fail "wifi_offload must remain 0 for M1"
	if [ "$FAILS" -eq 0 ] && [ "$UNKNOWNS" -eq 0 ]; then
		M1=$(read_mem_kib)
		case "$M1" in ''|*[!0-9]*) unknown "MemAvailable could not be read";;
			*) echo "DIRECT M1: MemAvailable=${M1} kB image_sha256=$IMAGE_SHA hardware=${AX23_HARDWARE_REVISION} utc=$TS"
			   [ "$M1" -ge 37888 ] && pass "M1 meets the unchanged 37 MiB gate" || fail "M1 below 37 MiB; stop before ath11k";; esac
	else
		fail "M1 withheld because full wired/ECM/pbuf/flow-ownership prerequisites failed"
	fi
	echo "NEXT STAGE REQUIRES operator to copy this M1 value, image SHA, hardware revision and UTC into the Stage E environment."
	;;
E)
	metadata_match_m1 || :
	module_loaded ath11k && pass "ath11k core module loaded" || fail "ath11k core is not loaded; operator action required: modprobe ath11k"
	module_loaded ath11k_ahb && fail "ath11k_ahb has probed too early; do not continue this stage" || pass "ath11k_ahb is not loaded yet"
	echo "No module command was executed by this tool."
	;;
F)
	metadata_match_m1 || :
	module_loaded ath11k && pass "ath11k core module loaded" || fail "ath11k core not loaded"
	module_loaded ath11k_ahb && fail "ath11k_ahb already loaded; debug_mask ordering cannot be verified" || pass "ath11k_ahb has not probed"
	mask=$(ath11k_param debug_mask); offload=$(ath11k_param nss_offload)
	case "$mask" in 97|0x61|0X61) pass "debug_mask is 0x61 (readback $mask) before AHB probe";; *) fail "debug_mask must read back 0x61/97 before AHB probe (got ${mask:-unavailable})";; esac
	[ "$offload" = 0 ] && pass "nss_offload=0 before AHB probe" || fail "nss_offload must read 0 before AHB probe (got ${offload:-unavailable})"
	echo "No sysfs or module parameter was changed by this tool."
	;;
G)
	metadata_match_m1 || :
	module_loaded ath11k_ahb && pass "ath11k_ahb module loaded" || fail "ath11k_ahb has not loaded"
	phys=$(phy_count)
	[ "$phys" -eq 2 ] && pass "two PHYs registered after AHB/Q6/QMI initialization" || fail "expected two PHYs after AHB initialization; found $phys (inspect QSEE/Q6/QMI logs)"
	if [ -x "$(p /sbin/dmesg)" ]; then
		logs=$("$(p /sbin/dmesg)" 2>/dev/null | grep -Ei 'qsee|q6|remoteproc|qmi|ath11k|firmware|caldata|regulatory' | tail -35 | sed -E 's/([0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}/xx:xx:xx:xx:xx:xx/g; s/[0-9]{1,3}(\.[0-9]{1,3}){3}/x.x.x.x/g')
	elif command -v dmesg >/dev/null 2>&1; then
		logs=$(dmesg 2>/dev/null | grep -Ei 'qsee|q6|remoteproc|qmi|ath11k|firmware|caldata|regulatory' | tail -35 | sed -E 's/([0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}/xx:xx:xx:xx:xx:xx/g; s/[0-9]{1,3}(\.[0-9]{1,3}){3}/x.x.x.x/g')
	else
		unknown "dmesg unavailable; QSEE/Q6/QMI logs not inspected"
		logs=''
	fi
	if [ -n "$logs" ]; then
		printf '%s\n' "$logs"
		if printf '%s\n' "$logs" | grep -Ei 'fatal|failed|timeout|crash|oops|out of memory|allocation failed'; then
			fail "failure signature found in selected Q6/QMI/ath11k log lines"
		else
			pass "no selected Q6/QMI/ath11k failure signature found"
		fi
	else
		unknown "selected QSEE/Q6/QMI/ath11k kernel log lines are unavailable"
	fi
	echo "NOTE: two PHYs plus clean logs are diagnostic evidence, not proof of long-term Q6 recovery."
	;;
H)
	metadata_match_m1 || :
	module_loaded ath11k_ahb && pass "AHB radio driver loaded" || fail "ath11k_ahb not loaded"
	[ "$(phy_count)" -eq 2 ] && pass "two PHYs remain registered" || fail "two PHYs are not registered"
	[ "$(cfg_get nss.general.wifi_offload 2>/dev/null || true)" = 0 ] && pass "configured Wi-Fi NSS remains disabled" || fail "wifi_offload must remain 0 for M2"
	offload=$(ath11k_param nss_offload)
	[ "$offload" = 0 ] && pass "runtime ath11k nss_offload=0" || fail "runtime nss_offload must be 0 (got ${offload:-unavailable})"
	if [ "$FAILS" -eq 0 ] && [ "$UNKNOWNS" -eq 0 ]; then
		M2=$(read_mem_kib)
		case "$M2" in ''|*[!0-9]*) unknown "MemAvailable could not be read";;
			*) echo "DIRECT M2: MemAvailable=${M2} kB image_sha256=$IMAGE_SHA hardware=${AX23_HARDWARE_REVISION} utc=$TS"
			   [ "$M2" -ge 16384 ] && pass "M2 meets the unchanged 16 MiB diagnostic gate" || fail "M2 below 16 MiB; stop before any Wi-Fi NSS activation";; esac
	fi
	echo "NOTE: M2 diagnostic threshold is not a production Wi-Fi NSS RAM guarantee."
	;;
I)
	metadata_match_m1 || :
	case "${AX23_M2_KIB:-}" in ''|*[!0-9]*) unknown "provide directly measured AX23_M2_KIB from Stage H";;
		*) [ "$AX23_M2_KIB" -ge 16384 ] && pass "recorded M2 meets diagnostic gate" || fail "recorded M2 below 16 MiB";; esac
	[ "$(printf '%s' "${AX23_M2_IMAGE_SHA256:-}" | tr '[:upper:]' '[:lower:]')" = "$IMAGE_SHA" ] && pass "M2 image SHA matches" || fail "M2 image SHA does not match this boot"
	[ "${AX23_M2_HARDWARE_REVISION:-}" = "${AX23_HARDWARE_REVISION:-}" ] && pass "M2 hardware revision matches" || fail "M2 hardware revision does not match"
	[ -n "${AX23_M2_CAPTURED_UTC:-}" ] && pass "M2 capture timestamp recorded" || unknown "record M2 capture UTC timestamp"
	note "this passive tool never activates Wi-Fi NSS; a separate reviewed next-boot experiment is required"
	echo "Do not arm Wi-Fi NSS unless every prior gate passes and the activation procedure is approved for this exact image and device."
	;;
J)
	[ "$PHASE" = before ] || [ "$PHASE" = after ] || unknown "use phase before or after and capture both around one named workload"
	if out=$(run_nss_status); then
		safe_nss_summary "$out"
		printf '%s\n' "$out" | grep -A8 -E '^  Wi-Fi:.*NSS mode selected|firmware Wi-Fi data path' | sed -E 's/([0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}/xx:xx:xx:xx:xx:xx/g' || true
		printf '%s\n' "$out" | grep -q 'NSS mode selected' && pass "Wi-Fi NSS is configured/selected; this alone is not datapath proof" || fail "Wi-Fi NSS is not selected in current status"
		printf '%s\n' "$out" | grep -q 'packets since boot' && unknown "counters are cumulative; compare the before/after captures for positive deltas" || unknown "no per-radio packet evidence; registration/datapath remains unverified"
	else fail "nss-status unavailable"; fi
	echo "J evidence requires before/after deltas for both radios during the same controlled traffic flow; zero/unchanged counters do not prove offload."
	;;
esac

status_result
