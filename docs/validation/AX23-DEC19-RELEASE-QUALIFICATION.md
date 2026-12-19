# AX23 v2 OpenWrt — release qualification programme (19 December 2026)

This is a **proposed** engineering roadmap and acceptance matrix, not a release announcement. It complements (does not replace) the upstream ROADMAP.md and the existing AX23-DEC15 hardware runbook.

## Operating principles

1. Preserve and identify known-good non-NSS `main`, accepted OFF, ON-3b and 4096-descriptor correctness reference images. No experimental tuning in a production/default branch.
2. Keep the 8192 QCN6122 descriptor experiment, pbuf readiness fix, TCL depth, switch PAUSE/flow control, packet steering and sysupgrade behavior as **independent** changes. Record SHA256 of FIT/source/config and a full test environment for each image.
3. No in-place ath11k NSS ownership switch: only a clean fresh boot. Use an authorized, recoverable UART/TFTP RAM-test device for experimental integration. **No NAND flash/MTD writes**, no speculative family-C deployment.
4. Evidence precedence: synchronized per-run receiver goodput, per-radio hardware counters and memory > peaks or unpaired internet speedtests. A missing counter is `UNAVAILABLE` rather than zero. An uncorrelated counter increase is not a root cause.
5. For unattended/user-facing releases, fail toward the **known-good host/non-NSS path** and retain management access; any experimental Wi-Fi offload gate must fail closed instead of silently claiming acceleration.

## M0 — close baseline evidence gaps

- [x] Three RAMTEST-4 images booted on **AX21 v5 family D**, as reported by Sply, with hashes and 16 MTD read-only gates passing.
- [x] Independent ZIP retest screenshot and R4 boundary review: [audit](AX23-DEC19-RAMTEST4-RETEST-AUDIT.md).
- [x] Independent 275-sample phase-group audit: [OCM report](AX23-DEC19-OCM-PHASE-AUDIT.md).
- [ ] Collect exact receiver/server goodput time-series on a controlled local path, with per-run MCS/channel/width/RSSI and station details.
- [ ] Reconcile QCN6122 WIFILI namespace and positive RADIO_BUF_CFG reply; no ACK inferred from silence.
- [ ] Verify which direction produces OCM pressure and PAUSE-frame bursts.

**Decision:** Baseline shows working Wi-Fi NSS on AX21 v5, but a peak screenshot is insufficient for a throughput-stability claim.

## M1 — pbuf startup correctness (highest-priority coding item)

**Dependency:** Sply publishes proposed readiness patch as a separate review branch; no full diff is available yet.

- [ ] Review exact source diff for early init guard, correct treatment of `n2h` debugfs and optional DWMAC status, and both Wi-Fi offload and wired-only call sites.
- [ ] Unit/fixture tests under BusyBox ash and dash for not-ready, missing debugfs, DWMAC not started, missing status, successful later retry, failed write, failed read, duplicate invocation, stale success marker and wired-only boot.
- [ ] Explicit deferred/success/failure instrumentation; early `exit 0` must not produce the exact `AX23-pbuf: writes-complete wifi=unchanged` marker.
- [ ] The actual later tuning invocation must verify fresh `extra_pbuf_core0=802816` and high-water `16336`; firmware Wi-Fi policy left untouched (cached pool 0 is not an ACK).
- [ ] Experimental Wi-Fi NSS probe stays blocked on missing pbuf evidence. A wired-only failure is visible and cannot be advertised as fully initialized; define a safe host fallback that does not strand management.
- [ ] On a new independently authorized recoverable UART/TFTP RAM boot, capture boot syslog, core state, init return values, markers, and live pool readbacks. No flash.
- [ ] Retain negative controls demonstrating that the unpatched early path can execute prematurely, without assuming the exact `-EAGAIN` return code unless observed.

**Exit criterion:** Reproducible, idempotent and observable initialization, no false success, no changed default on stable images. Host-only tests are necessary but not hardware evidence.

## M2 — Wi-Fi NSS performance and memory

