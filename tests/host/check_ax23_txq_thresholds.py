#!/usr/bin/env python3
"""Check AX23 admission limits against source ring capacity, not throughput."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
PATCH = (ROOT / "patches/0028-ath11k-txq-backpressure.patch").read_text()


def value(name):
    match = re.search(rf"^\+\+#define {name}\s+(\d+)$", PATCH, re.MULTILINE)
    assert match, f"missing {name}"
    return int(match.group(1))


def feasible(high, low, tcl=512, ids=4094):
    # This is an admission safety check; it cannot predict AMPDU or latency.
    return 0 < low < high < tcl and high < ids


high = value("ATH11K_TXQ_HIGH")
low = value("ATH11K_TXQ_LOW")
assert feasible(high, low), (high, low)
assert (high, low) == (384, 288), "this iteration intentionally retains the published trial pair"
assert feasible(256, 192)
assert feasible(384, 288)
assert not feasible(512, 384), "negative control: no TCL headroom"
assert not feasible(768, 576), "negative control: above the source ring"
assert not feasible(384, 384), "negative control: no hysteresis"
print(f"PASS published {high}/{low}, TCL headroom {512-high}, hysteresis {high-low}")
print("INFO 256/192 remains a lower occupancy experiment; 512/384 and 768/576 exceed the conservative TCL capacity rule")
