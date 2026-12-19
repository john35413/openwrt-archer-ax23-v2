#!/usr/bin/env python3
"""ax23-ramboot-check.sh strict MTD gate on a simulated mtd0..mtd15 (two-digit indices included)."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

CHECK = Path(__file__).resolve().parents[2] / "tools/ramtest/ax23-ramboot-check.sh"
MTD = ["0:SBL1", "0:MIBIB", "0:BOOTCONFIG", "0:BOOTCONFIG1", "0:QSEE", "0:DEVCFG", "0:CDT", "0:APPSBLENV",
       "0:APPSBL", "0:ART", "0:TRAINING", "rootfs", "rootfs_1", "tp_data", "radio", "data"]
MARKER = "all flash partitions read-only (RAM test image, not for installation)\0"
PASS = "PASS: 16 expected MTD partitions, all read-only"


@unittest.skipUnless(shutil.which("busybox"), "BusyBox is required")
class StrictMtd(unittest.TestCase):
    def check(self, names=MTD, flags=None):
        w = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, w, True)
        (w / "proc/device-tree").mkdir(parents=True)
        (w / "proc/device-tree/ax23,ram-test-read-only").write_text(MARKER)
        (w / "proc/mounts").write_text("rootfs / rootfs rw 0 0\n")
        (w / "proc/mtd").write_text("dev: size erasesize name\n")
        (w / "sys/class/ubi").mkdir(parents=True)
        for i, name in enumerate(names):
            d = w / f"sys/class/mtd/mtd{i}"
            d.mkdir(parents=True)
            (d / "name").write_text(name + "\n")
            value = (flags or {}).get(i, "0x0")
            if value is not None:
                (d / "flags").write_text(value + "\n" if value else "")
            (w / f"sys/class/mtd/mtd{i}ro").mkdir()  # real sysfs has these, without name/flags
        (w / "bin").mkdir()
        for tool in ("dmesg", "iw", "uname"):
            (w / "bin" / tool).write_text("#!/bin/sh\nexit 0\n")
            (w / "bin" / tool).chmod(0o755)
        script = CHECK.read_text()
        for p in ("/proc/device-tree", "/proc/mounts", "/proc/mtd", "/proc/cmdline", "/sys/class/mtd", "/sys/class/ubi"):
            script = script.replace(p, str(w) + p)
        (w / "check.sh").write_text(script)
        return subprocess.run(["busybox", "sh", str(w / "check.sh"), "early"], capture_output=True, text=True,
                              env=dict(os.environ, PATH=f"{w / 'bin'}:{os.environ['PATH']}"))

    def assert_fails(self, result, message):
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(message, result.stdout)
        self.assertNotIn(PASS, result.stdout)

    def test_all_16_read_only(self):
        r = self.check()
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn(PASS, r.stdout)
        self.assertIn("mtd15 data flags=0x0 ro", r.stdout)

    def test_writable_two_digit_partitions(self):
        for i in (10, 15):
            with self.subTest(mtd=i):
                self.assert_fails(self.check(flags={i: "0x400"}), f"{MTD[i]} must be read-only")

    def test_missing_partition(self):
        self.assert_fails(self.check(names=MTD[:-1]), "MTD partition data: found 0, expected 1")

    def test_unexpected_partition(self):
        self.assert_fails(self.check(names=MTD + ["extra"]), "expected 16 MTD partitions, found 17")
        self.assert_fails(self.check(names=MTD[:-1] + ["extra"]), "MTD partition data: found 0")

    def test_duplicate_name(self):
        self.assert_fails(self.check(names=MTD[:-1] + ["radio"]), "MTD partition radio: found 2, expected 1")

    def test_unreadable_flags(self):
        for value in (None, "", "junk", "0x"):
            with self.subTest(flags=value):
                self.assert_fails(self.check(flags={15: value}), "mtd15 data: flags unreadable or malformed")


if __name__ == "__main__":
    unittest.main()
