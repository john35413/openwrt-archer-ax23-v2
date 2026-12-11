# AX23 v2 family-C 17–20 s reset loop: evidence-ranked hypotheses (update after Run #3)

**The incident:** Sply's own AX23 v2 (RTL8367S family C) running `v0.8.1-alpha1` from NAND with Keep settings. It reached preinit and squashfs, then reset every ~17–20 s for about five cycles before LAN came up. Stock TP-Link recovery restored v0.8-1-beta.

**What exists:** the maintainer's narrative, the alpha1-vs-beta Kconfig and package diffs, and the stock QSEE and APPSBL hashes.

**What does not exist:** no UART, no pstore, no reset-reason register reading, and no exact failed `.config`.

**What Run #3 adds:** evidence for **AX21 v5 family D** only, with the switch, QSEE and AP variables all different from the incident.

No hypothesis below is confirmed. The Realtek built-in variant (`pub/ax23-realtek-builtin-variant`, `52408be`) is a discriminator build, **not** a fix.

| Rank | Hypothesis | Supporting | Contradicting | Missing | Smallest safe discriminating test |
|---|---|---|---|---|---|
| 1 | **Reset source unknown** (panic, HW watchdog, TZ/QSEE fatal, remoteproc-induced reset, PMIC) | 17–20 s is far earlier than any userspace watchdog timeout; a hard reset leaves no flash log | — | any trace of the reset itself | AX23 family-C **UART from U-Boot through the reset**, RAM boot of ramtest-2 with **no** NSS start and **no** ath11k. If it resets, the cause lies below NSS and Wi-Fi. |
| 2 | **Realtek module vs built-in / probe ordering** (`RTL8365MB=m`, `REALTEK_SMI=y` in alpha1; built-in and no SMI in beta) | the exact Kconfig delta between failing and working images; the module autoloads at priority 42 and `99-nss-topology` waits for a bound `rtl8365mb-mdio` | Sply reports the Realtek/DSA *source* is byte-identical beta→alpha1, and SMI does not match the MDIO node; Run #3 (module, family D) builds the DSA tree at 3.28 s without trouble | family-C probe log under the module build | Same AX23 RAM boot: does `found an RTL8367S…` (family-C ID) appear and does `DSA: tree 0 setup` complete? If the module path fails only on family C, compare against the `52408be` built-in variant on the same unit. |
| 3 | **Switch takeover / tag_8021q on family C** (`switch_to_8021q` near 16.3 s) | timing sits right before the reset; the `rtl8367s-nss` fabric path is family-D specific; Run #3 shows `tag_8021q … -ENOENT` teardown noise on family D | Run #3: takeover and VLAN nodes are fine on family D | family-C takeover log | Stage 4a on AX23: profile A only (manual `nss start` plus `network restart`) with UART attached, **after** test 1 passes. A reset here localizes it to the wired takeover. |
| 4 | **Q6 / QSEE secure-PIL on AX23's TZ** | Q6 start falls in the ~17 s window in alpha1; AX23 QSEE hash `bf455c3a…` is not shown identical to AX21's | Run #3: secure PIL up in 113 ms, no `-95`, on AX21 QSEE | AX23 QSEE behaviour; any SCM return code | After test 3: profile B steps on AX23 (`modprobe ath11k`, 0x60, `ath11k_ahb`). Watch for `-95`, a remoteproc fatal, or a silent reset within about 1 s of `powering up q6wcss`. |
| 5 | **Preserved wireless config / AP autostart** | alpha1 Keep settings brought both APs up; Veraxis's runs had APs off | none direct | any AP-start trace on AX23 | AP-only runbook on AX21 first (cheap, safe). Then on AX23, only after tests 1–4 pass: manual `wifi up`, one band at a time. |
| 6 | **Implicit early `wifi_load 0` from the NSS service** | source-confirmed in the old `nss.init`/`nss-dwmac.init` fallbacks; fixed by the guard branches (manual gate, armed refusal) | not shown to reset anything | — | Covered by tests 3 and 4. The Stage 4a image already suppresses it. |
| 7 | **Memory pressure** | a 256 MiB unit, NSS plus Wi-Fi | Run #3 on the same RAM size: M1 85,952 / M2 56,084 kB with ~27 MiB initramfs overhead; a NAND image has more headroom; OOM would log before a reset | AX23 meminfo before the reset | Profile A/B snapshots on AX23 (M1, M2, buddyinfo) |
| 8 | **NSS takeover timing vs netifd** | `deferring NSS core probe until a port is armed` shows the ordering depends on netifd | Run #3 fine on family D | family-C timing | Test 3 with timestamps |
| 9 | **Hardware/unit-specific** (DRAM, power, PMIC) | only one failing unit | beta runs stable on the same unit | a second family-C unit | A second family-C tester, same image |

## Order of tests (each needs an owner-authorized AX23 family-C UART tester; RAM-only)

1. ramtest-2 boot with no NSS and no ath11k: `ramboot-check early` and stage-capture A; idle for 5 minutes. **This separates the kernel/bootloader/switch level from everything else.**
2. Profile A: wired takeover.
3. Profile B: Q6 and ath11k with `debug_mask` 0x60.
4. AP-only, one band at a time.
5. Only if 1–4 all pass: compare `52408be`'s built-in Realtek build. The A/B changes one variable: the same tests on the same unit.

No NAND flashing is involved. No crash is provoked. Each step ends with a power cycle. Without a family-C UART tester, the reset cause stays unresolved.
