# Qualification after maintainer clarification

| Gate | Decision | Evidence or remaining prerequisite |
|---|---|---|
| Published artifact provenance | CONDITIONAL | Test2 hash and board containers verified; ART origin attested, independent derivation unverified. |
| Kernel and PAGE_POOL/RELAY | Existing source/artifact review | No new kernel build or runtime proof; prior limitations remain. |
| Early module loading | Source/artifact reviewed | Effective restored settings and actual boot still require verification. |
| Watchdog software | HOST TESTED | Corrected local source passed 12 isolated ARP cases. Published test2 lacks the correction. |
| Physical watchdog rollback | UNVERIFIED | No physical rollback test on this unit. |
| Family-C wired NAND | HOLD | Mandatory slot, recovery, effective radio isolation and owner authorization gates in the checklist. |
| Family-C host Wi-Fi | HOLD | Local calibration consumption and region/cross-unit suitability unverified. |
| Family-C Wi-Fi NSS | NO-GO | No qualifying hardware evidence. |
| Public release | NO-GO | Boot, recovery, radio and stability qualification outstanding. |

The clarification resolves the claimed origin of the board payloads through
maintainer attestation, without establishing reproducible derivation or
cross-device safety. The 25/93 byte differences alone imply no defect.
For a strictly wired-only test, RF provenance can remain a documented
limitation only if radio initialization is demonstrably prevented and
all mandatory recovery gates pass.

The OEM Q6 comparison describes a different QSDK memory layout. It supports
retaining the existing OpenWrt reservations pending evidence. No memory
or firmware changes were made. Performance remains unmeasured.
