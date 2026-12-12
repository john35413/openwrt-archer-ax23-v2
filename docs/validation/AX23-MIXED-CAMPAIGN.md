# Mixed-load experiments after AX21 Run 3

Use e4c13739566df4edf6a65cd5dceb443ffa3de21a as the hardware-evidence checkpoint. Run 3 covers AX21 v5 family D in initramfs, APs down, both PHYs registered, wired NSS up, host Wi-Fi, debug_mask=96. The next experiment on that FIT remains AP-only. See [the UART analysis](AX23-RUN3-INDEPENDENT-ANALYSIS.md) and [the AP procedure](AX23-AP-ONLY-OPERATOR-RUNBOOK.md). Maintain the independent host image as recovery. Stock bootloader environment writes and early failures precede the userspace watchdog.

## Forwarding and ownership

The arrows below describe eligible steady flows. First packets, exceptions and unsupported encapsulations can take different paths. Capturing the counters for both endpoints and the specific flow, before and during the run, is essential.

~~~mermaid
flowchart LR
  Port[Realtek LAN or WAN port] <--> Trunk[Tagged CPU port / GMAC]
  Trunk <--> NSS[NSS Ethernet and VLAN interfaces]
  NSS <--> Host[Host exceptions / routing / firewall]
  Host <--> Radio[ath11k and radio firmware]
  NSS <-. Wi-Fi NSS candidate .-> WIFILI[WIFILI / radio VDEV]
  WIFILI <--> Radio
~~~

| Traffic | Host control | Wired NSS + host radios | Full-plane research candidate |
|---|---|---|---|
| WAN ↔ wired LAN, separate routed subnets | DSA ingress, host routing/netfilter/NAT, DSA egress. Software flowtable accelerates eligible established connections. | ECM classifies connections and programs eligible forward/reverse NSS rules. GMAC carries tags for the selected ports. | Same Ethernet path. |
| WAN ↔ 2.4 GHz or 5 GHz | RX/TX crosses the host Wi-Fi stack on IPQ5018 or QCN6122 respectively. | Ethernet exception/host delivery and host forwarding remain on the critical path. Software flowtable is disabled. Local radio TCP and WAN TCP answer different questions. | Require both VDEVs registered and per-radio WIFILI plus ECM byte deltas in each direction during the specific routed workload. |
| Wi-Fi ↔ wired LAN | Linux bridge if both endpoints share a VLAN, otherwise route/filter. | A wired NSS interface alone does not offload the Wi-Fi endpoint. | Separate bridge and routed tests. First establish interface hierarchy support on this bridge. |
| Wi-Fi ↔ Wi-Fi | AP isolation, bridge/VLAN and intra-BSS handling determine delivery. | Same policy dependency. | Test intra-BSS and inter-radio separately. Guest isolation must hold before testing throughput. |
| IPv6, NAT44, tagged VLAN, PPPoE | Neighbor discovery and control traffic remain distinct from established unicast data. | Each protocol/interface hierarchy requires its own rule and byte evidence. | Repeat with valid MTU, unsolicited WAN traffic denied, guest-to-LAN denied, and PPPoE reconnect. Check exceptions and stale rules after teardown. |

