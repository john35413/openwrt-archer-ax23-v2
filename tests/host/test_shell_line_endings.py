#!/usr/bin/env python3
"""Keep Linux-run project and packaged shell scripts executable after checkout."""

from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]
SHELL_SCRIPTS = (
    "tools/prepare-openwrt.sh",
    "tools/stage-wifi-nss-ref-b.sh",
    "package/nss/nss-tools/files/nss-dwmac-up",
    "package/nss/nss-tools/files/nss-wifi-experiment",
    "tests/nss-wifi-experiment.test.sh",
)


class ShellLineEndingTests(unittest.TestCase):
    def test_linux_shell_scripts_use_lf(self):
        for relative in SHELL_SCRIPTS:
            with self.subTest(path=relative):
                data = (ROOT / relative).read_bytes()
                self.assertNotIn(b"\r", data, f"{relative} contains CR bytes")
                self.assertTrue(data.startswith(b"#!"), f"{relative} has no shebang")


if __name__ == "__main__":
    unittest.main()
