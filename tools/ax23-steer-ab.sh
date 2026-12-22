#!/bin/sh
# ax23-steer-ab: attended, reversible RPS / IRQ-affinity A/B harness for the
# Archer AX23 v2 on v0.8 (wired NSS active, Wi-Fi on the host path).
#
# EXPERIMENTAL RESEARCH TOOL. It changes only three kinds of runtime values:
#   /sys/class/net/<dev>/queues/rx-<n>/rps_cpus
#   /proc/irq/<n>/smp_affinity_list
#   /proc/sys/vm/percpu_pagelist_high_fraction (memory A/B only)
# It never runs uci set/commit, never writes under /etc, never reloads a
# service and never touches the NSS interrupts (nss_*), ECM, packet_steering,
# vm.min_free_kbytes or any other sysctl. Every value it changes is restored at the end of each phase,
# on exit, on Ctrl-C and on TERM/HUP; "restore" repairs a crashed run. A
# reboot also returns everything, because nothing is persistent.
#
# Usage:
#   ax23-steer-ab.sh check
#   ax23-steer-ab.sh capture OUTDIR             # exact baseline snapshot only
#   ax23-steer-ab.sh run PLAN OUTDIR [--seconds N] [--settle N]
#                        [--min-avail-kb N] [--timed]
#   ax23-steer-ab.sh restore                    # after a crashed run
#   ax23-steer-ab.sh status
#
# Plan file, one directive per line ('#' starts a comment):
#   phase NAME                     start a phase (letters, digits, . _ -)
#   rps DEV rx-N HEXMASK           e.g. rps wan rx-0 2 (mask 0..3; 0 = RPS off)
#   irq NUM CPULIST NAME           e.g. irq 64 0 ce1   (NAME must match the
#                                  /proc/interrupts action name of NUM)
#   pcp FRACTION                   vm.percpu_pagelist_high_fraction: 0 (kernel
#                                  default, auto-tuned) or 8..1000
# Every phase starts from the restored baseline, so the experiments are
# independent; put baseline phases (no directives) between them (A-B-A).
set -u

PROC=${AX23_AB_PROC:-/proc}
SYS=${AX23_AB_SYS:-/sys}
RUN=${AX23_AB_RUN:-/tmp}
UCI=${AX23_AB_UCI:-uci}
BOARD=${AX23_AB_BOARD:-/tmp/sysinfo/board_name}
SLEEP=${AX23_AB_SLEEP:-sleep}
STATE=$RUN/ax23-steer-ab

SECONDS_PER_PHASE=30
SETTLE=5
MIN_AVAIL_KB=16384
TIMED=0
OUT=
CUR_PHASE=none

say() { printf '%s\n' "$*"; }
err() { printf 'ax23-steer-ab: %s\n' "$*" >&2; }
log() { [ -n "$OUT" ] && printf '%s %s\n' "$(date +%s)" "$*" >> "$OUT/events.log"; say "$*"; }
uci_get() { "$UCI" -q get "$1" 2>/dev/null || true; }
readv() { cat "$1" 2>/dev/null || true; }
now() { if [ -n "${AX23_AB_CLOCK:-}" ]; then "$AX23_AB_CLOCK"; else date +%s; fi; }

# ---------------------------------------------------------------- gates ---
online_cpus() {
	awk '/^cpu[0-9]+ / { n++ } END { print n + 0 }' "$PROC/stat"
}

irq_name() { # IRQ number -> last field of its /proc/interrupts line
	awk -v want="$1:" '$1 == want { print $NF; exit }' "$PROC/interrupts"
}

check_ready() {
	ok=0
	[ "$(readv "$BOARD")" = 'tplink,archer-ax23-v2' ] || { err 'not an Archer AX23 v2'; ok=1; }
	[ "$(online_cpus)" = 2 ] || { err 'expected 2 online CPUs'; ok=1; }
	[ "$(uci_get nss.general.enabled)" != 0 ] || { err 'wired NSS is disabled (nss.general.enabled=0)'; ok=1; }
	[ "$(uci_get nss.general.wifi_offload)" = 0 ] || { err 'nss.general.wifi_offload is not 0: not the host-path Wi-Fi control'; ok=1; }
	[ "$(uci_get 'firewall.@defaults[0].flow_offloading')" != 1 ] || { err 'software flow offload is on (must stay off under ECM)'; ok=1; }
	[ "$(uci_get 'firewall.@defaults[0].flow_offloading_hw')" != 1 ] || { err 'hardware flow offload is on'; ok=1; }
	grep -q '^ecm ' "$PROC/modules" 2>/dev/null || { err 'ECM module is not loaded'; ok=1; }
	grep -q ' nss_queue0$' "$PROC/interrupts" 2>/dev/null || { err 'no nss_queue0 interrupt: NSS is not armed'; ok=1; }
	return $ok
}

