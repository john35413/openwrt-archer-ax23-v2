# AX23 RAMTEST-4 retest — decompressed OCM-phase audit

**Source:** [ramtest4_retest_12-18-26.zip](https://github.com/Veraxis1/ax23v2-testing-file-transfer/blob/main/ramtest4_retest_12-18-26.zip). Distinct from the 17 December ZIP summarized in Issue #10.

**Method:** Parse the ZIP, then decode each concatenated gzip member of the two `*-ocm-phases.gz` files. Each member contains one approximately 5-second sampler snapshot with `### uptime=<seconds> phase=<name>`. Compute endpoint deltas within *contiguous* matching phase groups, never subtract counters across boot IDs or noncontiguous intervals. The listed endpoints are observed samples, not necessarily the exact traffic boundary. A phase label identifies the entire combined speedtest block, not a pure upload or download direction.

## Phase-group results

| Image | Phase | Samples | Uptime range (s) | OCM payload alloc-fail delta | DDR payload alloc-fail delta |
|---|---|---:|---|---:|---:|
| correctness | idle | 21 | 180.72–283.32 | 0 | 0 |
| correctness | speedtestx3 / set 1 | 34 | 288.45–458.06 | +49,406 | 0 |
| correctness | recovery 1 | 24 | 463.20–581.21 | 0 | 0 |
| correctness | speedtestx3 / set 2 | 33 | 586.34–751.12 | +20,765 | 0 |
| correctness | recovery 2 | 29 | 756.25–899.92 | 0 | 0 |
| experiment | idle | 17 | 137.63–219.70 | 0 | 0 |
| experiment | speedtestx3 / set 1 | 35 | 224.83–399.56 | +30,700 | 0 |
| experiment | recovery 1 | 25 | 404.69–527.77 | 0 | 0 |
| experiment | speedtestx3 / set 2 | 33 | 532.90–697.30 | +2,616 | 0 |
| experiment | recovery 2 | 24 | 702.43–820.38 | 0 | 0 |

These phase differences reconcile exactly to the R4 whole-session endpoints: correctness 49,406 + 20,765 = **70,171**, experiment 30,700 + 2,616 = **33,316**. Each archive's DDR allocation-failure counter was constant across the sampled phases.

### OCM free-count gauges

- Correctness: minimum observed `n2h_pbuf_ocm_free_count` **852 of 1500** over the two combined speedtest phases; idle/recovery minimum was 1372.
- Experiment: minimum observed **34 of 1500** during combined speedtest phases; idle/recovery minimum was 1372.
- Do not interpret the count of OCM allocation-failure attempts as the number of dropped network packets. The logs do not prove a specific fallback path or consumer correlation.

### Host memory snapshots

| Image | Initial idle sample | End of first speedtest set | End of first recovery | End of second speedtest set | End of second recovery |
|---|---:|---:|---:|---:|---:|
| correctness MemAvailable (kB) | 54,964 | 52,056 | 53,684 | 54,228 | 54,020 |
| experiment MemAvailable (kB) | 57,220 | 53,944 | 53,236 | 51,820 | 51,960 |

Memory values are gauges, reflect different baseline starting conditions, and cannot alone prove a persistent leak. The experiment ended the second recovery 5,260 kB below its initial idle sample; this deserves a matched longer-duration idle, slab and buddy allocator investigation before any claim of release readiness. The correctness variant ended 944 kB below its initial sample.

## Observations versus outstanding questions

**Observed:** OCM failures accumulate only during `speedtestx3` groups in both images, not idle/recovery. The DDR allocation-failure counter does not increase. Both images have at least one group of successful high-throughput OpenSpeedTest screenshots. In the experiment OCM free-count can get close to depletion (34/1500) without corresponding new DDR allocation-failure counts.

**Unresolved:** Which direction within each speedtest produced the OCM pressure, whether fallback was successful, whether switch PAUSE or packet drops were correlated, whether the 8192-descriptor pool changes causality, and whether memory returns to the same baseline after extended recovery.

## Next runbook changes

1. **Split phases** into `down`, `down-recovery`, `up`, `up-recovery`, `bidir` with run IDs; `speedtestx3` is too coarse for directional attribution.
2. Use a fixed **local wired iperf3 server** with receiver-side one-second rate series and matched A/B workload; interleave rather than running all A first, then all B.
3. At each phase, capture full indexed QCN6122 per-PDEV TX descriptor in-use/failures, TCL-full, WBM/REO/RXDMA; N2H OCM/DDR counters; per-core CPU; switch/GMAC PAUSE; `MemAvailable`, slab, buddy and RTT.
4. Trigger **NO-GO** on actual new drops/recovery faults, exhausted memory safety margins, persistent memory decline or loss of management. Do not equate OCM attempt failures with packet loss.
5. Keep original ON-3b/OFF controls, QCN6122-only descriptor experiment and the pbuf correctness patch separate. Any pbuf readiness fix needs its own isolated host-tested candidate before the next attended UART/TFTP RAM boot.

**Status:** Observational review of externally supplied hardware logs. No new firmware image, shell test run, hardware command or patch validation performed in this review.
