#!/usr/bin/env python3
"""Exercise the experimental ECM startup gate from nss-dwmac-up."""

import os
from pathlib import Path
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
SERVICE = ROOT / "package/nss/nss-tools/files/nss-dwmac-up"
START = "if ! modprobe ecm front_end_selection=1 2>/dev/null; then"
END = "# The PPPoE manager only learns sessions that are created after it loads"
DEBUGFS_PARAMETER = "/sys/kernel/debug/ecm/ecm_classifier_default/accel_delay_pkts"


class ExperimentalEcmStartupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source = SERVICE.read_text()
        begin = source.index(START)
        end = source.index(END, begin)
        cls.block = source[begin:end]

    def run_block(self, modprobe_rc, ready):
        with tempfile.TemporaryDirectory(prefix="ax23-ecm-start-") as temp:
            root = Path(temp)
            bin_dir = root / "bin"
            bin_dir.mkdir()
            state_log = root / "state.log"
            param = root / "accel_delay_pkts"
            if ready:
                param.write_text("0\n")
            modprobe = bin_dir / "modprobe"
            modprobe.write_text("#!/bin/sh\nexit \"$NSS_TEST_MODPROBE_RC\"\n")
            modprobe.chmod(0o755)
            nss = bin_dir / "nss-wifi-experiment"
            nss.write_text("#!/bin/sh\nprintf '%s\\n' \"$*\" >> \"$NSS_TEST_STATE_LOG\"\n")
            nss.chmod(0o755)
            block = self.block.replace(DEBUGFS_PARAMETER, str(param)).replace(
                "/usr/sbin/nss-wifi-experiment", str(nss)
            )
            script = root / "case.sh"
            script.write_text(
                "#!/bin/sh\n"
                "set +e\n"
                "WIFI_ACTIVATION=experimental\n"
                "poll_until() { shift; \"$@\"; }\n"
                f"{block}\n"
                "printf 'SNIPPET_DONE\\n'\n"
            )
            env = os.environ.copy()
            env.update({
                "PATH": f"{bin_dir}:{env['PATH']}",
                "NSS_TEST_MODPROBE_RC": str(modprobe_rc),
                "NSS_TEST_STATE_LOG": str(state_log),
            })
            result = subprocess.run(["sh", str(script)], env=env, text=True, capture_output=True, timeout=5)
            return (
                result,
                state_log.read_text() if state_log.exists() else "",
                param.read_text() if param.exists() else "",
            )

    def test_module_load_failure_is_fatal_and_requires_reboot(self):
        result, states, _ = self.run_block(modprobe_rc=1, ready=False)
        self.assertEqual(result.returncode, 1)
        self.assertIn("failed_ecm", states)
        self.assertIn("reboot with wifi_offload=0", result.stdout)
        self.assertNotIn("SNIPPET_DONE", result.stdout)

    def test_missing_ecm_debugfs_readiness_is_fatal(self):
        result, states, _ = self.run_block(modprobe_rc=0, ready=False)
        self.assertEqual(result.returncode, 1)
        self.assertIn("failed_ecm", states)
        self.assertIn("ECM did not reach its ready state", result.stdout)

    def test_ready_ecm_is_configured_before_the_plane_continues(self):
        result, states, param_value = self.run_block(modprobe_rc=0, ready=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(param_value, "1\n")
        self.assertEqual(states, "")
        self.assertIn("SNIPPET_DONE", result.stdout)


if __name__ == "__main__":
    unittest.main()
