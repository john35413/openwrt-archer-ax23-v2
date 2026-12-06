#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""ax23-ab-pathcheck.sh and the lan3-routed plan, against the v0.8 fixture.

The harness runs the shipped lan3 plan (--timed) while a stub clock moves
traffic along one path per case. The path check must confirm only lan3 -> phy1-ap0.
"""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_ax23_steer_ab as t  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools" / "ax23-steer-ab.sh"
CHECK = ROOT / "tools" / "ax23-ab-pathcheck.sh"
PLAN = ROOT / "research" / "steering-ab" / "plans" / "v08-lan3-routed-wifi.plan"
SHELLS = [s for s in (["dash"], ["busybox", "sh"], ["bash", "--posix"]) if shutil.which(s[0])]
CASES = {  # name -> (ingress device, egress device, bytes per second)
    "lan3-to-wifi": ("lan3", "phy1-ap0", 15000000),
    "wan-to-wifi": ("wan", "phy1-ap0", 15000000),
    "lan3-local-only": ("lan3", "br-lan", 15000000),
    "idle": ("lan3", "phy1-ap0", 0),
}


def make(root, case):
    fake = t.Fake(root)
    for dev in ("lan3", "wan", "phy1-ap0", "br-lan", "eth0"):
        for c in ("rx_bytes", "tx_bytes", "rx_packets", "tx_packets", "rx_dropped", "tx_dropped"):
            p = fake.sys / "class" / "net" / dev / "statistics" / c
            if not p.exists():
                t.Fake.put(p, "0\n")
    t.Fake.put(fake.sys / "class" / "net" / "lan3" / "queues" / "rx-0" / "rps_cpus", "0\n")
    ing, egr, rate = CASES[case]
    net = fake.sys / "class" / "net"
    fake.clock.write_text(f"""#!/bin/sh
t=$(cat "{fake.counter}"); t=$((t + 1)); echo "$t" > "{fake.counter}"
a=$(cat "{net}/{ing}/statistics/rx_bytes"); echo $((a + {rate})) > "{net}/{ing}/statistics/rx_bytes"
b=$(cat "{net}/{egr}/statistics/tx_bytes"); echo $((b + {rate})) > "{net}/{egr}/statistics/tx_bytes"
echo "$t"
""")
    return fake


class PathCheck(unittest.TestCase):
    def run_case(self, sh, case):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            fake = make(root, case)
            out = root / "out"
            r = subprocess.run(sh + [str(TOOL), "run", str(PLAN), str(out), "--seconds", "5", "--settle", "0", "--timed"],
                               env=fake.env(), capture_output=True, text=True, timeout=300)
            self.assertEqual(r.returncode, 0, r.stdout[-800:] + r.stderr[-800:])
            self.assertEqual((out / "final.diff").read_text(), "")
            phases = (out / "phases.txt").read_text().split()
            self.assertEqual(phases.count("done"), 31)
            return subprocess.run(sh + [str(CHECK), str(out)], capture_output=True, text=True)

    def test_lan3_to_wifi_confirmed(self):
        for sh in SHELLS:
            with self.subTest(shell=sh[0]):
                r = self.run_case(sh, "lan3-to-wifi")
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertIn("PATH: all 31 phases lan3 rx -> phy1-ap0 tx", r.stdout)

    def test_wrong_paths_not_confirmed(self):
        for sh in SHELLS:
            for case in ("wan-to-wifi", "lan3-local-only", "idle"):
                with self.subTest(shell=sh[0], case=case):
                    r = self.run_case(sh, case)
                    self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
                    self.assertIn("PATH: 31 of 31 phases NOT CONFIRMED", r.stdout)

    def test_plan_differs_from_published_only_in_r1_device(self):
        pub = (ROOT / "research" / "steering-ab" / "plans" / "v08-host-path-wifi.plan").read_text().splitlines()
        new = PLAN.read_text().splitlines()
        diff = [(a, b) for a, b in zip(pub, new) if a != b]
        self.assertEqual(len(pub), len(new))
        self.assertEqual({b for a, b in diff if not b.startswith("#")}, {"rps lan3 rx-0 2"})
        self.assertEqual(sum(1 for a, b in diff if a == "rps wan rx-0 2"), 3)

    def test_usage(self):
        r = subprocess.run(["sh", str(CHECK), "/nonexistent"], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main()
