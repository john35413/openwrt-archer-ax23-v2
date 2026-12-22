#!/usr/bin/env python3
"""Host tests for tools/ax23-steer-ab.sh and tools/ax23-steer-ab-report.py.

The harness runs against a fake /proc and /sys tree under every POSIX shell
found (dash, busybox ash, bash --posix). Nothing touches the host's real
/proc or /sys: every path is redirected with AX23_AB_* variables.
"""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
TOOL = Path(os.environ.get("AX23_AB_TOOL_UNDER_TEST", ROOT / "tools" / "ax23-steer-ab.sh"))
REPORT = ROOT / "tools" / "ax23-steer-ab-report.py"


def shells():
    found = []
    if shutil.which("dash"):
        found.append(["dash"])
    if shutil.which("busybox"):
        found.append(["busybox", "sh"])
    if shutil.which("bash"):
        found.append(["bash", "--posix"])
    return found


INTERRUPTS = """           CPU0       CPU1
 45:       1000      20000     GICv3 320 Edge      ce1
 64:       3000      2096825   GICv3 448 Edge      ce1
 65:       100       553514    GICv3 449 Edge      ce2
 66:       10        1000      GICv3 450 Edge      ce3
 72:       0         99860     GICv3 457 Edge      DP_EXT_IRQ
 73:       0         121154    GICv3 458 Edge      DP_EXT_IRQ
 79:       44231858  0         GICv3 431 Edge      nss_queue0
 80:       0         413610    GICv3 432 Edge      nss_queue1
"""

ORIGINAL_IRQ = {"45": "1", "64": "1", "65": "1", "66": "1", "72": "1", "73": "1", "79": "0", "80": "1"}
ORIGINAL_RPS = {"wan": "0", "lan3": "0", "eth0": "0", "br-lan": "2", "phy1-ap0": "0"}  # lan3: routed L3 port (Sply, #10)


