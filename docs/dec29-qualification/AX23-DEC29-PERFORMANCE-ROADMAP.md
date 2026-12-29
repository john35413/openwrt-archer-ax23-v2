# Performance and latency roadmap

Keep the test2 correctness configuration as the reference. No descriptor, OCM, pbuf, WCSS or CPU-policy changes are justified by the existing measurements alone. Family-D results reported roughly 872/888 Mbps download and 757/799 Mbps upload across the two images. No TX descriptor allocation failures were observed, while OCM failures and WAN ingress discards were reported. These are contributor measurements and do not establish a family-C result or a descriptor benefit.

## Architecture

Wired eligible flows use the GMAC/NSS/ECM plane after Linux connection establishment. DSA still owns the RTL8365MB switch and its tag protocol. The host processes exceptions and non-offloaded traffic. Wi-Fi NSS is disabled in this test image, so Wi-Fi traffic still traverses ath11k/mac80211 and the host network stack. The actual path depends on interface, bridge/VLAN, NAT, PPPoE, IPv6 and connection eligibility.

The NSS startup guard and fw4 patch constrain conflicting nft flowtables. See `package/nss/nss-tools/files/nss-dwmac-up`, `nss-offload.defaults` and `package/patches/firewall4/100-nss-ecm-flowtable-guard.patch`. Do not enable both acceleration owners globally. Direct administrative nft changes remain outside the supported guard model.

## Reversible experiment profiles

| Profile | Configuration | Expected trade-off and proof needed |
|---|---|---|
| Throughput | Wired NSS only, host Wi-Fi, software flowtable off | Low CPU for eligible wired flows. Verify ECM byte deltas and mixed traffic. |
| Balanced | Non-NSS host baseline with software flow offload and packet steering | Better host forwarding is possible. Compare loaded latency and CPU against NSS with identical topology. |
| Low latency | Separate host-shaping test with SQM/CAKE, acceleration disabled for shaped flows | CPU and RAM cost may limit throughput. Verify qdisc byte counters and RTT under bidirectional load. |

These are experiment profiles, not new defaults. `nss-dwmac-up` has an SQM startup path for `nss-edma.qos`; this does not prove CAKE sees NSS-forwarded packets. Check qdisc counters and actual path before claiming shaping. If counters do not track traffic, do not claim latency control.

Measure local routed iperf3 TCP/UDP with 1, 4 and 8 streams, both directions, bidirectional and mixed clients. Record idle and loaded RTT p50/p95/p99, loss, retransmissions, per-core softirq/IRQ, MemAvailable, OCM/DDR failures, WAN discards and temperatures. Counterbalance at least three runs per condition. Compare counter deltas, not cumulative totals. Keep RF, topology, CPU policy and offload ownership fixed.

For descriptor work compare 4096 against 8192 on QCN6122 only, with IPQ5018 unchanged. Require sustained occupancy, no allocation errors, and repeatable goodput or latency benefit beyond run variance. No benefit is established by current low-occupancy runs. Test family C and D separately.
