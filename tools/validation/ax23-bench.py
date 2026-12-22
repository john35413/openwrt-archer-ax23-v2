#!/usr/bin/env python3
"""Repeatable AX21/AX23 throughput/latency matrix around tools/ax23-ab-client.py.

  ax23-bench.py plan  --variant V [--conditions a,b]        print the matrix, run nothing
  ax23-bench.py run   --variant V --server S --output DIR --confirm-traffic [...]
  ax23-bench.py summarize DIR                               -> ax23_report.py bench

Traffic starts only with --confirm-traffic (operator choice). Each condition runs
--reps times (minimum 3) in interleaved order, so a slow drift does not land on a
single condition. Router snapshots before/after every run are the operator's
job (ax23-validate.sh E LABEL over UART/SSH); this tool prints where they belong.
No internet speed tests; endpoints must be controlled iperf3 servers started with
"iperf3 -s -J" (without -J, uploads have no one-second receiver goodput).
"""
import argparse
import itertools
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLIENT = HERE.parent / "ax23-ab-client.py"

# name: (client-side path label, iperf3 extra args, note)
CONDITIONS = {
    "lan-to-wan-tcp1":   ("wired-lan-to-wan", ["--streams", "1"], "wired client, server on WAN side"),
    "lan-to-wan-tcp4":   ("wired-lan-to-wan", ["--streams", "4"], ""),
    "wan-to-lan-tcp4":   ("wired-wan-to-lan", ["--streams", "4", "--reverse"], ""),
    "lan-wan-bidir":     ("wired-bidir", ["--streams", "4"], "run lan-to-wan and wan-to-lan clients together with --start-at-epoch"),
    "wan-to-router-tcp4": ("wan-to-router", ["--streams", "4"], "iperf3 -s on the router: N2H receive path without Wi-Fi or forwarding"),
    "lan-to-lan-tcp4":   ("wired-lan-to-lan", ["--streams", "4"], "two wired clients: switch only"),
    "wan-to-lan-udp64":  ("wired-wan-to-lan-udp64", ["--streams", "1", "--reverse", "--udp-bps", "50M", "--length", "64"], "small packets, about 98k packets/s"),
    "2g-local-tcp4":     ("2g-to-lan", ["--streams", "4"], "Wi-Fi client to a wired LAN server (local, not routed)"),
    "2g-local-udp":      ("2g-to-lan-udp", ["--streams", "1", "--udp-bps", "50M"], "controlled UDP load; raise only below measured TCP"),
    "5g-local-tcp4":     ("5g-to-lan", ["--streams", "4"], ""),
    "5g-local-udp":      ("5g-to-lan-udp", ["--streams", "1", "--udp-bps", "200M"], ""),
    "2g-wan-up":         ("2g-to-wan", ["--streams", "4"], "routed through NAT"),
    "2g-wan-down":       ("wan-to-2g", ["--streams", "4", "--reverse"], ""),
    "5g-wan-up":         ("5g-to-wan", ["--streams", "4"], ""),
    "5g-wan-down":       ("wan-to-5g", ["--streams", "4", "--reverse"], ""),
    "5g-wan-tcp1":       ("5g-to-wan", ["--streams", "1"], "single stream"),
    "wired+5g":          ("wired+5g", ["--streams", "4"], "two clients, separate server ports, common --start-at-epoch"),
    "2g+5g":             ("2g+5g", ["--streams", "4"], "two clients, separate server ports, common --start-at-epoch"),
}


def plan(args):
    conds = args.conditions.split(",") if args.conditions else list(CONDITIONS)
    bad = [c for c in conds if c not in CONDITIONS]
    if bad:
        sys.exit(f"unknown condition(s): {bad}")
    order = [(r, c) for r, c in itertools.product(range(1, args.reps + 1), conds)]
    return conds, order


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=["plan", "run", "summarize"])
    ap.add_argument("dir", nargs="?")
    ap.add_argument("--variant", default="UNSET", help="e.g. ramtest2-wifinss-off / ramtest3-wifinss-on")
    ap.add_argument("--conditions")
    ap.add_argument("--reps", type=int, default=3)
    ap.add_argument("--seconds", type=int, default=30)
    ap.add_argument("--server")
    ap.add_argument("--port", type=int, default=5201)
    ap.add_argument("--output", type=Path)
    ap.add_argument("--confirm-traffic", action="store_true")
    a = ap.parse_args()
    if a.action == "summarize":
        if not a.dir:
            ap.error("summarize needs DIR")
        return subprocess.call([sys.executable, str(HERE / "ax23_report.py"), "bench", a.dir])
    if a.reps < 3:
        ap.error("at least 3 repetitions per condition are required")
    conds, order = plan(a)
    if a.action == "plan" or not a.confirm_traffic:
        print(f"variant={a.variant} reps={a.reps} seconds={a.seconds} conditions={len(conds)} runs={len(order)}")
        for rep, c in order:
            label, extra, note = CONDITIONS[c]
            print(f"  run {rep} {c}: path={label} {' '.join(extra)}" + (f"  # {note}" if note else ""))
            print(f"    before: sh ax23-validate.sh E {a.variant}-{c}-r{rep}-before > {a.variant}-{c}-r{rep}-before.txt")
            print(f"    after:  sh ax23-validate.sh E {a.variant}-{c}-r{rep}-after  > {a.variant}-{c}-r{rep}-after.txt")
        if a.action == "run":
            print("NOT STARTED: add --confirm-traffic to generate traffic (operator decision).")
        return 0 if a.action == "plan" else 3
    if not a.server or not a.output:
        ap.error("run needs --server (controlled iperf3 endpoint) and --output")
    rc = 0
    for rep, c in order:
        label, extra, _ = CONDITIONS[c]
        if "+" in c or c == "lan-wan-bidir":
            print(f"SKIP {c}: multi-client condition; start one ax23-ab-client.py per client with --start-at-epoch")
            continue
        cmd = [sys.executable, str(CLIENT), "--server", a.server, "--port", str(a.port), "--variant", a.variant,
               "--path", label, "--run", f"{c}-r{rep}", "--output", str(a.output), "--seconds", str(a.seconds)] + extra
        print("RUN", " ".join(cmd), flush=True)
        rc |= subprocess.call(cmd)
    return rc


if __name__ == "__main__":
    sys.exit(main())
