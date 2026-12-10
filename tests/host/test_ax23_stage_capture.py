#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Sanitized workflow tests for the passive AX23 staged RAM-test collector."""

import os
import subprocess
import tempfile
import unittest
from pathlib import Path

TOP = Path(__file__).resolve().parents[2]
SCRIPT = TOP / "tools/ramtest/ax23-stage-capture.sh"
IMAGE = "a" * 64
NSS_ACTIVE = """NSS offload status: active
  firmware:    12.2-156-MP.R (fw_mask 0x3, heartbeat 1591 pkts/s)
  DSA nodes:   one firmware node per switch port
  ECM:         loaded=1, accelerated: 10 IPv4 / 0 IPv6 / 0 multicast
  modules:     bridge-mgr=0 pppoe-mgr=1
  verdict:     OFFLOAD ACTIVE
  Wi-Fi:       host mode
"""


class StageCaptureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        for path in (
            "tmp/sysinfo", "proc/device-tree", "proc/sys/dev/nss/n2hcfg",
            "sys/class/mtd", "sys/class/ubi", "sys/module/ath11k/parameters",
            "sys/class/ieee80211", "etc", "sbin", "usr/sbin",
        ):
            (self.root / path).mkdir(parents=True, exist_ok=True)
        (self.root / "tmp/sysinfo/board_name").write_text("tplink,archer-ax23-v2\n")
        (self.root / "etc/openwrt_release").write_text('DISTRIB_REVISION="test-rev"\n')
        (self.root / "proc/device-tree/ax23,ram-test-read-only").write_bytes(b"\0")
        (self.root / "proc/mounts").write_text("rootfs / rootfs rw 0 0\n")
        (self.root / "proc/meminfo").write_text("MemTotal: 250000 kB\nMemAvailable: 70000 kB\n")
        (self.root / "proc/modules").write_text("")
        for index in range(16):
            part = self.root / f"sys/class/mtd/mtd{index}"
            part.mkdir()
            (part / "flags").write_text("0x0\n")
            (part / "name").write_text(f"partition{index}\n")
        (self.root / "proc/sys/dev/nss/n2hcfg/extra_pbuf_core0").write_text("18432\n")
        self.write_uci()
        self.write_nft("")
        self.write_nss(NSS_ACTIVE)

    def tearDown(self):
        self.tmp.cleanup()

    def write_uci(self, flow="0", hw="0", wifi="0", manual="1"):
        script = self.root / "sbin/uci"
        script.write_text(
            "#!/bin/sh\n"
            "case \"$3\" in\n"
            f"  'firewall.@defaults[0].flow_offloading') echo '{flow}' ;;\n"
            f"  'firewall.@defaults[0].flow_offloading_hw') echo '{hw}' ;;\n"
            f"  nss.general.wifi_offload) echo '{wifi}' ;;\n"
            f"  nss.general.manual_activation) echo '{manual}' ;;\n"
            "  *) exit 1 ;;\n"
            "esac\n"
        )
        script.chmod(0o755)

    def write_nft(self, output):
        script = self.root / "usr/sbin/nft"
        script.write_text("#!/bin/sh\n[ \"$1 $2\" = 'list flowtables' ] || exit 1\n" +
                          (f"printf '%s\\n' {output!r}\n" if output else "exit 0\n"))
        script.chmod(0o755)

    def write_nss(self, output):
        script = self.root / "usr/sbin/nss-status"
        script.write_text("#!/bin/sh\ncat <<'EOF'\n" + output + "EOF\n")
        script.chmod(0o755)

    def run_stage(self, stage, *, extra=None, phase=None):
        env = os.environ.copy()
        env.update({
            "AX23_STAGE_ROOT": str(self.root),
            "AX23_TEST_IMAGE_SHA256": IMAGE,
            "AX23_HARDWARE_REVISION": "AX23-EU-V2-family-C",
        })
        if extra:
            env.update(extra)
        cmd = ["sh", str(SCRIPT), stage]
        if phase:
            cmd.append(phase)
        return subprocess.run(cmd, text=True, capture_output=True, env=env)

    def m1_env(self):
        return {
            "AX23_M1_KIB": "70000",
            "AX23_M1_IMAGE_SHA256": IMAGE,
            "AX23_M1_HARDWARE_REVISION": "AX23-EU-V2-family-C",
            "AX23_M1_CAPTURED_UTC": "2026-12-10T12:00:00Z",
        }

    def test_A_passes_read_only_boot_without_requiring_phy(self):
        r = self.run_stage("A")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("exactly 16 MTD partitions", r.stdout)
        self.assertIn("no UBI device attached", r.stdout)
        self.assertIn("STAGE RESULT: PASS", r.stdout)

    def test_A_rejects_writable_partition_and_attached_ubi(self):
        (self.root / "sys/class/mtd/mtd7/flags").write_text("0x400\n")
        (self.root / "sys/class/ubi/ubi0").mkdir()
        r = self.run_stage("A")
        self.assertEqual(r.returncode, 1)
        self.assertIn("kernel-marked writable", r.stdout)
        self.assertIn("UBI device(s) attached", r.stdout)

    def test_A_rejects_pending_stage4a_defaults(self):
        pending = self.root / "etc/uci-defaults/zz-stage4a-manual"
        pending.parent.mkdir(parents=True, exist_ok=True)
        pending.write_text("pending\n")
        r = self.run_stage("A")
        self.assertEqual(r.returncode, 1)
        self.assertIn("UCI-default script is still pending", r.stdout)

    def test_D_withholds_M1_when_wired_plane_is_incomplete(self):
        self.write_uci(manual="0")
        self.write_nss("NSS offload status: host\n  verdict: host stack\n")
        r = self.run_stage("D")
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("DIRECT M1:", r.stdout)
        self.assertIn("M1 withheld", r.stdout)

    def test_D_accepts_direct_M1_only_before_ath11k(self):
        self.write_uci(manual="0")
        r = self.run_stage("D")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("DIRECT M1: MemAvailable=70000 kB", r.stdout)

    def test_D_rejects_loaded_ath11k_as_M1(self):
        self.write_uci(manual="0")
        (self.root / "proc/modules").write_text("ath11k 123 0 - Live 0\n")
        r = self.run_stage("D")
        self.assertEqual(r.returncode, 1)
        self.assertNotIn("DIRECT M1:", r.stdout)

    def test_C_rejects_existing_nft_flowtable(self):
        self.write_uci(manual="0")
        self.write_nft(" flowtable inet fw4 ft")
        r = self.run_stage("C")
        self.assertEqual(r.returncode, 1)
        self.assertIn("nft flowtable exists", r.stdout)

    def test_B_prints_but_does_not_execute_explicit_volatile_activation(self):
        r = self.run_stage("B")
        self.assertNotEqual(r.returncode, 0)  # manual flag remains 1 until operator action
        self.assertIn("uci -q set nss.general.manual_activation='0'", r.stdout)
        self.assertNotIn("switch_to_trunk", r.stdout)

    def test_E_F_require_core_then_verified_parameters_before_AHB(self):
        (self.root / "proc/modules").write_text("ath11k 123 0 - Live 0\n")
        self.assertEqual(self.run_stage("E", extra=self.m1_env()).returncode, 0)
        (self.root / "sys/module/ath11k/parameters/debug_mask").write_text("97\n")
        (self.root / "sys/module/ath11k/parameters/nss_offload").write_text("0\n")
        r = self.run_stage("F", extra=self.m1_env())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("before AHB probe", r.stdout)

    def test_F_rejects_wrong_debug_mask(self):
        (self.root / "proc/modules").write_text("ath11k 123 0 - Live 0\n")
        (self.root / "sys/module/ath11k/parameters/debug_mask").write_text("0\n")
        (self.root / "sys/module/ath11k/parameters/nss_offload").write_text("0\n")
        r = self.run_stage("F", extra=self.m1_env())
        self.assertEqual(r.returncode, 1)
        self.assertIn("debug_mask must read back", r.stdout)

    def test_G_requires_two_phys_after_AHB(self):
        (self.root / "proc/modules").write_text("ath11k_ahb 123 0 - Live 0\n")
        r = self.run_stage("G", extra=self.m1_env())
        self.assertEqual(r.returncode, 1)
        self.assertIn("found 0", r.stdout)

    def test_H_enforces_M2_and_wifi_offload_zero(self):
        (self.root / "proc/modules").write_text("ath11k_ahb 123 0 - Live 0\n")
        (self.root / "sys/class/ieee80211/phy0").mkdir()
        (self.root / "sys/class/ieee80211/phy1").mkdir()
        (self.root / "sys/module/ath11k/parameters/nss_offload").write_text("0\n")
        r = self.run_stage("H", extra=self.m1_env())
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        (self.root / "proc/meminfo").write_text("MemAvailable: 15000 kB\n")
        r = self.run_stage("H", extra=self.m1_env())
        self.assertEqual(r.returncode, 1)
        self.assertIn("below 16 MiB", r.stdout)

    def test_I_is_read_only_and_never_activates(self):
        env = self.m1_env() | {
            "AX23_M2_KIB": "40000",
            "AX23_M2_IMAGE_SHA256": IMAGE,
            "AX23_M2_HARDWARE_REVISION": "AX23-EU-V2-family-C",
            "AX23_M2_CAPTURED_UTC": "2026-12-10T12:01:00Z",
        }
        r = self.run_stage("I", extra=env)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("this passive tool never activates Wi-Fi NSS", r.stdout)
        self.assertNotIn("modprobe", r.stdout)

    def test_J_cumulative_counters_remain_unknown_without_delta(self):
        self.write_nss(NSS_ACTIVE.replace("Wi-Fi:       host mode", "Wi-Fi:       NSS mode selected") +
                       "               firmware Wi-Fi data path, packets since boot, per radio:\n")
        r = self.run_stage("J", phase="after")
        self.assertEqual(r.returncode, 2)
        self.assertIn("counters are cumulative", r.stdout)
        self.assertIn("compare the before/after captures", r.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
