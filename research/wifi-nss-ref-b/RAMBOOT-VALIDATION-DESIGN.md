# Strategy B: first runtime validation, RAM boot only (DESIGN and procedure, image not built)

**Status:** design only. No image has been built. Nothing has been run on hardware, and no tester has been contacted.
- Building the image, choosing a tester and every hardware step each need the owner's explicit approval first.
- Evidence labels follow the repository convention: SOURCE REVIEWED / HOST TESTED / TARGET COMPILED / QEMU TESTED / HARDWARE VERIFIED.

## 1. Entry gates (all offline, all must hold before an image is built)
| gate | state 2026-12-06 | evidence |
|---|---|---|
| ath11k/cfg80211/mac80211/qca-nss-drv, ref kernel patches | TARGET COMPILED, 0 unresolved | `VERIFY-REFB-e4380d3.log` |
| qca-nss-ecm + nf-conntrack-netlink + nss-tools-dwmac on the same tree | TARGET COMPILED, 0 unresolved | local build log (not published) |
| one ECM owner (nss-dwmac-up); pbuf init defers | HOST TESTED + packaged file checked | `tests/pbuf-ecm-owner.test.py`, VERIFY-ECM.log |
| DTS candidate A compiles, gates and negative controls | HOST TESTED | `dts-candidate/`, `DTS-CANDIDATE-CHECK.log` |
| SMP2P, spawn/stop/shutdown bits, reset GPIO, boot-args entry vs stock DTB | SOURCE REVIEWED against Sply's stock DTB | README §5 |
| `.mbn` firmware links in the AX23 firmware package | TARGET COMPILED: three relative links in the built package (stage step 5, `files-patches/0002`) | `tests/fw-mbn-links.test.py` 8/8; local build log (not published) |
| debug build for QMI memory requests (`CONFIG_PACKAGE_ATH_DEBUG=y`) | TARGET COMPILED: `CPTCFG_ATH11K_DEBUG=y`; `mem seg type %d size %d` and `req mem_seg[...]` present in ath11k.ko (absent before); stack still 0 unresolved | `VERIFY-DBG.log`, `VERIFY-ECM-DBG.log` |
| SMEM 507 per-user-PD table | SOURCE REVIEWED: no source change justified; hardware discriminator defined | `SMEM507-ANALYSIS.md` |
| build procedure and its safety gate | HOST TESTED with synthetic FITs (dummy payload): 1 positive path, 13 negative controls, approval guard, on-device read-only check | `tools/ramtest/build-refb-ramtest.sh`, `check-refb-ramtest.py`, `tests/ramtest-safety.test.py` |
| tester with UART and a proven recovery path | **open**, Sply has no UART | §6 |

## 2. Unknowns this test exists to measure (not assumed anywhere)
1. **QSEE pre-check:** does `__qcom_scm_is_call_available(SIP PIL 0x17)` succeed on the AX23 TZ?
   - If it fails, `ath11k_ahb` logs `failed to power up wifi: -95` for IPQ5018 before any SMC or spawn. That is a clean failure, and QCN6122 may still come up.
   - The pre-check is **not** bypassed or patched out.
2. **QMI target-memory requests per radio:** type and size for each segment, under firmware 01744 on AX23.
   - Inference only: v0.8 radios carry no `memory-region`, so HOST_DDR is evidently not requested.
3. **"qmi ignore invalid mem req type 10":**
   - Both stacks drop an unknown type at the same place (`mem_seg_count = idx`), and QCN6122 works with it on v0.8.
   - Confirm the same line, and only that line, under strategy B. What the type is stays unnamed.
4. **SMEM item 507 without the UPD table:**
   - The mpd driver writes a `userpd_boot_info` table after the boot-args; `wcss-sec` writes only `[u16 1][u16 len][bytes]`.
   - The reference ships the same 01744 package source for 40 device profiles on wcss-sec, all without it (source evidence, `SMEM507-ANALYSIS.md`). Whether 01744 on AX23 needs it is unknown until step 2.
5. **Memory headroom with Wi-Fi NSS:**
   - Reference EX511 reports about 20 MB available and 52 MB slab.
   - AX23 v0.8 baseline: MemTotal 183008 kB, about 41.8–47.5 MB available.
   - The projected strategy-B range (about 20–26 MiB available) is a projection, not a measurement.

