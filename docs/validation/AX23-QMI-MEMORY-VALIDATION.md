# QMI memory requests vs Candidate A: independent verification

**Inputs:**
- the Run #3 UART log (AX21 v5, ramtest-2);
- the compiled Candidate A DTS `refb-candidate.dts`, the same device tree as the FIT `fdt-1` used in Run #3; a minimal copy of its reserved-memory and wifi nodes is in `tests/host/fixtures/validation/candidate-a-reserved.dts`;
- the pinned backports-7.2 ath11k source (`qmi.c`, `ahb.c`, `core.c`) from the validated build tree.

The check is automated: `python3 tools/validation/ax23_report.py qmi LOG DTS` reports `failures=0` on Run #3, and six negative controls fail as required (`tests/host/test_ax23_validation.py`).

## Reserved memory (Candidate A, all `no-map`)

| Node | Start | End (incl.) | Size | Used by |
|---|---|---|---|---|
| `memory@40000000` | 0x40000000 | 0x407fffff | 8 MiB | NSS core DDR (log: "NSS core 0 DDR from 40000000 to 40800000") |
| `smem@4ab00000` | 0x4ab00000 | 0x4abfffff | 1 MiB | SMEM |
| `tz@4ac00000` | 0x4ac00000 | 0x4adfffff | 2 MiB | TrustZone |
| `wcss@4b000000` | 0x4b000000 | 0x4c3fffff | 20 MiB | `remoteproc@cd00000` (Q6 firmware image) |
| `q6-region-ipq5018@4c400000` | 0x4c400000 | 0x4d0fffff | 13 MiB | IPQ5018 `q6-region` **and** both radios' `m3-region` |
| `q6-region-qcn6122-1@4d100000` | 0x4d100000 | 0x4defffff | 14 MiB | QCN6122 `q6-region` |
| `m3-dump-qcn6122-1@4df00000` | 0x4df00000 | 0x4dffffff | 1 MiB | QCN6122 `m3-dump` |

- The last four regions run from 0x4b000000 to 0x4dffffff, a contiguous 48 MiB with no gaps and no overlaps.
- They end below the 0x4fe60000 SWIOTLB window and the 0x4fffffff DRAM end.
- The kernel log confirms each range in its `OF: reserved mem:` lines.
- All starts are 1 MiB-aligned.

## Pinned driver semantics

| Type | Name | `ath11k_qmi_assign_target_mem_chunk` behaviour |
|---|---|---|
| 1 | HOST_DDR | Uses reserved region index 0; fails if it is too small. **Not requested here.** |
| 2 | BDF_MEM | Uses the `q6-region` start if the request ≤ region size, else the `hw_params.bdf_addr` fallback (IPQ5018 0x4BA00000, QCN6122 0x4D200000). The host also writes the BDF there: `load_file_target_mem` with `fixed_bdf_addr=true` ioremaps the same `q6-region` start. |
| 3 | M3_DUMP | Uses `m3-dump` if present and large enough. **If absent, the segment is silently skipped** (`idx` is not advanced). No error is returned. |
| 4 | CALDB | Not requested here; `coldboot_cal` is off for both. |
| other | — | `ath11k_warn("qmi ignore invalid mem req type %d")`; skipped. |

## Per-request verification

| Radio | Type | Size (log) | Placed at | Region | Contained | Offset | Alignment | Result |
|---|---|---|---|---|---|---|---|---|
| IPQ5018 | 2 | 262,144 | 0x4c400000–0x4c43ffff | q6-region-ipq5018 | yes | 0 | 1 MiB | allocated |
| IPQ5018 | 3 | 1,048,576 | — | none named `m3-dump` on `&wifi` | — | — | — | **intentionally omitted** |
| QCN6122 | 2 | 262,144 | 0x4d100000–0x4d13ffff | q6-region-qcn6122-1 | yes | 0 | 1 MiB | allocated |
| QCN6122 | 3 | 1,048,576 | 0x4df00000–0x4dffffff | m3-dump-qcn6122-1 (exactly 1 MiB) | yes | 0 | 1 MiB | allocated |
| QCN6122 | 10 | 8,192 | — | — | — | — | — | **ignored by the driver** |

