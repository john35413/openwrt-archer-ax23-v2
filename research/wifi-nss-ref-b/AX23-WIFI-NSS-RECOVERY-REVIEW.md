# AX23 Wi-Fi NSS recovery review

**Date:** 2026-12-10  
**Scope:** pinned ref-B ath11k/NSS patch stack on Linux 6.18.55 and backports 7.2. No AX23 active-Wi-Fi-NSS hardware run has occurred.

## Source-reviewed recovery paths

| Failure/event | Existing source behavior | Audit assessment / required evidence |
|---|---|---|
| NSS radio registration or pdev initialization fails | `nss`-layer ath11k setup returns errors through probe; the AX23 activation service does not proceed if firmware, module parameter, AHB probe, two PHYs, or memory gates fail | The boot path is fail-closed but may leave no Wi-Fi until the operator changes the saved mode and reboots. No live unload is safe to assume. Need target fault tests and actual boot logs. |
| Partial DP ring setup / DMA allocation failure | AX23 ports 999-999-02 retain the proven error-path unwind from the earlier work, including idle-ring cleanup; ref-B patch stack has its own TX FIFO cleanup | Preserve these patches. Compile and host tests do not establish device DMA cleanup under Q6 timing. |
| Peer create rejection | `999-972-ath11k-nss-fix-the-peer-error-paths.patch` avoids deleting a half-created peer from the HTT RX softirq while `conf_mutex` is held; it records failure and lets process-context peer creation unwind | A real lock/lifecycle correction. Still test AP/STA peer churn, rejected peer response and concurrent teardown on device. |
| Root-PD/Q6 crash | `999-976-ath11k-ahb-spawn-the-user-pds-again-after-a-root-pd-crash.patch` respawns user PDs; `999-977` moves NSS teardown after ath11k HIF/CE IRQ quiesce | Correct ordering is source-present. It does not prove TrustZone accepts repeat boot or that both QCN6122 and internal IPQ5018 recover on AX23. |
| In-place recovery with existing VAPs/peers | `999-978-ath11k-nss-release-vap-nodes-before-in-place-recovery.patch` removes NSS peers, brings VAPs down, removes AP_VLAN extension VDEVs and deletes VAPs before NSS teardown; it also handles stale, never-added AP_VLAN nodes | Addresses a known accumulation/traffic-stall class. The cleanup path has not been run on AX23. |
| Radio stop/remove | Reference teardown unregisters WIFILI radio/VDEV contexts and releases host-side descriptors; 999-991 through 999-997 pair profile allocations with cleanup/drain paths | Exact unregister ordering and DMA completion safety require probe/remove/recovery testing with both radios and traffic. |
| Repeated activation | No live `rmmod`, Q6 stop or datapath handoff exists. `prepare` only changes next-boot UCI state; duplicate prepare is idempotent; `disable` selects host Wi-Fi for next boot | Reboot-based state transition is safer than unproven runtime switching. Verify config survives interrupted preparation and reboot on device. |
| pbuf/profile setup failure | The pinned qca-nss-pbuf init suppresses sysctl write errors and can return success for disabled/unset profiles. The AX23 experiment now requires `auto`/256 MiB UCI profiles and verifies active `extra_pbuf_core0=800000`, `n2h_high_water_core0=16336`, and `n2h_wifi_pool_buf=0` before the ath11k AHB probe. | New local fail-closed guard; positive and negative host cases pass. It adds no allocations and changes no pool size. Only a physical boot can establish that the real pbuf service exposes these nodes/values at the expected time. |

## Concrete activation defects corrected in this local branch

