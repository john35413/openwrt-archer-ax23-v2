# AX23 v2 v0.8: reversible RPS / IRQ-affinity / per-CPU-page A/B harness

**Status:** HOST TESTED only. The harness has not run on a router. Nothing in
this directory is a recommendation or a measured improvement.

Branch `research/v08-steering-ab`, based on `nss` `a46525f` (v0.8.1 with #8/#9).

## 1. Why
Sply's snapshot (issue #10, comment 7463214497, wired NSS with
`nss.general.wifi_offload=0`) shows:

| item | value |
|---|---|
| NET_RX softirq delta | CPU0 49254, CPU1 1961 (96.2 % on CPU0) |
| `nss_queue0` / `nss_empty_buf_sos` | pinned to CPU0 by `nss-irq-affinity` |
| QCN6122 copy-engine and several DP IRQs | CPU1 (`nss-irq-affinity`, `ax23-radio`) |
| `rps_cpus` | only `br-lan` = 2; it comes from `net.core.rps_default_mask=e` in `nss.sysctl` |
| VAP `rps_cpus` | 0, because `qca-nss-ecm` forces `network.globals.packet_steering=0` |

**Source-reviewed path model (no measurement yet):**
- **Downlink (WAN → Wi-Fi):** NSS N2H queue0 NAPI on CPU0, then `eth0` → DSA `wan`, then routing/NAT, `br-lan` and the ath11k VAP TX, all on CPU0.
- **Uplink:** ath11k DP rings on CPU1, then `br-lan` (RPS to CPU1).
- Wi-Fi flows are host flows here; ECM cannot accelerate them (no NSS interface number for the VAP).

The count imbalance is a hypothesis generator, not a defect. **Balancing NET_RX event counts is not treated as an improvement:** RPS adds an IPI and a cache transfer per packet batch, and NAPI coalesces more events when one CPU is busy. The only accepted evidence is client goodput, loaded latency and softnet drops, compared repeatedly against interleaved baselines.

## 2. What the harness changes, and what it never touches
`tools/ax23-steer-ab.sh` changes only three runtime value types:
- `/sys/class/net/<dev>/queues/rx-<n>/rps_cpus`
- `/proc/irq/<n>/smp_affinity_list`
- `/proc/sys/vm/percpu_pagelist_high_fraction`

It **never** runs `uci set/commit`, never writes under `/etc`, never reloads a service, and never touches:
- `nss_*` IRQs (refused by name)
- ECM, `packet_steering`, `dev.nss.*`
- `vm.min_free_kbytes` or any other sysctl

**Restore paths:**
- after every phase
- on exit, INT, TERM and HUP (trap)
- `restore` after a crash, from `$RUN/ax23-steer-ab/touched`
- a reboot also clears everything, because nothing persists

**Gates (`check`):**
- board `tplink,archer-ax23-v2`
- 2 CPUs online
- NSS enabled, `wifi_offload=0`
- SW and HW flow offloading off (ECM must not coexist with SW flow offload)
- `ecm` loaded, `nss_queue0` present
- no second run active

The run aborts and restores if MemAvailable drops below `--min-avail-kb` (default 16384; values under 8192 are refused).

**Validity checks:**
- **Name match:** an IRQ directive must name the `/proc/interrupts` action for that number, because numbers change across boots.
- **Drift:** each second the harness compares the live values with the expected ones. A foreign writer (hotplug, `ax23-radio`, irqbalance) or an applied value that fails to stick marks the phase **INVALID**.

## 3. Measurements per phase (1 s samples)
- **CPU and softirqs:** `/proc/stat` per CPU, and softirq NET_RX/NET_TX/TASKLET.
- **Interrupts:** IRQ counts for `nss_*`, `ce*` and `DP_EXT_IRQ*`.
- **softnet_stat:** processed, dropped, time_squeeze and received_rps.
- **Memory:** MemFree, MemAvailable, Slab, SUnreclaim, Percpu and AnonPages; vmstat `nr_free_pages`, allocstall, kswapd scans and compaction.
- **Net counters:** per-device counters.
- **Extras** at each phase start and end: `tx_resource_stats`, ECM `accelerated_count`, `dev.nss.rps`, `nss-status`.
- **Client side:** `tools/ax23-ab-client.py` (iperf3 + ping under load), with `--variant` set to the phase name.

`tools/ax23-steer-ab-report.py OUTDIR --client-dir DIR` prints a table and writes `report.json`. The verdicts are deliberately strict:
- **"better on every repetition":** the lowest goodput across all of the variant's repetitions beats the highest baseline goodput, with no more softnet drops and no higher loaded p95.
- **"worse on every repetition":** the mirror case.
- **Otherwise:** `inconclusive`, or `invalid` if every repetition drifted or aborted.

## 4. Plans (UNTESTED designs)
- **`plans/v08-host-path-wifi.plan`:** each experiment runs three times in a varied order, with A* baselines in between. IRQ numbers come from Sply's snapshot; regenerate them before use.
  - R1: `wan` RPS → CPU1
  - R2: `eth0` RPS → CPU1
  - R3: `br-lan` RPS off (control)
  - I1: QCN6122 CE IRQs → CPU0
  - I2: two DP_EXT_IRQ groups → CPU0
