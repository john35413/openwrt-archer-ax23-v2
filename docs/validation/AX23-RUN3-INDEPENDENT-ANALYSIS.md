# AX21 v5 Run #3: independent analysis of the UART log

- **Source:** Sply's Issue #10 comment 7634997510 and the original UART log at https://pastebin.com/LSGFkNPf (1,235 lines, read in full).
- **Image:** the unchanged `v0.8.1-refb-ramtest-2` FIT. The FIT SHA `6b8cc73c…` is Sply's statement; the log itself shows only the FIT kernel SHA-1 `f489de16…` and the FDT SHA-1 `4226aec3…`.
- **Hardware:** AX21 v5, RTL8367S-VB (family D).
- **Tester:** Veraxis.
- **ath11k settings:** `debug_mask=0x60` (read back as 96), `nss_offload=0`.

This is an AX21 result. It says nothing about the AX23 v2 family-C boot path.

## Classification legend

| Class | Meaning |
|---|---|
| **OK** | Confirmed successful, directly visible in the log. |
| **FB** | Expected fallback. The fallback is followed by success in the log. |
| **BN** | Benign but noteworthy. |
| **FAIL** | Actual failure. |
| **UNR** | Unresolved. |
| **MISS** | Missing evidence: not captured in this run. |

## 1. Boot sequence

| t (s) | Event | Class |
|---|---|---|
| U-Boot | `U-Boot 2016.01 (Feb 24 2025)`; 256 MiB DRAM; F50D1G41LB 128 MiB SPI-NAND | OK |
| U-Boot | `*** Warning - bad CRC, using default environment` | BN. This is a stock U-Boot state. Nobody ran `saveenv`; keep it that way. |
| U-Boot | `eth0/eth1 MAC Address from ART is not valid`; U-Boot uses placeholder MACs | BN. U-Boot-only; Linux takes its MACs elsewhere. |
| U-Boot | TFTP over eth1 (switch port 1), 12,748,380 bytes; FIT crc32 and sha1 OK; `config@mp02.1` | OK |
| U-Boot | `fdt_fixup_qpic: unable to find node`, `Could not find PCI` | BN. Stock fixups have nothing to patch. |
| 0.000 | Linux 6.18.55, GCC 14.4.0, `r0+37094-98b1185d03`, model "TP-Link Archer AX23 v2" | OK |
| 0.000 | `psci: [Firmware Bug]: failed to set PC mode: -1` | BN. Known on IPQ50xx TZ; PSCI falls back to the default mode. |
| 0.000 | Command line `root=/dev/ubiblock0_1 coherent_pool=2M` (from the FIT) | BN. The initramfs ignores it; no `ubi.mtd=` or `ubi.block=` is present. |
| 0.018 | `Memory: 171576K/262144K available … 88928K reserved` | OK (measured) |
| 1.97 / 2.05 | `remoteproc0: releasing q6wcss` then `q6wcss is available` (not booted) | OK |
| 2.58 | init, then the watchdog line | OK |
| 3.28 | `DSA: tree 0 setup` | OK |
| 10.2–11.6 | procd, ubus, init, then `kmodloader` for `/etc/modules.d` (no ath11k) | OK |
| 16.6–23.9 | netifd brings up the host-path bridge with lan1 up at 1 Gbit/s | OK |

## 2. MTD and UBI

- **All 16 MTD partitions `flags=0x0 ro`, listed twice:** OK. The checker reports `RAM-test read-only image: 1`, so the DT marker is present.
- **`ubi0` on mtd15 `data` and `ubi1` on mtd13 `tp_data`:** OK. Both log "MTD device N is write-protected, attach in read-only mode".
- **`tp_data`:** UBIFS mounted R/O. "recovery needed / recovery deferred" means no recovery write happened.
- **`ubi_eba_init: cannot reserve enough PEBs`:** BN. This happens on a small read-only attach and does nothing.
- **`ro_mode` sysfs readback:** MISS. The checker on the ramtest-2 image predates `4c8b31a` and printed only `mtd_num` plus a stale ubihealthd warning. In pinned Linux 6.18.55, `io_init()` forces read-only when `MTD_WRITEABLE` is clear, and every MTD here is read-only. This is a source inference, not a measurement. The published Stage A tool reads `ro_mode` on the next run.