class Fake:
    def __init__(self, root: Path):
        self.root = root
        self.proc = root / "proc"
        self.sys = root / "sys"
        self.run = root / "run"
        self.run.mkdir()
        self.counter = root / "clock"
        self.counter.write_text("1000\n")
        self.uci_file = root / "uci.txt"
        self.uci_file.write_text("nss.general.wifi_offload=0\n"
                                 "firewall.@defaults[0].flow_offloading=0\n")
        self.put(root / "board_name", "tplink,archer-ax23-v2\n")
        self.put(self.proc / "stat", "cpu  1 2 3 4 5 6 7\ncpu0 100 0 50 1000 0 5 40\ncpu1 100 0 50 1000 0 5 20\n")
        self.put(self.proc / "softirqs", "                    CPU0       CPU1\n"
                 "          NET_RX:   45239990     708862\n          NET_TX:          8          2\n"
                 "         TASKLET:     369325    3747012\n")
        self.put(self.proc / "interrupts", INTERRUPTS)
        self.put(self.proc / "net" / "softnet_stat",
                 "0000a000 00000000 00000001 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000\n"
                 "0000b000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000000 00000100 00000000 00000000 00000001\n")
        self.put(self.proc / "meminfo", "MemTotal: 183008 kB\nMemFree: 31240 kB\nMemAvailable: 47500 kB\nSlab: 30576 kB\n")
        self.put(self.proc / "modules", "ecm 1 0 - Live 0x0\nath11k 1 0 - Live 0x0\n")
        self.put(self.proc / "sys" / "vm" / "percpu_pagelist_high_fraction", "0\n")
        self.put(self.proc / "vmstat", "nr_free_pages 7810\nallocstall_normal 0\npgscan_kswapd 12\n")
        for irq, val in ORIGINAL_IRQ.items():
            self.put(self.proc / "irq" / irq / "smp_affinity_list", val + "\n")
        for dev, val in ORIGINAL_RPS.items():
            self.put(self.sys / "class" / "net" / dev / "queues" / "rx-0" / "rps_cpus", val + "\n")
            for c in ("rx_bytes", "tx_bytes", "rx_packets", "tx_packets", "rx_dropped", "tx_dropped"):
                self.put(self.sys / "class" / "net" / dev / "statistics" / c, "0\n")
        self.put(self.sys / "class" / "net" / "lo" / "statistics" / "rx_bytes", "0\n")
        self.n2h = self.sys / "kernel" / "debug" / "qca-nss-drv" / "stats" / "n2h"
        self.put(self.n2h, "\tn2h_rx_pkts                       = 2577365         common\n"
                 "\tn2h_rx_queue[0]_drops             = 100             drop\n"
                 "\tn2h_rx_queue[1]_drops             = 0               drop\n")
        self.uci = self.script("uci", f"""#!/bin/sh
[ "$1" = -q ] && shift
[ "$1" = get ] || exit 1
v=$(grep -F "$2=" "{self.uci_file}" | head -1 | cut -d= -f2-)
[ -n "$v" ] || exit 1
printf '%s\\n' "$v"
""")
        # Clock: every call advances one second and bumps the Wi-Fi counters a little.
        self.clock = self.script("clock", f"""#!/bin/sh
t=$(cat "{self.counter}"); t=$((t + 1)); echo "$t" > "{self.counter}"
b=$(cat "{self.sys}/class/net/phy1-ap0/statistics/tx_bytes"); echo $((b + 15000000)) > "{self.sys}/class/net/phy1-ap0/statistics/tx_bytes"
d=$(sed -n 's/.*queue.0._drops *= *\\([0-9]*\\).*/\\1/p' "{self.n2h}"); sed -i "s/= $d  /= $((d + 5))  /" "{self.n2h}"
echo "$t"
""")
        self.sleep = self.script("sleep", "#!/bin/sh\nexit 0\n")

    @staticmethod
    def put(path: Path, text: str):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def script(self, name, text):
        p = self.root / "bin" / name
        self.put(p, text)
        p.chmod(0o755)
        return p

    def env(self, **extra):
        e = dict(os.environ, AX23_AB_PROC=str(self.proc), AX23_AB_SYS=str(self.sys),
                 AX23_AB_RUN=str(self.run), AX23_AB_UCI=str(self.uci),
                 AX23_AB_BOARD=str(self.root / "board_name"), AX23_AB_SLEEP=str(self.sleep),
                 AX23_AB_CLOCK=str(self.clock))
        e.update(extra)
        return e

    def values(self):
        irq = {i: (self.proc / "irq" / i / "smp_affinity_list").read_text().strip() for i in ORIGINAL_IRQ}
        rps = {d: (self.sys / "class" / "net" / d / "queues" / "rx-0" / "rps_cpus").read_text().strip()
               for d in ORIGINAL_RPS}
        return irq, rps


PLAN = """# test plan
phase A0.1
phase R1.1
rps wan rx-0 2
phase I1.1
irq 64 0 ce1   # QCN6122 ce1
irq 65 0 ce2
phase A1.1
"""


class SteerAbTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.fake = Fake(self.root)
        self.out = self.root / "out"

    def tearDown(self):
        self.tmp.cleanup()

    def run_tool(self, shell, *args, env=None, stdin=""):
        return subprocess.run(shell + [str(TOOL), *args], env=env or self.fake.env(), input=stdin,
                              capture_output=True, text=True, timeout=60)

    def plan(self, text=PLAN):
        p = self.root / "plan.txt"
        p.write_text(text)
        return str(p)

    def assert_restored(self):
        irq, rps = self.fake.values()
        self.assertEqual(irq, ORIGINAL_IRQ)
        self.assertEqual(rps, ORIGINAL_RPS)
        self.assertEqual((self.fake.proc / "sys/vm/percpu_pagelist_high_fraction").read_text().strip(), "0")
        self.assertFalse((self.fake.run / "ax23-steer-ab").exists(), "state directory left behind")

    def test_full_run_restores_and_samples(self):
        for sh in shells():
            with self.subTest(shell=sh):
                self.setUp()
                r = self.run_tool(sh, "run", self.plan(), str(self.out), "--timed", "--seconds", "3", "--settle", "0")
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assert_restored()
                self.assertIn("applied rps wan rx-0 = 2", r.stdout)
                self.assertIn("applied irq 64 x = 0", r.stdout)
                self.assertIn("final state identical to the baseline", r.stdout)
                phases = (self.out / "phases.txt").read_text().split("\n")
                self.assertEqual([p.split()[0] for p in phases if p], ["A0.1", "R1.1", "I1.1", "A1.1"])
                self.assertTrue(all(p.endswith("1 done") for p in phases if p))
                samples = (self.out / "samples.txt").read_text()
                for kind in (" stat cpu0 ", " softirq NET_RX ", " irq 79 ", " softnet 1 ", " mem MemAvailable ", " net phy1-ap0 tx_bytes ", " n2hdrop 0 "):
                    self.assertIn(kind, samples)
                self.assertNotIn(" net lo ", samples)
                rep = subprocess.run([sys.executable, str(REPORT), str(self.out)], capture_output=True, text=True)
                self.assertEqual(rep.returncode, 0, rep.stderr)
                data = json.loads((self.out / "report.json").read_text())
                self.assertEqual(data["phases"]["R1.1"]["metrics"]["net"]["phy1-ap0"]["tx_mbps"], 120.0)
                self.assertEqual(data["phases"]["R1.1"]["metrics"]["n2h_dropped"], {"0": 15, "1": 0})
                self.tearDown()

    def test_nss_irq_is_refused(self):
        for sh in shells():
            with self.subTest(shell=sh):
                r = self.run_tool(sh, "run", self.plan("phase X.1\nirq 79 1 nss_queue0\n"), str(self.out), "--timed")
                self.assertNotEqual(r.returncode, 0)
                self.assertIn("NSS interrupt", r.stderr)
                self.assert_restored()
                self.assertFalse((self.out / "samples.txt").exists())

    def test_irq_name_mismatch_is_refused(self):
        for sh in shells():
            with self.subTest(shell=sh):
                r = self.run_tool(sh, "run", self.plan("phase X.1\nirq 64 0 ce2\n"), str(self.out), "--timed")
                self.assertNotEqual(r.returncode, 0)
                self.assertIn("numbers change across boots", r.stderr)
                self.assert_restored()

    def test_bad_mask_and_unknown_directive_rejected(self):
        for sh in shells():
            with self.subTest(shell=sh):
                r = self.run_tool(sh, "run", self.plan("phase X.1\nrps wan rx-0 4\nsysctl vm.x 1\n"), str(self.out), "--timed")
                self.assertNotEqual(r.returncode, 0)
                self.assertIn("mask must be 0, 1, 2 or 3", r.stderr)
                self.assertIn("unknown directive 'sysctl'", r.stderr)
                self.assert_restored()

    def test_readiness_gate_wifi_offload(self):
        self.fake.uci_file.write_text("nss.general.wifi_offload=1\n")
        for sh in shells():
            with self.subTest(shell=sh):
                r = self.run_tool(sh, "run", self.plan(), str(self.out), "--timed")
                self.assertEqual(r.returncode, 1)
                self.assertIn("wifi_offload is not 0", r.stderr)
                self.assert_restored()

    def test_readiness_gate_flow_offload(self):
        self.fake.uci_file.write_text("nss.general.wifi_offload=0\nfirewall.@defaults[0].flow_offloading=1\n")
        r = self.run_tool(shells()[0], "check")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("software flow offload is on", r.stderr)

    def test_low_memory_floor_refused(self):
        r = self.run_tool(shells()[0], "run", self.plan(), str(self.out), "--timed", "--min-avail-kb", "4096")
        self.assertEqual(r.returncode, 2)
        self.assertIn("below 8192 is refused", r.stderr)

    def test_memory_abort_restores(self):
        self.fake.put(self.fake.proc / "meminfo", "MemAvailable: 9000 kB\nSlab: 1 kB\n")
        for sh in shells():
            with self.subTest(shell=sh):
                r = self.run_tool(sh, "run", self.plan("phase R1.1\nrps wan rx-0 2\n"), str(self.root / ("mem-" + sh[0])),
                                  "--timed", "--seconds", "3", "--settle", "0")
                self.assertNotEqual(r.returncode, 0)
                self.assertIn("ABORT: MemAvailable 9000 kB < 16384 kB", r.stdout, r.stderr)
                self.assert_restored()

    def test_foreign_writer_marks_phase_invalid(self):
        # The third sleep call (inside the sampling loop of R1.1) rewrites br-lan,
        # as the packet_steering service would on an interface event.
        rps = self.fake.sys / "class" / "net" / "br-lan" / "queues" / "rx-0" / "rps_cpus"
        count = self.root / "sleeps"
        count.write_text("0\n")
        sleep = self.fake.script("sleep2", f"""#!/bin/sh
n=$(cat "{count}"); n=$((n + 1)); echo $n > "{count}"
[ $n = 3 ] && echo 0 > "{rps}"
exit 0
""")
        r = self.run_tool(shells()[0], "run", self.plan("phase R1.1\nrps wan rx-0 2\n"), str(self.out),
                          "--timed", "--seconds", "4", "--settle", "0", env=self.fake.env(AX23_AB_SLEEP=str(sleep)))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("INVALID: drift (foreign rps br-lan rx-0)", r.stdout)
        self.assertIn("R1.1 0 done", (self.out / "phases.txt").read_text())
        # the tool restores what it changed and reports the foreign change, it does not undo it
        self.assertEqual(self.fake.values()[1]["wan"], "0")
        self.assertIn("differs from the baseline", r.stdout)
        self.assertIn("br-lan", (self.out / "final.diff").read_text())

    def test_sigterm_restores(self):
        sleep = self.fake.script("sleep3", "#!/bin/sh\nkill -TERM $PPID\nexit 0\n")
        for sh in shells():
            with self.subTest(shell=sh):
                r = self.run_tool(sh, "run", self.plan("phase R1.1\nrps wan rx-0 2\nirq 64 0 ce1\n"), str(self.out),
                                  "--timed", env=self.fake.env(AX23_AB_SLEEP=str(sleep)))
                self.assertNotEqual(r.returncode, 0)
                self.assertIn("interrupted in phase R1.1", r.stdout)
                self.assert_restored()

    def test_restore_after_crash(self):
        state = self.fake.run / "ax23-steer-ab"
        state.mkdir()
        (state / "pid").write_text("999999\n")
        (state / "touched").write_text("rps wan rx-0 0\nirq 64 x 1\n")
        (self.fake.sys / "class/net/wan/queues/rx-0/rps_cpus").write_text("2\n")
        (self.fake.proc / "irq/64/smp_affinity_list").write_text("0\n")
        for sh in shells()[:1]:
            r = self.run_tool(sh, "status")
            self.assertIn("rps wan rx-0 0", r.stdout)
            r = self.run_tool(sh, "restore")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assert_restored()

    def test_second_run_refused_while_state_exists(self):
        (self.fake.run / "ax23-steer-ab").mkdir()
        r = self.run_tool(shells()[0], "run", self.plan(), str(self.out), "--timed")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("run 'restore' first", r.stderr)

    def test_operator_can_stop(self):
        r = self.run_tool(shells()[0], "run", self.plan(), str(self.out), "--seconds", "2", "--settle", "0", stdin="\nq\n")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("stopped by operator", r.stdout)
        self.assert_restored()

    def test_tool_never_calls_uci_set_or_writes_etc(self):
        text = TOOL.read_text()
        code = "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("#"))
        for forbidden in ("uci set", "uci commit", "$UCI\" -q set", "/etc/", "sysctl -w", "reload", "restart"):
            self.assertNotIn(forbidden, code)


    # Memory A/B: the single allowlisted sysctl is applied, sampled and restored.
    def test_pcp_applied_sampled_and_restored(self):
        for sh in shells():
            with self.subTest(shell=sh):
                out = self.root / ("pcp-" + sh[0])
                r = self.run_tool(sh, "run", self.plan("phase A0.1\nphase M1.1\npcp 100\nphase A1.1\n"), str(out),
                                  "--timed", "--seconds", "2", "--settle", "0")
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertIn("applied pcp vm x = 100", r.stdout)
                self.assertIn("restored pcp vm x -> 0", r.stdout)
                self.assert_restored()
                self.assertIn(" vmstat nr_free_pages 7810", (out / "samples.txt").read_text())
                self.assertIn("pcp vm x 0", (out / "baseline.snapshot").read_text())

    def test_rps_off_mask_zero_applied_and_restored(self):
        for sh in shells():
            with self.subTest(shell=sh):
                self.setUp()
                r = self.run_tool(sh, "run", self.plan("phase A0.1\nphase R3.1\nrps br-lan rx-0 0\nphase A1.1\n"),
                                  str(self.out), "--timed", "--seconds", "2", "--settle", "0")
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertIn("applied rps br-lan rx-0 = 0", r.stdout)
                self.assert_restored()
                self.tearDown()

    def test_shipped_plans_run_against_v08_fixture(self):
        """Every plan in research/steering-ab/plans must pass check_plan and restore cleanly."""
        plans = sorted((ROOT / "research" / "steering-ab" / "plans").glob("*.plan"))
        self.assertTrue(plans)
        for sh in shells():
            for plan in plans:
                with self.subTest(shell=sh, plan=plan.name):
                    self.setUp()
                    r = self.run_tool(sh, "run", str(plan), str(self.out), "--timed", "--seconds", "1", "--settle", "0")
                    self.assertEqual(r.returncode, 0, r.stdout[-800:] + r.stderr)
                    names = [l.split()[1] for l in plan.read_text().splitlines() if l.startswith("phase ")]
                    phases = [p.split() for p in (self.out / "phases.txt").read_text().splitlines()]
                    self.assertEqual([p[0] for p in phases], names)
                    self.assertTrue(all(p[1:] == ["1", "done"] for p in phases))
                    self.assertEqual((self.out / "final.diff").read_text(), "")
                    self.assert_restored()
                    self.tearDown()

    def test_pcp_range_refused(self):
        for bad in ("5", "1001", "x1"):
            r = self.run_tool(shells()[0], "run", self.plan(f"phase M1.1\npcp {bad}\n"), str(self.root / ("bad" + bad)), "--timed")
            self.assertNotEqual(r.returncode, 0)
            self.assertRegex(r.stderr, "fraction must be")
            self.assert_restored()


