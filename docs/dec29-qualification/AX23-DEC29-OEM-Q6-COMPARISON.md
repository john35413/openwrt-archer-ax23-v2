# OEM and OpenWrt Q6 comparison

The [official EU download](https://www.tp-link.com/de/support/download/archer-ax23/v2/) for 1.1.2 Build 20250814 was inspected locally. ZIP SHA-256 `235ec25b2f160a37723c7a3d2a4e81c6a922ca0f59319df4531f7bc25e6abe1e`, signed image SHA-256 `e192b66448e501f1a95ee420c1ef8e20cab0022ddd2d73a76521fec01c2a429a`. The existing verifier reported RSA-2048 PSS valid before unpacking. The selected FDT model is IPQ5018/AP-MP02.1. The metadata is recorded in `oem-dtb-metadata.log`; no OEM payload is included. This agrees with [Sply's source reference](https://github.com/Sply-Dev/openwrt-archer-ax23-v2/blob/5fdc43e29e36ededd9946d8cbb85581cf81c6141/docs/STOCK-Q6-RESERVED-MEMORY.md). Stock uses 32-bit QSDK 11.4 and Linux 4.4.60. OpenWrt uses a different arm64 kernel and remoteproc implementation.

| Item | OEM reference | Test2 / OpenWrt | Interpretation and confidence |
|---|---|---|---|
| Root PD | qcom,ipq5018-wcss-pil; stock vendor Q6 | wcss-sec-pil, firmware via remoteproc | Different driver bindings. Source supported, boot unverified. |
| Q6 span | 0x4b000000 + 42 MiB | 0x4b000000 + 48 MiB, split nodes | Port allocates 20+13+14+1 MiB. No proof that stock sizes are safe here. |
| Internal data | 0x4c000000 + 11 MiB | 0x4c400000 + 13 MiB | Different layout and dump handling. Preserve port allocation. |
| QCN6122 data | 0x4cc00000 + 13 MiB | 0x4d100000 + 14 MiB | Different layout, plus 1 MiB M3 dump at 0x4df00000. |
| TrustZone | 0x4ac00000 + 4 MiB | 0x4ac00000 + 2 MiB | Linux reservations differ. Secure firmware ownership cannot be inferred from Linux alone. |
| NSS | 0x40000000 + 8 MiB | same no-map reservation | Matching address does not prove ABI or runtime compatibility. |
| Memory mode | both radios 2 | both radios 2 | Compiled DTB checked. |
| Board IDs | IPQ 0x24, QCN 0x60 | variant TP-Link-Archer-AX23-v2; runtime lookup depends on firmware and OTP | BDF selection is separate from per-unit ART calibration. |
| Switch | vendor SSDK | rtl8365mb built-in, 802.1Q tagger | Family C/D detection needs real hardware. |
| NAND | vendor partitions and boot policy | 16 partition nodes, A/B upgrade scripts | Layout and bootloader behavior need physical recovery evidence. |

The v1 boot-args format is PCIe index, length, user-PD ID, reset GPIO, then two reserved bytes. The stock groups are `1 4 3 15 0 0` and `2 4 2 27 0 0`. The second group maps to QCN6122, PCIe1, GPIO27. The internal radio is not described by either group. UPD3 being unused is an inference. The first word is not an ASID.

The pinned NSS reference patch `target/linux/qualcommax/patches-6.18/0813-remoteproc-qcom_q6v5_wcss_sec-support-passing-v1-boo.patch` defines the v1 fields and copies the DT words as bytes into SMEM item 507. Firmware interprets them. The compiled test2 DTB has `boot-args = <2 4 2 27 0 0>`. The root-PD property is not a direct list of `qca,asid` node values.

The [Sply correction](https://github.com/Sply-Dev/openwrt-archer-ax23-v2/issues/10#issuecomment-8150095979), PRs [11](https://github.com/Sply-Dev/openwrt-archer-ax23-v2/pull/11) and [12](https://github.com/Sply-Dev/openwrt-archer-ax23-v2/pull/12) are documentation evidence. No memory-map change is justified from them alone.

## Board data and calibration

The official EU 1.1.2 image passed the existing RSA verification tool. Its mp02.1 DTB and board templates were inspected locally. Both packaged board-2 containers have the expected scoped AX23 keys, but the selected 131072-byte payloads differ from the signed OEM templates by 25 bytes for IPQ5018 and 93 bytes for QCN6122. The origin of those differences is unverified. They may reflect per-unit data, but the release alone cannot establish that. The build-input hashes or derivation are needed before certifying the packaged board-data provenance.

The installed firmware hotplug script requests `caldata_extract "0:ART" 0x1000 0x20000` and `caldata_extract "0:ART" 0x26800 0x20000`. The caldata helper locates the named MTD partition and reads the device's own data into the requested firmware path. The board-2 container and runtime calibration are distinct inputs. Do not copy another unit's ART or assume the container replaces it. See board-provenance.log and calibration-inspection.log for the inspected evidence.
