# Strategy B, candidate A: RAM-test handoff (build by the maintainer; RAM boot only)

**Status, 2026-12-06:**
- Everything below is SOURCE REVIEWED, HOST TESTED or TARGET COMPILED. Nothing is HARDWARE VERIFIED.
- No image has been built by this research line.
- The maintainer builds the image, and the maintainer and the tester decide every hardware step.
- Each step stops at its first failure. Nothing in this procedure writes to flash.

## 1. Pinned inputs
| input | revision |
|---|---|
| OpenWrt core | `98b1185d039344553aaf8270d0661cfad4f0a54d` |
| AX23 port applied to it | `nss` @ `91ead84fbd208704910f3c7a09b0a1f6074998f6` (v0.8-1-beta), via `tools/prepare-openwrt.sh <port> <core>` |
| Reference | kuncy7/openwrt-nss-edma `13b4ecfdaf944be08f4bc467b88ef5744e155f4d` |
| Feeds, as compiled | nss `dfbcb50228166ce3d4a4b30ca9716ee48c5f97ab`, packages `a16d10144dd3f854a57d9a512dfa84f990b45d65`, routing `4b9891b9136259f93294a424507ed24c5e8c1cbd`, luci `4bc2f85da82894c6a5d28ab1b610ca6e6ffc29ba` |
| Research tooling | `research/v081-wifi-nss-ref-b` @ `2da88c67149b4350029aaab5dd6f6b5dd1d91896` |
| ath11k firmware package | `ath11k-firmware` `15f050122da5ef5bef2cc8c7c19dfb7f98060a49` (unchanged), plus 3 links (§3) |
| Board data | your locally generated `board-2.bin` files, as for v0.8. They are not in any repository. |

- `nss` is now at `a46525f`, which adds #8 (preserve `enabled=0`) and #9 (tagger guard). Those two changes touch only `nss-dwmac.init`, the v0.8 defaults patch and tests.
- Strategy B was compiled on `91ead84`, not on `a46525f`.
  - **Option 1: build on `91ead84`**, to match what was compiled.
  - **Option 2: build on `a46525f`.** Then `stage-wifi-nss-ref-b.sh` and `check-refb-ramtest.py` must still pass unchanged. The defaults check reads the real `98z`/`99-nss-topology` files, so it re-verifies `wifi_offload=0`.

## 2. Build (as the build user, under your build lock)
```sh
git -C <core> rev-parse HEAD                     # 98b1185d...
git -C <ref>  rev-parse HEAD                     # 13b4ecfd...
git -C <research> rev-parse HEAD                 # the commit with the initramfs-factory.ubi fix (2026-12-08) or later
AX23_RAMTEST_BUILD_APPROVED='<your approval note>' \
  sh <research>/tools/ramtest/build-refb-ramtest.sh <core> <ref> <outdir>
```
- The script refuses to run without the approval variable, refuses to run as root, and checks both pinned HEADs.
- It then does the following, in order:
  0. refuses if `<core>/bin` already holds an installable image from an earlier build (sysupgrade, factory, squashfs, ubifs, `.ubi`, `.img`, `.bin`, `.trx`, `.chk`). It lists them and deletes nothing: move them out of the tree first
  1. stages strategy B, including the `.mbn` links
  2. installs DTS **candidate A**, keeping the original as `*.pre-ramtest`
  3. sets the config: Wi-Fi NSS, 12.2 LOW, ECM, `ATH_DEBUG=y`, **initramfs only** (squashfs, ubifs and ext4 off), plus `configs/ramtest-minimal.fragment` (no LuCI, uhttpd, PPP or odhcpd), and checks after `defconfig` that every required package is still `=y`
     - then `ramtest-artifacts.sh prevent`: the AX23 v2 recipe in `ipq50xx.mk` sets `ARTIFACTS := initramfs-factory.ubi` whenever `CONFIG_TARGET_ROOTFS_INITRAMFS=y`, and `include/image.mk` builds ARTIFACTS whatever filesystems are enabled. That `.ubi` is the initramfs kernel wrapped for the NAND kernel volume, so it is installable. The step removes exactly those two lines in this tree (original kept as `ipq50xx.mk.pre-ramtest`; any other recipe shape is refused)
  4. adds a `files/` overlay that stops ath11k from autoloading
  5. runs `make`, then `ramtest-artifacts.sh postcheck`: if the prevented `*-tplink_archer-ax23-v2-initramfs-factory.ubi` appears anyway and is newer than the build start, it removes that one file and verifies it is gone (failure: exit 6); any other installable image anywhere under `bin/` is refused (exit 5). It also requires exactly one freshly built `initramfs-uImage.itb`
  6. runs `make_ramtest_fit.sh`, which copies the kernel byte-identical and marks every NAND partition `read-only`
  7. runs `check-refb-ramtest.py`, which must print `RESULT: PASS`; its part D rejects the same installable patterns under `bin/`
  8. copies only `ax23-refb-ramtest.itb` and `SHA256SUMS`
