# AX23 v2 offline evidence summary — 2026-12-11

Scope: the source-only branches stacked on Sply's `nss` at `6e5774c`. No image was generated and no router was accessed for this work. Raw build logs, module dumps and the hardware UART log analysis are kept locally and are available on request. They are not in this repository.

## Evidence levels

| Level | Meaning |
|---|---|
| SOURCE REVIEWED | read against the pinned sources (OpenWrt `98b1185`, Linux 6.18.55, backports 7.2, NSS reference `13b4ecf`) |
| HOST TESTED | exercised by the host test suites below, including negative controls |
| TARGET COMPILED | built for `qualcommax/ipq50xx` with GCC 14.4.0 musl in the pinned OpenWrt tree; not installed |
| HARDWARE VERIFIED | observed on a real router |

## Contributions

| Contribution | Source reviewed | Host tested | Target compiled | Hardware verified |
|---|---|---|---|---|
| Stage 4a RAM-test gates up to `d1f22f4` (the `ramtest-2` image) | yes | yes | yes (`ramtest-2`, 22/22 offline gates) | AX21 v5 only. The manual gate held ath11k back until the operator step, and the wired plane came up for M1. |
| Wi-Fi NSS activation gate, fw4/ECM ownership guard, ECM fail-closed (after `d1f22f4`) | yes | yes | kernel, backports ath11k with NSS, `nss-tools-dwmac`, firewall4 and the AX23 DTB (cached tree). 70 staged modules resolve with 0 unresolved symbols. | **no**: these are not in `ramtest-2` |
| Stage diagnostic tooling corrections (gate C strip-kmod symbol, volatile manual gate) | yes | yes | n/a (host tools) | no |
| UBI read-only Stage A exception | yes, including the Linux 6.18.55 UBI `ro_mode` paths | yes | n/a | The two read-only attachments come from Sply's AX21 v5 UART log. Stage A itself has not been run on hardware. |
| `ramtest-2` `debug_mask=0x60` workaround and pbuf gate | yes, disassembly matched to the oops | yes | n/a | The 0x61 oops was observed on AX21 v5. **0x60 is not yet run.** |
| Realtek built-in DSA variant | yes | n/a | Linux Image and modules built from a clean copy. `verify-built-artifacts.sh` passes and the profile patch reverse-applies to the built tree. | no |

Directly measured on hardware, by Sply on AX21 v5 with `ramtest-2`:
- Full-plane M1 MemAvailable is **87,036 kB**. This replaces the ~84.7 MiB projection for AX21 v5 only.
- The 92,380 kB reading followed NSS-core-only startup.
- M2 and AX23 family-C runs: none yet.

## Regression on the exact branch exports

Each run used a `git archive` export of the branch: 0 CRLF files, 0 binaries, and no `reports/` changes except this file.

| Branch tip | Suites passed | Host unittest | Stage tool under BusyBox ash | Negative controls |
|---|---|---|---|---|
| activation guard `f92dea4` | 26 of 27 (see note) | 74 OK | 14 OK | 2 of 2 fail as expected |
| diagnostics fixes `f032f6b` | 27 of 27 | 74 OK | 14 OK | 2 of 2 |
| UBI read-only `4c8b31a` | 27 of 27 | 98 OK | 38 OK | 2 of 2 |
| `ramtest-2` 0x60 / pbuf `f7cf086` | 27 of 27 | 101 OK, 0 skipped | 41 OK | 2 of 2 |
| Realtek variant `52408be` | own checks 4 of 4 | 41 OK (upstream suite) | n/a | n/a |

Note: on `f92dea4`, `ramtest-safety` fails gate C against the stripped staged ATH_DEBUG `ath11k.ko`. OpenWrt's kmod strip localizes `__ath11k_dbg`. This is the false failure that the diagnostics branch fixes, and the same suite passes against the unstripped module.

The fw4 ownership tests run against the exact pinned `fw4`, recovered from the hash-verified firewall4 archive: 12 of 12 pass.

## Known gaps

- Wi-Fi NSS activation, the QSEE/SCM pre-check, Q6 ownership, M2 and memory safety with both radios are not verified on hardware.
- The family-C bootloop is unconfirmed. The Realtek variant is a configuration discriminator, not a fix.
- The fw4 guard covers supported fw4 lifecycle operations only. Direct `nft` and out-of-band firewall scripts can bypass it.
- `board-2.bin` is not shipped. Per-unit calibration is read at boot from the unit's own `0:ART`.
- `target/linux/qualcommax/image/ipq50xx-ax23v2-snippet.mk` has no `eol=lf` rule. A Windows `autocrlf` checkout copies CRLF into the prepared `ipq50xx.mk`. The resolved `.config` package selection was unaffected; prepare from an LF checkout or archive.
