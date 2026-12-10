# AX23 v2 Wi-Fi NSS, strategy B: reference-based experimental line

> **EXPERIMENTAL. TARGET COMPILED ONLY. NOT BOOT TESTED. NOT FLASHABLE.**
> This branch is for technical review and collaboration. It is not a merge
> candidate and produces no image. Do not build an image from it and flash a router.

**Status:**
- **Research, compile only.** No image here is meant to be flashed.
- **Candidate AX23 DTS is experimental:** this branch exposes the two NSS Wi-Fi capability properties and selects radio firmware memory mode 2. That only advertises the expected firmware hooks; it does not prove AX23 QSEE/TrustZone, Q6 user-PD startup, firmware ABI, dual-radio ownership, or crash recovery. This line is still not boot-tested and is not a working Wi-Fi NSS image.
- **Evidence labels:** SOURCE REVIEWED / HOST TESTED / TARGET COMPILED / QEMU TESTED / HARDWARE VERIFIED. Nothing here is HARDWARE VERIFIED, and no performance is claimed.
- **No proprietary data:** no firmware, board data or ART data is included or referenced by content.

## 1. What this line is
| Input | Pin |
|---|---|
| AX23 base | `nss` @ `91ead84` (v0.8-1-beta), applied on OpenWrt `98b1185`, Linux 6.18.55, backports 7.2 |
| Reference | kuncy7/openwrt-nss-edma `13b4ecf`, NSS feed `dfbcb50` |
| Config | `configs/v081-wifi-nss-compile.fragment`: NSS firmware 12.2, NSS LOW profile, `ATH11K_NSS_SUPPORT`, `ATH11K_NSS_MEM_PROFILE_256M`, `NSS_DRV_WIFIOFFLOAD_ENABLE`, `MAC80211_NSS_SUPPORT` |

`tools/stage-wifi-nss-ref-b.sh` stages the following:
1. **mac80211:** the reference package as one unit: `Makefile`, `ath.mk`, and `patches/{build,subsys,ath,ath11k,nss,nss-extra}`.
2. **subsys/007 dropped.** See §3.2.
3. **Five AX23 ports** go into `nss-extra/ath11k/999-999-0[1-5]-ax23-*` (§2). They were regenerated against the fully patched reference ath11k, so they apply last.
4. **Four reference kernel patches**, renamed `0999-wifinss-ref-*` so that they apply after every AX23 qualcommax patch (§3.1). Each is checked by sha256.

The non-NSS and wired-NSS AX23 trees are not touched.

## 2. AX23-only ath11k patches: classification
The reference ath11k is not a superset of AX23's. The two trees solve several problems differently, so each AX23-only patch was judged on purpose, not on whether it applies. Several AX23 patches still *apply* with fuzz on the reference, duplicating code; "applies" was not taken as "correct".

| AX23 patch | Purpose | Reference status | Action |
|---|---|---|---|
| 201 bdf-addr/caldb-addr DT | Calibration / device | Ref 913 reads BDF and M3-dump addresses from named `memory-region`s (ath-next v1 series) | Not applied. **DTS translation needed** (§5) |
| 920–925 QCN6122 hw params, HAL, rings, hif/pci, multipd, device | Device-specific | Ref carries the newer ath-next v1 versions (920–925 of 16) | Not applied |
| 923 (fails) | Device (hif/pci ops) | Ref 923 | Not applied |
| 924 multipd | Q6 boot | Ref 911–916 + 924: ath11k owns the user PDs | Not applied. Model change, §4 |
| 931 m3-dump-addr | Q6 / crash dump | Ref 913 (`m3-dump` memory-region) | Not applied. DTS, §5 |
| 960 smaller RX rings in mode 2 (fails) | Memory | Ref 999-998: runtime profile table, 256M row | Superseded. Values differ, see below |
| 961 4096 TX completion ring (fails) | Memory | Ref 999-998 (256M: 8192, cap 8192) + 999-994 (NSS: 3 rings × 4096) | Superseded. Values differ, see below |
| 962 RX rings follow reference profiles | Memory | Ref 999-998 | Superseded. Values differ, see below |
| 963 unwind the bank array being allocated | Error path | **Bug still present in the reference** | **Ported**: 999-999-02 |
| 964 DP startup unwind (fails) | Error path | Idle-ring leak still present; TX-FIFO half already in the reference | **Ported** (first hunk): 999-999-02 |
| 965 exact DMA ring sizes | Memory (contiguous allocations) | Not in the reference | **Ported**: 999-999-03 |
| 966 = 0026 TX publication (fails) | TX publication | Pending accounting before publication already in the reference; debug dump after DMA hand-off still present | **Ported** (dump half): 999-999-04 |
| 966a = 0027 TX counters (fails) | Diagnostics | None; reference uses a bitmap allocator | **Re-ported**: 999-999-05 |
| (reference defect) `ath11k_nss_vdev_free` without a prototype | Build under `CONFIG_KERNEL_WERROR=y` | — | **Fixed**: 999-999-01 (`static`) |