## 3. Image composition (to build only after approval)
- **Tree:** `dec06-wifinss/core`, staged with strategy B, plus the ECM fragment from `configs/v081-wifi-nss-compile.fragment`.
- **DTS:** candidate A (`dts-candidate/0001`), with the 48 MiB `wcss@4b000000` window and every reserved-memory node unchanged in total (60416 KiB). Variant B is the documented fallback, a separate image used only if A fails on a memory-assignment error.
- **Firmware:** the existing package, plus three **links** only, the same as the reference package (`files-patches/0002`, applied by stage step 5): `IPQ5018/hw1.0/{q6_fw.mbn→q6_fw.mdt, m3_fw.mbn→m3_fw.mdt}` and `QCN6122/hw1.0/m3_fw.mbn→m3_fw.mdt`. No firmware file is added, changed or redistributed.
- **Debug:** `CONFIG_PACKAGE_ATH_DEBUG=y`, so `debug_mask=0x60` (BOOT|QMI; not 0x61, whose AHB bit oopses `ramtest-2` in the root PD notifier) logs each `mem seg type %d size %d` and `req mem_seg[...]`.
- **Autoload:** ath11k and ath11k_ahb are **not** autoloaded. OpenWrt writes the autoload as `/etc/modules.d/ath11k-ahb` (`AutoProbe`); the build's `files/` overlay replaces it with a comment-only file, so the first boot reaches a shell with Wi-Fi idle.
- **Defaults:**
  - `nss.general.wifi_offload=0` at every boot: `98z-ax23-v08-nss-defaults` (AX23-gated) sets 0 before `99-nss-topology`, which only fills an empty value; an initramfs runs the uci-defaults on each boot
  - SW and HW flow offload off; ECM is started only by `nss-dwmac-up`
- **Packaging:**
  - an initramfs FIT
  - then `tools/ramtest/make_ramtest_fit.sh <tree> <in.itb> <out.itb>`: the kernel is copied byte-identical, the fdt gets `read-only` on every NAND partition plus the marker `ax23,ram-test-read-only`
  - then `validate_ramtest_fit.py` must pass
  - then `check-refb-ramtest.py` A–D: FIT safety, the candidate-A DTB gate, the rootfs (no ath11k autoload, links, debug ath11k.ko, offload default, no flow offload default) and no flashable file under `bin/`
  - the whole sequence is `tools/ramtest/build-refb-ramtest.sh`, which refuses to run without `AX23_RAMTEST_BUILD_APPROVED`
- **Not built:** no sysupgrade, factory or other flashable image. squashfs/ubifs are switched off. Correction (2026-12-08, found by Sply): the AX23 v2 recipe still adds an `initramfs-factory.ubi` ARTIFACT whenever initramfs is enabled, so `ramtest-artifacts.sh` removes that recipe line in the disposable tree, removes the file if it appears anyway, and the procedure stops if any installable image (sysupgrade, factory, squashfs, ubifs, `.ubi`, `.img`, `.bin`, `.trx`, `.chk`) remains. The FIT is never written to flash.

## 4. Procedure (stop at the first failure; capture everything at each step)
Precondition: the tester has UART (1.8 V on JP1, 115200 8N1) and a TFTP server. The unit runs its normal NAND firmware and boots it unchanged after any power cycle.

For M1, fully initialize wired NSS first: `/etc/init.d/nss start`, then `/etc/init.d/network restart`; verify firmware `started`, GMAC/`eth0` ownership and link, pbuf, qca-nss-vlan/qca-dsa-nss and ECM registration/counters before taking the memory snapshot. The projected 84.7 MiB is not a measurement; the first direct full-plane M1 is 87,036 kB on AX21 v5 (`ramtest-2`, see HANDOFF-RAMTEST.md). `kmodloader` needs a trailing slash for a module-directory argument (`/tmp/ath11k-opts/`); the safer explicit procedure is `modprobe ath11k`, set `/sys/module/ath11k/parameters/debug_mask` to `0x60`, read back decimal `96` (never bit 0x01 on `ramtest-2`), verify `nss_offload=0`, and only then `modprobe ath11k_ahb`. A zero `iw phy` count or missing calibration output before AHB initialization is expected; assess these checks after ath11k/AHB has actually probed.

