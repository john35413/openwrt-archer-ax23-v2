#!/usr/bin/env python3
"""Host tests for `ax23_report.py r1analyze` on synthetic R1 OFF/ON captures.

The captures imitate what the R1 procedure produces: a UART/SSH console log
with prompts, stage-E snapshots, interrupt/affinity greps, the memtrace and
DHCP watch CSVs cat'ed on the console, and iperf3 client output from the PCs.
No firmware and no real addresses are used.
"""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TOOL = REPO / "tools/validation/ax23_report.py"
MEMHDR = ("uptime_s,phase,MemTotal,MemFree,MemAvailable,Buffers,Cached,Shmem,AnonPages,Slab,SReclaimable,SUnreclaim,"
          "KernelStack,PageTables,VmallocUsed,Percpu,untracked_kB,nss_skb_count,nss_pool_kB,nss_nbuf_alloc_errors,"
          "conntrack,ecm_conns,pcp_pages,free_o0_3,free_o4_7,free_o8_up,skbuff_head_objs,tcp_mem_pages,ath11k_in_flight,"
          "net_rx_cpu0,net_rx_cpu1,cpu0_busy,cpu0_total,cpu1_busy,cpu1_total")
DHCPHDR = ("uptime_s,dnsmasq_pid,iface_up,bridge_ipv4,forwarding_ports,udp67_sockets,udp67_rxq,udp67_drops,udp_in,"
           "udp_noports,udp_inerr,udp_rcvbuf,br_rx_packets,log_discover,log_offer,log_ack,signals")


def memtrace(avail, nbuf=None, stop=False):
    """idle0, burst1, idle1, ... with one idle phase per value in avail (idle MemAvailable, kB)."""
    rows, t, n0, n1, b0, b1 = [MEMHDR], 100, 1000, 1000, 1000, 1000
    phases = [p for i in range(len(avail)) for p in ((f"burst{i}",) if i else ()) + (f"idle{i}",)]
    nbuf = list(nbuf or [0] * len(phases)) + [0] * len(phases)
    for i, ph in enumerate(phases):
        idx = int(ph[4:] if ph.startswith("idle") else ph[5:])
        a = avail[idx] if ph.startswith("idle") else avail[idx - 1] - 8000
        for _ in range(6):
            t += 5
            if ph.startswith("burst"):
                n0, n1, b0, b1 = n0 + 900, n1 + 100, b0 + 400, b1 + 200
            rows.append(f"{t},{ph},245000,{a - 20000},{a},0,20000,1000,9000,30000,8000,22000,2000,600,9000,800,"
                        f"40000,1000,4000,{nbuf[i]},50,3,500,1000,2000,3000,4000,10,0,{n0},{n1},{b0},{t * 200},{b1},{t * 200}")
    if stop:
        rows.append("STOP: new OOM or allocation failure in kernel log")
    return "\n".join(rows) + "\n"


def ebloc(label, wifili):
    return (f"\n### evidence identity\nlabel={label}\nath11k.nss_offload={1 if label.startswith('on') else 0}\n"
            f"ath11k.debug_mask=0x0\n### NSS / ECM\n[/sys/kernel/debug/ecm/ecm_nss_ipv4/accelerated_count]\n3\n"
            f"[/sys/kernel/debug/qca-nss-drv/stats/wifili]\nrx_pkts = {wifili}\ntx_pkts = {wifili * 2}\n"
            f"fw_recovery_events=0\nalloc_failures=0\n")