**Memory values where the AX23 stack and the reference disagree.** I kept the reference values; the AX23 values are not imported or changed here. All of them are open hardware-measurement items.

| Value | AX23 (Sply, hardware-run, host datapath) | Reference 256M row |
|---|---|---|
| IPQ5018 RXDMA buffer ring | 1024 (962) | 512 |
| QCN6122 RXDMA buffer ring | 1024 | 1024 |
| RXDMA error-destination ring | 1024 (962) | 128 |
| Host TX completion ring | 4096 (961) | 8192, with an in-flight cap of 8192 |

- **With NSS active:** 999-991 skips the host TX arrays, and 999-994 caps each of the 3 NSS completion rings at 4096. The host TX values above then apply only in fallback (`nss.general.enabled=0`) or on non-256M boards.
- **Why AX23 changed these:** 962 raised the IPQ5018 RXDMA ring because 512 overflowed under upload bursts on a QCN6122.
- **What the reference does:** it applies that 1024 lesson only to the QCN6122.

### 2.1 Semantics of the 0026/0027 re-port
- **Pending accounting (0026):** the reference already increments `num_tx_pending` and `num_max_allowed` before `ath11k_hal_srng_access_end()` publishes the descriptor. That matches 0026's invariant, and it is kept as is.
- **DMA ownership (0026):** the `ATH11K_DBG_DP_TX` dump read `skb->data` after `dma_map_single()` and after publication. A completion on another CPU could free the skb meanwhile. The dump now runs before mapping (999-999-04).
- **Completion handling:** the reference completion handler copies the whole ready batch into `tx_status` (no head/tail FIFO). 0027's "size − 2" ID bound and the `fifo_full` condition therefore do not apply. `limit` = the bitmap size of the active profile, and `fifo_full` and `other` stay 0. Both are kept so the line format is unchanged for existing scripts.
- **Diagnostics (0027):**
  - `tx_ids_used` and `tx_ids_peak` move under `tx_idr_lock` at every `set_bit`/`clear_bit` site: allocation, the failure path, the FW and HTT completions, the TQM completion and the radio flush.
  - `tx_idr_full` counts bitmap exhaustion, alongside the reference's `idr_na`.
  - `dma_fail`, `invalid_release`, `unknown_fw` and `unknown_non_fw` are kept as in 0027.
  - A new first line reports `host_tx=active|inactive`, `nss`, `in_flight` and `cap`.
  - With `host_tx_allocated == false` (NSS owns TX), each ring reports `inactive` instead of reading arrays that were never allocated.
- **Behavioural addition:** the radio flush (`ath11k_dp_tx_flush`) now also sets `idr_pool[j].id = -1`, like every other release site. A late completion for a flushed ID is then counted as unknown instead of matching a freed entry.