| step | action | pass | stop / capture on failure |
|---|---|---|---|
| 0 | Interrupt U-Boot, `tftpboot` the RAM FIT, `bootm`. Nothing is written. | kernel boots; `ax23-ramboot-check.sh` finds the marker and fails on any writable MTD partition; only the read-only `data` (kernel auto-attach) and `tp_data` (preinit) UBI attachments are accepted, each with `ro_mode`=1; anything else fails (correction 2026-12-11: stopping `ubihealthd` is unnecessary because ro_mode blocks its scrub writes) | power off: the unit reboots its NAND firmware |
| 1 | Start NSS, restart networking, and wait with Wi-Fi unloaded for the complete wired plane (firmware started, GMAC/eth0 usable, pbuf, VLAN/DSA NSS modules, ECM registered); then record M1 | directly measured MemAvailable ≥37 MiB before ath11k; capture `/proc/meminfo`, slabinfo, buddyinfo and NSS/ECM counters; `wifi_offload=0` | incomplete wired initialization or M1 below 37 MiB: stop before ath11k; do not use the 84.7 MiB projection |
| 2 | `modprobe ath11k`; set/read back `debug_mask=0x60` (expect 96 decimal; 0x01 must stay clear), verify `nss_offload=0`, then `modprobe ath11k_ahb` | root PD via wcss-sec; both user PDs spawn; both radios register | record the QSEE result (`-95` or not), every QMI mem seg type/size, `failed to assign qmi target memory`, `-110`, board-file errors; check PHY count and calibration only after AHB probe |
| 3 | Bring up the radios with offload off; one client per band | association and traffic; type-10 warning unchanged; no new warnings | record dmesg and the `ath11k` debugfs |
| 4 | Memory gate: idle and loaded | MemAvailable stays above the 16 MiB harness floor under load; no allocation failures or OOM; `min_free_kbytes` unchanged | stop, record meminfo, buddyinfo and slabinfo |
| 5 | `nss.general.wifi_offload=1` in the RAM rootfs only, reload Wi-Fi | NSS VAP interfaces created; `tx_resource_stats` `host_tx=inactive`; ECM counters rise for Wi-Fi flows | stop, then reboot to NAND |
| 6 | Recovery: `simulate_fw_crash` assert ×5, VIF churn | both radios return each time; NSS node counts return to baseline; no oops | stop |
| 7 | Only then: A/B against the user's normal image, same unit, `ax23-ab-client.py` | measurements only; no claim without repetitions | — |

Every step ends with a power cycle back to NAND, unless the tester chooses to continue.

## 5. Recovery and risk
- **Persistent state:** none. The partitions are read-only in the DT, so the kernel refuses every write or erase with `-EROFS`, and UBI attaches only read-only (`ro_mode`, verified per device at Stage A). A power cycle returns to the unchanged NAND firmware.
- **Hangs and crashes:** a hang, Q6 crash or watchdog reset has the same outcome as a power cycle.
- **What the image cannot cover:** it does not protect against U-Boot environment edits typed by hand. The tester must not run `saveenv`, `nand`, `sf` or any `mtd` write command.
- **No live QSEE or SCM experiments:** the test only observes the pre-check result.

## 6. Tester options (none contacted; contacting anyone needs owner approval)
- **erikeah:** AX23 v2 with a stock UART log. Best match: same board and same DTS.
- **vram:** has UART and has extracted the OEM DTB. Board revision to be confirmed.
- **Veraxis:**
  - Owns an AX21 v5 with the same FCC ID (2BH7FAX53) and the same PCB family, and has TFTP RAM-boot experience with this project.
  - Correction (2026-12-06): his unit has run the AX23 DT from v0.2 to v0.8-beta (REPORTED), so no board-matched DT is needed for the wired or LED parts.
  - The differences that do matter are the antennas and regulatory limits, his own TZ version, and the memory cost of an initramfs. `HANDOFF-RAMTEST.md` §4 covers them.
  - 2026-12-06: the maintainer will build the image and coordinate with Veraxis (UART).
- **Sply:** has no UART on his AX23. He can run the read-only steps of the steering and memory A/B on v0.8, but not this RAM boot.
