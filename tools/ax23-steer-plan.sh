#!/bin/sh
# SPDX-License-Identifier: GPL-2.0-only
# Resolve a steering plan template against the live interrupt table. READ-ONLY.
#
#   ax23-steer-plan.sh TEMPLATE [INTERRUPTS]   resolved plan on stdout (default /proc/interrupts)
#
# A template is an ax23-steer-ab.sh plan in which IRQs are named by their GIC
# hardware number, fixed by the device tree, instead of the Linux IRQ number,
# which follows probe order (it moves when ath11k is loaded by hand, as on the
# ramtest images):
#   irqh HWIRQ CPULIST NAME    ->  irq NUM CPULIST NAME
# Every other line is copied unchanged. Nothing is printed unless every irqh
# line resolves to exactly one interrupt of that name; nss_* is refused.
# Exit: 0 resolved, 1 refused, 64 usage.
set -u
[ "$#" -ge 1 ] && [ "$#" -le 2 ] || { sed -n '4,6p' "$0" | sed 's/^# \{0,1\}//' >&2; exit 64; }
TPL=$1
IRQS=${2:-/proc/interrupts}
[ -r "$TPL" ] || { echo "ax23-steer-plan: cannot read $TPL" >&2; exit 64; }
[ -r "$IRQS" ] || { echo "ax23-steer-plan: cannot read $IRQS" >&2; exit 64; }

awk -v irqs="$IRQS" '
BEGIN {
	ncpu = 0
	while ((getline l < irqs) > 0) {
		n = split(l, f, " ")
		if (!ncpu) { for (i = 1; i <= n; i++) if (f[i] ~ /^CPU[0-9]+$/) ncpu++; continue }
		if (f[1] !~ /^[0-9]+:$/ || n < ncpu + 4) continue
		chip = f[ncpu + 2]; hw = f[ncpu + 3]
		if (chip !~ /^GIC/) continue
		num = f[1]; sub(/:$/, "", num)
		cnt[hw]++; irq[hw] = num; name[hw] = f[n]
	}
	if (!ncpu) { print "ax23-steer-plan: no CPU header in " irqs > "/dev/stderr"; bad = 1 }
}
{
	line = $0; sub(/#.*/, "", line); split(line, w, " ")
	if (w[1] != "irqh") { out[++o] = $0; next }
	if (w[5] != "" || w[4] == "") { printf "line %d: irqh HWIRQ CPULIST NAME\n", NR > "/dev/stderr"; bad = 1; next }
	hw = w[2]
	if (w[4] ~ /^nss_/ || name[hw] ~ /^nss_/) { printf "line %d: hwirq %s is an NSS interrupt: refused\n", NR, hw > "/dev/stderr"; bad = 1; next }
	if (!(hw in cnt)) { printf "line %d: hwirq %s (%s) not in %s: radio not loaded?\n", NR, hw, w[4], irqs > "/dev/stderr"; bad = 1; next }
	if (cnt[hw] != 1) { printf "line %d: hwirq %s appears %d times: refused\n", NR, hw, cnt[hw] > "/dev/stderr"; bad = 1; next }
	if (name[hw] != w[4]) { printf "line %d: hwirq %s is %s, template says %s: refused\n", NR, hw, name[hw], w[4] > "/dev/stderr"; bad = 1; next }
	c = $0; sub(/^[^#]*/, "", c)
	out[++o] = sprintf("irq %s %s %s%s", irq[hw], w[3], w[4], (c != "" ? "   " c : "   # hwirq " hw))
}
END {
	if (bad) exit 1
	printf "# resolved from %s against %s\n", FILENAME, irqs
	for (i = 1; i <= o; i++) print out[i]
}' "$TPL"