- **`plans/v08-pcp-memory.plan`:** `percpu_pagelist_high_fraction=100` against 0, three repetitions. It is a memory A/B only (see the plan header).

## 5. How to run (only with the device owner's approval)
1. Copy `tools/ax23-steer-ab.sh` to `/tmp` on the router. It is POSIX sh, busybox-compatible, and installs nothing.
2. `sh /tmp/ax23-steer-ab.sh check`, then `capture /tmp/ab-base`.
3. `sh /tmp/ax23-steer-ab.sh run plan /tmp/ab-out --seconds 60 --settle 10`. At each phase prompt, start the same client test (`ax23-ab-client.py --variant <phase>`), then press Enter. `--timed` runs unattended.
4. Copy `/tmp/ab-out` back, then run the report.
5. Check `final.diff`: it must be empty. `status` must report no active run.

## 5a. What the 15 December captures say about the target (2026-12-22)
Family D, NSS armed, Wi-Fi on the host (`outputs/dec15-r1-reporter/snapshots/off`), counters over each before/after window:

| run | N2H queue 0 drops | share of WAN RX | softirq CPU0 / CPU1 |
|---|---|---|---|
| 5 GHz 1 / 2 / 3 | 1778 / 4047 / 2321 | 1.15 / 2.50 / 1.44 % | 14.7 / 18.0, 15.5 / 14.9, 15.9 / 16.3 s |
| 2.4 GHz 1 / 2 / 3 | 2353 / 0 / 248 | 1.43 / 0 / 0.16 % | 4.7 / 29.3, 1.6 / 23.5, 2.0 / 26.5 s |

With Wi-Fi NSS on, all six runs show 0 drops. The firmware drops these packets because the host does not drain the queue; they never appear in `softnet_stat`. The harness therefore samples `n2h_rx_queue[N]_drops` every second, and the report counts them with the softnet drops.

Both CPUs carry load in the 5 GHz runs, so RPS to CPU1 (R1, R2) is not a certain gain. The captures do not say which part of the downlink is expensive. Two runtime checks separate the parts; both are operator steps, not harness directives:
- **No Wi-Fi:** iperf3 from a WAN-side host to the router itself. A similar ceiling with N2H drops points at the N2H receive path.
- **No ECM:** `echo 1 > /sys/kernel/debug/ecm/front_end_ipv4_stop`, then `echo 1 > /sys/kernel/debug/ecm/ecm_db/defunct_all`, repeat WAN → 5 GHz, then write 0 to `front_end_ipv4_stop`. Wired flows use the host meanwhile. A clear gain means that ECM's per-packet work on flows it cannot accelerate matters.

## 6. Tests
- `tests/host/test_ax23_steer_ab.py`: 19 tests, each run under dash, busybox sh and bash `--posix`, against a fake `/proc` and `/sys`, a fake `uci` and a stub clock.
- **Coverage:**
  - restore after a normal run, an abort, SIGTERM and a crash
  - NSS IRQ and name-mismatch refusal
  - bad mask and unknown directive refusal
  - readiness gates, memory floor and abort
  - foreign-writer drift
  - the second-run lock
  - no `uci set` and no `/etc` writes
  - pcp range and restore
  - report verdicts
- **Mutation controls** (2026-12-06, run in Debian WSL): no-op restore → 24 failures; NSS guard removed → 3; drift check disabled → 1; mask 0 rejected again → 9.
- **Shipped plans:** every file in `plans/` must run to completion against the v0.8 fixture and restore cleanly. That test was added after `329449f`, whose R3 line (`rps br-lan rx-0 0`) the harness rejected: mask 0 (RPS off) is now accepted.

## 7. Credit
An earlier untracked prototype (`tools/ax23-rps-trial.sh` with its test, in the `research-v081-rps-trial` worktree) explored the same RPS trial idea; this harness generalises it and was written separately. The client tool `ax23-ab-client.py` and the snapshot tool come from the existing repository.

## 5. Dec 12 ramtest host-path Wi-Fi template (UNTESTED design)
On the AX21 v5 ramtest-2 AP-only run (issue #10, 2026-12-12), ath11k was loaded by hand about 30 s after the NSS arm. `nss-irq-affinity` had already given up waiting for the copy engines, so every ath11k interrupt stayed on CPU0:
- traffic window NET_RX: CPU0 +782,933 vs CPU1 +27,004
- TASKLET on CPU0: +234,048

Because Linux IRQ numbers follow probe order, `plans/dec12-ramtest-host-wifi.tmpl` names interrupts by GIC hwirq (`irqh HWIRQ CPULIST NAME`). `tools/ax23-steer-plan.sh TEMPLATE [/proc/interrupts]` resolves it into a normal plan. It prints nothing and exits 1 if:
- a hwirq is missing, ambiguous or renamed
- a hwirq names an `nss_*` interrupt

Experiments:
- C1: both radios' copy engines → CPU1 (the designed placement)
- C2: QCN6122 DP_EXT groups → CPU1
- C3: IPQ5018 data rings → CPU1
- C4: wan RPS → CPU1

Each runs three times with A* baselines in between. Do not run it during the ramtest-3 NSS OFF/ON comparison: that comparison needs one recorded, identical placement on both FITs. Tests: `tests/host/test_ax23_steer_plan.py`. The resolved template completes all 25 phases under the harness fixture and restores every value.