# ------------------------------------------------------------- snapshot ---
# One line per value: "rps DEV QUEUE VALUE" / "irq NUM VALUE". A single awk
# reads every file, so a per-second drift check stays cheap.
snapshot() {
	set -- "$SYS"/class/net/*/queues/rx-*/rps_cpus "$PROC"/irq/[0-9]*/smp_affinity_list \
		"$PROC"/sys/vm/percpu_pagelist_high_fraction
	files=
	for f in "$@"; do [ -r "$f" ] && files="$files $f"; done
	[ -n "$files" ] || return 0
	# shellcheck disable=SC2086
	awk 'FNR == 1 {
		n = split(FILENAME, p, "/")
		if (p[n] == "rps_cpus") printf "rps %s %s %s\n", p[n - 3], p[n - 1], $0
		else if (p[n] == "percpu_pagelist_high_fraction") printf "pcp vm x %s\n", $0
		else printf "irq %s %s\n", p[n - 1], $0
	}' $files | sort
}

path_of() { # kind a b -> sysfs/procfs path
	case "$1" in
	rps) printf '%s/class/net/%s/queues/%s/rps_cpus' "$SYS" "$2" "$3" ;;
	irq) printf '%s/irq/%s/smp_affinity_list' "$PROC" "$2" ;;
	pcp) printf '%s/sys/vm/percpu_pagelist_high_fraction' "$PROC" ;;
	esac
}

# Hex masks may be printed with leading zeros or comma groups; compare as numbers.
# POSIX sh has no local variables: helpers use _-prefixed names so they never
# clobber the caller's loop variables.
same_value() { # kind expected actual
	case "$1" in
	rps)
		_sv1=$(printf '%s' "$2" | tr -d ',' | sed 's/^0*//'); _sv2=$(printf '%s' "$3" | tr -d ',' | sed 's/^0*//')
		[ "${_sv1:-0}" = "${_sv2:-0}" ] ;;
	irq|pcp) [ "$2" = "$3" ] ;;
	esac
}

write_value() { # kind a b value
	_wp=$(path_of "$1" "$2" "$3")
	[ -w "$_wp" ] || return 1
	(printf '%s\n' "$4" > "$_wp") 2>/dev/null
}

# -------------------------------------------------------- state/restore ---
# $STATE/baseline : full snapshot taken before the first change
# $STATE/touched  : "kind a b original" for every value changed (append-only)
# $STATE/expected : "kind a b value" applied by the current phase
lock() {
	mkdir "$STATE" 2>/dev/null || { err "a run is active or crashed ($STATE exists): run 'restore' first"; return 1; }
	: > "$STATE/touched"; : > "$STATE/expected"
	printf '%s\n' "$$" > "$STATE/pid"
}

restore_touched() {
	[ -f "$STATE/touched" ] || return 0
	failed=0
	# newest first is irrelevant: the original value is recorded once per key
	while read -r kind a b orig; do
		[ -n "$kind" ] || continue
		cur=$(readv "$(path_of "$kind" "$a" "$b")")
		same_value "$kind" "$orig" "$cur" && continue
		if write_value "$kind" "$a" "$b" "$orig" &&
			same_value "$kind" "$orig" "$(readv "$(path_of "$kind" "$a" "$b")")"; then
			log "restored $kind $a $b -> $orig"
		else
			log "RESTORE FAILED $kind $a $b (want $orig, have $cur)"
			failed=1
		fi
	done < "$STATE/touched"
	: > "$STATE/expected"
	return $failed
}

finish() {
	rc=$?
	trap - EXIT INT TERM HUP
	[ -d "$STATE" ] || exit "$rc"
	[ "$(readv "$STATE/pid")" = "$$" ] || exit "$rc"
	if restore_touched; then
		if [ -n "$OUT" ]; then
			snapshot > "$OUT/final.snapshot"
			if diff "$STATE/baseline" "$OUT/final.snapshot" > "$OUT/final.diff" 2>&1; then
				log 'final state identical to the baseline snapshot'
			else
				log "WARNING: final state differs from the baseline (see final.diff); values this tool did not touch were changed by another writer"
			fi
		fi
		rm -rf "$STATE"
	else
		log "WARNING: restore incomplete; state kept in $STATE - rerun 'restore' or reboot"
		rc=3
	fi
	exit "$rc"
}