def console(side, ce_cpu, wifili_delta, extra=""):
    pre, post = 1000, 1000 + wifili_delta
    ce = (f"{{n}}: 10 {{v}} GIC-0 {{i}} Level ce{{c}}" if ce_cpu else f"{{n}}: {{v}} 10 GIC-0 {{i}} Level ce{{c}}")
    irq = lambda v: "\n".join(ce.format(n=50 + c, v=v, i=200 + c, c=c) for c in (1, 2, 3))
    return (f"Booting Linux on physical CPU 0x0\n[    0.000000] Linux version 6.18.55\n"
            f"root@OpenWrt:/# cat /sys/module/ath11k/parameters/nss_offload\n{1 if side == 'on' else 0}\n"
            f"root@OpenWrt:/# sysctl vm.percpu_pagelist_high_fraction\nvm.percpu_pagelist_high_fraction = {100 if side == 'on' else 0}\n"
            f"root@OpenWrt:/# grep -E 'ce[0-9]|nss_' /proc/interrupts\n{irq(100)}\n"
            f"root@OpenWrt:/# grep . /proc/irq/*/smp_affinity_list\n"
            + "\n".join(f"/proc/irq/{50 + c}/smp_affinity_list:{ce_cpu}" for c in (1, 2, 3)) + "\n"
            + ebloc(f"{side}-5g-wan-r1-before", pre) + ebloc(f"{side}-5g-wan-r1-after", post)
            + f"root@OpenWrt:/# grep -E 'ce[0-9]|nss_' /proc/interrupts\n{irq(90000)}\n"
            + "root@OpenWrt:/# cat /tmp/ax23-dhcp/watch.csv\n" + DHCPHDR + "\n"
            + "100,1234,1,192.0.2.1/24,2,1,0,0,10,0,0,0,500,2,2,2,none\n"
            + "105,1234,1,192.0.2.1/24,2,1,0,0,12,0,0,0,600,3,3,3,none\n" + extra)


def iperf(mbps, band, direction):
    out = []
    for r, v in enumerate(mbps, 1):
        out += [f"### {band} {direction} rep {r}", f"iperf3 -c 198.51.100.2 -t 30 {'-R' if direction == 'down' else ''}",
                "[ ID] Interval           Transfer     Bitrate         Retr",
                f"[  5]   0.00-30.00  sec  400 MBytes  {v + 1:.1f} Mbits/sec    0             sender",
                f"[  5]   0.00-30.00  sec  400 MBytes  {v:.1f} Mbits/sec                  receiver", ""]
    return "\n".join(out)


def build(root, side, *, ce_cpu, wifili, tput, avail=(98000, 97500, 97800), nbuf=None, extra="", stop=False):
    d = Path(root) / side
    d.mkdir()
    (d / f"{side}-console.txt").write_text(console(side, ce_cpu, wifili, extra))
    (d / f"{side}-mem.csv").write_text(memtrace(avail, nbuf, stop))
    for band, vals in tput.items():
        for direction in ("down", "up"):
            (d / f"{side}-{band}-{direction}.txt").write_text(iperf(vals, band, direction))
    return d


OFF_T = {"5g": (81, 85, 83), "2.4g": (103, 101, 105)}
ON_T = {"5g": (300, 320, 310), "2.4g": (180, 175, 185)}


