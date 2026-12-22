# AX23 v2 NAND image: engineering qualification (22 December 2026)

Base: `5cc5994`. Branch `research/dec22-nand-qualification`. Nothing was flashed, built or booted here.

Claim labels: **SOURCE** read in source; **ARTIFACT** read from a packaged image; **HOST** host test; **EMULATION**; **HARDWARE**; **HYPOTHESIS**; **REPORTED** by the maintainer, not checked by us; **UNVERIFIED**.

## 1. Assessment

**Blocked.** Sply's new branch and image `8968999f…` are not available to us (upstream refs checked 22 December: newest is still `5cc5994`; his mail carries only a signature). The diff against `5cc5994` (patch 0031, the new `99-nss-topology`, the init refusal, the watchdog source) and the image itself are therefore unreviewed. His build and test results stay REPORTED.

**Done.** On `5cc5994` we found two boot-path defects, reproduced both on scripts packaged in a released RAM-test image, and fixed them. The stage-capture tool now works on NAND boots and with the single-owner pbuf init. A checker for the packaged sysupgrade file exists and has negative controls. A reset-loop guard is proposed.

**Decision for the first flash (wired only, his unit): PENDING INDEPENDENT REVIEW.** The exact branch and artifact are unavailable. F2 and F3 are reproduced on `5cc5994`-era scripts only; whether they apply to the new implementation, including on a clean first boot, is UNVERIFIED until its code is inspected. Every Wi-Fi NSS step on family C stays NO-GO. No Wi-Fi NSS run exists on family C; all such evidence is family D RAM boots.

## 2. Findings register

