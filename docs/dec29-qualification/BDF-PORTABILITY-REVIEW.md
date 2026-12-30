# BDF portability

The published containers match the builder's newly reported SHA-256 values.
Sply attests that the two 128 KiB payloads were sliced from his own unit's
0:ART and wrapped under two selectors each. This is an attestation of origin,
not an independently reproduced derivation or evidence of portability.

## Selection and calibration

* Patch 0015 installs the externally supplied containers as
  `IPQ5018/hw1.0/board-2.bin` and `QCN6122/hw1.0/board-2.bin`.
  The BOARD entries use bus=ahb, chip 0, board 255 and 36/96, with the
  TP-Link-Archer-AX23-v2 variant. Identical aliases are a lookup mechanism,
  not two independent calibrations. The matching IDs are not unit identifiers.
* In OpenWrt's pinned backports 7.2, ath11k/core.c
  `__ath11k_core_create_board_name` and `ath11k_core_fetch_bdf` construct
  the name and try API 2, then fallback names. qmi.c
  `ath11k_qmi_load_bdf_qmi` sends the selected BDF, then handles calibration
  separately. It checks firmware's eeprom_caldata response; otherwise it
  requests cal-<bus>-<device>.bin and falls back to the default cal file.
  ELF/REGDB and factory-test paths have different handling. The actual
  firmware response and file selected must be confirmed on each target.
* Patch 0001 adds `11-ath11k-caldata` cases reading 0x20000 bytes from
  this device's 0:ART at 0x1000 and 0x26800. The helper locates the MTD
  partition and writes the requested firmware file under /lib/firmware.
  It conditionally patches the MAC using the local label MAC. This path
  depends on the firmware request reaching hotplug and successful extraction.
  It does not prove that the firmware consumes both inputs or their precedence.

The signed EU 1.1.2 template comparison found 25/93 differing bytes. Their
meaning is undocumented. A signed firmware template can contain model or
region configuration; neither the selector nor a small difference proves
that a payload is generic, uniquely calibrated or region-neutral. Reusing
another unit's ART-derived BDF could duplicate or override local data,
depending on firmware behavior. Cross-unit and regulatory correctness remain
unverified. Do not copy another unit's calibration or change regulatory data.

Prefer investigating signed model/region templates plus each target's local
calibration if the firmware supports that split. This is a proposed architecture
for source and hardware validation, not a proven replacement. Sply reported
EU/EG/TW IPQ templates identical and CA different; the unit's selected region
and equivalent QCN behavior are unverified. Confirm the selected model/region
and local calibration consumption without sharing raw data or identifiers.

Source pin for the above ath11k review is OpenWrt
[mac80211 Makefile](https://github.com/openwrt/openwrt/blob/98b1185d039344553aaf8270d0661cfad4f0a54d/package/kernel/mac80211/Makefile),
backports-7.2.tar.zst SHA-256
`6ec76a4cb0988b5382b2fc5053610a56ada90b8ef6a5a4f2807cd433badb9454`.
The archive was verified and inspected, before OpenWrt patches. No RF
measurement or target firmware execution was performed.
