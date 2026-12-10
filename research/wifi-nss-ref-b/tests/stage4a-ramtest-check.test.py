#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Focused host tests for the Stage 4a RAM-test rootfs gate."""
import contextlib
import importlib.util
import io
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

TOP = Path(__file__).resolve().parents[3]
CHECKER = TOP / "tools/ramtest/check-refb-ramtest.py"
OVERLAY = TOP / "tools/ramtest/overlays/stage4a/zz-stage4a-manual"
NSS_INIT = TOP / "package/nss/nss-tools/files/nss-dwmac.init"
BUILD_SCRIPT = TOP / "tools/ramtest/build-refb-ramtest.sh"

spec = importlib.util.spec_from_file_location("ramtest_checker", CHECKER)
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)


class Stage4aRootfsGateTests(unittest.TestCase):
    def make_root(self, root, *, manual=None, init=None):
        for directory in (
            "etc/modules.d", "etc/modules-boot.d", "etc/uci-defaults",
            "etc/init.d", "etc/hotplug.d", "etc/hotplug.json.d", "lib/modules/6.18.55",
        ):
            (root / directory).mkdir(parents=True, exist_ok=True)
        (root / "etc/modules.d/ath11k-ahb").write_text("# manually loaded\n")
        (root / "etc/uci-defaults/98-nss-offload").write_text("# packaged NSS defaults\n")
        (root / "etc/uci-defaults/99-nss-topology").write_text("# packaged topology defaults\n")
        overlay = OVERLAY.read_text() if manual is None else manual
        (root / "etc/uci-defaults/zz-stage4a-manual").write_text(overlay)
        (root / "lib/modules/6.18.55/modules.builtin").write_text("")
        for module in ("ath11k", "ath11k_ahb"):
            (root / f"lib/modules/6.18.55/{module}.ko").write_bytes(b"mock module")
        service = NSS_INIT.read_text() if init is None else init
        (root / "etc/init.d/nss").write_text(service)

    def check_root(self, root):
        checker.FAIL.clear()
        with contextlib.redirect_stdout(io.StringIO()):
            checker.stage4a_manual_gate(root)
            checker.ath11k_load_safety(root)
            checker.ath11k_early_userspace_load_safety(root)
        return list(checker.FAIL)

    def make_wifi_defaults(self, root, later):
        defaults = root / "etc/uci-defaults"
        defaults.mkdir(parents=True, exist_ok=True)
        (root / "etc/config").mkdir(parents=True, exist_ok=True)
        (defaults / "98z-ax23-wifi-default").write_text(
            "if [ \"$(board_name)\" = 'tplink,archer-ax23-v2' ]; then\n"
            "  uci -q set nss.general.wifi_offload='0'\nfi\n"
        )
        (defaults / "99-nss-topology").write_text(
            "if [ -z \"$(uci -q get nss.general.wifi_offload)\" ]; then\n"
            "  uci -q set nss.general.wifi_offload='1'\nfi\n"
        )
        (defaults / "zz-stage4a-manual").write_text(later)

    def check_wifi_default(self, root):
        return checker.wifi_offload_default(root)[0]

    def test_ath_debug_symbol_check_rejects_non_elf_module(self):
        self.assertFalse(checker.elf_has_defined_symbol(b"not an ELF module", "__ath11k_dbg"))
        self.assertFalse(checker.elf_has_defined_symbol(b"not an ELF module", "__ath11k_dbg",
                                                        allow_local_function=True))

    @unittest.skipUnless(shutil.which("cc") and shutil.which("objcopy"), "host cc and objcopy are required")
    def test_ath_debug_symbol_survives_openwrt_strip_kmod_localization(self):
        """A packaged ATH_DEBUG ath11k.ko has `t __ath11k_dbg` after strip-kmod.sh."""
        with tempfile.TemporaryDirectory() as td:
            d = Path(td)
            (d / "dbg.c").write_text(
                "int __this_module;\n"
                "void __ath11k_dbg(void *ab, unsigned int mask, const char *fmt) {}\n")
            (d / "nodbg.c").write_text(
                "int __this_module;\nvoid ath11k_other(void) {}\n")
            (d / "ref.c").write_text(
                "int __this_module;\nextern void __ath11k_dbg(void);\n"
                "void caller(void) { __ath11k_dbg(); }\n")
            for name in ("dbg", "nodbg", "ref"):
                subprocess.run(["cc", "-c", "-O0", "-o", str(d / f"{name}.o"), str(d / f"{name}.c")],
                               check=True, capture_output=True)
                # Same objcopy arguments scripts/strip-kmod.sh uses without KEEP_SYMBOLS.
                subprocess.run(["objcopy", "-x", "-G", "__this_module", "--strip-unneeded",
                                str(d / f"{name}.o"), str(d / f"{name}.stripped.o")],
                               check=True, capture_output=True)
            unstripped = (d / "dbg.o").read_bytes()
            stripped = (d / "dbg.stripped.o").read_bytes()
            # Build-dir module: global definition passes either way.
            self.assertTrue(checker.elf_has_defined_symbol(unstripped, "__ath11k_dbg"))
            # Staged/packaged module: localized; only the gate's explicit mode accepts it.
            self.assertFalse(checker.elf_has_defined_symbol(stripped, "__ath11k_dbg"))
            self.assertTrue(checker.elf_has_defined_symbol(stripped, "__ath11k_dbg",
                                                           allow_local_function=True))
            # Negative controls: absent symbol, and an undefined reference, never pass.
            for name in ("nodbg.stripped.o", "ref.o", "ref.stripped.o"):
                with self.subTest(name=name):
                    self.assertFalse(checker.elf_has_defined_symbol(
                        (d / name).read_bytes(), "__ath11k_dbg", allow_local_function=True))

    def test_wifi_default_allows_explicit_safe_zero_setter(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.make_wifi_defaults(root, "uci -q set nss.general.wifi_offload='0'\n")
            self.assertTrue(self.check_wifi_default(root))

    def test_wifi_default_allows_explicit_safe_zero_setter_without_quiet_flag(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.make_wifi_defaults(root, "uci set nss.general.wifi_offload='0'\n")
            self.assertTrue(self.check_wifi_default(root))

    def test_wifi_default_allows_nested_board_default_behind_empty_guard(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            topology = (
                'if [ -z "$(uci -q get nss.general.wifi_offload)" ]; then\n'
                '  if [ "$(board_name)" = tplink,archer-ax23-v2 ]; then\n'
                "    uci set nss.general.wifi_offload='0'\n"
                "  else\n"
                "    uci set nss.general.wifi_offload='1'\n"
                "  fi\n"
                "fi\n"
            )
            self.make_wifi_defaults(root, topology)
            self.assertTrue(self.check_wifi_default(root))

    def test_wifi_default_rejects_assignment_in_empty_guard_else_branch(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            later = (
                'if [ -z "$(uci -q get nss.general.wifi_offload)" ]; then\n'
                "  :\n"
                "else\n"
                "  uci -q set nss.general.wifi_offload='1'\n"
                "fi\n"
            )
            self.make_wifi_defaults(root, later)
            self.assertFalse(self.check_wifi_default(root))

    def test_wifi_default_rejects_unconditional_one(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.make_wifi_defaults(root, "uci -q set nss.general.wifi_offload='1'\n")
            self.assertFalse(self.check_wifi_default(root))

    def test_wifi_default_rejects_unconditional_one_without_quiet_flag(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.make_wifi_defaults(root, "uci set nss.general.wifi_offload='1'\n")
            self.assertFalse(self.check_wifi_default(root))

    def test_wifi_default_rejects_unconditional_variable(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.make_wifi_defaults(root, "uci -q set nss.general.wifi_offload=\"$value\"\n")
            self.assertFalse(self.check_wifi_default(root))

    def test_wifi_default_rejects_unquoted_one(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.make_wifi_defaults(root, "uci -q set nss.general.wifi_offload=1\n")
            self.assertFalse(self.check_wifi_default(root))

    def test_valid_ax23_without_pci_module_passes(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.make_root(root)
            self.assertEqual([], self.check_root(root))

    def test_ath11k_core_modules_d_load_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.make_root(root)
            (root / "etc/modules.d/ath11k").write_text("ath11k\n")
            self.assertTrue(any("module is autoloaded" in f for f in self.check_root(root)))

    def test_ath11k_pci_modules_boot_load_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.make_root(root)
            (root / "etc/modules-boot.d/ath11k-pci").write_text("ath11k_pci\n")
            self.assertTrue(any("module is autoloaded" in f for f in self.check_root(root)))

    def test_ath11k_ahb_builtin_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.make_root(root)
            (root / "lib/modules/6.18.55/modules.builtin").write_text(
                "drivers/net/wireless/ath/ath11k/ath11k_ahb.ko\n"
            )
            self.assertTrue(any("not built into" in f for f in self.check_root(root)))

    def test_optional_pci_module_passes(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.make_root(root)
            (root / "lib/modules/6.18.55/ath11k_pci.ko").write_bytes(b"optional PCI module")
            self.assertEqual([], self.check_root(root))

    def test_missing_mandatory_ahb_module_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.make_root(root)
            (root / "lib/modules/6.18.55/ath11k_ahb.ko").unlink()
            self.assertTrue(any("ath11k_ahb.ko is present" in f for f in self.check_root(root)))

    def test_missing_mandatory_core_module_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.make_root(root)
            (root / "lib/modules/6.18.55/ath11k.ko").unlink()
            self.assertTrue(any("C. ath11k.ko is present" in f for f in self.check_root(root)))

    def test_duplicate_optional_pci_module_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for version in ("6.18.55", "6.18.55-extra"):
                (root / f"lib/modules/{version}").mkdir(parents=True, exist_ok=True)
            self.make_root(root)
            for version in ("6.18.55", "6.18.55-extra"):
                (root / f"lib/modules/{version}/ath11k_pci.ko").write_bytes(b"duplicate PCI")
            self.assertTrue(any("optional ath11k_pci.ko is absent or unique" in f
                                for f in self.check_root(root)))

    def test_duplicate_mandatory_core_module_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.make_root(root)
            extra = root / "lib/modules/6.18.55-extra"
            extra.mkdir()
            (extra / "ath11k.ko").write_bytes(b"duplicate core")
            self.assertTrue(any("C. ath11k.ko is present" in f for f in self.check_root(root)))

    def test_ath11k_pci_builtin_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.make_root(root)
            (root / "lib/modules/6.18.55/modules.builtin").write_text(
                "drivers/net/wireless/ath/ath11k/ath11k_pci.ko\n"
            )
            self.assertTrue(any("not built into" in f for f in self.check_root(root)))

    def test_missing_manual_overlay_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.make_root(root)
            (root / "etc/uci-defaults/zz-stage4a-manual").unlink()
            self.assertTrue(any("overlay sets manual_activation" in f for f in self.check_root(root)))

    def test_disabled_manual_activation_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            manual = OVERLAY.read_text().replace("manual_activation='1'", "manual_activation='0'")
            self.make_root(root, manual=manual)
            self.assertTrue(any("overlay sets manual_activation" in f for f in self.check_root(root)))

    def test_overlay_without_radio_quarantine_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            manual = OVERLAY.read_text().replace(
                'uci -q set "wireless.$section.disabled=1"', "# quarantine omitted"
            )
            self.make_root(root, manual=manual)
            self.assertTrue(any("disables every configured radio/AP" in f for f in self.check_root(root)))

    def test_later_uci_default_cannot_disable_manual_activation(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.make_root(root)
            (root / "etc/uci-defaults/zzz-override").write_text(
                "uci -q set nss.general.manual_activation='0'\n"
            )
            self.assertTrue(any("later UCI default overrides manual_activation" in f
                                for f in self.check_root(root)))

    def test_missing_service_guard_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            init = NSS_INIT.read_text().replace(
                "if manual_activation_enabled; then", "if manual_activation_gate_removed; then", 1
            )
            self.make_root(root, init=init)
            self.assertTrue(any("service fails closed" in f for f in self.check_root(root)))

    def test_service_without_pending_defaults_fail_closed_guard_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            init = NSS_INIT.read_text().replace(
                "\t[ -e /etc/uci-defaults/zz-stage4a-manual ] && return 0\n", "", 1
            )
            self.make_root(root, init=init)
            self.assertTrue(any("UCI-default overlay is pending" in f for f in self.check_root(root)))

    def test_service_module_action_before_manual_gate_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            init = NSS_INIT.read_text().replace(
                "local mask wifi_offload topology",
                "local mask wifi_offload topology\n\tmodprobe ath11k",
                1,
            )
            self.make_root(root, init=init)
            self.assertTrue(any("service fails closed" in f for f in self.check_root(root)))

    def test_service_module_action_inside_manual_branch_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            init = NSS_INIT.read_text().replace(
                "if manual_activation_enabled; then\n",
                "if manual_activation_enabled; then\n\t\tmodprobe ath11k\n",
                1,
            )
            self.make_root(root, init=init)
            self.assertTrue(any("service fails closed" in f for f in self.check_root(root)))

    def test_service_switch_takeover_inside_manual_branch_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            init = NSS_INIT.read_text().replace(
                "if manual_activation_enabled; then\n",
                "if manual_activation_enabled; then\n\t\tswitch_to_trunk\n",
                1,
            )
            self.make_root(root, init=init)
            self.assertTrue(any("service fails closed" in f for f in self.check_root(root)))

    def test_hotplug_ath11k_loader_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.make_root(root)
            hotplug = root / "etc/hotplug.d/firmware"
            hotplug.mkdir(parents=True)
            (hotplug / "99-ath11k").write_text("/sbin/modprobe ath11k\n")
            self.assertTrue(any("early userspace" in f for f in self.check_root(root)))

    def test_hotplug_modalias_loader_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.make_root(root)
            (root / "etc/hotplug.json.d/90-modalias.json").write_text(
                '["exec", "/sbin/modprobe", "%MODALIAS%"]\n'
            )
            self.assertTrue(any("early userspace" in f for f in self.check_root(root)))

    def test_udev_modalias_loader_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.make_root(root)
            rules = root / "lib/udev/rules.d"
            rules.mkdir(parents=True)
            (rules / "90-modalias.rules").write_text(
                'ENV{MODALIAS}=="?*", RUN+="/sbin/modprobe $env{MODALIAS}"\n'
            )
            self.assertTrue(any("early userspace" in f for f in self.check_root(root)))

    def test_uci_default_ath11k_load_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.make_root(root)
            (root / "etc/uci-defaults/97-ath11k").write_text("/sbin/modprobe ath11k\n")
            self.assertTrue(any("early userspace" in f for f in self.check_root(root)))

    def test_rc_local_ath11k_load_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.make_root(root)
            (root / "etc/rc.local").write_text("/sbin/modprobe ath11k\n")
            self.assertTrue(any("early userspace" in f for f in self.check_root(root)))

    def test_ramtest_builder_stages_manual_overlay(self):
        build = BUILD_SCRIPT.read_text()
        self.assertIn("files/etc/uci-defaults", build)
        self.assertIn('install -m 0644 "$top/tools/ramtest/overlays/stage4a/zz-stage4a-manual"', build)
        self.assertIn("kmodloader module-options directory", build)
        self.assertNotIn("modprobe ath11k debug_mask=", build)

    def test_overlay_sets_options_and_quarantines_saved_radios(self):
        shell = shutil.which("sh")
        if not shell:
            self.skipTest("POSIX sh is required")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bindir = root / "bin"
            bindir.mkdir()
            calls = root / "calls"
            uci = bindir / "uci"
            uci.write_text(
                "#!/bin/sh\n"
                "case \"$*\" in\n"
                "  *'show wireless'*) printf '%s\\n' wireless.radio0=wifi-device wireless.default_radio0=wifi-iface ;;\n"
                "  *'set nss.general.'*|*'set wireless.'*) echo \"$*\" >> \"$CALLS\"; [ \"$FAIL_SET\" != 1 ] ;;\n"
                "esac\n"
            )
            uci.chmod(0o755)
            env = os.environ.copy()
            env.update(PATH=f"{bindir}{os.pathsep}{env['PATH']}", CALLS=str(calls), FAIL_SET="0")
            overlay = root / "zz-stage4a-manual"
            overlay.write_text(OVERLAY.read_text().replace("\r\n", "\n"))
            result = subprocess.run([shell, "-c", '. "$1"', "sh", str(overlay)], env=env,
                                    capture_output=True, text=True)
            self.assertEqual(0, result.returncode, result.stderr)
            logged = calls.read_text()
            for setting in ("manual_activation=1", "wifi_autoload=0", "wifi_offload=0",
                            "wireless.radio0.disabled=1", "wireless.default_radio0.disabled=1"):
                self.assertIn(setting, logged)

    def test_overlay_fails_if_a_uci_write_fails(self):
        shell = shutil.which("sh")
        if not shell:
            self.skipTest("POSIX sh is required")
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            bindir = root / "bin"
            bindir.mkdir()
            uci = bindir / "uci"
            uci.write_text("#!/bin/sh\nexit 1\n")
            uci.chmod(0o755)
            env = os.environ.copy()
            env["PATH"] = f"{bindir}{os.pathsep}{env['PATH']}"
            result = subprocess.run([shell, "-c", '. "$1"', "sh", str(OVERLAY)], env=env,
                                    capture_output=True, text=True)
            self.assertNotEqual(0, result.returncode)


if __name__ == "__main__":
    unittest.main()