1. **DSA first-boot default bypass:** the generic C3PO DSA fast path set `wifi_offload=1` before the AX23-specific board defaults were evaluated. This affected AX23 because its switch uses DSA. The path now defaults AX23 to 0 while preserving other boards' existing default and any explicit value. `nss-dwmac-defaults.test.py` has AX23 DSA checks; a negative control with the prior code yields 1 where 0 is required.
2. **Wrong-board recovery write:** the generic `disable` command was available on all boards shipping `nss-tools-dwmac`. It now rejects non-AX23 boards before changing UCI. Host test verifies the other board's configuration remains unchanged.
3. **Partial UCI preparation:** a failure of either setting or the commit could previously exit after partially staging the next-boot mode. `prepare` now snapshots the prior activation value and attempts to restore the previous offload/marker values when either set or commit fails. Negative controls inject failures at each set and commit.
4. **False-positive datapath status:** the helper previously treated the presence of radio names in JSON as packet evidence. It now requires at least one nonzero WIFILI counter for each radio before saying both radios carried packets. Negative controls provide both radio rows with zero counters and confirm the state is not verified active.
5. **Early host fallback bypassed the probe memory gate:** on selected NSS-init failures, `nss-dwmac.init` called `wifi_load 0` before `nss-dwmac-up` reached its post-pbuf M1 check. With the AX23 experiment marker set, that could bind ath11k on the host path before the explicit gate. `wifi_load()` now refuses that fallback only for AX23 with both `wifi_offload=1` and `wifi_activation=experimental`; the service fails closed and leaves the radio unprobed. A focused host harness checks the armed refusal, unarmed AX23 host fallback, and unchanged behavior on another board.
6. **pbuf setup could fail silently before Wi-Fi NSS probe:** the pbuf init script suppresses individual sysctl failures, and its `auto`/off handling can return success without installing the IPQ5018 256 MiB values. The armed AX23 path now rejects explicit non-256 MiB NSS/pbuf profiles and verifies the active three sysctl values after tuning but before M1/AHB. A negative control with `n2h_wifi_pool_buf=4096` proves the helper refuses the probe condition. The general pbuf service behavior and all other boards are unchanged.

These are userspace activation/diagnostic changes. They do not modify ath11k's NSS ABI, DMA rings, reserved memory, NSS profile or recovery implementation.

## Remaining source-level risk, not claimed as a confirmed defect

In `999-978`, `ath11k_core_nss_vdev_peers_delete()` counts peer entries, allocates a temporary address array with `kcalloc(GFP_KERNEL)`, and returns without peer-by-peer deletes if allocation fails. The caller continues into VAP deletion and NSS teardown. That may be safely covered by full NSS interface teardown, but the complete teardown semantics and firmware-side peer cleanup under this exact allocation-failure path have not been independently proven. Do not call it a leak without evidence; add a targeted allocation-failure test that checks peer/VDEV counts and references after teardown before proposing code changes.

Other hardware-dependent unknowns include stale NSS interface registrations after firmware init races; radio removal while callbacks are in flight; Q6 and ath11k recovery concurrency; a failed teardown acknowledgement; and DMA mappings that the firmware still owns at shutdown. The current mock activation harness cannot emulate those kernel contexts or the remote Q6.

## Recovery protocol for this research candidate

1. Do not attempt Wi-Fi NSS before the **same AX23** has passed the applicable Stage 4a RAM-only diagnostic gates and image/rootfs/compiled-DTB verification. AX21 results do not transfer to AX23.
2. On the host-Wi-Fi boot, use `/usr/sbin/nss-wifi-experiment prepare`; it checks prerequisites and requests reboot-only activation. Do not manually set UCI and do not manually load `ath11k_ahb`.
3. On experiment boot, if an initialization, memory, or verification gate fails, do not unload Q6/ath11k or change datapath ownership live. If reachable, run `/usr/sbin/nss-wifi-experiment disable` and confirm `wifi_offload=0` plus no experimental marker, then reboot. The unarmed AX23 path forces host Wi-Fi even if an old explicit value is preserved.
4. If SSH/userspace does not return, use only a separately validated control/recovery image and the previously demonstrated recovery method for that exact board. Do not assume A/B selection, watchdog recovery, or stock U-Boot write behavior without evidence.
5. Capture serial/UART, QMI allocation messages, Q6/user-PD state, NSS/WIFILI counters, both `tx_resource_stats`, memory, interrupts and kernel log before retrying. Do not retry repeatedly after a QSEE/Q6 failure.