class R1Analyze(unittest.TestCase):
    def run_case(self, off_kw, on_kw):
        with tempfile.TemporaryDirectory() as td:
            off = build(td, "off", **off_kw)
            on = build(td, "on", **on_kw)
            r = subprocess.run([sys.executable, str(TOOL), "r1analyze", str(off), str(on)],
                               capture_output=True, text=True, timeout=120)
            return r

    def base(self, **kw):
        off = dict(ce_cpu=1, wifili=0, tput=OFF_T)
        on = dict(ce_cpu=1, wifili=50000, tput=ON_T)
        on.update(kw)
        return off, on

    def test_success(self):
        r = self.run_case(*self.base())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("**SUCCESS**", r.stdout)
        self.assertIn("COUNTER-LEVEL ACTIVITY on ON (1/1 pairs)", r.stdout)
        self.assertIn("| 5g down | 3 | 83.0 (81.0-85.0) | 3 | 310.0 (300.0-320.0) |", r.stdout)
        self.assertIn("| recovery verdict | RECOVERED", r.stdout)
        self.assertIn("| NET_RX share on CPU0 % | 90.0 | 90.0 |", r.stdout)
        self.assertNotIn("192.0.2.1", r.stdout)  # output is redacted

    def test_partial_when_one_band_does_not_improve(self):
        r = self.run_case(*self.base(tput={"5g": ON_T["5g"], "2.4g": (104, 102, 103)}))
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("**PARTIAL**", r.stdout)
        self.assertIn("NO CLEAR CHANGE", r.stdout)

    def test_regression_fails(self):
        r = self.run_case(*self.base(tput={"5g": (60, 62, 61), "2.4g": ON_T["2.4g"]}))
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("REGRESSED", r.stdout)
        self.assertIn("**FAILED**", r.stdout)

    def test_oops_and_firmware_crash_fail_once_each(self):
        crash = ("[  120.000000] Internal error: Oops: 0000000096000005 [#1] SMP\n"
                 "[  120.000000] Internal error: Oops: 0000000096000005 [#1] SMP\n"  # repeated dmesg dump
                 "[  130.100000] ath11k c000000.wifi: firmware crashed: MHI_CB_EE_RDDM\n")
        r = self.run_case(*self.base(extra=crash))
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("| kernel oops/BUG/panic | 0 | 1 |", r.stdout)
        self.assertIn("ON: radio firmware crash/recovery (1)", r.stdout)

    def test_nbuf_errors_and_memory_floor_fail(self):
        r = self.run_case(*self.base(nbuf=(0, 0, 3, 7, 7)))
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("ON nbuf_alloc_errors increased", r.stdout)
        r = self.run_case(*self.base(avail=(30000, 15000, 15000)))
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("below the 16 MiB M2 floor", r.stdout)
        r = self.run_case(*self.base(avail=(98000, 90000, 90000)))  # one-time pool: not a failure
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("RETAINED-POOL", r.stdout)

    def test_memtrace_stop_and_leak_fail(self):
        r = self.run_case(*self.base(stop=True))
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("memtrace stop condition", r.stdout)
        r = self.run_case(*self.base(avail=(98000, 80000, 60000, 40000)))
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("LEAK-SUSPECT", r.stdout)

    def test_irq_placement_mismatch_is_inconclusive(self):
        off = dict(ce_cpu=0, wifili=0, tput=OFF_T)
        on = dict(ce_cpu=1, wifili=50000, tput=ON_T)
        r = self.run_case(off, on)
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn("**INCONCLUSIVE**", r.stdout)
        self.assertIn("copy-engine interrupts are served on different CPUs OFF vs ON (ce1, ce2, ce3)", r.stdout)

    def test_missing_reps_and_contaminated_control(self):
        r = self.run_case(*self.base(tput={"5g": (300, 310), "2.4g": ON_T["2.4g"]}))
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertIn("INSUFFICIENT (<3 runs per side)", r.stdout)
        off = dict(ce_cpu=1, wifili=40000, tput=OFF_T)
        r = self.run_case(off, dict(ce_cpu=1, wifili=50000, tput=ON_T))
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("OFF shows wifili packet activity", r.stdout)

    def test_dhcp_failure_signal_is_reported_not_fixed(self):
        bad = "root@OpenWrt:/# sh /tmp/ax23-dhcp-diag.sh snapshot fail1\n### signals\nsignals=DHCP_CHECK_REFUSED\n"
        r = self.run_case(*self.base(extra=bad))
        self.assertIn("FAILURE SIGNALS: DHCP_CHECK_REFUSED", r.stdout)
        self.assertIn("map to the hypothesis table", r.stdout)

    def test_empty_and_usage(self):
        with tempfile.TemporaryDirectory() as td:
            (Path(td) / "a").mkdir()
            (Path(td) / "b").mkdir()
            r = subprocess.run([sys.executable, str(TOOL), "r1analyze", str(Path(td) / "a"), str(Path(td) / "b")],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, 2)
        self.assertEqual(subprocess.run([sys.executable, str(TOOL), "r1analyze", "x"], capture_output=True).returncode, 64)


if __name__ == "__main__":
    unittest.main()
