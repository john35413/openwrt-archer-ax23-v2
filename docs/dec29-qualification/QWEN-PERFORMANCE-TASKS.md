# Local Qwen performance queue

Work on isolated branches with synthetic or redacted logs. Do not change
production NSS settings, run hardware tests or publish. Preserve the existing
iperf parser work at `5be4f333c67e9cb066e7f72773971f092af300b7` and
`58709224aa7bbce8c6c41b540e3f957c348a7efd` from research/qwen-pilot.

1. **Benchmark parser** — extend the existing iperf3 JSON parser with explicit
   direction and run metadata. Test unidirectional and bidirectional sums,
   missing fields, failed runs and units. Reject incomplete data. Produce
   per-condition median and spread for at least three repeats.
2. **Buffer telemetry** — parse timestamped OCM/DDR/pbuf snapshots with
   documented counter semantics. Report per-run deltas and resets; mark
   missing or unsupported counters UNKNOWN. Fixtures must cover resets,
   wrap ambiguity and absent counters. Never infer allocation success from
   a single cumulative sample.
3. **WAN discards** — correlate ethtool and switch CPU-port counter deltas
   with traffic direction, duration and PAUSE counts. Preserve each interface
   identity. Tests must distinguish ingress drops from PAUSE and avoid summing
   duplicate counters. Output hypotheses with evidence, without asserting cause.
4. **Latency under load** — parse timestamped RTT samples and report p50/p95/p99,
   loss, jitter and run count for idle and loaded tests. Test missing samples,
   loss and mixed directions. Compare matched, counterbalanced runs only.
5. **QoS compatibility** — inspect NSS forwarding and qdisc paths. Provide a
   source-referenced test that requires qdisc byte deltas for shaped traffic
   and ECM deltas for offloaded traffic. Mark unsupported coexistence unknown;
   do not enable CAKE or change firewall defaults.
6. **Regression runner** — add a host-only command that combines the above
   reports into a machine-readable comparison. Test mismatched topology,
   missing baselines and noisy measurements. Exit inconclusive for incomplete
   evidence. No hardware commands or tuning changes.