on_signal() { log "interrupted in phase $CUR_PHASE"; exit 130; }

record_original() { # kind a b
	grep -q "^$1 $2 $3 " "$STATE/touched" 2>/dev/null && return 0
	_ro=$(readv "$(path_of "$1" "$2" "$3")")
	printf '%s %s %s %s\n' "$1" "$2" "$3" "$_ro" >> "$STATE/touched"
}

# ------------------------------------------------------------ plan parse ---
valid_name() { case "$1" in ''|*[!A-Za-z0-9._-]*) return 1 ;; esac; }
valid_hexmask() { case "$1" in ''|*[!0-9a-fA-F]*) return 1 ;; esac; [ $((0x$1)) -le 3 ]; }
valid_cpulist() { case "$1" in 0|1|0-1|0,1) return 0 ;; esac; return 1; }

# Validate the whole plan before anything is changed. Prints phase count.
check_plan() {
	phases=0; line=0; bad=0
	set -f # plan words must never glob
	while IFS= read -r raw || [ -n "$raw" ]; do
		line=$((line + 1))
		set -- ${raw%%#*}
		[ $# -gt 0 ] || continue
		case "$1" in
		phase)
			[ $# = 2 ] && valid_name "$2" || { err "line $line: phase NAME"; bad=1; }
			phases=$((phases + 1)) ;;
		rps)
			[ "$phases" -gt 0 ] || { err "line $line: directive before the first phase"; bad=1; }
			[ $# = 4 ] && valid_name "$2" || { err "line $line: rps DEV rx-N HEXMASK"; bad=1; continue; }
			case "$3" in rx-[0-9]|rx-[0-9][0-9]) ;; *) err "line $line: queue must be rx-N"; bad=1 ;; esac
			valid_hexmask "$4" || { err "line $line: mask must be 0, 1, 2 or 3 (0 = RPS off)"; bad=1; }
			[ -w "$(path_of rps "$2" "$3")" ] || { err "line $line: $2/$3 has no writable rps_cpus"; bad=1; } ;;
		irq)
			[ "$phases" -gt 0 ] || { err "line $line: directive before the first phase"; bad=1; }
			[ $# = 4 ] || { err "line $line: irq NUM CPULIST NAME"; bad=1; continue; }
			case "$2" in ''|*[!0-9]*) err "line $line: IRQ must be a number"; bad=1; continue ;; esac
			valid_cpulist "$3" || { err "line $line: cpulist must be 0, 1, 0-1 or 0,1"; bad=1; }
			name=$(irq_name "$2")
			case "$name" in
			nss_*|'') err "line $line: IRQ $2 ('$name') is an NSS interrupt or does not exist: refused"; bad=1 ;;
			*) [ "$name" = "$4" ] || { err "line $line: IRQ $2 is '$name', plan says '$4': refused (numbers change across boots)"; bad=1; } ;;
			esac
			[ -w "$(path_of irq "$2" x)" ] || { err "line $line: IRQ $2 affinity is not writable"; bad=1; } ;;
		pcp)
			[ "$phases" -gt 0 ] || { err "line $line: directive before the first phase"; bad=1; }
			[ $# = 2 ] || { err "line $line: pcp FRACTION"; bad=1; continue; }
			case "$2" in ''|*[!0-9]*) err "line $line: fraction must be a number"; bad=1; continue ;; esac
			{ [ "$2" = 0 ] || { [ "$2" -ge 8 ] && [ "$2" -le 1000 ]; }; } || { err "line $line: fraction must be 0 or 8..1000"; bad=1; }
			[ -w "$(path_of pcp vm x)" ] || { err "line $line: vm.percpu_pagelist_high_fraction is not writable"; bad=1; } ;;
		*) err "line $line: unknown directive '$1'"; bad=1 ;;
		esac
	done < "$1"
	set +f
	[ "$phases" -gt 0 ] || { err 'plan has no phase'; bad=1; }
	[ $bad = 0 ] && printf '%s\n' "$phases"
	return $bad
}

