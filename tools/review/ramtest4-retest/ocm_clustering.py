#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""How OCM payload failures cluster inside download intervals (counter-only CSVs).

  python3 -I ocm_clustering.py correctness.csv experiment.csv

Per download run: intervals, failing intervals, share of failures in the worst
1/3 intervals, mean download rate, and Spearman rank correlation of the
per-interval failures with the other columns. Descriptive only.
shortcut: Spearman without ties correction, 5 s samples; fine to rank drivers, not to test them.
"""
import csv
import sys


def rank(v):
    o = sorted(range(len(v)), key=lambda i: v[i])
    r = [0.0] * len(v)
    i = 0
    while i < len(o):  # average ranks for ties
        j = i
        while j + 1 < len(o) and v[o[j + 1]] == v[o[i]]:
            j += 1
        for k in range(i, j + 1):
            r[o[k]] = (i + j) / 2
        i = j + 1
    return r


def corr(a, b):
    n = len(a)
    if n < 4:
        return None
    ma, mb = sum(a) / n, sum(b) / n
    sa = sum((x - ma) ** 2 for x in a) ** .5
    sb = sum((y - mb) ** 2 for y in b) ** .5
    return None if sa == 0 or sb == 0 else sum((x - ma) * (y - mb) for x, y in zip(a, b)) / (sa * sb)


def spearman(a, b):
    return corr(rank(a), rank(b))


COLS = ["wan_down_mbps", "n2h_rx_pkts", "n2h_tx_pkts", "wifili_tx_desc_alloc_fail", "wifili_tcl_ring_full",
        "wifili_tx_enqueue_drop", "wifili_tx_sent", "ocm_free_min", "ocm_fail_nopayload"]


def runs(rows):
    cur = []
    for r in rows:
        if r["dir"] == "down":
            cur.append(r)
        elif cur:
            yield cur
            cur = []
    if cur:
        yield cur


def main(paths):
    for p in paths:
        rows = list(csv.DictReader(open(p)))
        for k, v in enumerate(runs(rows)):
            f = [float(r["ocm_fail_payload"]) for r in v]
            tot = sum(f)
            top = sorted(f, reverse=True)
            third = max(1, len(f) // 3)
            mbps = sum(float(r["wan_down_mbps"]) for r in v) / len(v)
            print(f"{p} run{k}: n={len(f)} mean_down={mbps:.0f}Mbps failing={sum(1 for x in f if x)} total={tot:.0f}"
                  + (f" worst-third share={sum(top[:third]) / tot:.2f}" if tot else ""))
        d = [r for r in rows if r["dir"] == "down"]
        f = [float(r["ocm_fail_payload"]) for r in d]
        print(f"{p} ALL download n={len(d)} failing={sum(1 for x in f if x)} total={sum(f):.0f}")
        for c in COLS:
            rho = spearman(f, [float(r[c]) for r in d])
            print(f"  spearman(ocm_fail_payload, {c}) = {rho:.2f}" if rho is not None else f"  {c}: constant")


if __name__ == "__main__":
    main(sys.argv[1:])