## 3. Kernel prerequisites: provenance and implications
### 3.1 Reference qualcommax patches (all dry-run clean on the fully patched AX23 6.18.55 tree)
| Patch | Origin | What it does | Implication for AX23 |
|---|---|---|---|
| 0192 `qcom_scm_pas_set_wifi_power_mode` | G. Moussalem, ath-next v1 series `20260917-ipq5018-qcn6122-mpd` 06/16 (posted, not merged) | Exported SCM call to power the internal Wi-Fi up or down; checks that the QSEE supports it | Inert unless called. Ref ath11k 915/916 call it. **Whether the AX23 QSEE supports the call is a hardware question** |
| 0813 wcss_sec v1 boot-args | G. Moussalem, 2026-09-23 | `wcss-sec-pil` passes v1 boot-args to the root PD | AX23 passes boot-args through q6v5_mpd (0815) today; the reference format differs (§5) |
| 0819 wcss-sec no inline coredump | C. Griffin, 2026-11-06 | Stops a crash from holding recovery for 5 min waiting for a devcoredump reader | Recovery safeguard for the reference model |
| 0908 DT `qcom,smp2p-feature-ssr-ack` on ipq5018 | kuncy7 | Without it the Q6 starts once per boot; a restart times out (-110) | Changes the shared `ipq5018.dtsi`, affecting every IPQ5018 board in this tree. Research line only |

Both `QCOM_Q6V5_WCSS_SEC` and `QCOM_Q6V5_MPD` are `=y` in the AX23 kernel. **Which Q6 model runs is decided by the DTS and the ath11k package, not by the kernel config.**

### 3.2 Flow table: mac80211 subsys/007 dropped
- **The pair:** `subsys/007` (`DEV_PATH_IEEE80211`, Pablo Neira Ayuso) is one half of a pair. The other half is kernel backports `706-01` (pass `net_device_path_ctx`, v7.3), `706-02` (restore ieee80211 path, v7.3) and `706-03` (bail out if the forward path cannot be discovered, v7.2).
- **Why dropping it is safe:** the AX23 6.18.55 kernel carries none of those three, so it still has the fallback that 706-03 removes. mac80211's existing `.ndo_fill_forward_path` therefore works there without 007.
- **The alternative, rejected:** backporting the three patches would change `dev_fill_forward_path()` for every caller (DSA, bridge, VLAN, PPP, mtk/airoha PPE) in a kernel Sply has validated.
- **Re-check:** if a future AX23 kernel takes 706-03, it must take 706-01/02 and restore 007 together with them.

## 4. Safeguards retained from the reference (unchanged)
- **Host TX arrays:** allocated depending on runtime state; skipped only when NSS is active in the 256 MiB profile, and the decision holds through recovery (999-991).
- **Profiles:** 256 MiB LOW NSS profile, plus the runtime ath11k memory profile (999-998, below 384 MB → 256M) and the NSS runtime profile (feed 0153).
- **Ring limits:** the NSS TX completion rings are capped at 4096 × 3 (999-994).
- **Recovery:**
  - peer-creation failure paths (999-972)
  - user-PD respawn after a root-PD crash (999-976; the counterpart of AX23 0821)
  - NSS teardown after the crash-path IRQ quiesce (999-977)
  - VAP and peer node release before in-place recovery (999-978)
- **Firmware ABI:** 12.2 vs 12.5 peer-stats layout selected at runtime from the image's version string (feed 0151/0152, ath11k 999-9973).
- **What was not changed:** reserved memory, ring sizes and firmware parameters. The only allocation change is 965's removal of alignment slack, which leaves ring geometry unchanged.

## 5. What blocks a runnable image (needs Sply and hardware)
The AX23 DTS must move from the mpd model to the reference model:
- **Status, 2026-12-06:** the DT side is drafted as `dts-candidate/`. Its evidence level is SOURCE REVIEWED + HOST TESTED: it compiles, its static checks pass, and 5 negative controls fail as intended. It is not boot tested. See `dts-candidate/README.md` for the three-model comparison and the derivation.
- **Root PD and user PDs:** the candidate uses the reference `ipq5018-qcn6122.dtsi` (wcss-sec, no `pd-N`), with `&wifi`/`&wifi1` `qcom,rproc = <&q6v5_wcss>`. The smp2p bits are identical in both models (UPD1 = 8.., UPD2 = 16..).
- **BDF/M3 addresses:** kept exactly, as region starts inside the unchanged 48 MiB `wcss@4b000000` window (20 + 13 + 14 + 1 MiB). The reserved total is unchanged.
  - The QCN6122 region is 14 MiB at 0x4d100000, because the hardware-proven BDF is 0x4d100000. The B3000 layout (13 MiB at 0x4d200000) is not copied.
  - *Open:* the firmware's QMI target-memory sizes per radio have not been seen on AX23 hardware.