# Print the directives of phase number $2 (1-based) of plan $1.
phase_lines() {
	awk -v want="$2" '{ sub(/#.*/, "") } NF == 0 { next }
		$1 == "phase" { n++; next } n == want { print }' "$1"
}
phase_name() {
	awk -v want="$2" '{ sub(/#.*/, "") } $1 == "phase" { n++; if (n == want) { print $2; exit } }' "$1"
}

apply_phase() { # plan index
	: > "$STATE/expected"
	phase_lines "$1" "$2" | while read -r kind a b c; do
		case "$kind" in
		rps) record_original rps "$a" "$b"; key_a=$a; key_b=$b; val=$c ;;
		irq) # re-check the name right before the write
			[ "$(irq_name "$a")" = "$c" ] || { log "IRQ $a name changed; skipped"; exit 1; }
			record_original irq "$a" x; key_a=$a; key_b=x; val=$b ;;
		pcp) record_original pcp vm x; key_a=vm; key_b=x; val=$a ;;
		esac
		if write_value "$kind" "$key_a" "$key_b" "$val" &&
			same_value "$kind" "$val" "$(readv "$(path_of "$kind" "$key_a" "$key_b")")"; then
			printf '%s %s %s %s\n' "$kind" "$key_a" "$key_b" "$val" >> "$STATE/expected"
			log "applied $kind $key_a $key_b = $val"
		else
			log "APPLY FAILED $kind $key_a $key_b = $val"
			exit 1
		fi
	done
}

# Returns non-zero when a value this phase set, or any baseline value this
# tool did not set, no longer holds (another writer: packet_steering,
# ax23-radio, nss-irq-affinity on a re-arm, a netdev re-creation).
drift() {
	snapshot > "$STATE/now"
	awk '
	function key() { return $1 " " $2 " " ($1 == "irq" ? "x" : $3) }
	function norm(k, v) { if (k ~ /^rps/) { gsub(/,/, "", v); sub(/^0+/, "", v); if (v == "") v = "0" } return v }
	FILENAME == ARGV[1] { want[key()] = $NF; next }
	FILENAME == ARGV[2] { base[key()] = $NF; next }
	{ now[key()] = $NF }
	END {
		for (k in want) if (norm(k, want[k]) != norm(k, now[k])) { print "applied " k; exit 1 }
		for (k in base) if (!(k in want) && norm(k, base[k]) != norm(k, now[k])) { print "foreign " k; exit 1 }
	}' "$STATE/expected" "$STATE/baseline" "$STATE/now"
}

# ------------------------------------------------------------- sampling ---
# One awk process per second reads every counter, so the sampling cost is the
# same in every phase.
sample() { # epoch phase
	nets=; vmstat=; n2h=
	[ -r "$PROC/vmstat" ] && vmstat=$PROC/vmstat
	n2h=$SYS/kernel/debug/qca-nss-drv/stats/n2h
	[ -r "$n2h" ] || n2h=
	for d in "$SYS"/class/net/*; do
		n=${d##*/}
		case "$n" in lo) continue ;; esac
		[ -r "$d/statistics/rx_bytes" ] || continue
		nets="$nets $d/statistics/rx_bytes $d/statistics/tx_bytes $d/statistics/rx_packets $d/statistics/tx_packets $d/statistics/rx_dropped $d/statistics/tx_dropped"
	done
	# shellcheck disable=SC2086
	awk -v t="$1" -v ph="$2" '
	FILENAME ~ /\/stat$/ && $1 ~ /^cpu[0-9]+$/ { printf "%s %s stat %s %s %s %s %s %s %s %s\n", t, ph, $1, $2, $3, $4, $5, $6, $7, $8; next }
	FILENAME ~ /softirqs$/ && $1 ~ /^(NET_RX|NET_TX|TASKLET):$/ { sub(":", "", $1); printf "%s %s softirq %s %s %s\n", t, ph, $1, $2, $3; next }
	FILENAME ~ /interrupts$/ && $1 ~ /^[0-9]+:$/ && $NF ~ /^(nss_|ce[0-9]|DP_EXT_IRQ|eth|wbm|reo|ppdu|host2|rxdma|tcl)/ { sub(":", "", $1); printf "%s %s irq %s %s %s %s\n", t, ph, $1, $2, $3, $NF; next }
	FILENAME ~ /softnet_stat$/ { printf "%s %s softnet %d %s %s %s %s\n", t, ph, FNR - 1, $1, $2, $3, $10; next }
	FILENAME ~ /meminfo$/ && $1 ~ /^(MemFree|MemAvailable|Slab|SUnreclaim|Percpu|AnonPages):$/ { sub(":", "", $1); printf "%s %s mem %s %s\n", t, ph, $1, $2; next }
	FILENAME ~ /vmstat$/ && $1 ~ /^(nr_free_pages|allocstall_normal|allocstall_movable|pgscan_kswapd|pgsteal_kswapd|compact_stall|kswapd_low_wmark_hit_quickly)$/ { printf "%s %s vmstat %s %s\n", t, ph, $1, $2; next }
	FILENAME ~ /stats\/n2h$/ && $1 ~ /^n2h_rx_queue\[[0-9]+\]_drops$/ { gsub(/[^0-9]/, " ", $1); split($1, q, " "); printf "%s %s n2hdrop %s %s\n", t, ph, q[2], $3; next }
	FILENAME ~ /statistics/ { n = split(FILENAME, p, "/"); printf "%s %s net %s %s %s\n", t, ph, p[n - 2], p[n], $1; next }
	' "$PROC/stat" "$PROC/softirqs" "$PROC/interrupts" "$PROC/net/softnet_stat" "$PROC/meminfo" $vmstat $n2h $nets
}

