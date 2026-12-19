# AX23 WAN ingress discards and OCM pressure: what the evidence supports

> **Update (19 December, later):** the retest ZIP has now been downloaded and analysed per direction: see [the directional analysis](AX23-DEC19-DIRECTIONAL-WAN-OCM-ANALYSIS.md). It supports H1, rules out H2, H3 and H4 for these two runs, and shows the OCM failures occur only in download. The text below is the original pre-download reasoning; where it conflicts, the directional analysis wins. The OCM inference about the 34/1500 minimum is also tightened there.

**Date:** 19 December 2026. **Scope:** analysis of published AX21 v5 (family D) RAMTEST-4 numbers and repo source. No hardware, no register or flow-control change. Companion to [the OCM phase audit](AX23-DEC19-OCM-PHASE-AUDIT.md) and [the hardware package](AX23-DEC19-HW-TEST-PACKAGE.md).

## 1. WAN ingress discards (RTL8365MB switch) — separate track from OCM

**Measured** (Issue #10, Dec 15 and Dec 19 comments):

- `dot1dTpPortInDiscards` on `wan`: +175,553 (correctness 4096), +248,023 (experiment 8192), 110,184 on ON-3b in the earlier run. Per direction (see the [directional analysis](AX23-DEC19-DIRECTIONAL-WAN-OCM-ANALYSIS.md)): 100% and 99.9% in upload intervals and the transition intervals next to them, none in download, for the two retest images.
- `wan` is 1 Gbit/s with flow control off; `eth0` (CPU port, GMAC1) is 2.5 Gbit/s with flow control on.
- Dec 15: the switch's CPU port emitted `s00_p06_dot3OutPauseFrames` 791,004 + 581,956 and `eth0 mmc_rx_pause_frames` matched 1:1. So pause from the switch to the GMAC is real on family D. The DTS comment saying the pause bits were "not independently re-verified" (`ipq5018-archer-ax23-v2.dts`, near the gmac1 node) was out of date for family D and is reworded on branch `research/dec19-build-provenance`; the pinned build input (`91ead84`) still carries the old comment. Family C is still unmeasured, and the counters show the switch pausing the GMAC, not that the pause prevents loss.
- Dec 15: `ifOutDiscards` and `etherStatsDropEvents` stayed 0 on all ports. In the Dec 18 retest PAUSE appeared only in upload and the transition intervals next to it; that run has no separate bidirectional phase. The Dec 15 capture (different image and run) saw `wan` out-PAUSE of +3,506; the retest saw none on `wan` in either direction. Not reconciled: different sessions.

**What this already rules out:** the discards are not caused by the 4096/8192 Wi-Fi descriptor choice (ON-3b, a different image, shows them too), and are not Wi-Fi-specific until a wired-only run says otherwise. Do not compare 175,553 with 248,023 as a descriptor effect: one pass each, different upload volume.

| # | Hypothesis | Predicts | Status |
|---|---|---|---|
| H1 | Rate mismatch: the CPU port pushes up to 2.5G into a 1G `wan` egress queue, the switch pauses the CPU port, its shared buffer stays full, and the small ACK frames arriving on `wan` (which cannot be paused, FC off) are dropped at ingress | discards and CPU-port `OutPauseFrames` rise in the same phases (up, bidir) and not in idle/down; discard rate tracks upload packet rate; frames are small (little goodput effect); also seen with a wired-only upload | **Leading**, matches every published number; unconfirmed |
| H2 | A forwarding or ingress filter drops some WAN frames (VLAN ingress filter, unknown VID, port isolation, EFID lookup on family C, ISP multicast/LLDP) | discards also at idle and during download, not tied to upload or PAUSE | Weak: published data say upload only. Idle and download deltas are not in the issue text |
| H3 | The reverse direction: the GMAC or NSS RX side cannot drain the switch-to-CPU queue and the switch buffer fills from that side | `eth0 mmc_tx_pause_frames` and switch `dot3InPauseFrames` on port 6 rise | Unlikely: the observed pause direction is switch to GMAC. Cheap to check from the same snapshots |
| H4 | Link-level errors on `wan` (CRC, alignment, oversize) counted as discards | `ethtool -S wan` error counters rise with discards | Unlikely, trivially checkable |

**Do not do:** change pause or flow-control bits, switch buffer thresholds or the EFID mapping to chase this. If H1 holds and the ISP-side partner does not advertise pause (`ethtool wan`, "Link partner advertised pause frame use"), enabling pause on `wan` cannot help, and the lever would be limiting the rate into `wan`, a separate design decision.

**What answered it (done, see the directional analysis):** the `ocm-phases.gz` files in the Veraxis RAMTEST-4 retest ZIP contain `ethtool -S eth0/wan/lan1` every ~5 s with phase labels. Per contiguous phase group, compute the deltas of `dot1dTpPortInDiscards` (wan), `s00_p06_dot3OutPauseFrames`, `eth0 mmc_rx_pause_frames`/`mmc_tx_pause_frames` and `wan` in-octets/in-packets, exactly as the OCM audit did. H1 versus H2 is decided by whether idle and down-recovery phases are flat. (Done later the same day: [directional analysis](AX23-DEC19-DIRECTIONAL-WAN-OCM-ANALYSIS.md).)

**Decisive hardware set (read-only, about 20 minutes, no changes):** before traffic `ethtool wan; ethtool -a wan; ethtool -a eth0`; then phases idle / down / up / bidir / recovery from [the 4a runbook](../../AX23-DEC15-HARDWARE-TEST-RUNBOOK.md) with `ethtool -S eth0 wan lan1` at 1 s instead of 5 s; plus one **wired-only** upload (PC on lan1, `iperf3 -c <WAN server>` at 900 Mbit/s UDP and TCP, no Wi-Fi client). Wired-only discards without Wi-Fi mean it is purely a switch/CPU-port item.

## 2. OCM allocation failures and the 34/1500 minimum

**Measured** (see the phase audit): OCM payload allocation failures rise only in the combined speedtest phases (correctness 70,171; experiment 33,316); the DDR failure counter never moves; idle and recovery minima 1372/1500.

**Inference from the numbers (not a new measurement):** the correctness image failed 70,171 times with a sampled minimum free count of 852, while the experiment image failed 33,316 times with a sampled minimum of 34. With 5-second sampling, the free-count minimum says nothing reliable about depletion: failures happen in bursts shorter than the sampling interval, or the allocator can fail for a reason other than a fully empty pool. So "the pool ran out" and "the pool never ran out" are both unproven.

| Claim | Status |
|---|---|
| OCM failures occur during download phases (Sply's directional note) | Confirmed for both retest images by the [directional analysis](AX23-DEC19-DIRECTIONAL-WAN-OCM-ANALYSIS.md): 100% in download intervals, none in upload, idle or recovery. Cause still open |
| DDR absorbed the overflow | Plausible (DDR failure counter flat) but no positive evidence of the fallback path |
| Packet loss from OCM failures | Not shown; attempts are not drops |
| Memory leak | Not shown. `MemAvailable` ended 5,260 kB (experiment) and 944 kB (correctness) below its first idle sample, different baselines; needs a matched 2 h idle plus slab and buddy sampling |
| 8192 descriptors reduce OCM failures | One pass each, one client; no inference. Keep 4096 |

**Low-risk memory optimisation:** none identified that has a measurement behind it; the reserved-memory layout and pool sizes stay as they are.

**Smallest decisive measurement:** run phases down / up with `n2h` sampled every second (a one-second sampler on this path is already in the 4a runbook for the diagnostic pass) and report per-second `n2h_pbuf_ocm_free_count` min together with the failure delta in the same second.
