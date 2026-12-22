# AX23 v2: production hardening pass (22-23 December 2026)

Branch `research/dec22-production-hardening`, on top of `7e87644`. A separate commit for the steering harness is on `research/dec22-steering-n2h` (`c8a192e`, on top of `2338ccb`). Nothing was flashed, booted or built. No firmware image contains these changes.

Labels: **SOURCE** read in source; **ARTIFACT** read from a packaged image; **HOST** host test; **HARDWARE** measured on a device by a tester; **HYPOTHESIS**; **BLOCKED**. Family C is AX23 v2 (RTL8367S), family D is AX21 v5 (RTL8367S-VB). Results do not transfer between them.

## 1. Result

- Four defects in the boot and diagnostic scripts are fixed, each with a test that fails on the old code.
- The slow 5 GHz download with wired NSS has a measured symptom: the firmware drops packets because the CPU does not empty its queue. The cause inside the host path is not known yet. Section 3 has the runs that would find it.
- No performance gain is claimed. There is no new hardware measurement.
- The first family C flash is still **PENDING INDEPENDENT REVIEW**. Sply's branch and image are not published (checked 23 December).

## 2. Changes

| Commit | Kind | Change | Proof |
|---|---|---|---|
| `8ba5866` | correctness | `nss-dwmac-up` ended without a message when the glue refused the port mask or `qca-nss-vlan` was missing. ECM and deferred Wi-Fi then never loaded | 4 new tests failed on the old scripts |
| `8b83cc7` | safety | The reset-loop guard from `03b1e9e` counted service restarts as boots, and a restart stopped the timer that clears the count. It now counts boots, and a clean shutdown clears it | 2 new tests |
| `8ad9205` | correctness | After the documented `nss.general.enabled=0`, packet steering and flow offloading stay off, because the script that sets them runs only on the first boot after a flash. The service now logs this and prints the commands. It does not edit the configuration | new test fails on the old init |
| `23291f1` | diagnostics | `nss-status` shows packets dropped on the host queues (`n2h_drops` in JSON, one text line when not zero) | 3 checks fail on the old script |
| `d305102` | tooling | `nss-status.test.sh` can run from this repository with `PPE_GLUE_SRC` | first complete run |
| `c21d1be` | tooling | `ax23_report.py compare` applies the 15 December thresholds. The client stores one-second receiver goodput. New conditions: WAN to router, LAN to LAN, 64 byte UDP | tests, plus loopback runs with real iperf3 3.18 |
| `c8a192e` | tooling | The steering A/B harness samples the host-queue drops and counts them in its verdict | fails on the old tool in 3 shells |

`8b83cc7` corrects a defect in our own published proposal `03b1e9e`. Take both or neither.

The iperf3 server must run as `iperf3 -s -J`. Without `-J` it returns no per-second data for uploads. The client warns, and `compare` answers INCONCLUSIVE.

## 3. Host Wi-Fi download with wired NSS

Reported rates (HARDWARE):

| Path | Family | Rate |
|---|---|---|
| WAN to 5 GHz, wired NSS image | C | 120-160 Mbit/s |
| Router itself to 5 GHz client, same image | C | 412 average, 460 peak |
| 5 GHz, non-NSS image, steering 2, flow offloading 1 | C | 410-470 Mbit/s |

Counters from the 15 December captures (HARDWARE, family D, wired NSS armed, Wi-Fi on the host, one client):

| Run | Host-queue drops | Share of WAN RX | Softirq seconds CPU0 / CPU1 |
|---|---|---|---|
| 5 GHz 1 | 1,778 | 1.15 % | 14.7 / 18.0 |
| 5 GHz 2 | 4,047 | 2.50 % | 15.5 / 14.9 |
| 5 GHz 3 | 2,321 | 1.44 % | 15.9 / 16.3 |
| 2.4 GHz 1 | 2,353 | 1.43 % | 4.7 / 29.3 |
| 2.4 GHz 2 | 0 | 0 % | 1.6 / 23.5 |
| 2.4 GHz 3 | 248 | 0.16 % | 2.0 / 26.5 |
| Six runs with Wi-Fi NSS on | 0 | 0 % | 0-2 per CPU |

What follows:

- The firmware drops these packets before Linux sees them. `softnet_stat` cannot show them.
- Both CPUs carry load in the 5 GHz runs. Moving work to CPU1 is therefore not a certain gain.
- Host Wi-Fi transmit alone is not the limit: the router's own TCP download to a 5 GHz client is more than twice as fast as the forwarded one (family C, HARDWARE).
- Which part is expensive is a **HYPOTHESIS**: the queue receive path, ECM's work on flows that it cannot accelerate, or transmit of forwarded packets.

Isolation runs. Each is reversible, volatile and changes one thing. Three repeats each, interleaved with the baseline, with `ax23-steer-ab.sh` sampling:

