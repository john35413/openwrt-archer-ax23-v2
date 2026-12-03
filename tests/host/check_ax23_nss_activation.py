#!/usr/bin/env python3
"""Run the activation transaction with mock device operations."""
import subprocess
import tempfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "gate2" / "ax23-nss-arm"
MOCK = r"""
. "$1"
state="$2/state"
trace="$2/trace"
fail="$3"
step() {
    echo "$1" >>"$trace"
    case " $fail " in *" $1 "*) return 1 ;; esac
}
preflight() { step preflight; }
prepare_glue() { step glue; }
load_core() { step core; }
claim_port() { step claim; }
load_clients() { step clients; }
load_ecm() { step ecm; }
rollback_before_claim() { step rollback; }
contain_after_claim() { step contain; }
arm eth0
"""


def check(fail, expected, state=None):
    with tempfile.TemporaryDirectory() as work:
        result = subprocess.run(["sh", "-c", MOCK, "mock-test", SCRIPT, work, fail])
        assert (result.returncode == 0) == (fail == ""), (fail, result.returncode)
        trace = Path(work, "trace").read_text().splitlines()
        assert trace == expected.split(), (fail, trace)
        path = Path(work, "state")
        assert (path.read_text().strip() if path.exists() else None) == state


check("", "preflight glue core claim clients ecm", "active")
check("preflight", "preflight")
check("glue", "preflight glue rollback")
check("core", "preflight glue core rollback")
check("core rollback", "preflight glue core rollback", "reboot-required")
check("claim", "preflight glue core claim contain", "reboot-required")
check("clients", "preflight glue core claim clients contain", "reboot-required")
check("ecm", "preflight glue core claim clients ecm contain", "reboot-required")
check("ecm contain", "preflight glue core claim clients ecm contain", "reboot-required")
print("PASS activation and eight failure cases, including rollback/containment failure")