- **Audit before you run it:** the script appends to `<core>/.config`, edits `ipq50xx.mk` (AX23 v2 ARTIFACTS only) and writes `<core>/files/etc/modules.d/ath11k-ahb`. Use a disposable copy of the tree.
- **Keep the image small (memory gate M1, §5):** do not add LuCI or other packages to the RAM-test config.
  - The minimal fragment drops 22 packages (178 → 156 `=y` on the pinned config), roughly 2 MB of rootfs, which stays in RAM as tmpfs. That alone does not guarantee M1: Veraxis's v0.8-beta initramfs had 31 MiB available with LuCI and both radios loaded. M1 is measured before ath11k loads, and its 37 MiB threshold is unchanged.
  - Kept: dropbear, wpad-basic-mbedtls, iw, ethtool, dnsmasq, firewall4, kmod-ath11k-ahb and its firmware, NSS firmware and drivers, ECM, nss-tools-dwmac, debugfs. Recovery needs no package (power cycle).
- **The only output** is `ax23-refb-ramtest.itb` (read-only partitions, RAM-test marker) with `SHA256SUMS` and the check log. Nothing in `bin/` is for distribution.

## 3. Required firmware links (added by stage step 5)
| link | target |
|---|---|
| `/lib/firmware/ath11k/IPQ5018/hw1.0/q6_fw.mbn` | `q6_fw.mdt` |
| `/lib/firmware/ath11k/IPQ5018/hw1.0/m3_fw.mbn` | `m3_fw.mdt` |
| `/lib/firmware/ath11k/QCN6122/hw1.0/m3_fw.mbn` | `m3_fw.mdt` |

- They are relative links in the same directory, exactly as the reference package installs them.
- Step 5 patches the firmware Makefile only when its sha256 is the pristine one. A Makefile that is already patched is left alone. Any other Makefile is refused.
- No firmware file is added or changed.

## 4. AX21 v5 versus AX23 v2: what is known, and what it changes
The image is built for `tplink,archer-ax23-v2`. Veraxis's unit is an **Archer AX21 v5 (US)**. Do not treat the AX23 image as compatible by default. The project's evidence is:

| item | evidence | consequence for this test |
|---|---|---|
| FCC ID | `2BH7FAX53` covers AX23 and AX21/AX53. C2PC changes are limited to model name, RJ45 transformer and **higher-gain antennas** (docs/HARDWARE.md) | the PCB family is shared, but the antennas, and so the regulatory power limits, can differ (see "RF" below) |
| AX23 DTS on this unit | v0.2–v0.7-4 by TFTP RAM boot and v0.8-beta (REPORTED by Veraxis): Ethernet, the 2.5G trunk, LEDs and both radios on v0.7-4. The boot log shows `Machine model: TP-Link Archer AX23 v2`, which comes from our DTB. TESTING.md tags these results "for the tester's unit" | the wired, NSS and LED parts of the DT are proven on his unit. The Q6/`wcss-sec` part is new on **every** unit, AX23 included |
| switch | RTL8367S-VB, family D `0x6642` (AX23 retail: RTL8367S, family C `0x6367`). Both are supported by `777-01..10`; v0.8 wired NSS ran on his unit at 936/964 Mbps (REPORTED) | no change. Gate W1 still checks the switch ID |
| flash layout | identical 16-partition `/proc/mtd`, 128 MiB SPI-NAND (REPORTED, v0.7-4) | the read-only DT covers the same partitions. Gate N1 compares `/proc/mtd` anyway |
| calibration | per-unit, extracted at runtime from **this unit's own** `0:ART` (`0x1000` 2.4 GHz, `0x26800` 5 GHz) by `11-ath11k-caldata`, keyed on the board name `tplink,archer-ax23-v2`, which his unit reports under this DT | his own calibration is used, not the AX23 owner's. Gate C1 confirms the extraction |
| board data | `board-2.bin`, variant `TP-Link-Archer-AX23-v2`, generated from AX23 stock firmware. The same files ran his radios on v0.7-4 | AX21 stock board data was **not** compared. Gate C1 records the board-file and regdomain lines |
| QSEE/TZ | his TZ image comes from AX21 stock firmware, and its version is not recorded | **the QSEE result is unit-specific.** Record the TZ/QSEE banner from UART. An AX21 result does not transfer to the AX23 without an AX23 run |
| memory | AX21 v5 v0.7-4 initramfs: MemTotal 191256 kB, **45–50 MiB available**, against 63–66 MiB on AX23 NAND. That is a cost of about 15–20 MiB for the initramfs | **the main risk.** v0.8 on NAND is about 40 MiB; the projected Wi-Fi NSS increase is about 21 MB of slab; the initramfs costs another 15–20 MiB. The projected headroom in this RAM test is below the 16 MiB floor. Gates M1 and M2 decide; nothing is assumed |
| image selection | use the AX23 **initramfs** FIT from §2 (`config@mp02.1`), loaded the same way as his earlier RAM boots | never use a sysupgrade or factory image, or an AX21 stock image. Never run `saveenv`, `nand`, `sf`, `mtd` or `ubi` write commands at U-Boot |

**RF:** the diagnostics (QSEE, QMI, SMEM 507) need the radios only to register, not to transmit.
- For the first run on the AX21, leave both radios without an enabled interface.
  - The initramfs has no `wireless` config until ath11k registers the phys. At that point `10-wifi-detect` runs `wifi config`.
  - `wifi config` creates `default_radioN` with `disabled='1'`, unless `board.json` carries Wi-Fi defaults (SOURCE REVIEWED, `lib/wifi/mac80211.uc`).
- After step 2b, `uci show wireless | grep disabled` must show `'1'` for every `default_radioN`. If any shows `'0'`, run `wifi down` at once. All of this lives in RAM only.
- Bringing up APs (step 3) is optional. It is the maintainer's and the tester's call.

## 5. Procedure and gates (UART capture of everything, from U-Boot onward)
For a valid M1, do not sample immediately after loading the NSS firmware. **Only in the verified RAM-only diagnostic environment** (after Stage A passes, with a UART/recovery console attached), clear the manual-start gate in the volatile UCI delta only, then start NSS and restart networking. This is the same sequence `tools/ramtest/ax23-stage-capture.sh B` prints:

```sh
uci -q set nss.general.manual_activation='0'   # do not commit
/etc/init.d/nss start                          # NSS DSA takeover may interrupt Ethernet
/etc/init.d/network restart                    # rebuild VLAN/DSA interfaces after takeover
```

Do **not** run `uci commit`. On this image `/etc/init.d/nss` is `nss-dwmac.init` (byte-identical in the built rootfs). It reads the gate with `uci -q get`, which already returns the uncommitted `/tmp/.uci` delta, so committing is unnecessary and would only widen the change. Nothing in this sequence commits the `nss` package. `nss start` only reads it. ECM's start and its `network` reload trigger commit only `network.globals.*`. `network restart` writes no UCI. Later, the ath11k hotplug, rfkill and WPS scripts commit only `wireless`. The only `nss` committers are `/etc/init.d/boot` at first boot (before this step) and the explicit next-boot `nss-wifi-experiment prepare`. A replay with the pinned `uci` 2025.12.02~66127cd7 keeps `uci changes nss` = `nss.general.manual_activation='0'` and the stored value `1` through every step. `uci changes nss` is a read-only way to see the pending gate. If `/etc/uci-defaults/zz-stage4a-manual` is still present (the Stage 4a defaults script failed), the service stays fail-closed regardless of this setting; stop and investigate rather than forcing startup.