- **boot-args:** the AX23 cells `<0x2 0x4 0x2 0x1b 0x0 0x0>` carry over verbatim. Each entry is (PCIe index, length 4, UPD id, reset GPIO).
  - The stock DTB (Sply, 2026-12-06) has the same entry, preceded by `<0x1 0x4 0x3 0xf 0 0>` for PCIE0. That slot is unpopulated on AX23: Linux on AX23 claims neither GPIO15 nor GPIO27. It is **not** copied.
  - The earlier B3000 `<0x1 2 2 15>` translation idea was wrong.
- **SMEM item 507, correction (2026-12-06, SOURCE REVIEWED):** the two drivers do **not** write identical content.
  - `q6v5_mpd` (`share_upd_info_to_q6`) writes `[u16 1][u16 len][boot-args]`, then `[u16 len]` and a `userpd_boot_info` table: type 2, pid, boot address and data size per user PD.
  - `wcss-sec` writes only `[u16 1][u16 len][boot-args]`.
  - The reference configuration boots without the table, on the **same** firmware. Correction of the earlier "on other firmware builds": the reference package installs the same 01744 legacy tarball (`795809c7`) for 40 device profiles.
  - Both drivers load all of `q6_fw` under PAS for the root PD; only mpd reloads per-PD writable segments and describes them in the table.
  - No source change is justified. Whether 01744 on AX23 needs the table is a runtime question with a defined discriminator: `SMEM507-ANALYSIS.md`.
