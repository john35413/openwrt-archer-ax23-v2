# AX23/AX21 research engineering roadmap (contributor side)

This is the research track that supports Sply's maintainer `ROADMAP.md`. It does not replace it, and the release milestones there stay his. Status as of 2026-12-13.

## Done offline (no hardware claim)

| item | evidence |
|---|---|
| R1 OFF/ON artifacts: identical DTB, FIT properties and kernel code/data; only 4 rootfs entries differ | `AX23-DEC12-RELIABILITY.md` §4. The 38 kernel bytes are mapped (Sply's `vmlinux` and an independent decode agree); `compare_ramtest_fits.py --allow-kernel-relocation` |
| OFF/ON start-up asymmetries (IRQ order, pcp fraction, debug_mask) | §3, confirmed by Sply against the ramtest-3 tree; normalisation steps are in forum post 133 |
| DHCP and memory diagnostics, read-only and bounded | `ax23-dhcp-diag.sh`, `ax23-memtrace.sh` (published `60fe76e`) |
| NSS empty-buffer pool accounting; 16336 is a capacity ceiling, not an allocation | §2 (SRC) |
| `999-999-07` DMA cleanup: latent on the pinned kernel, not a runtime defect | `AX23-MIXED-CAMPAIGN.md` |
| R1 log analysis and outcome classes | `ax23_report.py r1analyze`, `AX23-R1-OUTCOME-STRATEGIES.md` |

## Next, in order

1. **R1 on AX21 v5 (Veraxis, HW).** Gate: an `r1analyze` outcome other than INCONCLUSIVE. Then follow `AX23-R1-OUTCOME-STRATEGIES.md`.
2. **Read-only `0:QSEE` hash comparison (Sply and Veraxis, HW, no writes).** Decides whether a TrustZone difference stays on the family-C hypothesis list.
3. **R1 follow-up without a rebuild:** per-flow ECM proof, the ON→OFF order control, and single-radio isolation if anything fails.
4. **R2 (Sply builds it, only after R1 is SUCCESS or PARTIAL):** mixed wired plus Wi-Fi load, reconnects, multiple clients, and a 2 h RAM soak. The parameters match R1 unless a measured condition (strategies §5.3) justifies a separate A/B pair.
5. **AX23 family C:** a UART-equipped tester for a RAM boot from reset through Q6/QMI. Until then, no NAND or bootloop reproduction on UART-less units.
6. **Persistent installation (v0.9 scope, maintainer):** `AX23-RELEASE-READINESS-MATRIX.md` part 2, only on a separately approved, recoverable device.

## Local commits awaiting review (not published)

Branch `local/dec13-consolidated`, based on the published `60fe76e`. Each commit is independently reviewable.

| group | commits (cherry-picked from) | note |
|---|---|---|
| bench and soak fixes | `4af115b`, `76c2863` | address families, incomplete runs, MemAvailable floor |
| mixed-load map | `fd94f47`, `bb061ff` | docs |
| Wi-Fi NSS verdict | `120b7f2` | removes the aggregate `ACCELERATED` verdict. Recommended first, because the release `ax23_report.py` still has it |
| DMA cleanup patch | `c514124`, `fa6c517`, plus the reachability note | optional; not for R1/R2 images |
| R1 evidence docs | `50f6fdf`, `9b72f4a`, `633ebc5`, `f684595` | docs |
| comparator tail check and relocation decode | new | closes the post-initramfs gap |
| R1 kernel mapping, DMA reachability, r1analyze, strategies, this roadmap | new | docs and host tool |

Publishing any of these needs explicit approval, commit by commit.
