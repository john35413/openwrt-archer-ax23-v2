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

    def test_packaged_shell_entrypoints_use_lf(self):
        for directory in (
            ROOT / "package/ax23-radio/files",
            ROOT / "package/nss/nss-tools/files",
        ):
            for path in directory.iterdir():
                data = path.read_bytes()
                if data.startswith(b"#!"):
                    with self.subTest(path=path.relative_to(ROOT)):
                        self.assertNotIn(b"\r", data, "shell entrypoint contains CR bytes")

    def test_build_config_fragments_use_lf(self):
        for path in (ROOT / "configs").glob("*.fragment"):
            with self.subTest(path=path.relative_to(ROOT)):
                self.assertNotIn(b"\r", path.read_bytes(), "config fragment contains CR bytes")
        overlay = ROOT / "tools/ramtest/overlays/stage4a/zz-stage4a-manual"
        self.assertNotIn(b"\r", overlay.read_bytes())


if __name__ == "__main__":
    unittest.main()