## 3. Realtek DSA initialization

- **`found an RTL8367S-VB switch` at 2.77 s, five user ports, Generic PHY, irq=POLL, 2500base-x link up:** OK (family D).
- **`missing child interrupt-controller node` / `no interrupt support`:** BN. The DT has no switch IRQ, so the ports use polling.
- **`port N failed to notify tag_8021q VLAN 3088 deletion: -ENOENT` (ports 1–4, 214.8 s, during `network restart`):** BN. These are teardown messages for a VLAN already removed while the bridge was re-created. The VLANs are re-added at 217.4 s, and the firmware later reports node if 29 (vid 3088). It is worth watching on family C.
- **`rtl8365mb: VLAN 0 is reserved by this driver`:** BN. The 8021q core asks for VLAN 0 and the driver declines.

## 4. NSS initialization (Stage 4a manual activation)

| Step | Evidence | Class |
|---|---|---|
| Stage 4a defaults | `manual_activation='1'`, `wifi_autoload='0'`, `wifi_offload='0'`; no NSS, ECM or ath11k modules loaded | OK |
| `uci set nss.general.manual_activation='0'; uci commit nss` | The operator committed to tmpfs. This is harmless in a RAM root, but the procedure says not to commit. | BN (procedure deviation) |
| `/etc/init.d/nss start` (207.5 s) | `TCSR GMAC_AXI_CACHE_OVERRIDE 0x0 -> 0x05050505`; glue `phys_if 1`; `deferring NSS core probe until a port is armed` | OK (expected deferral) |
| `/etc/init.d/network restart` (214.8 s) | 220.98 `armed as NSS phys_if 1`; `NSS.FW.12.2-156-MP.R`; `nss core 0 booted successfully`; DDR 0x40000000–0x40800000; 512 host RX buffers released; rings rx 3f02f000 / tx 3f02e000 | OK |
| Profile | `memory profile low (the build's default, 177 MB): 512 connections per IP family` | BN. The ECM connection limit is low; record it for the performance tests. |
| Glue status | `rx_unexpected: 0`, `started dev=eth0 fw_link=up`, `tx_busy=0`, `restores=0` | OK |
| `nss-status` | `OFFLOAD ACTIVE`, core0 1%, heartbeat 1562 pkts/s; DSA nodes wan if 28 vid 3072, br-lan if 29 vid 3088 | OK |
| Acceleration under traffic | `ECM accelerated: 0 IPv4 / 0 IPv6`; eth0 tx offloaded 11 packets only | MISS. No routed flow was run, so wired acceleration was not exercised. OFFLOAD ACTIVE is not acceleration evidence. |
| `extra_pbuf_core0 = 0`, `wifi_offload = 0`, `flow_offloading = 0` | — | OK. This matches the corrected Stage B gate (`957087c`). |

## 5. ECM initialization

- **`ECM init: selected_front_end=1 …` then `ECM init complete` at 222.40 s:** OK. The `ecm` module is loaded, and `nf_conntrack` lists `ecm,nft_flow_offload,nf_flow_table` as users.
- **`nft_flow_offload` / `nf_flow_table` modules loaded:** BN. They are loaded but unused while `flow_offloading=0`. The fw4 guard and Stage C refuse an active flowtable; no flowtable list was captured, so that part is MISS.

## 6. QSEE, SCM and Q6 remoteproc