Software RX steering adds cross-CPU enqueue and potentially an IPI. It helps only when work moves off the saturated CPU. Collect per-CPU NET_RX, softnet drops/time_squeeze, IRQ deltas and goodput with identical NSS, flowtable and IRQ settings. Keep RFS/XPS and CPU governor fixed in that comparison. For CAKE, measure qdisc byte/packet/overlimit deltas and actual shaped rate in both directions. If accelerated bytes bypass the intended qdisc, use the host-shaped profile for that workload. MAC port counters alone cannot prove shaping. Linux documents the [flowtable forwarding path](https://docs.kernel.org/networking/nf_flowtable.html) and [steering mechanisms](https://docs.kernel.org/networking/scaling.html).

### ABI and driver lifetime

Use 12.2-156 with the pinned 256M build for the first controlled comparison. The reference reports firmware-dependent peer statistics strides of 196 and 212 bytes, with runtime decoding. Its 12.5 payload buffer retention observation involved an older AC client on a different 256 MiB board. AX23 compatibility with 12.5 needs its own mixed-client and post-disconnect buffer recovery test. The OEM QSDK 11.4 binary has a different provenance. Stock-equivalent acceleration needs OEM-equivalent topology, ownership, memory and recovery evidence. PPE front-end eligibility is unproven for this GMAC/Realtek combination. Keep ECM on the selected NSS front end. [Reference implementation and cross-board observations](https://github.com/kuncy7/openwrt-nss-edma)

In compiled backports-7.2 drivers/net/wireless/ath/ath11k/nss.c, ath11k_nss_tx (1211) checks encapsulation, changes RAW/native headers when required and chooses the ext-VDEV send for AP_VLAN. A status failure increments nss_tx_fail. This does not establish a payload copy on every skb. ath11k_nss_deliver_rx (602) and the EAPOL/WDS callbacks are explicit host delivery/learning paths. Peer creation (2480) allocates and maps peer memory before sending a create message. After firmware acceptance even a subsequent failure requires coordinated peer deletion. Descriptor allocation (2872) uses coherent chunks and records the allocation sizes. VDEV create/delete (1503/1587) and WDS ext-VDEV create/delete (1907/1955) are separate lifetimes. Avoid live switching these owners while firmware holds references. Require recovery with two active VDEVs and repeated peer attach/detach including failed authentication, multicast join/leave and four-address operation before enabling these modes. The firmware scheduler, hidden queue occupancy, internal copies and radio TX completion latency still need measurement. See [ownership and boot audit](AX23-WIFI-NSS-READINESS-AUDIT.md).

## Memory budget and profile comparisons

The same AX21 RAM boot measured MemAvailable 97,752 → 85,952 → 56,084 KiB. Wired-plane startup cost 11,800 KiB and radio startup cost another 29,868 KiB. Slab grew 2,944 KiB from M1 to M2, shmem 276 KiB, VmallocUsed 2,312 KiB. These counters have different accounting rules. The remainder cannot be assigned to leaked buffers. NSS 8 MiB and the 48 MiB WCSS span are physical reservations already excluded at boot. Adding them to the M1→M2 difference would count them twice. Record pbuf high-water/free counts, conntrack/ECM connections, peer count, slabinfo, buddyinfo by zone, and process PSS at each stage. The current soak's order10_free column assumes the first zone ends at order 10; inspect raw buddyinfo when comparing zones or kernels.

| Profile under test | Change relative to balanced | Expected gain and confidence | Risk and rollback |
|---|---|---|---|
| Balanced | Full LuCI/SSH/DHCP/DNS/IPv6, baseline steering, software acceleration, host radios | Established host fallback; no new RAM saving forecast | Reuse validated configuration |
| Performance experiment | Wired NSS first, then separate guarded 12.2 dual-radio candidate. Keep host flowtables off while ECM owns flows | Possible CPU reduction; size and even sign of mixed goodput change unknown | Requires gated RAM boot and independent recovery |
| Ultra-efficient experiment | Keep essential services and both radios. Benchmark with only on-demand snapshots, then compare optional UI processes idle versus under use on the same full image | One meminfo read per soak sample replaces seven; no measured persistent MiB saving. Removing a package from squashfs cannot be counted as its file size in DRAM | Avoid simultaneous package/driver and traffic changes. End capture to restore normal operation |

Keep low-memory peer/descriptor profile, full WCSS, NSS, coherent pool, crypto/security mitigations and watchdog. Compare page allocation failures and contiguous orders under concurrent load before considering pool sizing. The 10–30 MiB goal has no attributed reclaimable allocation in Run 3. No independently measured production profile achieves it.

The optional `999-999-07-ax23-dma-page-ownership.patch` corrects a TX descriptor page cleanup condition in the Wi-Fi NSS reference tree. `dma_alloc_coherent()` indicates allocation success through the returned CPU pointer. Its DMA handle can validly be zero, and a failed allocation does not make an old handle an ownership flag. The cleanup path now checks `tx_desc_vaddr[i]`, matching the allocation path, and continues to clear that pointer after freeing. A source-extracted host fixture covers DMA address zero, a handle without an allocated CPU page, and repeated cleanup. The unpatched source fails the negative control. An isolated AArch64 rebuild of `nss.o` and relink of `ath11k.ko` passed with unchanged undefined-symbol inventory, vermagic `6.18.55 SMP mod_unload aarch64`, and dependencies `qca-nss-drv,mac80211,cfg80211,qmi_helpers`. The committed-source run produced `ath11k.ko` SHA-256 `ce565d3856fcb723d9f4349a0b8ecfced52e45dd7538b34e02c0035026a9b3d8`; its debug information includes the disposable build path, so this hash is evidence for that run only. The compiler output and exit status are in `outputs/dec12-nss-committed-build.txt`. This is a source and incremental module check. It establishes neither a measured RAM saving nor crash behavior on the router.

## Controlled matrix

Use Linux endpoints on separate routed subnets for WAN tests. Record image SHA, boot mode, switch ID, effective country/channel/width, station NSS/MCS, software flowtable, NSS ownership, governor and SQM before each block. For each architecture use at least six repetitions, alternate A/B then B/A across boots, and replay the same workload seed. Plan/run each physical topology separately. Example on the 5 GHz client with the server across the routed WAN:

~~~sh
python3 tools/validation/ax23-bench.py plan --variant host --family 4 --conditions 5g-wan-up,5g-wan-down --reps 6 --seed 23
~~~

Use run with the same arguments plus --server, --output and --confirm-traffic on the authorized client. Repeat with --family 6 only when IPv6 routing is configured. For bidirectional and simultaneous wireless/wired flows use separate iperf server ports and synchronized --start-at-epoch clients, including --reverse on the download client. Capture E snapshots around the common interval. Keep raw iperf and ping records, including failed runs. Compare goodput median/range, loaded RTT p50/p95/p99, retransmits, UDP jitter/loss, temperature and minimum available RAM. Use report bench and report memory from AX23-FINAL-VALIDATION-SUITE.md. Pin one factor per block:

| Objective | Compare | Required observation |
|---|---|---|
| Maximum routed throughput | 1/4 TCP streams, IPv4/IPv6, both directions, both radios and wired | Receiver data plus matching interface/ECM/WIFILI deltas |
| Gaming latency | Matched offered load, baseline vs host CAKE | Loaded p95/p99 and qdisc accounting even under download |
| Household mix | Wired + 5 GHz + low-rate 2.4 GHz IoT traffic | Per-client goodput, retries, memory floor, loss |
| Wireless concurrency | Single station vs multiple stations on each AP | Per-station fairness, aggregate goodput, disconnect/rejoin and delayed completions |
| Low overhead | Identical workload with monitoring off/on, same interrupt steering | CPU time, softirq, process PSS, memory trend and recovery after idle |
| RF capability and coverage | Fixed legal 20 MHz 2.4 GHz; compare legal 40/80 MHz on 5 GHz in measured congestion. Repeat near/mid/edge at fixed positions | Negotiated HE/VHT, retries and useful data by direction. Record CAC/radar events. Respect client capability, local country and ART. |
| Roaming and compatibility | Separate 11k/v/r trials with two APs and Apple/Android/Windows/IoT clients | Association success, roam downtime and authentication rollback. Require advertised capability and negotiation before crediting MU-MIMO, OFDMA or beamforming. |

Run multicast, guest isolation, legacy power-save, Block ACK and mixed-rate tests separately. Keep fixed channel for comparative tests, then test ACS in separate cold starts. Width and AP choice are client/environment dependent. Do not alter transmit power or apply an arbitrary weak-client disconnect threshold.

## New AX21 AP-only and ramtest-3 evidence, 12 December

Veraxis's AX21 v5 family-D `ramtest-2` AP-only trial reported 965/922 Mbps wired NSS, 103/117 Mbps on 2.4 GHz and 81/123 Mbps on 5 GHz with both APs active, `nss_offload=0`, and software flow offload disabled. The reported `NET_RX` totals were 990,420 on CPU0 and 28,382 on CPU1. These cumulative counters identify a possible imbalance, but a before/after interval and per-core CPU time are needed to quantify its contribution to the Wi-Fi result. The per-radio TX ID peaks were 1325 and 1512 out of 8192, with no full-ID or completion errors. Those observations shift the next investigation toward host forwarding, steering, and completion latency under offered load. They do not establish a Wi-Fi NSS result on the AX23. [Sply's AP-only report](https://github.com/Sply-Dev/openwrt-archer-ax23-v2/issues/10#issuecomment-7657443447)

The same AP-only report gave `MemAvailable` 98,388 KiB at clean boot, 46,224 KiB after NSS plus two APs, and 31,180 KiB after traffic. The extra 15,044 KiB decline needs an after-idle recovery sample, slab and buddyinfo deltas, peer/ECM counts, and process memory before anyone calls it a leak or reclaimable saving. These values come from initramfs on AX21 v5 and are separate from the earlier 97,752 → 85,952 → 56,084 KiB measurement at different stages. [Sply's AP-only report](https://github.com/Sply-Dev/openwrt-archer-ax23-v2/issues/10#issuecomment-7657443447)

Sply published the `v0.8.1-refb-ramtest-3` R1 OFF/ON pair from release commit `6e5774c1473468fb2a0b0dc8a9c7c513e1f32150`. The release says both FITs share the same kernel, modules, board file, and read-only DTB. Its ON image enables Wi-Fi NSS and AP startup during boot and stores M1/M2 values from the earlier RAM test in an activation gate file. The stored values are historical evidence. The staged `nss-wifi-experiment boot-preflight` also checks the live 37 MiB threshold before AHB probing, and `verify` checks the live 16 MiB threshold after both PHYs appear. Direct ON-run logs and offload counter deltas remain necessary to establish that these checks ran on the release artifact. The OFF and ON boot paths differ in service timing as well as NSS state, so record the actual effective configuration before each comparison. The release includes a country `US` AP baseline and a published temporary wireless key. The tester must confirm that the country setting is lawful for the test location and unit before booting an auto-start AP, and must isolate that temporary network. [Sply's R1 release](https://github.com/Sply-Dev/openwrt-archer-ax23-v2/releases/tag/v0.8.1-refb-ramtest-3)

Sply found that the published `ax23_report.py redact` misses compressed IPv6 addresses such as `fe80::/64`. Local commit `9692ea6` now validates IPv6 candidates with Python's `ipaddress` parser and masks compressed, scoped, full, and IPv4-mapped forms. The clean exported tree passed 138 host tests. The release attachment still has the earlier redactor. Before sharing an R1 log, use the corrected local tool or manually inspect every address, SSID, key, and identifier in the output. The release also predates local commit `120b7f2`: its `offload` command can print `ACCELERATED` from aggregate WIFILI packet counters and an ECM connection gauge even when the measured Wi-Fi flow has not been attributed to NSS. Treat that output as activity only, and require per-flow ECM rule and byte deltas, matching host and radio counters, and a controlled single-flow interval. [Sply's redaction review](https://github.com/Sply-Dev/openwrt-archer-ax23-v2/issues/10#issuecomment-7655521958)

### Decision gates

Critical: any unexpected writable MTD, cross-VLAN/guest leak, kernel oops or dual accelerator ownership stops the experiment. High: AX23 family-C early reset still needs UART from reset through native DSA, then QSEE/SCM, Q6 and QMI markers; the AX21 success cannot isolate this. For current ramtest-2 avoid the affected debug bit (use verified 0x60). M1 >=37 MiB before AHB, M2 >=16 MiB after both radios, zero OOM/alloc failures. Post-burst buffers and memory must recover; repeat 48–72 h under alternating mixed load. KASAN/lockdep instrumentation would alter allocation and timing; evaluate in a separate diagnostic target and re-establish headroom before use. Medium: 12.5 mixed-client buffer growth, unsupported multicast/PPPoE/IPv6 flow ownership and shaping bypass each require per-class counter evidence. Reject a repeatable goodput regression above 5% or latency degradation outside baseline run variability. Retain the host path for ordinary use pending those comparisons.
