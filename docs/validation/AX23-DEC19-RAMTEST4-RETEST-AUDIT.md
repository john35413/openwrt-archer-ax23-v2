# AX23 Wi-Fi NSS — RAMTEST-4 retest evidence audit (19 December 2026)

**Scope:** Independent desk review of Veraxis's additional `ramtest4_retest_12-18-26.zip`, uploaded to `Veraxis1/ax23v2-testing-file-transfer` on 2026-12-19 00:28 UTC (commit `4b14cbb`). This archive was not part of Sply's 18 December Issue #10 summary, which concerned `ramtest4_testing_12-17-26.zip`.

**Source:** https://github.com/Veraxis1/ax23v2-testing-file-transfer/blob/main/ramtest4_retest_12-18-26.zip

**Hardware / classification:** Veraxis's AX21 v5 / RTL8367S-VB family D; these are hardware observations for that board only. No AX23 v2 family C validation, new firmware build, flash operation or recovery test is implied by this report.

## Evidence inventory and provenance

The ZIP blob is 1,964,433 bytes (Git blob SHA `14e130ba4d39ec297a7d1e687c1e115b06edd360`). It contains two retest directories: correctness and experiment, each with a boot log, before/after R4 snapshots, an `ocm-phases.gz` capture and six `OpenSpeedTest` screenshots. The screenshots do **not** substitute for synchronized client/server iperf3 JSON or per-second receiver goodput. Data below are transcribed from the 12 screenshots and the *R4 snapshot boundaries*, not from claims about intermediate phases.

### OpenSpeedTest screenshots (Mbps)

| Run | Correctness down | Correctness up | Experiment down | Experiment up |
|---:|---:|---:|---:|---:|
| 1 | 889.12 | 602.28 | 870.32 | 805.05 |
| 2 | 844.70 | 878.18 | 840.76 | 797.83 |
| 3 | 860.54 | 846.99 | 888.16 | 803.82 |
| 4 | 872.71 | 691.54 | 935.35 | 826.93 |
| 5 | 895.40 | 667.06 | 907.19 | 869.58 |
| 6 | 871.30 | 856.74 | 886.51 | 692.03 |
| **Mean** | **872.30** | **757.13** | **888.05** | **799.21** |
| **Median** | **872.01** | **769.27** | **887.34** | **804.44** |
| **Range** | 844.70–895.40 | 602.28–878.18 | 840.76–935.35 | 692.03–869.58 |

The experiment's mean is approximately +1.81% down and +5.56% up relative to correctness, but these tests were *sequential, not interleaved* and lack a controlled wired endpoint and per-second receiver traces. This is **not evidence that 8192 TX descriptors caused a performance gain**, nor proof of sustained 900+ Mbps. Both variants can return high OpenSpeedTest results, a useful connectivity observation.

### Before/after R4 snapshot values

| Counter (same boot, before → after) | Correctness | Experiment |
|---|---:|---:|
| MemAvailable (kB) | 55,132 → 54,564 (−568) | 57,428 → 52,228 (−5,200) |
| n2h_pbuf_ocm_alloc_fail_payload | 0 → 70,171 | 0 → 33,316 |
| n2h_pbuf_def_alloc_fail_payload | 19 → 19 | 17 → 17 |
| eth0 mmc_rx_pause_frames | 0 → 6,972,894 | 0 → 9,459,562 |
| Switch CPU-port s00_p06_dot3OutPauseFrames | 0 → 6,972,894 | 0 → 9,459,562 |
| QCN6122 ATTACH 0 tx_desc_alloc_fail | 0 → 0 | 0 → 0 |
| QCN6122 ATTACH 0 tx_enqueue_drop | 0 → 0 | 0 → 0 |
| QCN6122 ATTACH 0 tcl_ring_full | 0 → 0 | 0 → 0 |