- **`powering up q6wcss` (390.948925) to `remote processor q6wcss is now up` (391.061936):** 113.0 ms, measured from timestamps. OK.
- **`Booting fw image ath11k/IPQ5018/hw1.0/q6_fw.mbn, size 1820`:** OK. The 1,820-byte `.mbn` is the MDT header; segments follow in `.b0x`.
- **QSEE `-95`:** absent, confirmed by grep. The secure-PIL path (`qcom,ipq5018-wcss-sec-pil`) needs SCM authentication to bring Q6 up, so Q6 reaching "up" implies the SCM calls succeeded. That is an inference from the control path.
- **QSEE "power-mode initialization successful":** not literally in the log. The only "pm" lines are ath11k's `boot pm policy 0` (driver PM policy) and PSCI's `failed to set PC mode` (TZ). No explicit QSEE or SCM return line exists, because AHB bit 0x01 was deliberately clear. So: OK for "the secure PIL boot succeeded", MISS for any individual SCM return code.
- **SMEM:** `smem@4ab00000` is reserved; no SMEM or hwlock error. OK, but no positive SMEM line exists either.
- **User PDs:** with 0x01 clear, no root-PD or user-PD notifier lines are printed. Both radios completing QMI shows both user PDs ran their firmware. So: OK by inference, MISS as a direct log line. Clearing 0x01 avoided the root-PD NULL `ath11k_dbg` oops as intended, and no oops occurred.

## 7. QMI, firmware memory mode, BDF and calibration (per radio)

| Item | IPQ5018 `c000000.wifi` | QCN6122 `b00a040.wifi` |
|---|---|---|
| Memory profile | `256M (from the RAM size, 177 MB)`: OK | same: OK |
| FW memory mode | 2 (DT `qcom,ath11k-fw-memory-mode = <2>`): OK | 2: OK |
| `firmware-2.bin` | `-12`, then `using fw api 1`: FB (see §10) | same: FB |
| QMI service connect to target cap | OK | OK |
| Requested segments | type 2 (256 KiB), type 3 (1 MiB) | type 2 (256 KiB), type 3 (1 MiB), type 10 (8 KiB) |
| Allocated segments | `mem_seg[0] 0x4c400000 262144 2` only | `mem_seg[0] 0x4d100000 262144 2`, `mem_seg[1] 0x4df00000 1048576 3` |
| Not allocated | type 3: `failed to get reserved memory region for m3-dump` (no DT region): BN, by design | type 10: `qmi ignore invalid mem req type 10`: BN |
| Memory ready | `delayed 0`, `firmware memory ready indication`: OK | same: OK |
| Chip and firmware | chip_id 0x0, family 0x4, board_id 0xff; `WLAN.HK.2.7.0.1-01744-QCAHKSWPL_SILICONZ-1` | same |
| Board name | `bus=ahb,qmi-chip-id=0,qmi-board-id=255,variant=TP-Link-Archer-AX23-v2` | same |
| `board-2.bin` | 262,352 bytes, match found, board API 2, bdf_type 0: OK | same: OK |
| Calibration | `nvmem-cell: -2, try file next`, then `cal-ahb-c000000.wifi.bin` (131,072 bytes), `caldata type: 2`: FB, then OK | same with `cal-ahb-b00a040.wifi.bin`: FB, then OK |
| BDF to WMI | `BDF download sequence completed`, `m3 info req`, `firmware init done`, `firmware start`, `wlan mode req mode 0`, HTC Control/HTT/WMI ready at 391.427: OK | same at 391.692: OK |
| `qmi SMBIOS bdf variant name not set` | BN. The variant comes from the DT. | BN |
| `hybrid bus BAR 0x81e00000 size 0x200000` | — | OK |

So not every requested segment was allocated. Of the five requests, three were placed in DT reservations. The IPQ5018 type 3 request was omitted, because no `m3-dump` name exists on `&wifi`. The QCN6122 type 10 request was ignored, because the pinned driver handles only types 1, 2, 3 and 4. The firmware accepted both reduced responses and signalled memory-ready. See [AX23-QMI-MEMORY-VALIDATION.md](AX23-QMI-MEMORY-VALIDATION.md).

