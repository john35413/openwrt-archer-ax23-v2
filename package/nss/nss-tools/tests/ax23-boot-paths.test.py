#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""AX23 wired-only boot: failure paths of the installed nss service and nss-dwmac-up.

Runs the real scripts with stubbed OpenWrt commands. AX23_ROOTFS=<dir> tests the
scripts of an unpacked image instead of the ones in this tree.
"""
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

FILES = Path(__file__).resolve().parents[1] / "files"
ROOTFS = os.environ.get("AX23_ROOTFS")
INIT, UP, FUNCS = ((Path(ROOTFS) / p for p in ("etc/init.d/nss", "usr/sbin/nss-dwmac-up", "lib/nss/functions.sh"))
                   if ROOTFS else (FILES / f for f in ("nss-dwmac.init", "nss-dwmac-up", "functions.sh")))
SHELL = os.environ.get("NSS_TEST_SH", "sh").split()
AX23 = "tplink,archer-ax23-v2"

STUBS = r'''
uci() {
	[ "$1" != -q ] || shift
	[ "$1" = get ] || return 0
	case "$2" in
	nss.general.topology) v=$T_TOPOLOGY ;;
	nss.general.wifi_autoload) v=$T_AUTOLOAD ;;
	nss.general.wifi_offload) v=$T_OFFLOAD ;;
	nss.general.wifi_activation) v=$T_ACTIVATION ;;
	nss.general.enabled) v=$T_ENABLED ;;
	network.globals.packet_steering) v=$T_STEER ;;
	'firewall.@defaults[0].flow_offloading') v=$T_FLOW ;;
	*) v='' ;;
	esac
	[ -n "$v" ] && echo "$v"
}
board_name() { echo "$T_BOARD"; }
logger() { echo "log $*" >> "$CALLS"; }
modprobe() { echo "modprobe $*" >> "$CALLS"; [ "$1" != "$T_NOMOD" ]; }
cat() { if [ "$T_ARM_FAILS" = 1 ] && [ "${1##*/}" = fw_mask ]; then echo 0x0; else command cat "$@"; fi; }
insmod() { echo "insmod $*" >> "$CALLS"; }
procd_open_instance() { echo "procd $*" >> "$CALLS"; }
procd_set_param() { echo "param $*" >> "$CALLS"; }
procd_close_instance() { :; }
ubus() { :; }
sleep() { :; }
sync() { echo sync >> "$CALLS"; }
'''


HAS_GUARD = "takeover_guard()" in INIT.read_text(encoding="utf-8")
guard = unittest.skipUnless(HAS_GUARD, "these scripts have no reset-loop guard")


class BootPaths(unittest.TestCase):
    def run_script(self, body, **t):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            for d in ("sys/class/net", "sys/bus/mdio_bus/drivers", "etc/nss", "tmp/sysinfo", "proc"):
                (root / d).mkdir(parents=True)
            board = t.get("board", AX23)
            (root / "tmp/sysinfo/board_name").write_text(board + "\n")
            (root / "proc/modules").write_text("")
            if t.get("conduit"):  # eth0 with one rtl8365mb user port
                port = root / "sys/class/net/lan1"
                (root / "sys/class/net/eth0/dsa").mkdir(parents=True)
                (root / "sys/class/net/eth0/dsa/tagging").write_text("rtl8365mb-8021q\n")
                port.mkdir()
                (port / "phys_switch_id").write_text("00\n")
                (root / "drv/rtl8365mb-mdio").mkdir(parents=True)
                (port / "device").mkdir()
                (port / "device/driver").symlink_to(root / "drv/rtl8365mb-mdio")
                (root / "sys/class/net/eth0/upper_lan1").symlink_to(port)
            glue = root / "sys/kernel/debug/qca-dwmac-nss"
            if t.get("arm_fails"):  # every write to fw_mask fails, as when the glue refuses the port
                glue.mkdir(parents=True)
                (glue / "fw_mask").symlink_to("/dev/full")
            if t.get("started"):
                glue.mkdir(parents=True)
                (glue / "status").write_text("phys_if 1: started dev=eth0 fw_link=up\n")
            attempts = root / "etc/nss/takeover-attempts"
            if "attempts" in t:
                attempts.write_text(t["attempts"])
            calls = root / "calls"
            calls.touch()
            funcs = FUNCS.read_text(encoding="utf-8")
            text = STUBS + funcs + body.replace(". /lib/functions.sh", ":").replace(". /lib/nss/functions.sh", ":")
            text = re.sub(r"(?<![\w./}])/(sys|etc|tmp|proc)/", rf"{root}/\1/", text)
            env = dict(os.environ, CALLS=str(calls), T_BOARD=board, T_TOPOLOGY=t.get("topology", "dsa"),
                       T_AUTOLOAD=t.get("autoload", ""), T_OFFLOAD=t.get("offload", "0"),
                       T_ACTIVATION=t.get("activation", ""), T_ENABLED=t.get("enabled", "1"),
                       T_STEER=t.get("steer", ""), T_FLOW=t.get("flow", ""),
                       T_NOMOD=t.get("nomod", ""), T_ARM_FAILS="1" if t.get("arm_fails") else "")
            (root / "s.sh").write_text(text)
            r = subprocess.run(SHELL + [str(root / "s.sh")], text=True, capture_output=True, env=env, timeout=30)
            self.count = attempts.read_text().strip() if attempts.exists() else None
            return r, calls.read_text()

    def service(self, **t):
        return self.run_script(INIT.read_text(encoding="utf-8") + "\nstart_service\n", **t)

    def up_until_firmware_check(self, **t):
        # Everything up to and including the "firmware takeover failed" branch.
        text = UP.read_text(encoding="utf-8")
        cut = text.index("# The core is up: now ath11k can register wifili")
        # poll once instead of waiting
        return self.run_script(re.sub(r"poll_until \d+", "poll_until 1", text[:cut]), **t)

    def up_until_best_effort(self, **t):
        # Everything that still runs under set -e, on a board whose firmware started.
        text = UP.read_text(encoding="utf-8")
        cut = text.index("# Everything below is best-effort")
        return self.run_script(re.sub(r"poll_until \d+", "poll_until 1", text[:cut]) + "\necho REACHED-ECM-SECTION\n",
                               started=True, **t)

    def assertNoWifi(self, calls):
        self.assertNotIn("modprobe ath11k", calls)

    # --- the harness itself reaches both outcomes ---
    def test_control_bound_switch_starts_the_takeover(self):
        r, calls = self.service(conduit=True, autoload="0")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("param command /usr/sbin/nss-dwmac-up", calls)
        self.assertNoWifi(calls)

    def test_control_unset_autoload_still_loads_host_wifi(self):
        _, calls = self.service(conduit=True)
        self.assertIn("modprobe ath11k_ahb", calls)

    # --- switch missing on a boot after topology=dsa was saved ---
    def test_missing_switch_with_saved_dsa_topology_refuses_takeover(self):
        r, calls = self.service(autoload="0")
        self.assertNotEqual(r.returncode, 0)
        self.assertNotIn("qca-nss-drv", calls)
        self.assertNotIn("nss-dwmac-up", calls)
        self.assertNoWifi(calls)

    def test_board_without_switch_is_unchanged(self):
        r, calls = self.service(board="linksys,mx6200")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("param command /usr/sbin/nss-dwmac-up", calls)

    # --- wifi_autoload=0 on every service exit ---
    def test_autoload_zero_holds_on_every_wired_path(self):
        for case in (dict(conduit=True), dict(), dict(conduit=True, enabled="0"),
                     dict(conduit=True, offload="1"), dict(offload="1")):
            with self.subTest(case=case):
                _, calls = self.service(autoload="0", **case)
                self.assertNoWifi(calls)

    # --- the same setting in nss-dwmac-up ---
    def test_up_honours_autoload_zero_with_a_stale_unarmed_offload(self):
        r, calls = self.up_until_firmware_check(conduit=True, autoload="0", offload="1")
        self.assertIn("firmware takeover failed", r.stdout)
        self.assertNoWifi(calls)

    def test_up_control_unarmed_offload_without_autoload_loads_host_wifi(self):
        r, calls = self.up_until_firmware_check(conduit=True, offload="1")
        self.assertIn("firmware takeover failed", r.stdout)
        self.assertIn("modprobe ath11k_ahb", calls)

    def test_up_default_wired_boot_never_loads_wifi(self):
        _, calls = self.up_until_firmware_check(conduit=True, autoload="0", offload="0")
        self.assertNoWifi(calls)

    # --- set -e must not end nss-dwmac-up without a word ---
    def test_up_reports_a_refused_arm_and_loads_deferred_wifi(self):
        r, calls = self.up_until_firmware_check(conduit=True, offload="1", arm_fails=True)
        self.assertIn("firmware takeover failed", r.stdout)
        self.assertIn("modprobe ath11k_ahb", calls)

    def test_up_control_started_firmware_reaches_ecm(self):
        r, calls = self.up_until_best_effort(conduit=True, autoload="0")
        self.assertIn("REACHED-ECM-SECTION", r.stdout, r.stderr)
        self.assertIn("modprobe qca-nss-vlan", calls)
        self.assertNotIn("qca-nss-vlan did not load", r.stdout)

    def test_up_survives_and_reports_a_missing_vlan_manager(self):
        r, calls = self.up_until_best_effort(conduit=True, autoload="0", nomod="qca-nss-vlan")
        self.assertIn("REACHED-ECM-SECTION", r.stdout, r.stderr)
        self.assertIn("qca-nss-vlan did not load", r.stdout)
        self.assertIn("modprobe qca-dsa-nss", calls)

    # --- reset-loop guard ---
    @guard
    def test_guard_records_the_start_before_touching_the_switch(self):
        _, calls = self.service(conduit=True, autoload="0")
        self.assertEqual(self.count, "1")
        self.assertLess(calls.index("sync"), calls.index("insmod"))
        self.assertRegex(calls, r"param command /bin/sh -c sleep 120; rm -f \S*/etc/nss/takeover-attempts; sync")

    @guard
    def test_guard_stops_after_three_starts_that_did_not_last(self):
        for n in ("1", "2", "junk", ""):
            with self.subTest(attempts=n):
                _, calls = self.service(conduit=True, attempts=n)
                self.assertIn("nss-dwmac-up", calls)
        r, calls = self.service(conduit=True, attempts="3")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertRegex(calls, r"\Alog [^\n]*did not last 120 s[^\n]*\n\Z")  # one log line, no other action
        self.assertEqual(self.count, "3")

    def test_disabled_nss_reports_the_missing_host_acceleration(self):
        told = lambda **t: "host path is slow" in self.service(conduit=True, **t)[1]
        self.assertTrue(told(enabled="0", steer="0", flow="0"))
        self.assertFalse(told(enabled="0", steer="2", flow="1"))
        self.assertFalse(told(enabled="1", steer="0", flow="0"))

    @guard
    def test_guard_counts_boots_not_service_restarts(self):
        body = INIT.read_text(encoding="utf-8") + "\nstart_service\n" * 5
        _, calls = self.run_script(body, conduit=True, autoload="0")
        self.assertEqual(self.count, "1")
        # stop kills the 120 s timer, so every start has to arm it again
        self.assertEqual(calls.count("sleep 120; rm -f"), 5)
        self.assertEqual(calls.count("param command /usr/sbin/nss-dwmac-up"), 5)

    @guard
    def test_guard_forgets_an_orderly_shutdown(self):
        init = INIT.read_text(encoding="utf-8")
        self.assertRegex(init, r"(?m)^STOP=\d+$")  # without STOP no K link, so procd never calls it
        r, _ = self.run_script(init + "\nstart_service\nshutdown\n", conduit=True, autoload="0")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIsNone(self.count)

    @guard
    def test_guard_is_ax23_only(self):
        _, calls = self.service(board="linksys,mx6200", attempts="3")
        self.assertIn("nss-dwmac-up", calls)
        self.assertEqual(self.count, "3")


if __name__ == "__main__":
    unittest.main()
