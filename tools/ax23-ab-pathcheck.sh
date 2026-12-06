#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# ax23-ab-pathcheck.sh OUTDIR [INGRESS] [WIFI] [WAN]   (defaults: lan3 phy1-ap0 wan)
# Read-only. Confirms from an ax23-steer-ab run's samples.txt that each phase's
# load took the intended path, INGRESS rx -> routed -> WIFI tx:
#   INGRESS rx >= 10 MB, WIFI tx within 0.8..1.25 of INGRESS rx, WAN rx <= 2 %.
# A phase that fails is "NOT CONFIRMED" and must not be used in a comparison.
# Exit 0 only if every phase is confirmed.
[ -r "${1:-}/samples.txt" ] || { echo "usage: ax23-ab-pathcheck.sh OUTDIR [INGRESS] [WIFI] [WAN]" >&2; exit 2; }
awk -v ing="${2:-lan3}" -v wifi="${3:-phy1-ap0}" -v wan="${4:-wan}" '
$3 == "net" && ($5 == "rx_bytes" || $5 == "tx_bytes") {
	k = $2 SUBSEP $4 SUBSEP $5
	if (!(k in first)) first[k] = $6
	last[k] = $6
	if (!($2 in seen)) { seen[$2] = 1; order[++n] = $2 }
}
function d(p, dev, c) { return ((p, dev, c) in first) ? (last[p, dev, c] - first[p, dev, c]) / 1e6 : -1 }
END {
	bad = 0
	printf "%-8s %10s %10s %10s  %s\n", "phase", ing "_rx_MB", wifi "_tx_MB", wan "_rx_MB", "path"
	for (j = 1; j <= n; j++) {
		p = order[j]; ir = d(p, ing, "rx_bytes"); wt = d(p, wifi, "tx_bytes"); xr = d(p, wan, "rx_bytes")
		ok = (ir >= 10 && wt >= 0.8 * ir && wt <= 1.25 * ir && xr >= 0 && xr <= 0.02 * ir)
		if (!ok) bad++
		printf "%-8s %10.1f %10.1f %10.1f  %s\n", p, ir, wt, xr, ok ? "ok" : "NOT CONFIRMED"
	}
	if (n == 0) { print "PATH: no samples"; exit 1 }
	if (bad) { printf "PATH: %d of %d phases NOT CONFIRMED\n", bad, n; exit 1 }
	printf "PATH: all %d phases %s rx -> %s tx\n", n, ing, wifi
}' "$1/samples.txt"
