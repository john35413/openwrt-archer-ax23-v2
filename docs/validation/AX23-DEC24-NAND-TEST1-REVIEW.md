# AX23 v2: review of `stage3/ax23-nand` and `v0.8.1-nand-test1` (24 December 2026)

Reviewed: branch head `d264a49`, file `v0.8.1-nand-test1` sysupgrade, SHA-256 `98a3936f2f602b13dfb9edaabf9440ef535b9b0b60495e56a2e789cc29e7c196`. Our branch: `research/dec24-nand-test1-review`, on top of `d264a49`. Nothing was flashed and no firmware was built.

Labels: **SOURCE** read in source; **ARTIFACT** read from the packaged file; **HOST** host test; **EMULATION** QEMU with the packaged kernel and root file system, but no switch, GMAC, NSS core or secure firmware; **HARDWARE**; **HYPOTHESIS**; **BLOCKED**. Family C is AX23 v2 (RTL8367S), family D is AX21 v5 (RTL8367S-VB). Results do not transfer between them.

## 1. Result

- The file matches its source in every property that we compared (section 2). This is not a claim of binary equivalence. We found nothing that should stop it from booting.
- Two defects should be fixed in one rebuild before the first flash:
  1. The boot watchdog confirms a boot when no LAN client can reach the router (R1).
  2. The image loads the NSS glue seconds earlier than in any hardware run we have, while `eth0` is still up, because of an unused MediaTek driver (R2).
- Recommendation: **HOLD this file. CONDITIONAL GO for the wired-only test with a rebuilt file that passes the checker.** The decision to flash stays with the owner of the unit.
- All Wi-Fi NSS steps on family C stay **NO-GO**.

| Statement | Status |
|---|---|
| The shipped watchdog confirms a boot with a dead LAN | **Confirmed**, EMULATION with the packaged files |
| `nand-test1` loads `qca-dwmac-nss` and `qca-nss-drv` before `init.d/nss` | **Confirmed**, ARTIFACT and EMULATION |
| The glue writes the TCSR register when it loads, so in this image the write comes while `eth0` is up | **Confirmed in the code** (SOURCE, ARTIFACT). In QEMU the call is made at that point, but there is no secure firmware to carry it out. Nobody has observed the early write on a router |
| That early write does harm | **Unverified** HYPOTHESIS |
| The watchdog rolls a real router back to the other slot | **Unverified**. `docs/TESTING.md` records the watchdog, A/B upgrades and HTTP recovery on hardware, but we found no record of a rollback that the watchdog triggered |
| The built-in RTL8365MB driver binds and works on family C | **Unverified**, new variable (R6) |
| Anything in this review works on a family C router | **Unverified**. There is no family C hardware validation of `nand-test1` or of our fixes |

## 2. The packaged file

| Check | Result | Class |
|---|---|---|
| SHA-256, tar layout, CONTROL, metadata, FIT hashes, kernel 6.18.55 | match | ARTIFACT |
| 9 installed boot scripts against `d264a49` and the rebuilt pbuf init (`321cad55…`) | identical | ARTIFACT |
| `platform.sh`, `nand.sh` against OpenWrt `98b1185d` plus the repository patches, rebuilt by us | identical | ARTIFACT |
| Device tree against our Candidate A build | byte-identical (`906bd102…`) | ARTIFACT |
| Device tree against RAMTEST-4 (ran on family D) | differs only in the RAM-test marker and four `read-only` flags | ARTIFACT |
| Both NSS capability properties, memory mode 2 on both radios, WCSS window, 16 partitions | present and correct | ARTIFACT |
| First boot with the switch bound, not bound, and topology already saved | always commits `wifi_autoload=0`, never `wifi_offload=1` | ARTIFACT, HOST |
| ath11k in any autoload list | none | ARTIFACT |
| ath11k, ath11k_ahb, mac80211, cfg80211, qca-dwmac-nss, qca-dsa-nss, qca-nss-vlan, rtl8367s-nss | same instruction mnemonics in the same order as RAMTEST-4. Operands, data and symbols were not compared, so this is not proof of identical modules | ARTIFACT |
| qca-nss-drv, ecm | differ from RAMTEST-4: shaper and IGS support added | ARTIFACT |
| `999-999-06` | present: the module has the message string that only the patch creates, and the same mnemonics as RAMTEST-4 | ARTIFACT |
| NSS firmware | `NSS.FW.12.2-156-MP.R`, as on family D | ARTIFACT |
| Switch driver | built in. RAMTEST-4 used a module, and so does the v0.8-1-beta source (`91ead84`). We hold no hardware run of the built-in one | ARTIFACT, SOURCE |
| Kernel configuration | not in the image. No KALLSYMS and no pstore (R7) | ARTIFACT |
| Differences claimed against `8968999f…` | not checked, that file is not available | BLOCKED |

