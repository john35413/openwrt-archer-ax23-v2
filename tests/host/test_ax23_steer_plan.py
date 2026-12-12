#!/usr/bin/env python3
"""Host tests for tools/ax23-steer-plan.sh (hwirq template -> ax23-steer-ab plan).

The interrupt table has the layout of the AX21 v5 ramtest-2 AP-only run
(issue #10, 2026-12-12) with ath11k loaded after the NSS arm; counts are
synthetic. The resolved plan must pass the harness's own check_plan and
restore every value it touched.
"""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_ax23_steer_ab as H  # noqa: E402

RESOLVE = ROOT / "tools" / "ax23-steer-plan.sh"
TMPL = ROOT / "research" / "steering-ab" / "plans" / "dec12-ramtest-host-wifi.tmpl"

DEC12 = [  # irq, hwirq, name
    (34, 431, "nss_queue0"), (35, 430, "nss_queue1"),
    (44, 325, "ce1"), (45, 326, "ce2"), (46, 327, "ce3"),
    (48, 370, "wbm2host-tx-completions-ring1"), (50, 343, "wbm2host-rx-release"),
    (51, 363, "rxdma2host-destination-ring-mac1"),
    (58, 348, "reo2host-destination-ring1"), (59, 347, "reo2host-destination-ring2"),
    (60, 346, "reo2host-destination-ring3"), (61, 345, "reo2host-destination-ring4"),
    (63, 449, "ce1"), (64, 450, "ce2"), (65, 451, "ce3"),
    (67, 453, "DP_EXT_IRQ, DP_EXT_IRQ"), (68, 454, "DP_EXT_IRQ, DP_EXT_IRQ"),
    (69, 455, "DP_EXT_IRQ"), (70, 456, "DP_EXT_IRQ"), (71, 457, "DP_EXT_IRQ"),
    (72, 458, "DP_EXT_IRQ"), (73, 459, "DP_EXT_IRQ"), (74, 460, "DP_EXT_IRQ"),
]


def table(rows=DEC12):
    out = ["           CPU0       CPU1"]
    out += [f" {i}: {1000 + i:>10} {0:>10} GIC-0 {hw:>3} Edge      {n}" for i, hw, n in rows]
    out += [" 26:          0          0 smp2p-wcss   0 Edge      q6v5 fatal", "IPI0:      2084       2319       Rescheduling interrupts"]
    return "\n".join(out) + "\n"


def resolve(tmpl_text, irq_text):
    with tempfile.TemporaryDirectory() as td:
        t, i = Path(td) / "p.tmpl", Path(td) / "interrupts"
        t.write_text(tmpl_text)
        i.write_text(irq_text)
        return subprocess.run(["sh", str(RESOLVE), str(t), str(i)], capture_output=True, text=True, timeout=30)


class ResolveTest(unittest.TestCase):
    def test_template_resolves_to_dec12_numbers(self):
        r = resolve(TMPL.read_text(), table())
        self.assertEqual(r.returncode, 0, r.stderr)
        irq = [l.split()[:4] for l in r.stdout.splitlines() if l.startswith("irq ")]
        self.assertIn(["irq", "44", "1", "ce1"], irq)
        self.assertIn(["irq", "63", "1", "ce1"], irq)
        self.assertIn(["irq", "67", "1", "DP_EXT_IRQ"], irq)
        self.assertIn(["irq", "61", "1", "reo2host-destination-ring4"], irq)
        self.assertFalse([l for l in r.stdout.splitlines() if l.startswith("irqh")])
        self.assertFalse([x for x in irq if x[1] in ("34", "35")])
        phases_t = [l for l in TMPL.read_text().splitlines() if l.startswith("phase ")]
        self.assertEqual(phases_t, [l for l in r.stdout.splitlines() if l.startswith("phase ")])

    def test_refusals_print_nothing(self):
        for tmpl, rows, msg in (
                ("phase X\nirqh 431 1 nss_queue0\n", DEC12, "NSS interrupt"),
                ("phase X\nirqh 999 1 ce1\n", DEC12, "not in"),
                ("phase X\nirqh 325 1 ce2\n", DEC12, "is ce1, template says ce2"),
                ("phase X\nirqh 325 1\n", DEC12, "irqh HWIRQ CPULIST NAME"),
                ("phase X\nirqh 449 1 ce1\n", [r for r in DEC12 if r[1] != 449], "radio not loaded")):
            r = resolve(tmpl, table(rows))
            self.assertEqual(r.returncode, 1, (tmpl, r.stdout))
            self.assertEqual(r.stdout, "")
            self.assertIn(msg, r.stderr)

    def test_usage(self):
        self.assertEqual(subprocess.run(["sh", str(RESOLVE)], capture_output=True).returncode, 64)
        self.assertEqual(subprocess.run(["sh", str(RESOLVE), "/nonexistent"], capture_output=True).returncode, 64)


class HarnessAcceptsResolvedPlan(unittest.TestCase):
    def test_resolved_plan_runs_and_restores(self):
        irqs = {str(i): "0" for i, _, _ in DEC12}
        r = resolve(TMPL.read_text(), table())
        self.assertEqual(r.returncode, 0, r.stderr)
        names = [l.split()[1] for l in TMPL.read_text().splitlines() if l.startswith("phase ")]
        for sh in H.shells():
            with self.subTest(shell=sh), tempfile.TemporaryDirectory() as td:
                root = Path(td)
                fake = H.Fake(root)
                fake.put(fake.proc / "interrupts", table())
                for i, v in irqs.items():
                    fake.put(fake.proc / "irq" / i / "smp_affinity_list", v + "\n")
                plan, out = root / "resolved.plan", root / "out"
                plan.write_text(r.stdout)
                p = subprocess.run(sh + [str(H.TOOL), "run", str(plan), str(out), "--timed", "--seconds", "1",
                                         "--settle", "0"], env=fake.env(), capture_output=True, text=True, timeout=120)
                self.assertEqual(p.returncode, 0, p.stdout[-800:] + p.stderr)
                self.assertIn("applied irq 44 x = 1", p.stdout)
                self.assertIn("final state identical to the baseline snapshot", p.stdout)
                phases = [x.split() for x in (out / "phases.txt").read_text().splitlines()]
                self.assertEqual([x[0] for x in phases], names)
                self.assertTrue(all(x[1:] == ["1", "done"] for x in phases))
                self.assertEqual((out / "final.diff").read_text(), "")
                for i, v in irqs.items():
                    self.assertEqual((fake.proc / "irq" / i / "smp_affinity_list").read_text().strip(), v, i)
                self.assertEqual((fake.sys / "class/net/wan/queues/rx-0/rps_cpus").read_text().strip(), "0")
                self.assertFalse((fake.run / "ax23-steer-ab").exists())


if __name__ == "__main__":
    unittest.main()
