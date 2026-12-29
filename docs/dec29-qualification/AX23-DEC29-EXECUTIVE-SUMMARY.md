# AX23 qualification, 29 December

## Decision

The published test2 file matches the release SHA-256 and passes the original packaged-image checker with independently staged OpenWrt scripts. The strengthened local checker additionally requires independently trusted board-container hashes, which are unavailable. This establishes package consistency, not a successful boot. Family C wired-only NAND testing remains **conditional**. No new firmware was built or installed.

| Gate | Decision | Evidence / condition |
|---|---|---|
| Published artifact provenance | GO | Release digest and local SHA-256 agree. This is GitHub release provenance, not a reproducible binary build. |
| Packaged board-data provenance | INCOMPLETE | Both scoped containers are structurally valid but their selected payloads differ from the signed OEM template. The build-input origin is not independently established. |
| Kernel configuration integrity | INCOMPLETE | DTB and modules checked; no embedded kernel config, vmlinux or build-time Module.symvers available. |
| PAGE_POOL / RELAY | GO for observed package needs | Kernel symbol-name evidence and actual module imports support the change. See the page-pool report for limits. |
| Early module loading | GO for packaged defaults | Checker found no autoload chain into NSS or early ath11k. Preserved settings and runtime events remain separate risks. |
| Watchdog software | GO for supervised test policy | Packaged scripts pass stub and isolated network-namespace cases. Client check is test-only. |
| Real hardware rollback | UNVERIFIED | Userspace tests do not establish bootloader or physical rollback. |
| Family C wired-only NAND | CONDITIONAL GO | Owner decision after verifying recovery, exact hardware and a fresh LAN client. Early failures remain uncovered. |
| Family C host Wi-Fi | INCOMPLETE | Test2 is a wired-only first test with automatic radio loading disabled. Establish trusted board inputs and qualify host radios separately. |
| Family C volatile / persistent Wi-Fi NSS | NO-GO | No qualifying family C evidence. |
| Public release | NO-GO | Boot, rollback and production watchdog policy remain unqualified. |

## Changes and evidence

Upstream main is `5fdc43e29e36ededd9946d8cbb85581cf81c6141`, documentation additions after the NAND branch. The published test2 source is `bc770922f587a6c5eb0005b889a021e4db58c105`. The local qualification branch adds checker fixes and a separately tested watchdog freshness correction. It does not change firmware defaults or the published image.

The final host suite ran 315 tests with the pinned firewall4 input and complete Git object history, with zero skips. Published-image NSS boot tests passed 11/11 and watchdog tests 8/8. The original test2 checker exited 0 with staged scripts and the independently recorded test1 AHB module digest. The strengthened checker requires trusted board inputs and reports INCOMPLETE without them. The final suite result is in host-suite-final.log.

Local source commits `e760850cae9bd112cf7c8c9cd093cec2faea2402` and `ba5cf1717df17642a627ee097cb2aea13036ae84` fix first-boot failure handling and require independent board-container expectations. The separate watchdog correction spans `b90879e603c9ace11878359cda11441ee1950fc3`, `a9e592601bbd022cfbe319dad53377017759351c` and its fixture correction `03e5506724597068cf8f64677337376f4517a4d8`. It changes only the opt-in LAN-client check in the local source.

Graphify 0.9.127 was reused and refreshed locally in code-only mode under `graphify-index/dec29-nand/graphify-out/`. Patch and DTB conclusions were checked directly. No graph was uploaded.

The greatest remaining value is a supervised family-C wired-only boot with recovery available, then a separate host-Wi-Fi check. Actual early boot and rollback require hardware. Do not enable family-C Wi-Fi NSS or treat a watchdog-confirmed boot as proof of all forwarding paths.