**Interpretation constraints:**
- OCM payload-allocation failures are **nonzero** in both retests despite no DDR payload-allocation failure increments. These counters do not on their own establish dropped packets or a failed DDR fallback. Compare per-phase deltas and synchronized packet delivery before assigning cause.
- Massive PAUSE counts need the actual upload/bidirectional phase breakdown and endpoint counters. The identical eth0 RX/CPU-port TX PAUSE totals support the known RTL8367S-VB accounting explanation; do **not** attribute a download dip to them without matching timestamps.
- No descriptor allocation failures in this **retest**: the larger 8192 pool was not shown to remedy descriptor exhaustion under the captured load. Earlier ON-3b 5 GHz runs showed descriptor failures under a different workload; the two observations must not be conflated.
- A before/after MemAvailable decrease over the entire session is **not a memory leak finding**. Capture recovery at a common idle time and buddy/slab status; the variant starting baselines differ.

### Startup trace — both retest boot logs

Correctness: `additional pbufs of size 0` at boot +18.743s, NSS core armed at +22.399s, and `additional pbufs of size 802816` at +24.768s; ath11k reports 4096/4096 for both radios.

Experiment: `additional pbufs of size 0` at +19.152s, NSS armed at +22.789s, and `additional pbufs of size 802816` at +25.340s; IPQ5018 is 4096/4096, QCN6122 8192/8192.

The sequence supports premature pbuf invocation before core arm, followed by a later successful invocation. It does **not** prove the early write returned `-EAGAIN` because no definitive syscall result or boot syslog was captured. A successful late allocation does not make the earlier zero-size success message accurate.

## Code review of current correctness branch and proposed Sply guard

Current reference: `research/dec15-followup-correctness` @ `e17e3ff7`.
- `research/wifi-nss-ref-b/files-patches/0002-ax23-pbuf.patch`: the AX23 path guards allocation/readback of `extra_pbuf_core0=802816` and `n2h_high_water_core0=16336`; leaves Wi-Fi pool request absent, avoiding the rejected 0 request.
- `package/nss/nss-tools/files/nss-dwmac-up`: after NSS firmware starts, `pbuf_tune` requires a successful fresh init invocation **and** the exact `AX23-pbuf: writes-complete wifi=unchanged` marker. Experimental Wi-Fi probing refuses to proceed unless `PBUF_TUNED=1`. The current `nss_core_ready` probe checks only readability of the N2H debugfs stats, not independently the NSS core state.
- Sply's **new** `0002-ax23-pbuf.patch` readiness fix is **draft / not yet published on a GitHub branch** as of this review. A full diff review and test execution against his code are therefore outstanding.

**Review conditions before accepting Sply's patch:**
1. Check both core readiness and DWMAC status when available; distinguish missing debugfs from ready, and handle absent optional status deterministically.
2. Early deferred exit **must not** be accepted as pbuf success. Only a fresh invocation plus exact success marker and readbacks may satisfy an NSS activation gate.
3. Prove `nss-dwmac-up` re-runs pbuf tuning after arm on both offload-ON and wired-only configurations, with no silent permanent skip, double allocation, or stale marker.
4. Test no-core, not-started, missing-debugfs, success, repeated call, failed write, failed read, incorrect pool, and wired-only branches under ash/dash.
5. Log deferred/attempted/success/failed states with enough boot timestamps to determine ordering, without claiming a positive Wi-Fi pool firmware ACK from the cached zero value.
6. Do not introduce waits/sleeps in early init or trigger experimental NAND writes.

## Immediate decisions

- **Hold** both 4096 and 8192 images as experimental; no descriptor-default change on this evidence.
- **Request** Sply's published readiness branch and review/host-test it against the current correctness tests. No merge on an unpublished draft.
- **Next controlled hardware session:** locally attached wired iperf3 endpoint (not Internet OpenSpeedTest), receiver-side per-second JSON and synchronized R4/OCM telemetry; interleaved A/B trials at P1/P4/P8. Preserve all RAM, ownership, regulatory and read-only safety gates.
- **Final qualification:** independent AX23 v2 RTL8367S family C validation on an owner-authorized recoverable device, long load/idle recovery, VLAN/NAT/firewall/IPv6, LuCI, A/B upgrade and rollback; no unsupported v1.0 claim.