The response count matched the allocations. `mem_seg[0]` for IPQ5018, and `mem_seg[0..1]` for QCN6122. The firmware answered with `memory ready` immediately (`delayed 0`) for both radios.

The BDF and calibration were written to the start of the type-2 segment. Board data is ≤256 KiB, with calibration at the +128 KiB `cal_offset` inside the same 256 KiB segment. So the region the firmware was told about and the region the host wrote are the same.

## Questions

**Why is type 10 ignored?** The pinned driver knows types 1, 2, 3, 4 and 9 (PAGEABLE, defined but not handled). Everything else takes the `default:` warning branch. Type 10 is a newer firmware memory class that this driver does not understand. The firmware tolerated the omission and completed init, WMI and HTC in Run #3. The functional consequence of not providing it is unknown: Qualcomm does not document type 10 publicly. It did not block bring-up, AP mode was not exercised, and it is listed as UNRESOLVED for the AP and Wi-Fi NSS runs.

**Why did the IPQ5018 M3 omission not prevent initialization?** The M3 firmware itself is not loaded through type 3. `ath11k_ahb_load_m3_firmware()` loads `m3_fw.mdt` into the `m3-region` before QMI, once per hardware revision, and the QMI `m3 info req` then carries no address. Type 3 is the M3 **crash-dump** buffer. The driver skips it when the DT has no `m3-dump` region, the firmware accepts a response without it, and `m3 info req`, `firmware init done` and WMI all completed.

**Is crash-dump functionality affected?**
- **IPQ5018:** yes. Its M3 crash-dump buffer has no host reservation. If the IPQ5018 M3 crashes, its dump cannot be collected through this segment. This is optional diagnostics, not a datapath function.
- **QCN6122:** has its 1 MiB dump region.

Recovery behaviour after a crash was not tested and is deliberately not provoked by the toolkit.

**Does the firmware behave differently with Wi-Fi NSS enabled?** Not from this run. In the pinned source:
- `nss_offload` does not feed into the QMI host-capability message or the memory assignment;
- the firmware memory mode comes from the DT (`qcom,ath11k-fw-memory-mode = <2>`), and `nss_offload` changes only the host interrupt and ring ownership (`ahb.c`) and the vdev/datapath setup (`mac.c`).

The requested segments are therefore *expected* to be the same with `nss_offload=1`, but this is unverified. The Wi-Fi NSS run must record the QMI lines again (debug_mask 0x60) and run `ax23_report.py qmi` on that log. Any new type or size is a stop-and-review item.

**One shared-region observation.**
- Both radios' DT `m3-region` points to `q6-region-ipq5018`. The M3 MDT segments load at their own physical addresses inside that 13 MiB region, which also holds the IPQ5018 type-2 segment at offset 0.
- No overlap was reported, and both M3 loads succeeded. The overlap check uses only addresses printed in the log, and the M3 segment addresses are not printed at `debug_mask=0x60`.
- Classification: **benign as observed, layout-dependent**. This matches the long-standing Candidate A design and is not changed here.

## Conclusion

- **On AX21 v5:** Candidate A satisfied every request the pinned driver handles. Every allocated segment lies wholly inside its named reservation with 1 MiB alignment, and no reserved regions overlap.
- **Two requests were not allocated, by design:**
  - IPQ5018 type 3, the optional crash-dump buffer;
  - QCN6122 type 10, unknown to the driver.
- **DTS:** no change is justified by this evidence, and none was made.
- **AX23 family C:** none of this proves that AX23 family C produces the same requests or boots its Q6 the same way. The family-C UART run must capture the same lines.
