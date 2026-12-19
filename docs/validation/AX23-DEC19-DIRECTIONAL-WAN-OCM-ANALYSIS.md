# AX23 RAMTEST-4 retest: directional WAN-discard and OCM analysis

**Date:** 19 December 2026. **Scope:** offline analysis of Veraxis's public `ramtest4_retest_12-18-26.zip` (family D, AX21 v5 / RTL8367S-VB). No hardware, no firmware change. Companions: [OCM phase audit](AX23-DEC19-OCM-PHASE-AUDIT.md) (phase-group totals), [WAN/OCM analysis](AX23-DEC19-WAN-DISCARDS-AND-OCM-ANALYSIS.md) (hypotheses H1-H4 and the hardware set), [hardware package](AX23-DEC19-HW-TEST-PACKAGE.md).

**What is new:** the earlier audit could only say "the `speedtestx3` phases". Each 5 s sample also carries `ethtool` switch MIBs for `wan` and `lan1`, so the direction of every interval can be recovered from WAN byte counters. This report attributes OCM failures, WAN discards and PAUSE frames to download or upload intervals.

## Provenance

| Item | Value |
|---|---|
| Source | https://github.com/Veraxis1/ax23v2-testing-file-transfer/blob/main/ramtest4_retest_12-18-26.zip |
| ZIP SHA-256 (downloaded 2026-12-19) | `6ff5970defe4200d4f8b47cec7669b0550c3d962ba6babaf0f3b04949fac9d15`, 1,964,433 bytes |
| Samples | correctness 141, experiment 134 (about 5.13 s apart, 140 and 133 intervals) |
| Screenshots | 12 OpenSpeedTest results; two re-read (`correctness3`, `experiment4`) and they match the [audit](AX23-DEC19-RAMTEST4-RETEST-AUDIT.md) |
| Tools | [`analyze_directional.py`](../../tools/review/ramtest4-retest/analyze_directional.py), [`segment_runs.py`](../../tools/review/ramtest4-retest/segment_runs.py), [`radio_split.py`](../../tools/review/ramtest4-retest/radio_split.py); synthetic test `tests/host/test_ramtest4_directional.py` |
| Derived data (counters only) | [`data/dec19-ramtest4-retest/`](data/dec19-ramtest4-retest/) per-interval CSV and per-class JSON. The raw ZIP, boot logs and R4 snapshots stay out of Git (they carry MACs) |

## Method

1. Decode every gzip member; one sample each. Interval deltas are taken only between consecutive samples. A counter that decreases is dropped, not subtracted (three `eth0` octet samples per image; no column used below is affected).
2. Direction per interval from WAN switch octets: `down` when `ifInOctets` is at least 3x `ifOutOctets` and above 50 Mbit/s; `up` the mirror; `mixed` otherwise above 50 Mbit/s; `idle` below. Thresholds are fixed in the script.
3. Intervals whose two samples carry different phase labels (4 per image) are excluded from class totals; they hold 0 OCM failures and 0 discards.
4. Totals reconcile exactly with the R4 whole-session endpoints (see table), so nothing is lost by the classification.

## Results

| Image | Class (intervals, seconds) | OCM payload failures | WAN in-discards | CPU-port PAUSE (`eth0 mmc_rx_pause_frames`) |
|---|---|---:|---:|---:|
| correctness | down (21, 108 s) | **70,171** | 0 | 0 |
| correctness | up (18, 93 s) | 0 | **172,989** | **6,873,185** |
| correctness | mixed transition (1) | 0 | 2,564 | 99,709 |
| correctness | idle, recovery, between tests (96) | 0 | 0 | 0 |
| correctness | **total = R4 delta** | 70,171 | 175,553 | 6,972,894 |
| experiment | down (21, 108 s) | **33,316** | 0 | 0 |
| experiment | up (17, 87 s) | 0 | **242,271** | **9,232,173** |
| experiment | mixed transition (3) | 0 | 5,572 | 212,313 |
| experiment | idle, recovery, between tests (88) | 0 | 180 | 15,076 |
| experiment | **total = R4 delta** | 33,316 | 248,023 | 9,459,562 |