Then wait for and capture the full wired plane, including the NSS firmware `started` state, `eth0` ownership/link, pbuf initialization, VLAN/DSA NSS modules and ECM registration/counters. If `eth0` remains overridden or the firmware link is down, the wired plane is incomplete and M1 is not valid. Record the measured `/proc/meminfo` only after these checks and before loading ath11k. The previously quoted 84.7 MiB is a projection, not a measured M1.

**Directly measured M1 (AX21 v5, `v0.8.1-refb-ramtest-2`, Veraxis, UART log of 2026-12-11):** MemAvailable **87,036 kB** (85.0 MiB) after `/etc/init.d/nss start` and `/etc/init.d/network restart`, with NSS 12.2 `OFFLOAD ACTIVE`, `eth0` firmware link up, DSA/VLAN NSS nodes for `wan` and `br-lan`, ECM loaded, `wifi_offload=0`, software flow offload 0 and ath11k not loaded. M1 passes the 37 MiB gate. This is a hardware measurement on AX21 v5 and replaces nothing on AX23: the earlier ~84.7 MiB figure was a cross-boot projection and the earlier 92,380 kB reading followed NSS-core-only startup; neither is a measured full-plane M1. Not captured in that run: hardware flow-offload UCI, the live nft flowtable state, and `/proc/slabinfo` (absent in this kernel). `extra_pbuf_core0=0` there is the expected pre-ath11k state (qca-nss-pbuf applies it only for ath11k `nss_offload=1`). Never clear this gate in an installed or normal-boot image; this sequence is for the verified RAM-only environment only. On failure after takeover, do not detach NSS live; return to the bootloader and restart the disposable RAM test.

Avoid `kmodloader` for the one-off parameter setup: its module-directory argument needs a trailing slash (for example `/tmp/ath11k-opts/`). Use the explicit sequence below instead. Load `ath11k` core only, set `debug_mask=0x60` (QMI|BOOT), read it back and require decimal `96` before loading `ath11k_ahb`; then capture QMI segment output. **Never set bit 0x01 (`ATH11K_DBG_AHB`) on `ramtest-2`:** its `ath11k_ahb_root_pd_state_notifier()` calls `ath11k_dbg(NULL, ...)`, and with the ATH_DEBUG module and bit 0x01 set the kernel oopses inside `rproc_boot()` during `ath11k_ahb` probe (AX21 v5 with `0x61`: fault address `0x10`, `pc __ath11k_dbg+0x54`). With 0x60 that call is skipped, because the image has no ath11k tracing. The old `0x61`/`97` instruction is withdrawn. An oops that names `__ath11k_dbg` also shows the ATH_DEBUG module was the one loaded. `iw phy` count and calibration-file checks are meaningful only after the relevant ath11k/AHB probe stage. A zero PHY count or absent calibration files before AHB is expected and is not a failure.