`tools/nand/check_nand_image.py` gives 46 passes and one failure, the new gate for R2. Run it from the checkout that built the image: it compares the installed scripts with that commit.

## 3. The two integrated commits

| Ours | Yours | Result |
|---|---|---|
| `993ff7a` | `f9d9500` | same patch-id |
| `8ba5866` | `d264a49` | shipped files identical line by line; only the test file differs, because the boot-loop guard is not in your branch |

The same 11 boot-path tests, under dash and BusyBox ash:

| Scripts | Result | Class |
|---|---|---|
| `5cc5994` | 4 fail | HOST |
| `d264a49` | 11 pass | HOST |
| unpacked from the image | 11 pass | ARTIFACT, HOST |

## 4. Early NSS module loading

**Why it happens.** `etc/modules.d/mt7915e` loads `mt7915e`. It needs `mac80211`, which `ATH11K_NSS_SUPPORT` links to `qca-nss-drv`, which needs `qca-dwmac-nss`. It is the only autoload entry that reaches the NSS driver (ARTIFACT). No package, device profile or target setting asks for `kmod-mt7915e`, so it comes from the local `.config`. It was already in the v0.7-3 package list, but was harmless there because mac80211 did not depend on the NSS driver.

**What it does.**

| Step at about 11-12 s | Effect | Class |
|---|---|---|
| `qca-nss-drv` init | sysctl, debugfs, work queues, notifiers | SOURCE |
| `nss_probe` | returns `-EPROBE_DEFER` before firmware, clocks, interrupts or netdev. `fw_mask` stays 0, 0 NSS interrupts | SOURCE, EMULATION |
| `qca-dwmac-nss` init | one secure write of `0x05050505` to `TCSR_GMAC_AXI_CACHE_OVERRIDE` | SOURCE, ARTIFACT |

The last line is the point. In every hardware log we have (family D), the write came just after `nss` had taken `eth0` down. In this image `eth0` is still up from preinit.

**Is it dangerous?** Probably not: the vendor code writes the register before it opens the port. But no run covers this order, and a bus fault would be a silent reset on a unit without a console. Harm is a HYPOTHESIS; the changed order is ARTIFACT verified.

**Fix, `b5527be`.** Remove the package. What goes with it, from a full comparison of the resolved `.config` (HOST, a leftover OpenWrt `98b1185d` tree without feeds, not your `.config`):

| Goes away | Needed by the rest? |
|---|---|
| `kmod-mt7915e`, `kmod-mt76-core`, `kmod-mt76-connac` | No. No other module or package in the image depends on them (ARTIFACT) |
| `KERNEL_RELAY` | No. Only `mt7915e.ko` imports `relay_*`. The RAMTEST-4 kernel has no relay support and ran on family D (ARTIFACT). `ATH_SPECTRAL` would select it again |
| `KERNEL_PAGE_POOL` | Needed by the Ethernet driver, and it stays: the target configuration sets `CONFIG_PAGE_POOL`, and the RAMTEST-4 kernel exports it without any MediaTek module (SOURCE, ARTIFACT) |

