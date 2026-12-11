# AX23 Wi-Fi NSS memory delta

**Date:** 2026-12-10  
**Status:** source-derived inventory; no active Wi-Fi NSS memory measurement exists on AX23.

## What the reported difference does and does not show

The project records maintainer-reported `MemAvailable` of approximately 65–70 MiB on the non-NSS Mixed-Control build and approximately 40–48 MiB on the wired-NSS build. The implied difference spans roughly 17–30 MiB, but these were not a same-image controlled comparison and do not isolate Wi-Fi NSS. Both builds also differ in NSS reservation, daemon/package set, pool tuning, kernel configuration and runtime workload. No AX23 active-Wi-Fi-NSS measurement has been reported.

Do not attribute that whole delta to Wi-Fi NSS. The table below separates static, profile-dependent, and dynamic allocations. Sizes described as capacities or upper bounds are not measured resident-memory deltas.

## Allocation inventory

| Component | Source evidence | Likely effect / accounting | Confidence and safe action |
|---|---|---|---|
| WCSS/Q6 reserved memory | AX23 DTS `reserved-memory`; established 48 MiB WCSS region | Removed from Linux `MemTotal` regardless of Wi-Fi NSS runtime mode | Static baseline reservation. Preserve; previous allocations reached its upper boundary. |
| NSS reserved window | AX23 research DTS: 8 MiB region at `0x40000000`, matching the wired NSS layout | Removed from Linux `MemTotal` on the NSS image, even while Wi-Fi offload is off | Static image delta, not Wi-Fi-specific. Do not alter without firmware/DMA proof. |
| Secure/bootloader/other reservations | Physical DRAM map and firmware/boot handoff | Some RAM is absent from Linux beyond the named WCSS/NSS windows | Exact complete map is not reconstructed by `/proc/meminfo`; capture compiled DTB, `/proc/iomem`, memblock log and bootloader/TrustZone reservations on the same board. |
| NSS shared packet buffers | `work/nss-feed/qca-nss-drv/patches/0105-*`, `0119-*`; `work/nss-openwrt/package/kernel/mac80211/files/qca-nss-pbuf.init` | IPQ5018 256 MiB profile sets `extra_pbuf_core0=800000`, `n2h_high_water_core0=16336`, `n2h_wifi_pool_buf=0`. These tune a shared NSS pool; they are not a direct `MemAvailable` subtraction. The script's prior 850/740 Mbps and 20 MB-available observation is from an EX511 v2, not this AX23. | Source values verified; no AX23 runtime figure. Runtime occupancy, high-water and allocation failures must be sampled from NSS debugfs. Do not lower them. |
| Wi-Fi activation profile guard | `nss-wifi-experiment` and `nss-dwmac-up` in the research branch; pbuf implementation above | The activation path now accepts only NSS `mem_profile=auto/256m` and pbuf `memory_profile=auto/256m`; immediately before ath11k AHB probe it checks the active sysctls equal `800000 / 16336 / 0`. This is a fail-closed configuration gate and adds no pool allocation. | Host-tested with positive and oversized-pool negative controls. It does not measure actual allocated/resident memory or establish active Wi-Fi NSS safety. |
| Wi-Fi RXDMA payload buffers | `nss-dwmac-up` comment and ath11k RXDMA setup patches | Source expects each offloaded radio to pin about 4096 RXDMA payloads from the shared N2H pool. Two radios give a nominal 8192-buffer capacity. At 4 KiB per payload the arithmetic ceiling would be 32 MiB, but buffer size, shared-pool backing, page reuse and actual occupancy make this **not** an incremental RAM estimate. | Strong evidence that active Wi-Fi can increase pool pressure; actual per-radio pin count and resident bytes are hardware-dependent. Measure instead of shrinking. |
| TX descriptor pool | `999-992-ath11k-nss-256m-tx-descriptor-pools.patch`, runtime profile patch `999-998` | 256 MiB profile caps descriptor count at 4096; logs report descriptor bytes/pages. The source defines 80-byte descriptor and 160-byte extension entries, which would total about 0.94 MiB per allocation instance at 4096 each if both arrays are full-sized. Whether allocation is per radio and exact applied byte count comes from runtime logs. | Source-derived capacity arithmetic only. Preserve cap and verify allocation log per radio. |
| TX completion rings | `999-994-ath11k-nss-256m-tx-completion-rings.patch` | NSS path caps each of three completion rings at 4096 entries; exact allocated sizes depend on HAL element sizes and the compiled profile | Do not reduce based on estimates. Record logs and allocator ownership. |
| Host TX arrays | `999-991-ath11k-nss-256m-host-tx-allocations.patch` | In the active NSS profile, host TX arrays are skipped; they are kept for host fallback. This is a source-proven saving when the runtime NSS 256 MiB profile is selected. | Verify the startup log says `host_tx=inactive`; no runtime profile change is supported. |
| RX fragment caches | `999-993` and `999-997` | Private `page_frag_cache` pools are used for RXDMA/CE RX in the 256 MiB NSS profile and are explicitly drained on teardown | Can retain pages under traffic; capture slab/buddy data before/after and confirm drain after recovery. No reduction justified. |
| CE5 rings and buffers | `999-995-ath11k-nss-256m-ce5-buffer-pool.patch` | NSS 256 MiB mode limits CE5 queues/buffers and logs actual counts. Other CE pipes retain their normal setup, with per-pipe private fragment caches from 999-997. | Already constrained for this target. Preserve until measured. |
| Firmware/Q6 allocations | QMI memory-request flow, `999-973`/`999-974` user-PD integration and reference kernel Q6/SCM patches | Firmware heaps and requested segments are reserved/allocated during Q6 and ath11k startup and may not appear in ordinary userspace RSS/slab | Exact segments require ATH_DEBUG QMI capture from the real device. Firmware ABI and QSEE acceptance are unverified here. |
| Userspace and packages | `nss-tools-dwmac`, ECM, NSS managers, LuCI, hostapd/netifd | Adds process text/data, kernel modules and caches; package presence is not equal to private memory consumed | Compare same image and settings, account for process PSS and slab. No generic package reduction selected. |
| SKB/page pools and GRO | Linux network stack, ath11k/mac80211 and netdev datapaths | Workload-dependent packet memory; may rise with flow count, bursts and RX recycling | Measure with `/proc/slabinfo`, `/proc/net/sockstat`, `/proc/buddyinfo`, `/proc/meminfo` and tracepoints. Not attributable offline. |