| ID | Severity | Finding | Location (`5cc5994`) | Evidence and reproduction | Correction |
|---|---|---|---|---|---|
| F1 | High | A NAND image without an explicit setting loads host ath11k in the alpha1 reset window | `nss-dwmac.init:69`, no setter in `nss-dwmac.defaults` | SOURCE; REPORTED: his QEMU boot reproduced it | Fixed in his unpushed branch; UNVERIFIED by us. `check_nand_image.py` runs the image's own first-boot scripts with the switch bound, not bound, and topology already saved |
| F2 | Medium | `wifi_autoload=0` is ignored by `nss-dwmac-up`: a stored, unarmed `wifi_offload=1` loads `ath11k_ahb` on the host path | `nss-dwmac-up:95-100`, `:162` | SOURCE, HOST; fails on the RAMTEST-4 packaged scripts | `993ff7a` |
| F3 | Medium | With `topology=dsa` saved and the switch not bound on a later boot, `switch_to_8021q` returns success; the service loads `qca-nss-drv` and starts the takeover | `nss-dwmac.init:212-215` | as F2. Whether his new refusal of a missing dsa topology covers this case (the topology is present here) is UNVERIFIED | `993ff7a` |
| F4 | High (process) | The watchdog is not armed for the planned power cycle. He re-arms it, then restores a backup through LuCI, which reboots; that boot auto-confirms after about 85 s, and the power cycle that follows runs unprotected | `docs/RFC.md` section 3 | SOURCE (documentation; the watchdog code is not in this tree) | Check `ax23-confirm-boot --status` and `--reset` again directly before cutting power |
| F5 | Medium | The first flash runs the beta's upgrade code. A failed NAND write is not detected and `tp_boot_idx` still changes; if `fw_printenv` fails, it assumes Slot 0 is running and overwrites the running Slot 1 | patches 0021 (old code), 0029, 0030 | SOURCE | His check (`tp_boot_idx=1`, running from `rootfs_1`) removes the second case. The first remains: a damaged rootfs is not caught by U-Boot and ends in HTTP recovery |
| F6 | Medium | The U-Boot environment has one copy: 256 KiB over two 128 KiB erase blocks. An interrupted `fw_setenv` can leave it invalid. What U-Boot then selects, and whether recovery still works, is unknown | patch 0017 | SOURCE for the layout, UNVERIFIED for the outcome | Do not cut power during sysupgrade or a watchdog rollback. Keep a copy of the environment off the router |
| F7 | Medium | A reset loop after START=19 is not ended by U-Boot or by the 300 s watchdog | alpha1 record, `TESTING.md:309` | HARDWARE (maintainer's unit) for the loop | Proposal `03b1e9e`, section 4 |
| F8 | Medium | Stage capture rejected correct single-owner pools and could never pass Stage A on NAND | `ax23-stage-capture.sh` | HOST: 15 failures and 1 error with the new tests on the old tool | `9b82af5` |
| F9 | Low | First-boot state is spread over three uci-defaults and the default is "load Wi-Fi" when the option cannot be read | `nss-dwmac.init:69` | SOURCE | None now: inverting the default would remove host Wi-Fi on normal releases |
| F10 | Low | `nss-status.test.sh` cannot run in this repository; it reads a `qca-ppe-nss` source that is not here | `package/nss/nss-tools/tests` | HOST | Not changed |

Checked and not a problem:

- No other script in the RAMTEST-4 rootfs loads ath11k, and its `hotplug.json` has no MODALIAS rule (ARTIFACT, that image only).
- The Q6 driver sets `auto_boot = false` and its probe makes no secure-world call, so a wired-only boot should not start Q6 (SOURCE, upstream 6.18.66; his patched tree not seen).
- The NSS glue returns a port to the host path when the firmware open fails (SOURCE).

## 3. Boot dependencies, wired-only NAND boot

| Order | Step | If it fails | Who recovers |
|---|---|---|---|
| U-Boot | slot by `tp_boot_idx`, header and hash | tries the other slot, this power cycle only | U-Boot |
| Kernel | Candidate A DTB, built-in RTL8365MB, squashfs | panic, reboot after 1 s (`PANIC_TIMEOUT=1`), repeats | HTTP recovery only |
| Preinit | overlay mount | settings are volatile; first-boot scripts rerun each boot | – |
| START=10 | module autoload, uci-defaults (98, 98z, 99-nss-topology) | switch not bound: no topology, retried next boot | watchdog, if LAN stays down |
| START=15 | watchdog, 300 s; confirms after about 85 s healthy | – | flips the slot |
| START=19 | `nss`: tagger, glue, NSS driver, then `nss-dwmac-up` | clean failure: host path. Reset: loop | F7 guard (proposed), else HTTP recovery |
| after netifd | arm, pbuf pools, VLAN/PPPoE/DSA managers, ECM | clean failure: host path, or ECM not loaded | watchdog only if LAN, SSH, LuCI or 25 MiB memory is lost |

New on family C compared with the beta in this boot: the Candidate A device tree and the 802816/16336 pool sizing on the wired plane. Wired NSS itself has run on that unit with the beta (REPORTED, HARDWARE).

`wifi_autoload=0` after `993ff7a` holds on every service exit tested: bound switch, missing switch, NSS disabled, and stale `wifi_offload=1` in both scripts (HOST).

## 4. Early boot guard

A userspace guard cannot help with a panic before it runs. It would help with the one loop this project has seen: alpha1 reached userspace and reset at 17-20 s.

`03b1e9e` counts NSS starts on the overlay before touching the switch and clears the count after 120 s. After three starts that did not last, the AX23 stays on the host stack without ath11k. It writes no boot environment.

Limits: blind to resets before START=19 and to an unwritable overlay. Three reboots within 120 s of the NSS start also trip it, and the operator must then delete the record. Whether it would have caught alpha1 is a HYPOTHESIS, because that reset source is unknown.

It is host tested only and is not a validated recovery mechanism. Recommendation: optional for his own first wired flash, required before any persistent Wi-Fi NSS or public release.

## 5. NAND provenance

Status for `8968999f…`: **UNVERIFIED**. The file was not supplied. To run in his checkout, on the exact file:

```
tools/nand/check_nand_image.py IMAGE --sha256 8968999f486d34d542aa56b76f3d3d559d846bbaf377a1ce12a99b4fec8db12e \
  --pbuf-init STAGED_INIT --expect lib/upgrade/platform.sh=FILE --expect lib/upgrade/nand.sh=FILE \
  --expect ath11k_ahb.ko=BUILT_MODULE --keep OUT
AX23_ROOTFS=OUT/rootfs package/nss/nss-tools/tests/ax23-boot-paths.test.py
```

The second command shows whether F2 and F3 apply to that image.

Controls: a synthetic correct image passes; 27 spoiled variants are rejected, 26 of them asserted to fail only on the intended check; missing inputs give INCOMPLETE. On real files it parses an older AX23 sysupgrade image and rejects it, and its first-boot check rejects the RAMTEST-4 rootfs, which is armed for Wi-Fi NSS.

Not covered: the full kernel `.config` (not in the image; built-in drivers are read from `modules.builtin`), whether `ath11k_ahb.ko` contains `999-999-06` (it proves only that the module equals the build output), and reproducibility, which needs a second independent build.

## 6. NSS correctness and performance

No new NSS driver patch is proposed; this pass found no evidence for one. The review of 15 December stands: the extra-pool leak and use-after-free (0999), the ath11k NSS context teardown (999-999-09) and the RADIO_BUF_CFG length and reply (999-999-10) are fixed in source and unproven on hardware. A positive RADIO_BUF_CFG reply has still not been captured.

Performance facts are all family D, one client, one pass per image (HARDWARE): OCM allocation failures occur only in download, WAN discards only in upload with CPU-port PAUSE. The cause of either is a HYPOTHESIS.

| Order | Experiment | One variable | Decides |
|---|---|---|---|
| 1 | Wired-only upload and download, 1 s `ethtool -S`, iperf3 to a local peer | none | whether PAUSE and WAN discards need Wi-Fi at all |
| 2 | Same on family C, step (a) image | board | whether family D wired numbers transfer |
| 3 | Factory firmware on the same bench | firmware | the target to match; no such baseline exists |
| 4 | Repeated 5 GHz runs with receiver time series | none | whether OCM failures cost throughput |
| 5 | 4096 against 8192 descriptors, interleaved, 3 runs each | descriptors | only if 4 shows descriptor pressure |
| 6 | Flow control on the CPU port | PAUSE | only if 1 reproduces the discards and shows a cost |

Keep 4096 descriptors, current pools and flow control until then. Thresholds: `AX23-DEC15-OPTIMIZATION-PLAN.md`.

## 7. Qualification gates

Every gate: stop on oops, panic, reset, unexpected ath11k load, lost management access, or memory below the gate. End with a power cycle.

| Gate | Required evidence | Accept | Fail | Recovery needed first | Remaining risk | Decision |
|---|---|---|---|---|---|---|
| 1. Offline | pushed branch, exact image, both commands in section 5 | checker exit 0; F2/F3 results explained | any FAIL or INCOMPLETE | none | says nothing about booting | **GO** (blocked on inputs) |
| 2. Family C wired only | gate 1; `tp_boot_idx=1` on `rootfs_1` before `sysupgrade -n`; environment copy; watchdog armed before the power cycle (F4) | Stage A and D pass as NAND evidence; warm boot and power cycle; LAN/WAN traffic; no ath11k | any stop condition | HTTP recovery with stock 1.1.2 at hand | reset loop means stock in Slot 0; no console | **PENDING INDEPENDENT REVIEW** of the new branch and artifact; then his decision for his unit |
| 3. Family C host Wi-Fi | gate 2 on another day; M1 at least 37,888 kB; ath11k loaded by hand, nothing committed | two PHYs, clean Q6 log, M2 at least 16,384 kB | reset, `-95`, one PHY | as gate 2 | prime alpha1 suspect; a silent reset gives no cause | **CONDITIONAL** after gate 2 |
| 4. Gated volatile Wi-Fi NSS | gate 3; Stage 4a evidence for this unit; R2 reviewed and run once on a unit with a console | all script gates and `verify` pass | any gate refuses | console strongly preferred | R2 never run; load order after ECM untested | **NO-GO** now |
| 5. Sustained traffic, memory | gate 2 (wired) or 4 (Wi-Fi); time series | 30 min load, 10 min recovery, then 24 h; memory returns within 5% | leak, allocation errors | as gate 2 | one unit, one client | **NO-GO** until its input gate passes |
| 6. Reboot and recovery | 10 warm and 10 cold boots; upgrade and rollback with 0029/0030 | correct slot every time | wrong slot, lost settings | tested return to both slots | interrupted environment write untested (F6) | **NO-GO** now |
| 7. Persistent Wi-Fi NSS | gates 4-6; loop guard on hardware | 7 days without intervention | one loop | console | panic repeats each boot | **NO-GO** |
| 8. Public release | gates 1-6 on families C and D, two units each; second reproducible build; watchdog source reviewed | all met | any open High finding | recovery any user can do | – | **NO-GO** |

Recovery note: HTTP recovery returns the unit to stock. Going back to Slot 1 without a console uses a maintainer-specific procedure that we did not review and do not rely on. Without it the unit stays usable on stock. It is not a recovery path for other users (gates 6 to 8).

### Operator checklist, gate 2

1. Run section 5. Record the image hash and the unit's family; no serial or MAC.
2. On the beta: `fw_printenv -n tp_boot_idx` prints 1; UBI is attached to `rootfs_1`; save `fw_printenv` output off the router.
3. `sysupgrade -n`. Do not cut power until it is back.
4. `ax23-stage-capture.sh A`, then `D`. Keep the output, including the JSON line.
5. Restore the filtered backup. Confirm it has no `nss`, `wireless`, `etc/nss/` or `etc/ax23-boot-confirmed`.
6. After that reboot: run A again, then `ax23-confirm-boot --reset`, check `--status`, and only then cut power.
7. After the power cycle: A and D again, plus the NSS and pbuf log lines.

## 8. Tests (clean clone, WSL)

`tests/host`: 270 run, 1 skipped, OK. `ax23-boot-paths` 11, under dash and BusyBox ash. Stage capture 49, both shells. NAND checker 6 tests. `nss-wifi-experiment.test.sh` 100/100. Init fallback 0 failures. `ax23-pbuf.test.sh` 52 PASS in each shell. The other nss-tools Python tests pass. **Corrected 23 December:** an earlier version said that all `wifi-nss-ref-b` tests pass. Four of them (`fw-mbn-links`, `switch-pkg-staging`, `ramtest-config`, `ramtest-safety`) had stopped at a missing input, and the runner lost their exit status. See `AX23-DEC23-PRODUCTION-HARDENING.md`, section 7. Not run: `nss-status.test.sh` (F10, its `qca-ppe-nss` source is not in this repository), QEMU, any firmware build, any hardware. There is no family C hardware validation of this work.

## 9. Missing inputs

The pushed branch; image `8968999f…`; the staged pbuf init and the built `ath11k_ahb.ko`; the watchdog source; his written recovery steps.