The 180 and 15,076 are one end-of-upload interval classed idle (the rate had already dropped). Share in upload or its edges: discards 100% and 99.9%, PAUSE 100% and 99.8%; OCM failures are 100% in download in both images.

## Finding 1: WAN ingress discards follow CPU-port PAUSE during upload

- Inside upload intervals the interval-level correlation of discards with CPU-port PAUSE is r = 0.993 (correctness, n = 18) and 0.995 (experiment, n = 17).
- Upload rate also correlates (r = 0.82 and 0.90), so rate alone could explain it. It does not: the partial correlation of discards with PAUSE holding upload rate fixed is 0.979 and 0.975, while discards with rate holding PAUSE fixed is 0.01 and -0.18. PAUSE carries the signal; rate adds nothing once PAUSE is known.
- The ratio is stable across both images: 39.7 and 38.1 PAUSE frames per discard.
- The discarded frames are small. WAN ingress during upload is ACK traffic (mean 75 and 71 bytes per frame from octet and packet deltas). In the steady upload runs 23-36% of WAN ingress packets were discarded (3.9% in the first correctness run, which also had the lowest rate). Across runs more discards go with higher throughput, so there is no sign here that the discards limit upload; the data cannot say whether they cost anything.
- Not seen anywhere: `eth0 mmc_tx_pause_frame` (0), CPU-port `dot3InPauseFrames` (0), `wan` pause in either direction (0), `eth0 mmc_rx_fifo_overflow` (0), CPU-port discards (flat at 21 and 17), and FCS, symbol, collision, fragment and jabber errors on every port (0, from the R4 snapshots).
- Correctness only: `lan1`, a port with almost no data traffic (tens of packets), emitted 3,865,361 PAUSE frames, again only in upload; the experiment image's `lan1` emitted none (its link and flow-control state were not captured). A pause stream from an idle port points at chip-wide buffer pressure, not a per-port queue on the CPU port; it is consistent with the shared-buffer reading of H1 but is one image only.

**Hypothesis status**

| # | Result in this dataset |
|---|---|
| H1 (CPU port pushes more than the 1G `wan` egress drains; switch pauses the CPU port; the unpausable `wan` ingress drops ACKs) | **Supported as the leading explanation.** Every prediction that this dataset can test holds: upload-only, PAUSE-coupled, small frames, no pause on `wan`. |
| H2 (filter or lookup drop at idle or in download) | **Not supported.** 0 discards in all 42 download intervals and in idle and recovery. |
| H3 (reverse direction, GMAC cannot drain) | **Ruled out here.** `mmc_tx_pause_frame` and CPU-port `dot3InPauseFrames` are 0. |
| H4 (link errors counted as discards) | **Ruled out here.** All error counters are 0. |

**What this does not establish.** It is an association over one client, one pass per image and 5 s samples. It does not show which switch resource fills (shared buffer or the `wan` egress queue), whether a wired-only upload reproduces it without Wi-Fi, what pause the ISP-side partner advertises, or anything about family C (AX23 v2). The cause stays unproven until the [wired-only upload and per-second capture](AX23-DEC19-HW-TEST-PACKAGE.md) (section 5) are run. No flow-control, buffer-threshold or steering change is justified by this data.

## Finding 2: OCM allocation failures are a download-path event, not tied to rate or to the sampled minimum