`ath11k_ahb`, `ath11k`, `mac80211`, `cfg80211`, `qca-nss-drv`, `qca-dwmac-nss`, `qca-dsa-nss`, `qca-nss-vlan`, `ecm` and `rtl8367s-nss` keep every module they depend on (ARTIFACT). `DRIVER_11AX_SUPPORT`, `DRIVER_11AC_SUPPORT` and `wpad` stay selected (HOST).

In emulation, without that autoload entry, no wireless or NSS module loads before `nss` starts. The checker now follows module dependencies and rejects such an image. The glue itself is unchanged, to keep the order that has run on hardware.

A check on the running beta, without risk:

```
dmesg | grep -E 'kmodloader|TCSR|eth0: Link'
lsmod | grep -E 'nss|mt79'
```

If the TCSR line already appears before `eth0` goes down there, the order has run on family C and R2 drops to Low.

## 5. Findings

| ID | Severity | Finding | Evidence | State |
|---|---|---|---|---|
| R1 | High | The watchdog checks `lan` in ubus, port 22, HTTP on 127.0.0.1 and free memory. None of these leaves the router. With a LAN port that carries nothing, the image confirmed itself after 85 s. A failed takeover would be confirmed and never rolled back | EMULATION with the packaged files, HOST | fixed, `5e96321`, turned on by `bc77092` |
| R2 | Medium | Early NSS module loading, section 4 | ARTIFACT, EMULATION | fixed, `b5527be` |
| R3 | Medium | The first upgrade runs the beta's scripts, without 0029 and 0030. A failed NAND write is not detected and the slot still changes | SOURCE | cannot be fixed in the new image; steps in section 9 |
| R4 | Medium | The U-Boot environment has one copy over two erase blocks. The result of an interrupted write is unknown | SOURCE | do not cut power during an upgrade or rollback |
| R5 | Medium | A reset loop faster than 300 s is not ended by the watchdog, because each boot starts its timer again | SOURCE; loop seen on HARDWARE with alpha1 | guard available, section 7 |
| R6 | Medium | The built-in switch driver has no hardware run that we hold | ARTIFACT | first thing stage 2 shows |
| R7 | Low | No KALLSYMS and no pstore: an oops shows raw addresses, and nothing survives a reset | ARTIFACT | keep `vmlinux` and the unstripped modules of the exact build |
| R8 | Low | A saved `wifi_autoload=1` survives an upgrade that keeps settings, and ath11k then loads on the host path. The v0.8-1-beta source (`91ead84`) does not set it | EMULATION, SOURCE | `sysupgrade -n`, or check the option first |
| R9 | Low | If `fw_setenv` fails, the watchdog logs it and ends without a second try | SOURCE | open |
| R10 | Low | `mt7981-wo-firmware` (2.45 MB) and `kmod-phy-airoha-en8811h` are not used on this board | ARTIFACT | optional removal |

**R1 fix.** `5e96321` adds an optional check. `bc77092` turns it on and is marked TEST IMAGE ONLY.

**Evidence required to confirm a boot:**

1. `lan` up, port 22 listening, HTTP on 127.0.0.1 and at least 25 MiB of free memory, for 30 s without a break, not before 60 s.
2. Then, at that moment, at least one LAN client answers a **new** IPv4 ARP request. The old neighbour entry is deleted first.

An old entry (REACHABLE or STALE), an IPv6 entry or a static ARP entry is not evidence. The check shows that frames pass between the CPU and one client in both directions. It does not show routing, WAN, NSS acceleration, speed, or that the client is wired: a Wi-Fi client in `br-lan` counts too. In the wired-only test no Wi-Fi is loaded.

Tests with real kernel ARP in network namespaces, neighbour timers at their defaults, watchdog timers shortened (HOST, `tests/ax23-watchdog-arp.test.sh`):

| Case | Result |
|---|---|
| Client blocks ping | confirmed |
| Client with a static IP, first packet 8 s after the start | confirmed |
| Neighbour entry expired before the first check | confirmed |
| Client unplugged for 25 s, then back | confirmed |
| LAN interface up 30 s late | confirmed |
| Client talks to the router all the time | confirmed |
| LAN dead, old entry STALE | rolled back |
| LAN dies just before the check, entry still REACHABLE | rolled back |
| LAN dies between the first check and the confirmation | rolled back |
| LAN dead, IPv6 entry still REACHABLE | rolled back |
| Client connected, but it never sent the router a packet | rolled back: **known limit** |
| Option off, no client | confirmed, log says `LAN client not checked` |