class ReportVerdictTest(unittest.TestCase):
    def load(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("report", REPORT)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def phase(self, valid, goodputs, p95=10.0, drops=0, n2h=0):
        return {"valid": valid, "metrics": {"softnet_dropped_total": drops, "n2h_dropped": {"0": n2h}},
                "client": [{"goodput_mbps": g, "loaded_p95_ms": p95} for g in goodputs]}

    def test_verdicts(self):
        mod = self.load()
        base = {f"A{i}.1": self.phase(True, [120 + i]) for i in range(4)}
        better = dict(base, **{f"R1.{i}": self.phase(True, [150]) for i in range(1, 4)})
        self.assertEqual(mod.verdicts(better, "A")["R1"], "better on every repetition")
        worse = dict(base, **{f"R1.{i}": self.phase(True, [100]) for i in range(1, 4)})
        self.assertEqual(mod.verdicts(worse, "A")["R1"], "worse on every repetition")
        overlap = dict(base, **{"R1.1": self.phase(True, [150]), "R1.2": self.phase(True, [121]), "R1.3": self.phase(True, [150])})
        self.assertEqual(mod.verdicts(overlap, "A")["R1"], "inconclusive (ranges overlap)")
        few = dict(base, **{"R1.1": self.phase(True, [150])})
        self.assertTrue(mod.verdicts(few, "A")["R1"].startswith("inconclusive (fewer than 3"))
        drops = dict(base, **{f"R1.{i}": self.phase(True, [150], drops=50) for i in range(1, 4)})
        self.assertTrue(mod.verdicts(drops, "A")["R1"].startswith("inconclusive (goodput up, but"))
        n2h = dict(base, **{f"R1.{i}": self.phase(True, [150], n2h=50) for i in range(1, 4)})
        self.assertTrue(mod.verdicts(n2h, "A")["R1"].startswith("inconclusive (goodput up, but"))
        latency = dict(base, **{f"R1.{i}": self.phase(True, [150], p95=40.0) for i in range(1, 4)})
        self.assertTrue(mod.verdicts(latency, "A")["R1"].startswith("inconclusive (goodput up, but"))
        invalid = dict(base, **{f"R1.{i}": self.phase(False, [150]) for i in range(1, 4)})
        self.assertEqual(mod.verdicts(invalid, "A")["R1"], "invalid (drift or abort in every repetition)")


if __name__ == "__main__":
    unittest.main()