### Static memory map

The research DTS keeps the established 48 MiB WCSS region and adds/retains the 8 MiB NSS window at `0x40000000`. Both remain reservations when Wi-Fi NSS is disabled in the installed wired-NSS image. These addresses do not change dynamically when UCI flips. A scratch DTB compiled from the research DTS and pinned OpenWrt include tree confirms those static properties; it is not extracted from an installable image. The AX23 image does not include ramoops. `/proc/iomem`, memblock output, and final-artifact DTB extraction are still required to validate the complete runtime map. 

## M1 and M2 are diagnostic gates only

- **M1 ≥37 MiB** is the Stage 4a RAM-test gate before the ath11k AHB probe, after NSS pool tuning in this candidate.
- **M2 ≥16 MiB** is the Stage 4a post-probe stop floor.
- These values are unchanged. They are not validated production Wi-Fi NSS minima, do not guarantee low-memory stability under traffic, and do not account for every future cache/flow burst.
- The helper's gate record is only an operator-supplied record. Verify the currently booted artifact SHA and original same-device measurements outside the router.

## Measurement needed to resolve the 17–30 MiB interval

Use the same AX23 family-C hardware, image revision, packages, wireless configuration, uptime and test topology for host-Wi-Fi and active-Wi-Fi-NSS phases. Collect at idle, after both radios probe, and under fixed single/multi-client traffic:

1. `/proc/meminfo`, `/proc/buddyinfo`, `/proc/slabinfo`, `/proc/iomem`, `/proc/zoneinfo`, `/proc/vmallocinfo`, `/proc/net/sockstat`.
2. `dmesg` lines containing `mem_profile`, `NSS 256 MiB`, QMI `mem_seg`, descriptor/ring sizing, NSS firmware alloc failures, `page allocation failure`, Q6 restart and ath11k recovery.
3. NSS `stats/n2h`, `stats/wifili`, per-core load and any allocator/pbuf counters; capture before and after each traffic phase.
4. `tx_resource_stats` on both radios, `/proc/interrupts`, `/proc/softirqs`, CPU idle/softirq, and a per-interface packet-counter delta.
5. Same-image control with Wi-Fi offload off, then active mode only after all same-device Stage 4a gates pass; do not change NSS firmware, flow offload, packet steering, SQM or IRQ placement between the two states.
6. Repeat after interface stop/start, Q6 recovery and a sustained run; confirm all page-fragment caches and NSS registrations return to baseline.

Until those captures exist, the only defensible conclusion is that active Wi-Fi NSS adds profile-specific descriptors and shared-pool pressure, while the actual `MemAvailable` delta is unknown. No ring, pbuf, reserved-memory or Stage 4a threshold changes are justified.

## Dec 10 activation guard and build evidence

The NSS pbuf init script can suppress sysctl write errors and return success when its profile is off or missing. The explicit AX23 experiment now checks that configuration is `auto` or 256 MiB, then verifies the active pool sysctls before ath11k AHB probes. If values differ or are unreadable, it refuses the NSS radio probe. This does not resize anything and preserves the existing low-memory profile.

The pinned cached target build compiled the kernel, backports ath11k NSS modules and the updated `nss-tools-dwmac` package. A scratch DTB was compiled with the target kernel DTC and pinned OpenWrt base includes; its SHA-256 is recorded in a local build manifest (not published; available on request). This is target compilation evidence, not an installed image, memory measurement or hardware safety result.

## Final scratch-DTB and package verification — 2026-12-10

The final compiled scratch DTB confirms the reserved-memory entries are NSS `0x40000000`/8 MiB and WCSS `0x4b000000`/48 MiB. Both NSS Wi-Fi capability flags and both mode-2 radio properties are present. No reservation or buffer size was changed by the activation guard. The pbuf check only verifies the existing 256 MiB profile values (`800000 / 16336 / 0`) before AHB probe; it does not allocate or size a new pool.

The cached `nss-tools-dwmac` package compile includes the activation helper, whose packaged payload matches the reviewed script SHA-256. No installed image was generated and no active Wi-Fi NSS memory measurement exists. M1 ≥37 MiB and M2 ≥16 MiB remain diagnostic Stage 4a gates only, never production Wi-Fi NSS safety guarantees.

## Final flow-ownership validation — 2026-12-10

The final change adds only shell control flow and diagnostics before ECM registration; it adds no ring, pbuf, descriptor, VDEV, peer, SKB-pool, firmware-memory or reserved-memory allocation. The package staging payload hashes match the final helper and service script. This code change therefore has no source-defined memory-capacity delta. It does not estimate runtime memory saved or consumed by activating Wi-Fi NSS.

The experiment now refuses ECM registration if a software/hardware offload setting or active nft flowtable conflicts with ECM ownership at the pre-ECM check. This safety interlock does not alter the 256 MiB pbuf values, the 8 MiB NSS reservation, the 48 MiB WCSS reservation, or Stage 4a diagnostic gates. M1 ≥37 MiB and M2 ≥16 MiB remain diagnostic thresholds only, not production Wi-Fi NSS guarantees. Only same-image AX23 measurements under controlled radio/traffic phases can quantify live allocation and memory headroom.