"Rolled back" means that the script called `fw_setenv` and `reboot`, which were stubs.

With the kernel, `ip`, `ping`, `ubus` and `jsonfilter` of the image (EMULATION, a simulated client that speaks only ARP, short timers):

| Case | Result |
|---|---|
| Dead LAN, shipped script, default timers | confirmed at 85 s: the defect |
| Client answers, then goes silent, kernel still says REACHABLE, new script | not confirmed |
| Client answers, new script | confirmed, `LAN client answered` |

**Limits for a healthy router.** It is rolled back when no client has sent it an IPv4 or ARP packet on this boot, when the client stays away until the deadline, or when the LAN is not up and stable by about 265 s. The last one is not new. An open SSH session or a DHCP lease on this boot is enough.

**Only for this experiment.** Without the option, a release still confirms a dead LAN. With it, a release would roll back a healthy router that has no client, for example after an unattended upgrade at night. Neither is right for users, so the option is off by default and a release policy is an open decision. Revert `bc77092` before any release.

**Timing.** `nss-dwmac-up` waits at most 30 s for `eth0` and 30 s for `lan` before it arms the port. The first possible confirmation is about 85 s after the watchdog starts, so it should come after the takeover (SOURCE).

**R6, the switch driver.** `5dd202e` builds RTL8365MB into the kernel. Its probe now runs at another point of the boot, before any module or script. RAMTEST-4 and the beta loaded it as a module, and QEMU has no switch. Whether it binds in time and brings up the ports on the RTL8367S of family C can only be seen on the router. If it does not bind, the scripts refuse the takeover, but the LAN ports are then missing too, and the way back is the watchdog or HTTP recovery.

## 6. Boot and recovery cases

| Case | Result | Class |
|---|---|---|
| Clean configuration, switch missing | takeover refused, host path, no ath11k | EMULATION |
| `topology=dsa` saved, switch missing | refused | EMULATION, HOST |
| Invalid topology | refused | EMULATION |
| Old `wifi_offload=1`, `wifi_autoload=1`, NSS firmware missing, switch missing | offload reset to 0, takeover refused, ath11k loads on the host path (R8) | EMULATION |
| `nss` restarted by hand | refused again, same state | EMULATION |
| pbuf init run by hand without an NSS core | reports the error and returns 1 | EMULATION |
| Refused port mask, missing `qca-nss-vlan` | logged, remaining steps run | HOST |
| Missing firmware with a working switch, late switch binding on hardware, real reset | not testable here | BLOCKED |

**What the watchdog cannot do.** It is a userspace script that starts at START=15. It does not help with a kernel panic before that, a damaged boot environment, or a loop faster than 300 s. HTTP recovery worked on one unit and installs stock firmware. It is not a general recovery path.

## 7. The commits you left out

| Commit | Assessment | Reason |
|---|---|---|
| `03b1e9e` + `8b83cc7`, boot-loop guard | useful, optional for the first wired test; required before persistent Wi-Fi NSS | It is the only thing here that would end a fast loop, but it adds untested logic to the boot path, and three quick reboots trip it. Take both or neither |
| `8ad9205`, message after `enabled=0` | defer | log text only |
| `23291f1`, host-queue drops in `nss-status` | defer to stage 3 | needed to explain slow host Wi-Fi, not for a wired boot |
| `c21d1be`, report thresholds | defer to stage 5 | runs on the PC, not in the image |
| `d305102`, `nss-status` test input | optional | without it that test needs the glue source copied to a fixed path |

None is harmful. `23291f1`, `c21d1be` and `d305102` apply cleanly on `d264a49`. The guard and `8ad9205` conflict in the test file only.

## 8. Tests