The calibration files were extracted from `0:ART` into tmpfs by `/etc/hotplug.d/firmware/11-ath11k-caldata` at the moment ath11k requested them. They were absent at the first checker run and present (2 × 131,072 bytes) after the probe. Per-unit data was read from this unit's own ART; nothing was substituted. The file timestamps say `Jan 1 00:06` because the RTC is not set.

## 8. PHY registration and regulatory domain

- **`phy0` is `c000000.wifi`, `phy1` is `b00a040.wifi`, count 2:** OK. remoteproc0 is `q6wcss running`.
- **`iw dev` is empty:** OK, no AP and no interface. APs stay disabled.
- **Global regulatory `country 00`; `phy#1 (self-managed) country US: DFS-FCC`, including 6 GHz rules:** BN. The QCN6122 firmware reports a self-managed US domain from board data. The AP runbook has the tester set their legal country and check the resulting `iw reg get`.
- **AP operation, association, traffic:** MISS. Not tested; two PHYs do not mean working APs.

## 9. Memory at every available stage (all directly measured unless marked)

| Stage | MemAvailable kB | MemFree | Slab | SUnreclaim | Shmem | VmallocUsed | order-10 free blocks |
|---|---|---|---|---|---|---|---|
| Kernel init (`Memory:` line) | — (171,576K available of 262,144K; 88,928K reserved) | | | | | | |
| Stage 4a, before NSS (first checker) | **97,752** | n/c | n/c | n/c | n/c | n/c | n/c |
| M1: full wired NSS plane, before ath11k | **85,952** | 95,628 | 19,684 | 14,472 | 27,500 | 8,292 | 22 |
| M2: two radios up, +60 s, APs off | **56,084** | 65,700 | 22,628 | 17,292 | 27,776 | 10,604 | 15 |
| End of second checker run (later) | 55,800 | n/c | | | | | |

- **Wired NSS plane cost** (97,752 → 85,952): **−11,800 kB**. Both values are measured at different times in the same boot. The difference is a derived estimate, because netifd and cache state also moved.
- **Both radios (M1 → M2)** confirms Sply's figures. MemAvailable −29,868 kB (29.2 MiB) and MemFree −29,928 kB. Only part of this shows up in a meminfo counter:

  | Counter | Change |
  |---|---|
  | Slab | +2,944 kB (SUnreclaim +2,820, SReclaimable +124) |
  | VmallocUsed | +2,312 kB |
  | KernelStack | +496 kB |
  | Shmem | +276 kB (≈ the two 128 KiB cal files in tmpfs) |
  | PageTables | +24 kB |

  The remaining ≈23.9 MiB has no meminfo counter. It is consistent with ath11k DMA-coherent and page allocations (SRNG rings, CE, RX buffers), but that is an estimate. Without slabinfo or per-driver accounting it is not attributed further. `/proc/slabinfo` is absent in this image (MISS).
- **Fragmentation:** the free order-10 (4 MiB) blocks fell from 22 to 15 (−28 MiB of the highest order). 15 × 4 MiB remain.
- **Gates:** M1 ≥ 37 MiB and M2 ≥ 16 MiB both pass on AX21. These are diagnostic floors, not stability guarantees. The initramfs keeps about 27 MiB in Shmem, so the numbers do not transfer to an installed image.

## 10. All error-like lines

