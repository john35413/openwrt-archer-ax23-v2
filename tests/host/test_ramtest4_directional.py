# SPDX-License-Identifier: GPL-2.0-only
"""Synthetic check of tools/review/ramtest4-retest/analyze_directional.py.

Three phases of one boot: idle, an upload-shaped interval (WAN out-octets, discards and CPU-port
PAUSE rise) and a download-shaped interval (WAN in-octets and OCM allocation failures rise).
The analyzer must attribute each counter to the matching direction only."""
import gzip
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parents[2] / "tools" / "review" / "ramtest4-retest" / "analyze_directional.py"
N2H = "/sys/kernel/debug/qca-nss-drv/stats/n2h"


def sample(up, phase, w_in=0, w_out=0, disc=0, pause=0, ocm_fail=0, ocm_free=1372):
    return (f"### uptime={up} phase={phase}\n== {N2H}\n"
            f"\tn2h_pbuf_ocm_free_count           = {ocm_free}   special\n"
            f"\tn2h_pbuf_ocm_alloc_fail_payload   = {ocm_fail}   special\n"
            f"\tn2h_pbuf_def_free_count           = 13000   special\n"
            f"== ethtool eth0\n     mmc_rx_pause_frames: {pause}\n"
            f"== ethtool wan\n     ifInOctets: {w_in}\n     ifOutOctets: {w_out}\n"
            f"     dot1dTpPortInDiscards: {disc}\n== ethtool lan1\n     ifInOctets: 0\n").encode()


class Directional(unittest.TestCase):
    def test_attribution(self):
        mb = 125_000_000  # bytes in 1 Gbit
        rows = [sample(10.0, "idle"), sample(15.0, "idle"),
                sample(20.0, "speedtestx3", w_out=mb, w_in=1000, disc=500, pause=20000),   # up
                sample(25.0, "speedtestx3", w_out=2 * mb, w_in=2000, disc=900, pause=36000),
                sample(30.0, "speedtestx3", w_out=2 * mb, w_in=2000 + mb, disc=900, pause=36000, ocm_fail=700, ocm_free=40),  # down
                sample(35.0, "speedtestx3", w_out=2 * mb, w_in=2000 + 2 * mb, disc=900, pause=36000, ocm_fail=700)]
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "x.gz"
            src.write_bytes(b"".join(gzip.compress(r) for r in rows))
            subprocess.run([sys.executable, "-I", str(TOOL), str(src), "t", str(Path(d) / "o")],
                           check=True, stdout=subprocess.DEVNULL)
            g = json.loads((Path(d) / "o.json").read_text())["by_phase_dir"]
        up, down = g["speedtestx3|up"], g["speedtestx3|down"]
        self.assertEqual((up["wan_in_discard"], up["eth0_rx_pause"], up["ocm_fail_payload"]), (400, 16000, 0))  # idle->test boundary interval is excluded
        self.assertEqual((down["wan_in_discard"], down["eth0_rx_pause"], down["ocm_fail_payload"]), (0, 0, 700))
        self.assertEqual(down["ocm_free_min"], 40)
        self.assertEqual(g["idle|idle"]["wan_in_discard"], 0)


if __name__ == "__main__":
    unittest.main()