| Order | Run | Decides |
|---|---|---|
| 1 | WAN to an iperf3 server on the router (`wan-to-router-tcp4`) | drops here mean the queue receive path is at fault, not Wi-Fi |
| 2 | WAN to 5 GHz with the ECM front end stopped | a clear gain means ECM's per-packet work matters |
| 3 | WAN to wired with ECM stopped | cost of host forwarding without Wi-Fi |
| 4 | Plans R1 and R2: receive steering of `wan`, then `eth0`, to CPU1 | whether a second CPU helps |
| 5 | GRO off on `eth0` | whether segmentation matters |

Do not raise `n2h_queue_limit_core0`. A longer queue hides the drops and adds delay while the CPU stays too slow.

## 4. Three profiles

None is a new default. A and B already exist in the image. C needs a package that the AX23 image does not contain.

| Profile | Settings | Why | Conflicts | Benchmark |
|---|---|---|---|---|
| **A. Wired throughput** (current default) | `nss.general.enabled=1`, `packet_steering=0`, `flow_offloading=0`, `wifi_offload=0` | Wired flows bypass the CPU. 490-500 Mbit/s on a 500 Mbit/s line (C), 936-964 (D), HARDWARE | Wi-Fi to WAN is slow (section 3). No CAKE on accelerated flows | `lan-to-wan-*`, `wan-to-lan-*` |
| **B. Wi-Fi first** | `nss.general.enabled=0`, `packet_steering=2`, `flow_offloading=1`, reboot | The non-NSS image reached 410-470 Mbit/s on 5 GHz (C, HARDWARE). That this image gives the same in host mode is a HYPOTHESIS | Wired traffic uses the CPU. Set both options to 0 before NSS is enabled again | `5g-wan-*`, `2g-wan-*`, `compare` against A |
| **C. Low latency** | A plus `sqm-scripts-nss` on `wan`, download and upload at about 90 % of the measured line, `nssqos` marks for games and calls only | The firmware shaper keeps the queue short without CPU load. About 3 ms under load on another IPQ5018 board | HYPOTHESIS here: its author states that 256 MB boards were not tried. It also reserves a 1 MB pool. It does not shape traffic from the router itself | loaded RTT p95 against A, goodput loss, `MemAvailable`, `n2h_drops` |

For a gaming client on Wi-Fi today, B is the first one to test. It avoids the path that drops packets.

## 5. Memory budget

| Item | kB | Source |
|---|---|---|
| Physical RAM | 262,144 | board |
| WCSS and NSS reserved memory | 49,152 + 8,192 | SOURCE, device tree |
| Linux `MemTotal`, RAM-test image | 182,176 | HARDWARE, family D |
| Other reservations and kernel, by subtraction | 22,624 | derived |
| `MemAvailable`, wired NSS and host Wi-Fi, 12 snapshots | 30,856-38,280 | HARDWARE, family D |
| `MemAvailable`, Wi-Fi NSS, 12 snapshots | 52,832-58,560 | HARDWARE, family D |
| Slab, both modes | 23,940-25,556 | HARDWARE, family D |
| Gates | M1 37,888, M2 16,384 | project |

- Host Wi-Fi leaves about 20 MB less than Wi-Fi NSS on that image. The RAM image also keeps its root file system in memory, so a NAND image will differ.
- The snapshots are before and after load. The minimum during load is unknown.
- OCM allocation failures: they rise in 5 GHz downloads, but the reported speed dips also occurred in a 2.4 GHz run with none. No capture has both time series, so a link to real loss is a HYPOTHESIS. No pool or ring size is changed. Ring costs are in `AX23-DEC15-RING-MEMORY-TRADEOFFS.md`.

## 6. Other areas reviewed

- **No defect found:** both glue drivers, `functions.sh`, `nss-wifi-experiment`, `nssqos`, `nss-irq-affinity`, `ax23-radio`, the LuCI NSS pages and their access list (SOURCE). `nss-wedge-watch` needs `qca-ppe-nss` and exits at once on this board.
- **Switch, PAUSE and WAN discards:** no new evidence. Still a HYPOTHESIS, first experiment in the 22 December report, section 6.
- **Boot and recovery:** the dependency table and limits of 22 December stand. A script cannot protect against a panic before START=19, a damaged boot environment or an unwritable overlay. HTTP recovery installs stock firmware and is not a general rollback.
- **NAND checker:** no new control added. It already rejects 27 spoiled variants, and the missing piece is the real file.
- **Optional network layer (design only):** keep it off the NSS and boot path. Collect channel load, retries and roaming events from each access point by read-only polling on the Raspberry Pi, and only advise. 802.11r needs the same mobility domain and key set-up on both devices. The image has `wpad-basic-mbedtls`; check that 802.11k and 802.11v are built in before planning on them. The Xiaomi 4A is a routed repeater whose limit is its shared-radio uplink (HARDWARE, 18 December), so fast roaming would not raise its speed. A cable or a separate uplink radio would.

## 7. Tests