| step | action | pass gate | stop on |
|---|---|---|---|
| 0 | `tftpboot` the FIT, then `bootm`. Run `sh ax23-ramboot-check.sh` | **N1:** the marker `ax23,ram-test-read-only` is present; every `/sys/class/mtd/mtd*/flags` lacks `MTD_WRITEABLE` (0x400); `/proc/mtd` matches the 16 partitions of §4. **U1:** the only accepted UBI devices are `data` (kernel auto-attach, no `ubi.mtd=`) and `tp_data` (preinit factory-MAC mount, ubifs `ro` at `/tmp/tp_data`), each with `/sys/class/ubi/ubiN/ro_mode` = `1` on a read-only MTD; `ax23-stage-capture.sh A` is the authoritative check. Do not attach, detach or stop anything. **W1:** the switch ID line is present | any writable partition, missing or wrong marker, any other UBI device, `ro_mode` ≠ `1`, a missing or malformed UBI/MTD sysfs value, or a writable UBI-backed mount: power off |
| 1 | run `/etc/init.d/nss start`, then `/etc/init.d/network restart`; wait for full wired NSS/ECM plane as described above; ath11k remains unloaded | 12.2 LOW firmware is `started`; GMAC is claimed and `eth0` is usable; pbuf, qca-nss-vlan/qca-dsa-nss and ECM are initialized; `uci get nss.general.wifi_offload` = `0`; software/hardware flow offload remain disabled. Capture `dmesg`, NSS/ECM status and counters, `/proc/meminfo`, `/proc/slabinfo`, `/proc/buddyinfo`. **M1:** directly measured MemAvailable ≥ **37 MiB** after complete wired initialization and before ath11k. Do not substitute a projection | incomplete wired plane or M1 <37 MiB: do not load ath11k; report captures and stop |
| 2a | `modprobe ath11k`; set `echo 0x60 > /sys/module/ath11k/parameters/debug_mask`; read it back and require `96`; confirm `ath11k.nss_offload=0`. Do not enable any ath11k tracepoint | core module present; debug mask verified before AHB probe; Wi-Fi NSS remains disabled | parameter absent/wrong, any value with bit 0x01 set (for example `97`), unexpected Wi-Fi NSS enable, or oops |
| 2b | `modprobe ath11k_ahb`, then wait 60 s | **Q1 (QSEE):** no `failed to power up wifi: -95` for IPQ5018. **Q2 (QMI):** every `mem seg type %d size %d` and `req mem_seg[...]` line recorded; no `failed to assign qmi target memory`. **S1 (SMEM 507):** both user PDs spawn and both radios register (`iw phy` shows 2 phys). Only now assess PHY count and per-unit calibration extraction | see the failure classes below |
| 2c | record | `dmesg`, `/sys/class/remoteproc/*/{name,state}`, `/proc/meminfo`, `/proc/slabinfo`. **M2:** MemAvailable ≥ 16 MiB; no `page allocation failure`, OOM or `-12` from ath11k/NSS | M2 fails: power off |
| 3 | optional: radios up, offload off (§4 RF) | association; the type-10 warning unchanged | record, then power off |
| 4 | power off | the unit boots its unchanged NAND firmware | — |

**C1 (calibration and board):** at step 2b, `dmesg` shows no board-file or caldata fetch error. The caldata hotplug used `0:ART` (the files appear under `/lib/firmware/ath11k/*/` in RAM). Record the regdomain and country lines.

**Failure classes. Record each one, power off and stop:**
- **QSEE unavailable:** `-95` before any SMC or spawn. This is a clean refusal, and the pre-check is never bypassed. Record the TZ banner from U-Boot.
- **SMEM 507 pattern:** the root PD comes up (`wcss-sec` remoteproc `running`, glink up), but a user PD never sends spawn-ack and ath11k times out. There is no `-95`. Only this pattern points to the missing table (`SMEM507-ANALYSIS.md`). Its contingency is a separate design that needs its own review.
- **QMI memory:** `failed to assign qmi target memory`, or a request that exceeds the 48 MiB `wcss` window layout. Record every segment, then fall back to DT variant B **only** as a separate, reviewed image.
- **Memory:** M1 or M2 fails, or there is an allocation failure or OOM.
- **Anything else:** a hang, Q6 crash, watchdog reset or oops. Capture UART, then power off.

**Rollback:** a power cycle. Partitions are read-only in the DT, so the kernel refuses every write or erase with `-EROFS`. The expected `data` and `tp_data` UBI attachments run in `ro_mode`: UBI's own write, erase and bad-block paths return `-EROFS`, its background thread idles, and fastmap is not built. Stage A verifies this at runtime. Nothing persists: no uci commit on flash, no U-Boot env change and no sysupgrade. The watchdog thresholds are unchanged from v0.8. This image does not protect against commands typed at the U-Boot prompt.

## 6. What goes back
- the full UART log from U-Boot through step 2c
- the `ax23-ramboot-check.sh` output
- the step 1 and step 2c meminfo, slabinfo and buddyinfo
- the remoteproc states
- the board, TZ and switch lines

Keep MAC addresses masked. Do not post ART or caldata dumps, or board data.