- [ ] Control testbed: fixed local wired iperf3 peer capable of sustaining the measured wired ceiling, calibrated client/driver/RF conditions, board identity and switch revision.
- [ ] A/B compares **correctness 4096** against **QCN6122-only 8192**, with unchanged IPQ5018, 512/512 TCL, pbuf, firmware, flow control and NSS/ECM ownership.
- [ ] Interleaved order and >=3 repeats/condition; P1/P4/P8 download, upload and bidirectional; 60-s receiver-side interval JSON and simultaneous latency; both bands and a non-NSS control.
- [ ] Sample on-router gauges and counters during one controlled diagnostic pass; evaluate instrument overhead against an uninstrumented run.
- [ ] Report median and p10 receiver throughput, minimum MemAvailable, buddy orders, slab drift, RTT p95, TCP retransmits, actual NSS/ECM bytes, active-radio TX descriptor peak/failures/drops, OCM/DDR failure/free gauges and CPU/switch MIBs.
- [ ] Run 30-min sustained mixed load, 10-min idle recovery before considering a candidate. Follow with extended >24h stability testing prior to stable release; no claim of completion before logs exist.
- [ ] Retain 8192 **only** on repeatable, practically material performance/stability advantage and acceptable memory/recovery margin; otherwise retain 4096.
- [ ] Do not increase TCL ring size without a demonstrated active-ring-full failure and firmware-compatible ring evidence. Do not tune flow control/steering to explain unrelated PAUSE statistics.

**Stop gates:** existing pre-probe M1 37 MiB and diagnostic M2 16 MiB floors; panic/oops, Q6/NSS recovery, watchdog, sustained allocation failure, loss of management or unexpected NAND writes = NO-GO. These are minimum emergency gates, not production memory targets.

## M3 — actual AX23 v2 family C compatibility

**Blocker:** Owner-approved AX23 v2 RTL8367S family-C tester with working UART + RAM-boot recovery.

- [ ] Independently verify boot and board switch ID, kernel/DT, radio IDs, calibration and region configuration in family C.
- [ ] Repeat baseline, then guarded NSS, memory and throughput matrix with regulatory-compliant configuration, isolated clients and fresh credentials. Existing diagnostic FITs can contain a publicly known password and `US` locale — do **not** operate them as an ordinary access point.
- [ ] Compare family-C Realtek DSA VLAN/CPU-port/PAUSE behavior with family D; test built-in Realtek hypothesis only if data calls for it.
- [ ] Validate WCSS/root PD recovery through normal events; never intentionally force an unrecoverable crash.
- [ ] No persistent installation until recovery and expected MTD slot layout are independently verified and explicitly approved.

## M4 — 0.9 and 1.0 release candidate

- [ ] User-facing LuCI/NSS status accurately separates firmware loaded, ownership active, measured acceleration, degraded mode and unavailable metrics.
- [ ] NAT/firewall/ECM ownership and IPv4/IPv6 flows verified; VLAN isolation, DHCP/DNS, both bands, roaming/reconnect and mixed LAN/WAN loads.
- [ ] Settings-preserving upgrade obeys explicit `nss.general.enabled=0`; A/B upgrade validates `tp_boot_idx`, attached UBI and cmdline root agreement; slot switched only after successful write/readback; watchdog and rollback tested on recoverable hardware.
- [ ] Power-cycle, cold-boot, shutdown, longer memory/leak/stress, recovery and upgrade/rollback trials documented per hardware family.
- [ ] Release artifacts include source SHA/config, checksums, firmware provenance (no proprietary blobs published), board-family support matrix, reproducible build instructions, known limitations and rollback instructions.
- [ ] Keep experimental Wi-Fi NSS and unverified family C variants **pre-release / RAM-only** until their own gates pass. Publish stable v1.0 only after completing the applicable qualification matrix.

## Suggested division of work (pending maintainer agreement)

- **john35413/Codex:** source reviews, regression fixtures, data normalization and comparison reports, guarded patches on isolated fork branches, no hardware claims.
- **Sply:** upstream architecture/integration review, pinned builds, patch merging and release candidacy decisions.
- **Veraxis/authorized tester:** attended recoverable hardware sessions, complete receiver-side logs and safety gate evidence.

**Current decision:** No descriptor default change; request isolated pbuf branch; schedule the next controlled test only when the tester is available. The next output should be either a reviewed/host-tested pbuf correctness patch or a synchronized performance dataset, not another speculative optimization.
