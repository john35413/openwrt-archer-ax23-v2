# SMEM item 507: does the strategy-B Q6 path need the per-user-PD table?

**Evidence level:** SOURCE REVIEWED. Nothing here has run on hardware.

**Scope:** source analysis only, done 2026-12-06 on these trees:
- **AX23 core:** OpenWrt `98b1185` plus Sply's patches. Kernel 6.18.55 sources taken after the patches are applied: `qcom_q6v5_mpd.c`, `qcom_q6v5_wcss_sec.c` with reference 0813, `mdt_loader.c`.
- **Reference:** kuncy7/openwrt-nss-edma `13b4ecf`.
- **ath11k:** as staged by `tools/stage-wifi-nss-ref-b.sh`.

## 1. What each driver writes

| | `qcom_q6v5_mpd` (AX23 v0.8, mainline 98b1185) | `qcom_q6v5_wcss_sec` + ref 0813 (strategy B) |
|---|---|---|
| when | `q6_wcss_load()` (root PD), if `boot-args` exists | root PD load, if `boot-args` exists |
| SMEM 507 size | 4096 | 4096 |
| header | `[u16 version=1][u16 cnt][cnt bytes of boot-args]` | the same |
| then | `[u16 len]`, then per user PD `{type 2, length, pid = pd_asid + 1, bootaddr, data_size}` | nothing |
| `bootaddr` / `data_size` | `rproc_get_boot_addr()` / `qcom_mdt_get_size()` of the user PD's `firmware-name` | — |

On AX23 every user PD's `firmware-name` is `ath11k/IPQ5018/hw1.0/q6_fw.mdt`, which is the root image. The table therefore describes `q6_fw` itself, once per user PD, and not the M3 images.

The mpd driver states the purpose in its own comment: the Q6 "needs user pd parameters like loadaddress and PIL size to authenticate user pd with underlying security software", and spawns the user PD only if that succeeds.

## 2. How the user-PD code reaches memory in each model
- **Root PD, both models:** `qcom_mdt_load()` loads all of `q6_fw`. It runs PAS init, so TZ authenticates the image, and with `pd_asid = 0` it applies no per-PD filter. Every user-PD segment is therefore in memory once the root PD is up.
- **mpd also, at each user-PD start:** `qcom_mdt_load_pd_seg()` reloads only that PD's **writable** segments (`QCOM_MDT_PF_ASID_MASK == asid` and `PF_W`), then sets the spawn bit. The table lets the Q6 check these reloaded segments.
- **wcss-sec plus ath11k user PDs (reference 911–916):**
  - There is no per-PD reload. The user PD starts through the spawn bit, preceded on IPQ5018 by `qcom_scm_pas_set_wifi_power_mode` (0192).
  - The M3 images are loaded by `ath11k_ahb_load_m3_firmware()` with `qcom_mdt_load_no_init()`, which has no PAS step. The mpd model also loads M3 that way (`wcss->firmware[1..]`, `qcom_mdt_load_no_init`).
  - So the M3 handling is the same in both models; only the per-PD segment reload and its table differ.

## 3. Evidence that 01744 runs without the table
- **Same firmware:** the reference ships the same firmware package source as AX23: legacy tarball `795809c7`, `WLAN.HK.2.7.0.1-01744`. The `ATH11K_LEGACY_FW_*` lines are identical in both Makefiles, and the install section differs only by the three `.mbn` links (`files-patches/0002`).
- **Same model on many boards:** in the reference, 40 device profiles select `ath11k-firmware-ipq5018-qcn6122`, and 39 DTS include its `ipq5018-qcn6122.dtsi`, which uses wcss-sec with no `pd-N` nodes. Every one of them boots 01744 without the table.
- **Hardware status:** not established by us. The reference tree is a single squashed commit (`13b4ecf`) with no Tested-by history. Its 0813 author, the IPQ5018 remoteproc maintainer, documents firmware-internal boot-arg defaults, which shows knowledge of this firmware.
- **Mainline OpenWrt `98b1185`** uses the mpd model and writes the table, so it is no evidence either way for wcss-sec.

## 4. Conclusion
- **No source change is justified now.**
  - Adding the table to wcss-sec would depart from the reference configuration that ships this exact firmware. It would also reintroduce the per-PD reload semantics that the reference intentionally dropped.
  - The table values would also have to be derived for a load path wcss-sec does not have.
- **Inference (not measured):** given §2 and §3, 01744 tolerates the absence of the table in the wcss-sec flow. The decisive test is RAM-boot step 2.
- **Discriminator on hardware:** the root PD comes up (`wcss-sec-pil` running, glink up), but a user PD never sends spawn-ack. ath11k then times out waiting for the user PD while QSEE has not failed (no `-95`). That pattern, and only that pattern, points to the table. Record it, power-cycle, and stop.
- **Contingency, design only, not implemented:** a wcss-sec variant that writes the mpd table. It would compute pid = asid + 1, plus `rproc_get_boot_addr()` and `qcom_mdt_get_size()` of `q6_fw.mdt`, for UPD1 and UPD2. It would need its own review and approval, because it changes what the Q6 is told.

## 5. Related, unchanged
Boot-args stay as they are. 0813 says the firmware's built-in UPD2 default is PCIE1, UPD 2, reset GPIO `0x12`. AX23 needs GPIO `0x1b`, which the candidate passes, `<0x2 0x4 0x2 0x1b 0x0 0x0>`, byte-identical to the stock DTB entry.
