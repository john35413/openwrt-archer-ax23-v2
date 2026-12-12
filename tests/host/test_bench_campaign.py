import argparse
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[2] / "tools"


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


client = module("client", TOOLS / "ax23-ab-client.py")
bench = module("bench", TOOLS / "validation/ax23-bench.py")


class CampaignTests(unittest.TestCase):
    def test_loss_without_replies(self):
        self.assertEqual(client.latency("30 packets transmitted, 0 received")["loss_percent"], 100)
        self.assertIsNone(client.latency("ping: command failed")["loss_percent"])

    def test_randomized_complete_blocks(self):
        args = argparse.Namespace(conditions=None, reps=5, seed=23)
        names, order = bench.plan(args)
        self.assertEqual(order, bench.plan(args)[1])
        for rep in range(1, 6):
            self.assertCountEqual([c for r, c in order if r == rep], names)
        self.assertNotEqual(order[0][1], order[len(names)][1])

    def test_family_for_all_probes(self):
        for family in ("4", "6"):
            cmd = [sys.executable, client.__file__, "--server", "localhost", "--variant", "test",
                   "--path", "test", "--run", "1", "--output", ".", "--family", family, "--dry-run"]
            for argv in json.loads(subprocess.check_output(cmd)).values():
                self.assertIn("-" + family, argv)

    def test_missing_workloads(self):
        with tempfile.TemporaryDirectory() as output:
            rc = subprocess.call([sys.executable, bench.__file__, "run", "--variant", "test",
                                  "--conditions", "wired+5g", "--confirm-traffic", "--server", "localhost",
                                  "--output", output])
            self.assertNotEqual(rc, 0)
            self.assertNotEqual(subprocess.call([sys.executable, bench.__file__, "summarize", output]), 0)