| Line (first occurrence) | Path in pinned source | Class |
|---|---|---|
| `boot failed to load firmware-2.bin: -12` (both) | `fw.c:ath11k_fw_pre_init` → `firmware_request_nowarn`. The file is absent; with `CONFIG_FW_LOADER_USER_HELPER_FALLBACK=y` the request goes to the hotplug script, whose `*) exit 1` aborts it, and `fallback.c` returns `-ENOMEM`. The driver then sets API 1 and logs `using fw api 1`. | FB |
| `qmi failed to load calibration data from nvmem-cell: -2, try file next` (both) | `qmi.c:ath11k_qmi_load_bdf_qmi`. There is no `calibration` nvmem cell, so it requests `cal-ahb-<dev>.bin`; the user helper extracts it from `0:ART`; then `caldata type: 2`. | FB |
| `qmi failed to get reserved memory region for m3-dump` (IPQ5018) | `ath11k_qmi_assign_target_mem_chunk`, M3_DUMP case: the segment is skipped and nothing fails | BN (by design) |
| `qmi ignore invalid mem req type 10` (QCN6122) | `default:` branch, `ath11k_warn` | BN |
| `psci: [Firmware Bug]: failed to set PC mode: -1` | PSCI | BN |
| `ubi*: cannot reserve enough PEBs` | UBI read-only attach | BN |
| `failed to notify tag_8021q VLAN 3088 deletion: -ENOENT` | DSA teardown during network restart | BN |
| `Cannot parse config file '/etc/fw_env.config'`, `Failed to find NVMEM device` | preinit userspace (`fw_printenv` and the MAC helper on a RAM image) | BN. Linux MACs came from `tp_data`; check MAC assignment on the AP run. |
| `sed: write error` (both checker runs) | Checker pipeline `mask \| head -10` closed early | BN. Fixed in `af14a22` (cosmetic). |
| Checker `WARN: UBI attached - ubihealthd may scrub` | Old checker text inside the ramtest-2 image | BN. Superseded by the `ro_mode` gate in `4c8b31a`. |
| Checker `FAIL: expected 2 wiphys, found 0` (first run) | Run before ath11k | BN. Expected at that stage. |
| Checker `FAIL: board/cal load error in dmesg` (second run) | Over-broad grep matched the two FB lines | Checker false positive. Fixed in `b8cf58e` (replays Run #3 with 0 failures). |
| Oops, BUG, panic, call trace, allocation failure, OOM | none | OK |

## 11. Interrupts, CPU, thermal

`/proc/interrupts`, `/proc/softirqs`, per-core CPU, thermal zones and `tx_resource_stats` were not captured: MISS. The new `ax23-validate.sh B` snapshot collects them.

## 12. Comparison with earlier RAM-test runs (all AX21 v5, family D)

| Run | Image | Wired plane | M1 kB | After radios kB | Δ radios | Outcome |
|---|---|---|---|---|---|---|
| Run 1 (Veraxis) | ramtest-1 (`bcd58a89…`) | NSS core only, no network restart (incomplete) | 92,380 (not M1) | 63,448 | −28,932 (different plane) | radios up; not a valid M1 |
| earlier report | full wired NSS + radios | full | n/a | ~55,880 (M2-like) | n/a | no M1 |
| Run 2 (Sply) | ramtest-2, `debug_mask=0x61` | full | **87,036** | — | — | root-PD NULL `ath11k_dbg` oops during AHB probe |
| **Run 3** | ramtest-2, `debug_mask=0x60` | full | **85,952** | **56,084** | **−29,868** | both radios to WMI; no oops |

- **M1, Run 2 vs Run 3:** −1,084 kB on the same image and the same unit, in different boots. That is boot-to-boot variance of about 1 MiB. Repeat measurements are needed before treating any delta under about 2 MiB as meaningful.
- **Radio cost:** Run 1 (−28,932) and Run 3 (−29,868) agree within about 0.9 MiB, despite the different wired state. This suggests the radio cost is largely independent of the wired plane. That is an inference from two samples.

## 13. What this run does and does not establish

- **Established, on AX21 v5 family D:** all of the following work together on the ramtest-2 image:
  - the read-only RAM boot;
  - the full wired NSS takeover;
  - the Q6 secure-PIL boot;
  - Candidate A QMI placement;
  - BDF and per-unit calibration for both radios;
  - two PHYs.

  With 0x60 there is no oops. M1 and M2 pass their diagnostic gates.
- **Not established:**
  - AP operation, client traffic or wired acceleration under load;
  - Wi-Fi NSS registration or acceleration;
  - firmware recovery;
  - long-term memory behaviour;
  - anything about AX23 v2 family C (switch, QSEE or the 17–20 s reset).