Clean clone of `bc77092`, Debian WSL: 38 of 41 suite runs passed directly. The real ARP test needs root and ran separately, from the same clone.

| Suite | Tests | Suite | Tests |
|---|---|---|---|
| Boot paths | 11 | A/B upgrade | 25 |
| Watchdog, new, in dash and BusyBox ash | 8 in each | Build inputs | 26 |
| Watchdog with real ARP, new | 12 | fw4 guard | 30 |
| NAND checker | 7 | Wi-Fi experiment | 100 and 19 |
| Stage capture | 49 | pbuf | 52 in each shell |
| Validation tools | 40 | Wi-Fi autoload | 16 |

The three that did not pass directly:

| Suite | Cause | Result |
|---|---|---|
| `nss-status` | looks for the glue source at a fixed path | 79 pass with the pinned file there |
| `ramtest-safety` | needs a build tree | 36 pass, with the device tree and boot defaults of this image and the ath11k module of RAMTEST-4. The module of this image is not usable: its symbols are renamed (R7) |
| `ramtest-config` | our remaining build tree has no `ATH11K_NSS_SUPPORT` or `NSS_MEM_PROFILE_LOW` | **BLOCKED**. 5 of 6 checks pass, the sixth cannot |

Your `checker.txt` shows both `ramtest` suites passing with older device trees and modules. That is valid for the RAM-test tools and says nothing about this image.

Stage capture (`9b82af5`) runs in the emulated image and refuses to accept it as RAM or NAND evidence, as it should. Its NAND branch has only run against fixtures.

## 9. Hardware runbook

Stop in every stage on an oops, panic, reset, unexpected ath11k load, lost management access, or memory below the gate. Keep the logs and do not go on.

| Stage | Before it | Evidence | Accept | Risk that remains | Recovery needed first | Decision |
|---|---|---|---|---|---|---|
| 1. Offline artifact | rebuilt file | checker with all inputs, boot-path tests on its rootfs | exit 0 | says nothing about booting | none | **done for test1: HOLD**; open for the rebuild |
| 2. Family C, wired only | stage 1, steps below | captures A and D, warm boot, power cycle, LAN and WAN traffic | all PASS as NAND evidence, no ath11k | R3 to R6, no console | stock image and HTTP recovery at hand | **CONDITIONAL GO** after 1 |
| 3. Family C, host Wi-Fi | stage 2 on another day; M1 at least 37,888 kB; ath11k loaded by hand, nothing saved | Q6 log, two radios, M2 | M2 at least 16,384 kB | suspected cause of the alpha1 loop | as 2 | **NO-GO** until 2 |
| 4. Family C, volatile Wi-Fi NSS | stage 3, preferably a console | every script gate and `verify` | all pass | never run on family C | as 2 | **NO-GO** |
| 5. Benchmarks | 2 for wired, 3 or 4 for Wi-Fi | three paired runs, `ax23_report.py compare` | section 10 | one client, one place | as 2 | **NO-GO** until its input stage |
| 6. Endurance | stage 5 | 30 min load, 10 min idle, then 24 h | memory back within 5 % | slow leaks | as 2 | **NO-GO** |
| 7. Recovery | stage 2, tested way back to both slots | 10 warm and 10 cold boots, upgrade and rollback with 0029 and 0030 | right slot every time | interrupted environment write | second working slot | **NO-GO** |
| 8. Persistent Wi-Fi NSS | stages 4 to 7, loop guard proven | 7 days | no intervention | a panic repeats on each boot | console | **NO-GO** |
| 9. Public release | stages 1 to 7 on two units of each family, second reproducible build | full record | no open High finding | – | a method any user can follow | **NO-GO** |

### Stage 2, step by step