Clean clone of `8ad9205`, Debian WSL: 36 test files pass. Main counts: boot paths 17 (dash and BusyBox ash), `nss-status` 83, `nss-wifi-experiment` 100, pbuf 52 in each shell, stage capture 49, validation tools 42, NAND checker 6. Steering harness, on its own branch: 19 and 4.

- **fw4 guard**, skipped until now: 30 pass with `AX23_FW4_SOURCE` set to the pinned source.
- **`fw-mbn-links` (8) and `switch-pkg-staging` (9)** pass with the pinned reference and firmware Makefile.
- **BLOCKED: `ramtest-config`, `ramtest-safety`.** They need a complete OpenWrt build tree. Ours was deleted to free disk space, and drive C is at the 40 GB limit for new builds.

These tests prove script and tool behaviour against stubs. They do not prove module loading, radio behaviour, speed or recovery on a router.

## 8. Gates

Failure in any gate: oops, panic, reset, lost management access, or memory below its limit. Stop at once, keep the logs, do not go on to the next gate. Details for the flash itself: 22 December report, section 7.

| Gate | Evidence and acceptance | Before starting | Risk that remains | Status |
|---|---|---|---|---|
| 1. Source | published branch, reviewed diff, section 7 tests pass | – | tests use stubs | ours **PASS** except two BLOCKED tests; Sply's **BLOCKED** |
| 2. Offline artifact | `check_nand_image.py` exit 0 on the exact file | gate 1 | says nothing about booting | **BLOCKED**, no file |
| 3. Family C, wired only | stages A and D, warm boot, power cycle, no ath11k | gates 1-2, stock image and HTTP recovery at hand | reset loop, no console | **PENDING INDEPENDENT REVIEW** |
| 4. Family C, host Wi-Fi | two radios, clean Q6 log, M1 and M2 | gate 3 | suspected cause of the alpha1 reset | **NO-GO** until 3 |
| 5. Family C, volatile Wi-Fi NSS | every script gate and `verify` | gate 4, preferably a console | never run on C | **NO-GO** |
| 6. Performance | `compare` says GO in three paired runs; objective of 800 Mbit/s median on 5 GHz | gate 3 for wired, 4 or 5 for Wi-Fi | one client | **NO-GO**, no data |
| 7. Endurance | 30 min load, 10 min idle, then 24 h; memory within 5 % | gate 6 | slow leaks | **NO-GO** |
| 8. Recovery | 10 warm and 10 cold boots, upgrade and rollback | gate 3, tested way back to both slots | interrupted environment write | **NO-GO** |
| 9. Persistent Wi-Fi NSS | 7 days without help, loop guard proven on hardware | gates 5-8, console | a panic repeats each boot | **NO-GO** |
| 10. Public release | gates 1-8 on two units of each family, second reproducible build | no open High finding | – | **NO-GO** |

## 9. Hardware runbook, after gate 3

1. Record image hash, family and `nss-status -j`. Start `iperf3 -s -J` on a wired WAN-side computer.
2. Measure the wired ceiling: `ax23-bench.py run --variant A --conditions lan-to-wan-tcp1,wan-to-lan-tcp4`. This is `C`.
3. After gate 4, run `5g-wan-down` and `wan-to-router-tcp4`, three repeats, 60 s each. Read `n2h_drops` before and after each.
4. Run section 3 in order. Stop when one run explains the loss.
5. Test profile B on a separate boot. Judge with `ax23_report.py compare DIR A B C`.
6. Finish with A and check that it returns to its first range.

## 10. Backlog

| Priority | Item | State |
|---|---|---|
| Critical | Review of Sply's branch and image | BLOCKED on publication |
| High | Cause of the host Wi-Fi download loss | needs section 3 on hardware |
| High | Watchdog source, damaged boot environment behaviour | BLOCKED, not available |
| Medium | Host mode on the NSS image compared with the non-NSS image | needs hardware |
| Medium | Factory firmware baseline | needs hardware |
| Medium | `ramtest-config`, `ramtest-safety` | needs a build tree and disk space |
| Low | NSS shaper on a 256 MB board | after gate 3 |

## 11. Claims

| Claim | Class |
|---|---|
| The defects in section 2 exist in the old scripts and are fixed in the new ones | HOST TESTED |
| `99-ax23-network-tuning` does not run again after `enabled=0` | SOURCE VERIFIED |
| Up to 2.5 % of WAN packets were dropped on the host queue, family D | HARDWARE VERIFIED (tester capture) |
| The same drops explain 120-160 Mbit/s on family C | HYPOTHESIS |
| Profile B is faster for Wi-Fi than profile A on the same image | HYPOTHESIS |
| The NSS shaper works on the AX23 | HYPOTHESIS |
| The reset-loop guard stops a real reset loop | HYPOTHESIS |
| The packaged NAND image is correct | BLOCKED |
| Any change here works on a router | BLOCKED, not run |
| Anything was emulation tested | none |