- **Stock cross-check (Sply's stock DTB and boot log, SOURCE REVIEWED):**
  - **Matches the candidate exactly:**
    - SMP2P SMEM items 435/428, interrupt GIC 177, and mailbox bit 9
    - root wdog GIC 291
    - root in 0..3 and out 0/1
    - UPD1 in 8/9/12/11, out 8/9/10
    - UPD2 in 16/17/20/19, out 16/17/18
    - glink GIC 179, mailbox 8
  - **Stock differs, and is not copied:**
    - stock uses 42 MiB in three remoteproc regions, with BDF at 0x4c000000/0x4cc00000 and caldata at BDF+0x20000
    - stock fw `0x25017fff`, against `0x270206d0` (01744) in OpenWrt
    - the stock per-PD sizes (IPQ5018 11 MiB, QCN6122 13 MiB) are at or below candidate A's (13 and 14 MiB), but they come from different firmware
  - The 48 MiB window and the v0.8 hardware-proven addresses stay.
  - Stock has `qseecom` (0x4a400000, 2 MiB) and `qcom,scm-ipq5018`, but the log starts at U-Boot (no TZ banner), so the QSEE pre-check stays unknown.
- **QMI memory (SOURCE REVIEWED, both stacks):**
  - **Unknown types:** an unknown request type (the AX23 `type 10` warning) is dropped at the same point in v0.8 (931) and in the reference (913), and QCN6122 works with it on v0.8.
  - **BDF:** the reference takes it from the `q6-region` start and silently falls back to `hw_params.bdf_addr` if the request exceeds the region.
  - **M3 dump:** the reference drops it if the request exceeds the `m3-dump` region; v0.8 assigns it unchecked.
  - **HOST_DDR:** none needed. v0.8 wifi nodes carry no `memory-region` and work, so 01744 evidently requests no HOST_DDR. That is an inference, to be confirmed with `debug_mask=0x40`.
- **SCM, partly resolved:** the same SMC (SIP PIL cmd 0x17, PAS id 0xD) has already run on AX23 hardware through `qcom_scm_internal_wifi_powerup` in the mpd driver.
  - 0192 adds an `is_call_available` pre-check, and that check is unverified on this TZ.
  - If the pre-check fails, the result is `-95`. The check is not bypassed.
- **Firmware package:** the root PD requests `q6_fw.mbn`, so the AX23 ath11k-firmware package needs the reference `.mbn` links. The reference Makefile installs three symlinks: `IPQ5018/hw1.0/m3_fw.mbn` and `q6_fw.mbn` → the `.mdt` files, and `QCN6122/hw1.0/m3_fw.mbn` → `m3_fw.mdt`. The AX23 package installs none of them. **Done (2026-12-06):** stage step 5 applies `files-patches/0002`, and the built package then carries exactly these three relative links (TARGET COMPILED, `tests/fw-mbn-links.test.py`). No firmware is added, changed or redistributed.
- **QMI memory-request logging (TARGET COMPILED):** with `CONFIG_PACKAGE_ATH_DEBUG=y`, ath11k.ko contains the `mem seg type %d size %d` and `req mem_seg[...]` debug messages (`debug_mask=0x40`). They are absent from the non-debug build. The full stack still resolves with 0 unresolved symbols.
- **ECM on this tree, resolved (2026-12-06, TARGET COMPILED):** `CONFIG_PACKAGE_kmod-nf-conntrack-netlink=y` selects `NF_CONNTRACK_EVENTS=y`, as on Sply's v0.8.
  - qca-nss-ecm, vlan-mgr, dsa-nss, dwmac-nss and nss-tools-dwmac then compile together with the strategy-B Wi-Fi stack.
  - 20 modules share one vermagic, with 0 unresolved symbols.
  - `nss-dwmac-up` is the only ECM loader; the `qca-nss-ecm` init has no START line, and the pbuf init defers to `nss-dwmac-up`.
  - Lines: `configs/v081-wifi-nss-compile.fragment`. Verifier: `tools/verify-ecm-stack.sh`.
- **First runtime validation:** `RAMBOOT-VALIDATION-DESIGN.md`. It is RAM boot only, uses a read-only FIT, does not autoload ath11k, adds a QMI debug build, and needs owner approval for each step.
  - The build procedure is `tools/ramtest/build-refb-ramtest.sh`, which refuses to run without approval and produces the initramfs only.
  - Its gate is `tools/ramtest/check-refb-ramtest.py`.
  - Both are HOST TESTED with synthetic FITs and 13 negative controls (`tests/ramtest-safety.test.py`). No image has been built.
- **Reference userspace packaged with kmod-ath11k (`files/`, staged as-is; source reviewed, not run).**
  - `qca-nss-pbuf.init` runs only when ath11k `nss_offload=1`. It writes the n2h/pbuf sysctls; on IPQ5018 at 256 MB these are `extra_pbuf_core0=800000`, `n2h_high_water_core0=16336`, `n2h_wifi_pool_buf=0` and `vm.percpu_pagelist_high_fraction=100`, the values the reference measured on a 256 MiB IPQ5018 + QCN6122 board.
  - **ECM ownership (resolved):** the reference `apply_sysctl` ran `/etc/init.d/qca-nss-ecm start` whenever `dev.nss.general.redirect` was 0. On the AX23, `nss-dwmac-up` owns ECM: it calls this init from `pbuf_tune` right after the arm, and loads ECM only later, after qca-nss-vlan, qca-nss-pppoe, qca-dsa-nss and the LAN bridge. So the reference init could start ECM early, through a second path. `files-patches/0001` skips that start when `/usr/sbin/nss-dwmac-up` is installed and logs it; other boards keep the reference behaviour, and the sysctls are unchanged. The stage script sha-checks the reference file and then applies the patch. Test: `tests/pbuf-ecm-owner.test.py` passes 3/3 cases under dash and busybox ash, and its negative control (the unpatched file) fails case 1. HOST TESTED.
  - `nss_diag.sh` is read-only diagnostics. `pbuf-governor.defaults` only drops a stale `scaling_governor=performance` option.

## 6. Hardware validation procedure (for Sply, after §5 is agreed)
Use a unit with a known recovery path. RAM boot only, with the read-only DT approach used for earlier tests. Stop at the first failure.
1. **Q6 boot:** dmesg shows `wcss-sec-pil` bringing up the root PD and ath11k spawning UPD1 and UPD2. Both radios probe. There is no `-110`, no `failed to fetch board` and no `-12`.
2. **Firmware ABI:** the NSS log shows `line 1202`. If it does not, stop (the 12.5 layout would be read from 12.2 firmware).
3. **Memory profile:** ath11k logs `memory profile 256M`, and NSS selects LOW. Record `/proc/meminfo`, buddyinfo, slabinfo and reserved-memory at idle and under load.
4. **TX ownership:** with NSS active, `tx_resource_stats` shows `host_tx=inactive`. With `nss.general.enabled=0` and a reboot, it shows `active` with live counters.
5. **Recovery:**
   - `echo assert > /sys/kernel/debug/ath11k/<dev>/simulate_fw_crash`, then both radios come back without a reboot (999-976).
   - Ifdown/ifup the VIFs and churn peers. The NSS node counts return to baseline, and there is no oops.
   - Repeat 5×.
6. **Fallback:** a failed DSA tagger setup (#9 behaviour) and `enabled=0` (#8) both leave a working host path.
7. **Only after all of the above:** a same-unit A/B against the current wired-NSS image for throughput, CPU, loaded RTT and memory.

## 7. Reproduce the compile
```
git -C <core> rev-parse HEAD           # 98b1185d...; AX23 patches from nss@91ead84 applied
git -C <ref>  rev-parse HEAD           # 13b4ecfd...
cat configs/v081-wifi-nss-compile.fragment >> <core>/.config && make -C <core> defconfig
sh tools/stage-wifi-nss-ref-b.sh <core> <ref>
make -C <core> target/linux/clean
make -C <core> target/linux/compile package/kernel/mac80211/compile package/feeds/nss/qca-nss-drv/compile
```
The stage script also copies the reference `package/kernel/mac80211/files/`. The first compile, on 2026-12-06 (research commit a8483fe), built every module and then failed packaging kmod-ath11k because that directory was missing; c4b3f89 fixes it.

### 7.1 Historical compile result (2026-12-06 16:19, research commit c4b3f89): TARGET COMPILED, not run
- **Modules:** mac80211, cfg80211, ath11k, ath11k_ahb and qca-nss-drv packaged; vermagic `6.18.55 SMP mod_unload aarch64` throughout.
- **Symbols:** ath11k.ko has 277 undefined, all resolved by the kernel, qca-nss-drv or backports; ath11k_ahb.ko has 122, all resolved, including `qcom_scm_pas_set_wifi_power_mode`, `rproc_get_by_phandle` and `qcom_smem_state_*` from the reference kernel patches.
- **Config:** `CPTCFG_ATH11K_NSS_SUPPORT`, `CPTCFG_ATH11K_NSS_MEM_PROFILE_256M`, `CPTCFG_MAC80211_NSS_SUPPORT`; qca-nss-drv `-DNSS_MEM_PROFILE_LOW`, 12.2.
- **Present in compiled sources:** the 5 ports (vdev_free static, `bank_free(ab, desc_bank)`, the exact ring size, 6 `tx_ids_used` references, the `host_tx=` debugfs line); `host_tx_allocated`; `ATH11K_NSS_256M_TX_DESC_LIMIT 4096`; the runtime `mem_profile` table; `qcom,smp2p-feature-ssr-ack` in ipq5018.dtsi.
- **That historical build used the earlier unchanged AX23 DTS.** The current research source has since added capability properties and mode-2 settings, but they have not been independently compiled or boot-tested as of this historical result. No image was built and nothing was run in that compile.
- **Evidence:** `outputs/dec06-unified-review/VERIFY-REFB.log` in the workspace; the build log is `/home/ax23build/dec06-wifinss/refb-build.log`.
Build as a non-root user, with git `safe.directory` covering the tree and `feeds/*`. If the staging_dir was copied from another tree, relocate it first (see CONTINUATION.md, "host-tool contamination").

## 8. Licensing and exclusions
- **Licences:** the branch's own scripts and tests are GPL-2.0-only, like this repository (`LICENSE`). The ath11k ports modify files under ath11k's own licence (BSD-3-Clause-Clear, per their SPDX headers). `files-patches/0001` modifies the reference `qca-nss-pbuf.init`, which carries an ISC-style Linux Foundation notice; that notice is unchanged.
- **Reference sources** (kuncy7/openwrt-nss-edma `13b4ecf`, its mac80211 package and 4 kernel patches) are not copied into this branch. The stage script fetches them from a pinned checkout and verifies them by sha256.
- **Not included and not referenced by content:** NSS or ath11k firmware, BDF/board-2.bin, ART/caldata, or any other proprietary blob.
