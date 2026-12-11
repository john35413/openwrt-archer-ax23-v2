# AX23 v2 Q6 DTS candidate for strategy B (wcss-sec root PD)

**EXPERIMENTAL. DTS CANDIDATE ONLY. NOT BOOT TESTED. NOT FLASHABLE.**
Evidence level: **SOURCE REVIEWED + HOST TESTED** (it compiles with the kernel's dtc, and static checks pass on the decompiled DTB). No image contains it. Nobody has run it.

This directory translates the AX23 Q6 description from the mpd model (`qcom,ipq5018-q6-mpd`, patch 0814) to the reference model (`qcom,ipq5018-wcss-sec-pil` root PD, with ath11k spawning the user PDs). The goal is to keep every address the hardware has already proven. It adds no Q6 memory and moves no reservation.

## 1. Three Q6 boot models

| | Stock TP-Link QSDK (4.4.60) | AX23 OpenWrt today (hardware-proven, `91ead84`) | Reference strategy B (`13b4ecf`) |
|---|---|---|---|
| Root PD | `q6v5_wcss` PIL | `qcom,ipq5018-q6-mpd` at `cd00000` | `qcom,ipq5018-wcss-sec-pil` at `cd00000` |
| User PDs | 2 separate userpd remoteprocs | `pd-1`/`pd-2`/`pd-3` children of the mpd node | none in DT; ath11k spawns UPD *n* = `spawn` smem bit / 8 |
| Q6 reserved window | 42 MiB layout (from Sply) | `wcss@4b000000`, 48 MiB (`0x4b000000..0x4dffffff`) | B3000: 20 + 13 + 1 + 13 + 1 MiB of named regions |
| IPQ5018 BDF | stock layout | `qcom,bdf-addr = 0x4c400000` | start of `q6-region` |
| QCN6122 BDF | stock layout | `qcom,bdf-addr = 0x4d100000` | start of `q6-region` |
| QCN6122 M3 dump | stock layout | `qcom,m3-dump-addr = 0x4df00000` | start of `m3-dump` region (optional) |
| Boot-args (SMEM 507) | stock `qcom,bootargs` | `<0x2 0x4 0x2 0x1b 0x0 0x0>` | same SMEM item and the same `[u16 ver=1][u16 len][bytes]` framing |
| Wi-Fi power-up SCM | stock TZ | `qcom_scm_internal_wifi_powerup(0xD)`, SIP PIL cmd 0x17, called after spawn | `qcom_scm_pas_set_wifi_power_mode(0xD, 1)`, the same svc/cmd, with an is-call-available pre-check, called before spawn |
| Firmware | stock | WLAN.HK.2.7.0.1-01744, `.mdt` | WLAN.HK.2.7.0.1-01744 (the same files), `.mbn` names |

The stock QSDK layout (42 MiB, separate userpd remoteprocs) is **not** used. Both the OpenWrt AX23 image and the reference load the same 2.7.0.1-01744 firmware. The 48 MiB OpenWrt window is the layout this firmware has run on, on this board.

## 2. Derivation of the reserved-memory split

The reference ath11k (`ahb.c`/`qmi.c`) takes the BDF and HOST_DDR address from the *start* of the `q6-region` memory-region. It loads M3 into the `m3-region`, and skips `m3-dump` when it is absent. It ignores `qcom,bdf-addr`. So each proven address has to become the start of a region:

| Region | Base | Size | End | Reason |
|---|---|---|---|---|
| `q6_region` (root PD, `wcss@4b000000`) | 0x4b000000 | 20 MiB | 0x4c400000 | The same as the reference. Root `q6_fw` spans 0x4b000000..0x4c247000 (1.72 MiB headroom). |
| `q6_region_ipq5018` | 0x4c400000 | 13 MiB | 0x4d100000 | The same as the reference. Start = the proven IPQ5018 BDF. Contains both M3 images (0x4c440000.., 0x4c4a0000..). |
| `q6_region_qcn6122_1` | 0x4d100000 | **14 MiB** | 0x4df00000 | Start = the proven QCN6122 BDF; it runs up to the proven M3 dump. The reference B3000 places it at 0x4d200000 after a 1 MiB `m3_dump_ipq5018`. That would move the BDF, so it is not used. |
| `m3_dump_qcn6122_1` | 0x4df00000 | 1 MiB | 0x4e000000 | Start = the proven QCN6122 M3 dump. |

- **The 48 MiB window is tiled exactly.** There are no gaps or overlaps, all regions are `no-map`, and the reserved-memory total is unchanged (60416 KiB).
- **`m3_dump_ipq5018@4d100000` is deleted.** Today the AX23 passes no M3 dump address for IPQ5018, so dropping it keeps today's behaviour, and that address now belongs to the QCN6122 BDF.
- **The IPQ5018 `m3-region` is its own `q6-region`.** The reference board DTS does the same.

### 2.1 Variant B: the reference layout (an alternative, not the default)

All 18 wcss-sec boards in the reference tree use the reference split unchanged, with the same 01744 firmware. These include TP-Link Archer AX55 v1 and Magic RC3000 v2/v3, which use the same type-2 boot-args form as AX23. The split is 20 MiB root, 13 MiB IPQ5018, a 1 MiB IPQ5018 M3 dump at 0x4d100000, 13 MiB QCN6122 at 0x4d200000, and a 1 MiB QCN6122 M3 dump.

The same firmware therefore runs with the QCN6122 BDF at 0x4d100000 (AX23 mpd) on some boards and at 0x4d200000 (reference wcss-sec) on others. That suggests the BDF location is chosen by the host rather than fixed in firmware. This is an inference from source and board data, not a hardware result on AX23.

`0002-ax23-dts-variant-b-reference-layout.patch`, applied on top of 0001 (`make-candidate.sh … b`), produces that layout. It uses the same 48 MiB, the same reserved total, and the same IPQ5018 BDF and QCN6122 M3 dump addresses, but it moves the QCN6122 BDF.

**Variant A stays the default.** It follows Sply's direction to keep the OpenWrt firmware's proven layout and changes fewer things at once. B is the fallback if A fails at QMI memory assignment on hardware, because B has fleet evidence under the wcss-sec driver itself.

## 3. Files

- `0001-ax23-dts-wcss-sec-candidate.patch`: a unified diff against `ipq5018-archer-ax23-v2.dts` (LF blob sha256 `e7a59e65…`).
- `0002-ax23-dts-variant-b-reference-layout.patch`: variant B, applied on top of 0001.
- `make-candidate.sh <ax23-dts> <ref-tree> <outdir> [a|b]`:
  - checks the reference HEAD `13b4ecf` and the sha256 of both inputs
  - copies the reference `ipq5018-qcn6122.dtsi` verbatim as `ipq5018-qcn6122-wcss-sec.dtsi`
  - applies the patch
  - writes only into `<outdir>`
- `compile-dtb.sh`: runs `cpp -nostdinc -undef -D__DTS__` with the kernel's `dtc` and keeps the warnings.
- `check-candidate.py <cand.dts> [<baseline.dts>]`: static gates on the decompiled DTB:
  - reserved-memory overlaps, exact 48 MiB tiling, `no-map`, and total equal to the baseline
  - compatible, no `pd-N` children, boot-args equal to the baseline
  - root firmware span inside the root region
  - per radio: the rproc phandle, no stale `bdf-addr`/`m3-dump-addr`/`userpd-subsys-name`, BDF = region start equal to the proven address, BDF+256K clear of the M3 images, `m3-region` containing the right M3 image, `m3-dump`, spawn bit → UPD, interrupt names
  - the `nss0` Wi-Fi offload properties

## 4. Results (2026-12-06, research merge `2a7247a`; raw outputs kept locally)

- **Baseline:** the AX23 DTB compiles (27878 B, 7 dtc warnings).
- **Candidate:** compiles (28344 B, 6 dtc warnings, none new). `check-candidate.py` gives **PASS**.
- **Negative controls:** all fail, as intended:
  1. The unmodified baseline fails with 25 findings.
  2. Reference-exact QCN6122 at 0x4d200000 gives a gap, a total mismatch and a BDF mismatch.
  3. An overlapping 15 MiB QCN6122 region gives an overlap.
  4. UPD3 boot-args give a boot-args mismatch.
  5. An IPQ5018 `m3-region` set to the root region fails the M3 containment check.
- **Variant B:** compiles (28448 B, 6 dtc warnings) and passes `--layout=b`. The cross controls fail as intended: B checked under layout a fails, and A checked under layout b fails, each on the QCN6122 BDF and the IPQ5018 M3 dump.

## 5. What this does not establish (open gates)

1. **QSEE pre-check.** The reference calls `__qcom_scm_is_call_available(SIP PIL, 0x17)` before the power-up SMC. The SMC itself has run on this board through the mpd driver with no error. Whether this TZ answers the availability query for 0x17 is unknown. A "no" would show as `failed to power up wifi: -95`. This is not assumed and not patched around.
2. **QMI target-memory sizes.** With the reference ath11k, HOST_DDR and BDF both come from the `q6-region` start. The firmware's requested segment sizes per radio (types and sizes) have not been seen on AX23 hardware, so it is unproven that 13 MiB and 14 MiB satisfy them. The v0.8 log shows only `qmi ignore invalid mem req type 10`.
3. **Firmware names.** The root PD loads `ath11k/IPQ5018/hw1.0/q6_fw.mbn`. The AX23 ath11k-firmware package ships `.mdt`/`.bNN` only. The reference package adds `q6_fw.mbn`/`m3_fw.mbn` links. That package change is not part of this candidate.
4. **Boot-args.** Both drivers write the same SMEM 507 framing, so the cells carry over verbatim. Whether the firmware's UPD2 reset-GPIO handling also behaves the same under the wcss-sec start order (power-up before spawn) is only verifiable on hardware.
5. **No boot, no image.** Nothing here has been placed in an image or booted.