- All 70,171 and 33,316 failures fall in download intervals. Zero in upload, idle and recovery. The DDR payload failure counter never moved after boot (19 and 17), and the DDR pool's free count never fell below 12,269 and 12,431 of 14,884.
- Download carries the traffic the NSS path handles for the client: about 6.3 M packets out of the `wifili` TX rings, all on the QCN6122 radio (the only radio with traffic; the boot log names `ath11k` `b00a040` as qcn6122 and `c000000` as ipq5018). The host-bound `n2h_rx_pkts` count is similar in upload (141,641 and 133,662) and download (161,273 and 161,084) yet failures occur only in download, so host-bound packets do not explain them. The consumer of the OCM payload buffers stays unidentified.
- Failures are bursty and independent of rate: interval-level r with WAN download rate is -0.05 and 0.19. Failures occur in 9 of 21 (correctness) and 5 of 21 (experiment) download intervals; the two largest intervals hold 49% and 89% of all failures.
- Per download run (six per image): correctness 21,072, 26,987, 1,347, 13,238, 0, 7,527; experiment 26,487, 4,213, 0, 672, 0, 1,944.
- **The sampled free-count minimum does not predict failures.** The first correctness run failed 21,072 times with a sampled minimum of 1,038 of 1,500; two experiment runs with minimum 878 and 958 failed 0 times; the 34/1500 minimum sits next to 26,487 failures. At 5 s sampling the failures are not explained by a sampled depleted pool, and the "34 means near exhaustion" reading from the phase audit is not supported either way.
- Correctness had 2.1x the failures of the experiment image in this pass; one pass each cannot rank them. 8192 descriptors stay unproven as a remedy.
- The failures are allocation attempts, not drops. No counter in this capture shows lost packets (WAN-out packets at download, 166,902 and 171,803, match the client's ACKs received on the radio, 166,550 and 171,244).

**Clustering, second pass** (`tools/review/ramtest4-retest/ocm_clustering.py`, counter-only CSVs, descriptive; n = 21 download intervals per image):

- Inside a failing run the failures sit in one or two intervals: the worst third of the intervals holds 50-100% of that run's failures.
- Whether a run fails does not follow its rate. Mean download rate of the three failure-free runs is 645, 831 and 822 Mbit/s; the nine failing runs span 618-841.
- Spearman rank correlation of the per-interval failures with WAN download rate, `n2h_rx_pkts`, `n2h_tx_pkts` and `wifili_tx_sent` stays within -0.26..0.03 in both images. With the sampled free minimum it is -0.31 and -0.25: the expected sign for depletion but too weak to rely on at n = 21 and 5 s sampling.
- With the no-payload failure counter it is 0.87 and 0.76: both counters belong to the same allocation event, not two causes.
- As parsed here, `wifili_tx_desc_alloc_fail`, `wifili_tcl_ring_full` and `wifili_tx_enqueue_drop` are 0 in every interval of both images, so the TX descriptor pool is not what runs dry in these captures. The Dec 15 capture of a different image (REfgZqHG) reported +554,420 descriptor-allocation failures; that is not comparable with this pass.

This narrows nothing to a cause: the data contains no per-client, per-station or per-radio-rate series that could separate the failing runs from the clean ones.

**Still unknown:** what the OCM payload buffer is used for in the download direction, whether the DDR fallback always succeeds (the counters suggest it, nothing shows it), and why failures concentrate in some runs (up to 26,987) and vanish in others (0) at similar WAN rates.

## Incidental: QCN6122 FCS errors

`ath11k` `b00a040` (QCN6122) counted 96,528 and 109,504 FCS errors in upload intervals against 1,240 and 1,299 in download. Relative to delivered packets that is about 2.2% and 2.4% in upload. This is RX of corrupted client frames under uplink load, an air-quality observation for this one client and RSSI; no firmware or driver cause is implied. It is the "FCS counter increase" noted on Dec 18, now attributed to upload.

## Decisions

1. WAN discards and OCM failures are **two independent tracks**: different directions, different counters, nothing coupling them in this data.
2. Keep 4096 TX descriptors, current pbuf sizes and all switch and flow-control settings unchanged. Neither track gives a reason to change them.
3. Do not call the discards harmless or harmful yet: no sustained receiver goodput series exists and the OpenSpeedTest numbers are sequential internet tests.
4. The next hardware set is already specified; this analysis sharpens two items, recorded in the test package: a wired-only upload with 1 s `ethtool -S` and `ethtool -a` before traffic (decides H1 without Wi-Fi), and a per-direction OCM sampler at 1 s with the `lan1` link and flow-control state recorded.