1. Run the checker on the exact rebuilt file. Keep `vmlinux` and the unstripped modules of that build.
2. On the beta: `fw_printenv -n tp_boot_idx` prints 1 and UBI is attached to `rootfs_1`. Save the `fw_printenv` output and a settings backup off the router. Run the two commands of section 4.
3. Connect a computer to a LAN port, with DHCP. Leave it there until the boot is confirmed, on every unconfirmed boot, and keep a ping or an SSH session to the router running.
4. Check the SHA-256 on the router, run `sysupgrade -T FILE`, then `sysupgrade -n FILE`. Do not cut power until the router answers.
5. Wait for `ax23-confirm-boot --status` to say CONFIRMED with `LAN client answered`. If it says `not checked`, the image lacks `bc77092`. If the watchdog rolls back, the beta in the other slot starts: stop there.
6. Run captures A, then D, from the computer. Keep the full output.
7. Before the warm reboot: `ax23-confirm-boot --reset`. The status is then INACTIVE; that is correct, it is armed at the next boot. Reboot, wait for CONFIRMED, repeat A and D.
8. Restore settings only now, without `nss`, `wireless`, `etc/nss/` and `etc/ax23-boot-confirmed`.
9. Run `--reset` again directly before the power cycle, because the restore also reboots and confirms itself. Then repeat A and D.

## 10. Performance preparation

No gain is claimed and no driver change is proposed. There is no new measurement.

What we know:

| Path | Family | Rate | Class |
|---|---|---|---|
| Wired NSS | C | 490-500 Mbit/s on a 500 Mbit/s line | HARDWARE, reported |
| Wired NSS | D | 936-964 Mbit/s | HARDWARE |
| WAN to 5 GHz, wired NSS, host Wi-Fi | C | 120-160 Mbit/s | HARDWARE, reported |
| WAN to 5 GHz, non-NSS image | C | 410-470 Mbit/s | HARDWARE, reported |
| Drops on the host queue in 5 GHz downloads, host Wi-Fi | D | 1.15-2.50 % of WAN packets; 0 with Wi-Fi NSS | HARDWARE |

Order of work:

| Order | Experiment | Stage | Decides |
|---|---|---|---|
| 1 | Factory firmware on the same bench: LAN to WAN with 1 and 4 streams, WAN to 5 GHz and 2.4 GHz, loaded latency, 60 s, three runs | any | the target; no baseline exists |
| 2 | The same wired runs on this image | 2 | whether family D wired results hold on C |
| 3 | WAN to an iperf3 server on the router, then WAN to 5 GHz, with `n2h_drops` before and after | 3 | whether the host queue or Wi-Fi is at fault |
| 4 | 5 GHz with the ECM front end stopped | 3 | cost of ECM on flows it cannot accelerate |
| 5 | Receive steering of `wan`, then `eth0`, to CPU1 | 3 | whether the second CPU helps |
| 6 | Profile C below | 2 | shaper cost and latency on 256 MB |

Keep descriptors, pools and flow control as they are until 1 to 3 give a reason.

| Profile | Settings | State |
|---|---|---|
| A. Maximum throughput | the current default: wired NSS and ECM, `packet_steering=0`, `flow_offloading=0` | tested wired, slow for host Wi-Fi |
| B. Balanced, Wi-Fi first | `nss.general.enabled=0`, `packet_steering=2`, `flow_offloading=1`, reboot | HYPOTHESIS that this image matches the non-NSS image |
| C. Low latency, gaming | A plus `sqm-scripts-nss` on `wan` at about 90 % of the line | the package is in this image and disabled; not tried on 256 MB. HYPOTHESIS |

Accept a change only with three paired runs in the same direction: tenth percentile at least 10 % better and at least half the low seconds, median not more than 5 % worse, loaded latency p95 not more than 10 % or 5 ms worse. The 5 GHz objective is a median of 800 Mbit/s. The iperf3 server is a separate computer running `iperf3 -s -J`; for test 3 the image needs the `iperf3` package.

## 11. Limits

- One reviewer, one file, no hardware. There is no family C validation of this image or of our fixes.
- QEMU ran the packaged kernel and root file system on a generic machine. It has no IPQ5018, switch, GMAC, NSS core, secure firmware, NAND or U-Boot environment. It shows script and module-load behaviour only, not timing, data paths, slot changes or radio.
- Passing tests and a passing checker do not make this production ready.