## Validation status

- **HOST TESTED:** activation/profile/pbuf failure harness **63/63**, early-fallback harness **6/6**, project host suite **41/41**, NSS status parser **79 PASS / 0 SKIP / 0 FAIL**, and the AX23 NSS defaults suite PASS. Pbuf and memory-profile mismatch cases were negative controls. The NSS status parser used the pinned reference `qca-ppe-nss/src/qca_ppe_nss.c` source through a temporary local build-tree fixture.
- **TARGET COMPILED:** cached Linux 6.18.55, mac80211/backports 7.2 with `CONFIG_ATH11K_NSS_SUPPORT=y`, ath11k/ath11k_ahb module links and modpost, and updated `nss-tools-dwmac` package compile all passed. A scratch AX23 DTB was separately preprocessed against the exact cached OpenWrt base includes and compiled with the target kernel DTC. No firmware image or final rootfs was produced; the final installed-DTB/autoload inventory remains unverified.
- **HARDWARE VERIFIED:** no active Wi-Fi NSS on AX23, no Q6 crash loop, peer churn, repeated restart or memory-pressure run.
- The scratch DTB had six nonfatal DTC warnings: three from the intentional NSS node names/addresses and three upstream QFPROM duplicate unit addresses. It had no unresolved phandle errors. Its 8 MiB NSS and 48 MiB WCSS reservations, both Wi-Fi NSS capability flags and both radio memory-mode values were confirmed in the compiled blob; see the build manifest/hash. These checks do not replace extraction from the final image or live `/proc/iomem` evidence.

## Final activation-path correction — 2026-12-10

The compiled target DTB names its SoC root `/soc@0`; the first helper version searched only `/soc` and could not arm even with a correct tree. The final helper searches `soc*`, requires a matching NSS node, and checks both Wi-Fi capability flags. The fixture now uses `/soc@0`. Activation, early-fallback, and project host suites pass 63/63, 6/6 and 41/41; the NSS parser passes 79/79 with the pinned fixture; the pbuf ownership suite passes 3/3. The final NSS tools package compile contains the exact helper source hash recorded in the build manifest.

The experiment remains reboot-only. A failed armed boot may leave Wi-Fi unprobed; recovery is configuration reset and reboot if reachable, otherwise the tester needs the prevalidated console/recovery path. No live Q6/ath11k unload was added. This mechanism is source-reviewed and target-compiled, not hardware-validated.

## Final ownership-race correction — 2026-12-10

The last source pass found that `nss-dwmac-up`'s old nft-flowtable check was only a warning after `modprobe ecm`. The AX23 experiment now performs a second flow-ownership check immediately before ECM registration. If software/hardware flow offload is enabled, nft inspection is unavailable, or an active nft flowtable is present, it records `failed_flow_ownership` and exits without loading ECM. This avoids starting ECM alongside an already-active Linux flowtable in the tested startup path.

The radio may already have been probed on the NSS path when this later gate fails. Do not attempt live Q6/ath11k unloading or ownership reassignment. If reachable, request host Wi-Fi with `nss-wifi-experiment disable` and reboot; otherwise use only the separately validated recovery method for that unit. An administrator can still create a custom flowtable after this check; do not make runtime firewall changes that introduce one during the experiment. No automatic live rollback or flowtable rewrite is implemented.

Updated source-tested evidence: activation/flow-ownership harness **79/79**, early fallback **6/6**, project host suite **41/41**, and final `nss-tools-dwmac` package compile exit **0**, with packaged `nss-dwmac-up` and experiment helper byte-identical to source. This does not establish a safe live flow path on hardware. Stage 4a gates on the same AX23, firmware ABI, WIFILI packet counters, memory, throughput, Q6 recovery and 48–72-hour stability remain mandatory.

These final counts supersede the earlier 63/63 activation result in this report.