mem_available() { awk '$1 == "MemAvailable:" { print $2 }' "$PROC/meminfo"; }

extras() { # tag -> start/end-of-phase snapshots that are too large per second
	{
		printf '== %s %s\n' "$1" "$(date +%s)"
		for f in "$SYS"/kernel/debug/ath11k/*/tx_resource_stats; do
			[ -r "$f" ] && { printf -- '-- %s\n' "$f"; cat "$f"; }
		done
		for f in "$SYS"/kernel/debug/ecm/ecm_nss_ipv4/accelerated_count "$SYS"/kernel/debug/ecm/ecm_nss_ipv6/accelerated_count \
			"$PROC"/sys/dev/nss/rps/enable "$PROC"/sys/dev/nss/rps/pri_map; do
			[ -r "$f" ] && printf -- '-- %s\n%s\n' "$f" "$(cat "$f")"
		done
		command -v nss-status >/dev/null 2>&1 && [ "$PROC" = /proc ] && nss-status 2>&1
	} >> "$OUT/extras.txt"
}

run_phase() { # plan index
	CUR_PHASE=$(phase_name "$1" "$2")
	log "=== phase $2: $CUR_PHASE"
	if ! restore_touched; then log 'restore before phase failed: stopping'; return 2; fi
	if ! (apply_phase "$1" "$2"); then log "phase $CUR_PHASE could not be applied: restoring and stopping"; restore_touched; return 2; fi
	"$SLEEP" "$SETTLE"
	if [ "$TIMED" = 1 ]; then
		log "phase $CUR_PHASE: sampling now for ${SECONDS_PER_PHASE}s (client variant label: $CUR_PHASE)"
	else
		say "Phase $CUR_PHASE is applied. Start the client run now, labelled --variant $CUR_PHASE,"
		say "then press Enter here to begin ${SECONDS_PER_PHASE}s of sampling (q + Enter stops the run)."
		read -r answer || answer=q
		[ "$answer" != q ] || { log 'stopped by operator'; return 2; }
	fi
	extras "start $CUR_PHASE"
	valid=1; i=0
	while [ "$i" -lt "$SECONDS_PER_PHASE" ]; do
		t=$(now)
		sample "$t" "$CUR_PHASE" >> "$OUT/samples.txt"
		if why=$(drift); then :; else
			[ "$valid" = 1 ] && log "phase $CUR_PHASE INVALID: drift ($why)"
			valid=0
		fi
		avail=$(mem_available)
		if [ "${avail:-0}" -lt "$MIN_AVAIL_KB" ]; then
			log "ABORT: MemAvailable ${avail} kB < ${MIN_AVAIL_KB} kB"
			printf '%s %s %s\n' "$CUR_PHASE" "$valid" aborted >> "$OUT/phases.txt"
			return 2
		fi
		i=$((i + 1))
		"$SLEEP" 1
	done
	sample "$(now)" "$CUR_PHASE" >> "$OUT/samples.txt"
	extras "end $CUR_PHASE"
	printf '%s %s %s\n' "$CUR_PHASE" "$valid" done >> "$OUT/phases.txt"
	restore_touched || { log 'restore after phase failed'; return 2; }
	return 0
}

# ------------------------------------------------------------- commands ---
cmd_capture() {
	[ $# = 1 ] || { err 'capture OUTDIR'; return 2; }
	mkdir -p "$1" || return 1
	snapshot > "$1/baseline.snapshot"
	{
		cat "$PROC/interrupts"; echo; cat "$PROC/softirqs"; echo; cat "$PROC/net/softnet_stat"; echo
		cat "$PROC/meminfo"; echo
		for k in net.core.rps_default_mask net.core.rps_sock_flow_entries net.core.netdev_max_backlog \
			net.core.netdev_budget net.core.netdev_budget_usecs net.core.dev_weight \
			vm.min_free_kbytes vm.percpu_pagelist_high_fraction dev.nss.rps.enable; do
			f="$PROC/sys/$(printf '%s' "$k" | tr . /)"
			[ -r "$f" ] && printf '%s = %s\n' "$k" "$(cat "$f")"
		done
		for k in network.@globals[0].packet_steering nss.general.enabled nss.general.wifi_offload nss.general.enable_rps \
			'firewall.@defaults[0].flow_offloading' 'firewall.@defaults[0].flow_offloading_hw'; do
			printf '%s = %s\n' "$k" "$(uci_get "$k")"
		done
	} > "$1/baseline.context"
	say "baseline written to $1 ($(wc -l < "$1/baseline.snapshot") values)"
}

cmd_run() {
	[ $# -ge 2 ] || { err 'run PLAN OUTDIR [options]'; return 2; }
	plan=$1; OUT=$2; shift 2
	while [ $# -gt 0 ]; do
		case "$1" in
		--seconds) SECONDS_PER_PHASE=$2; shift ;;
		--settle) SETTLE=$2; shift ;;
		--min-avail-kb) MIN_AVAIL_KB=$2; shift ;;
		--timed) TIMED=1 ;;
		*) err "unknown option $1"; return 2 ;;
		esac
		shift
	done
	case "$SECONDS_PER_PHASE$SETTLE$MIN_AVAIL_KB" in *[!0-9]*) err 'numeric options only'; return 2 ;; esac
	[ "$MIN_AVAIL_KB" -ge 8192 ] || { err '--min-avail-kb below 8192 is refused'; return 2; }
	[ -r "$plan" ] || { err "no plan $plan"; return 2; }
	check_ready || { err 'readiness gates failed: nothing changed'; return 1; }
	nphases=$(check_plan "$plan") || { err 'plan rejected: nothing changed'; return 1; }
	mkdir -p "$OUT" || return 1
	[ ! -e "$OUT/samples.txt" ] || { err "$OUT already has samples: use a new directory"; return 1; }
	lock || return 1
	trap finish EXIT
	trap on_signal INT TERM HUP
	snapshot > "$STATE/baseline"
	cmd_capture "$OUT" > /dev/null
	cp "$plan" "$OUT/plan.txt"
	log "run start: $nphases phases, ${SECONDS_PER_PHASE}s each, settle ${SETTLE}s, abort below ${MIN_AVAIL_KB} kB available"
	k=1
	while [ "$k" -le "$nphases" ]; do
		run_phase "$plan" "$k" || return 1
		k=$((k + 1))
	done
	log 'run complete'
	return 0
}

cmd_restore() {
	[ -d "$STATE" ] || { say 'nothing to restore'; return 0; }
	pid=$(readv "$STATE/pid")
	if [ -n "$pid" ] && [ "$pid" != "$$" ] && kill -0 "$pid" 2>/dev/null; then
		err "run $pid is still active; stop it (Ctrl-C) instead"; return 1
	fi
	if restore_touched; then rm -rf "$STATE"; say 'restored'; else err 'restore incomplete; reboot returns all values'; return 3; fi
}

cmd_status() {
	if [ -d "$STATE" ]; then say "active/crashed run state in $STATE:"; cat "$STATE/touched"; else say 'no run state'; fi
}

main() {
	cmd=${1:-}; [ $# -gt 0 ] && shift
	case "$cmd" in
	check) check_ready && say 'ready' ;;
	capture) cmd_capture "$@" ;;
	run) cmd_run "$@" ;;
	restore) cmd_restore ;;
	status) cmd_status ;;
	*) sed -n '2,36p' "$0"; return 2 ;;
	esac
}

main "$@"
