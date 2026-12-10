# AX23 Wi-Fi NSS activation procedure

**This is for a future authorized tester, not permission to run the experiment now.** Do not begin until the corrected Stage 4a artifact has passed all applicable gates on the exact AX23 v2 unit being tested and the builder has verified the compiled DTB, rootfs module-autoload inventory, firmware/package inputs, image integrity and SHA-256. AX21 UART results are not an AX23 gate.

## Safety envelope

- Start from a known-good, installed wired-NSS/host-Wi-Fi image with a recovery path already demonstrated for that exact board.
- No NAND install or boot-slot change is part of this test. Stage 4a approval covers only its authorized RAM-only diagnostic image; the Wi-Fi NSS activation test needs a separately reviewed artifact and explicit authorization.
- Keep M1 ≥37 MiB and M2 ≥16 MiB unchanged. These are Stage 4a diagnostic gates, not production Wi-Fi NSS memory guarantees.
- Preserve the current memory profiles. The helper accepts only `nss.general.mem_profile=auto/256m` and `pbuf.opt.memory_profile=auto/256mb`; it does not rewrite either setting. After the pbuf service runs, the AX23 experiment requires `extra_pbuf_core0=800000`, `n2h_high_water_core0=16336`, and `n2h_wifi_pool_buf=0`. A mismatch refuses the ath11k AHB probe; do not lower or override the values to make the check pass.
- The helper reads `/etc/nss/wifi-stage4a-gates`, but this record is not cryptographically bound to the running kernel. Confirm the current image's exact SHA-256 and the same-device gate evidence outside the router before entering the record.
- Do not use a manual `modprobe ath11k_ahb`, live `rmmod`, live Q6 stop, or live switch/tagger change. The supported transition is explicit UCI preparation then reboot.
- Do not proceed if the Stage 4a family-C AX23 bootloop remains unresolved for the test unit or if console/recovery is not available as required by the approved plan.

## Preparation on the known host-Wi-Fi boot

Capture the actual current configuration before changing anything:

```sh
date -Is
cat /tmp/sysinfo/board_name
cat /proc/cmdline
sha256sum /boot/* 2>/dev/null
uci show nss
uci show wireless
cat /sys/module/ath11k/parameters/nss_offload
cat /proc/meminfo | grep -E '^(MemTotal|MemAvailable|Slab):'
nss-status -j
```

The operator must compare the running artifact digest with the approved test manifest; `sha256sum /boot/*` is only a local inventory and may not hash the active FIT on every boot layout.

Confirm that the two expected radios appear in `iw phy`, wired NSS is already started, the current host path reports `ath11k.nss_offload=0`, and `nss-status -j` shows no Wi-Fi WIFILI packet counters in this host mode. Check the NSS firmware string reported by `nss-status` against the exact approved 12.2 test input; the helper only checks a 12.2 version prefix and does not verify a firmware hash.

For the first NSS probe with no configured AP/client traffic, leave both `wifi-device` sections enabled so ath11k/Q6 can initialize. Disable every `wifi-iface` section, then commit the operator's prior config backup:

```sh
uci show wireless | sed -n 's/^wireless\.\(@wifi-iface\[[0-9][0-9]*\]\)=wifi-iface$/\1/p'
```

For each listed section, set `wireless.<section>.disabled='1'`; keep `wireless.radio0.disabled` and `wireless.radio1.disabled` unset/0. Commit and reboot once in host mode to confirm both PHYs still initialize and no AP/STA/mesh interface comes up. If the service does not report both radios ready with all VIF sections disabled, stop; do not bypass the two-radio guard. Confirm the VIF list is empty and the wireless netdev TX counters stay flat. This avoids configured beacons/data traffic; it cannot guarantee the firmware emits no internal/control transmissions.

After the host-mode check, verify the Stage 4a gate record and that `MemAvailable` is at least the unchanged 16 MiB M2 floor. Then run only:

```sh
/usr/sbin/nss-wifi-experiment prepare
uci show nss
cat /run/nss-wifi-experiment.state
```

Expected: `prepare` says the next boot is prepared and reboot is required; UCI shows `wifi_offload=1` and `wifi_activation=experimental`; current `/sys/module/ath11k/parameters/nss_offload` remains `0`; state is `reboot-required`. If any command fails or values differ, do not reboot into the experiment. Use the `disable` command and verify host mode, or restore the captured config.

## First experimental boot: no client traffic

Reboot only after the external artifact and Stage 4a checks pass. Capture UART from reset if available. After SSH becomes available, run:

```sh
cat /tmp/sysinfo/board_name
cat /sys/module/ath11k/parameters/nss_offload
grep -E '^(ath11k|ath11k_ahb|qca_nss)' /proc/modules
find /sys/class/ieee80211 -mindepth 1 -maxdepth 1 -type l -o -type d
cat /proc/meminfo | grep -E '^(MemTotal|MemAvailable|Slab):'
nss-status -j
/usr/sbin/nss-wifi-experiment status
/usr/sbin/nss-wifi-experiment pbuf-check
/usr/sbin/nss-wifi-experiment diagnostics
dmesg | grep -Ei 'qmi|q6|wcss|ath11k|wifili|NSS 256 MiB|mem_seg|failed|error|warn'
```

Expected at this stage: correct AX23 board, 12.2 firmware string, compatible 256 MiB profiles, the three expected pbuf sysctls, `nss_offload=1`, `ath11k_ahb` loaded, two PHYs, M2 ≥16 MiB, healthy Q6/QMI/ath11k probe messages, no AP/STA/mesh VIFs and no client traffic. The activation state should remain `initialized_waiting_for_traffic`; `datapath_evidence=none` is expected without traffic. `ecm_flow_ownership_at_check=clear` is a point-in-time check only. If it reports `conflict_or_unverified` or `ownership_conflict_or_unverified_reboot_required`, stop; do not try to repair flow ownership live. Restore host mode and reboot when reachable. This is not a successful Wi-Fi data-path test.

M1 must be ≥37 MiB at the helper's second preflight immediately before `ath11k_ahb` binds, after pbuf/profile setup. The helper prints this in startup logs; collect the full log. Do not infer M1 from a later `/proc/meminfo` sample. M2 is checked after both PHYs initialize. Stop if either is below threshold.

If the pbuf guard fails, the experiment must leave ath11k AHB unprobed. Stop and use the documented host-mode reboot recovery; do not manually load modules or edit live sysctls to bypass the gate.

## Controlled packet-path validation

Only after the no-VIF boot passed and the operator explicitly approves active RF testing:

| Phase | Build/runtime mode | Fixed controls |
|---|---|---|
| A | Public non-NSS/Mixed-Control baseline; host Wi-Fi | Record its exact artifact and settings; no NSS firmware or NSS reserved-memory additions beyond that baseline |
| B | Wired NSS active, `wifi_offload=0`, host ath11k | Record the wired-NSS image hash and the same Wi-Fi/firewall/client setup |
| C | Same wired-NSS image, `wifi_offload=1`, explicit experiment marker | Only Wi-Fi datapath ownership changes from phase B; keep flow offload, packet steering, IRQ policy, SQM, RF channel/width, client, RSSI and traffic schedule fixed |

Phase A is a general reference. The B-to-C comparison isolates the Wi-Fi NSS transition. Do not compare B and C if the NSS firmware, 256 MiB profile, packet steering, software flow offload, IRQ affinity or pool settings changed between reboots.

1. Enable one test `wifi-iface` on one radio using the saved pre-test configuration. Use an isolated test SSID/VLAN without production clients, credentials or guest network exposure. Keep the second radio's test VIF disabled initially.
2. Connect one controlled client. Capture `nss-status -j` and `nss-wifi-experiment diagnostics` before/after a fixed short transfer. Require nonzero WIFILI counters for the test radio, and confirm the corresponding host/netdev, NSS exception and ECM/flow counts behave consistently. A module parameter or heartbeat alone is insufficient.
3. Repeat with the other radio, then both radios, one client each. Verify packet counts increase on each PDEV and no unexplained host/NSS duplicate ownership, packet loss, Q6 reset, invalid TX release, DMA error, or memory-floor breach occurs.
4. Run TCP and UDP in both directions. Record goodput, unloaded/loaded RTT p50/p95/p99, jitter/loss, CPU/softirq per core, IRQ distribution, RX/TX errors, host/NSS counters, available memory/slab/buddy info and temperature. Use a local routed topology; do not use LAN switching alone as a forwarding benchmark.
5. Compare against the same image and same settings with Wi-Fi offload disabled after a reboot. Keep wired NSS, software flow offload, packet steering, IRQ affinity, SQM, channel, width, regulatory domain, client, RSSI and WAN/test path fixed. Alternate test order if practical.
6. Add multiple simultaneous clients, mixed traffic, sustained load, VIF stop/start, station join/leave churn and a controlled recovery test only after single-radio behavior is clean. Do not simulate a Q6 crash until a console/recovery path is available and the tester explicitly approves.

Each phase needs repeated measurements. Record exact configuration and hashes; do not combine this data with ISP-ceiling results as an independent maximum-throughput claim.

## Failure and recovery

Stop immediately for a failed image/hash check, missing firmware/DT capability, M1/M2 breach, only one PHY, QMI/QSEE/remoteproc failure, `-ENOMEM`, repeated allocation failures, kernel warning/oops, radio reset, resource/completion error, unexpected active VIF, counters contradicting the selected path, loss of SSH, or persistent packet loss/stall.

If the system remains reachable:

```sh
/usr/sbin/nss-wifi-experiment disable
uci show nss
cat /run/nss-wifi-experiment.state
```

Expected: `wifi_offload=0`, no `wifi_activation` key, running kernel parameter remains unchanged, and the tool states that a reboot is required. Reboot only after verifying the saved values. Do not unload Q6 or ath11k in place. If the device is not reachable, follow the exact prevalidated recovery method for that test unit; do not assume watchdog, A/B fallback, U-Boot write behavior or an unverified stock bootloader is safe.

## Stability gate

No daily-use recommendation until a same-device 48–72-hour test has no kernel warnings/oops, OOM or allocation stalls, memory-floor violations, unhandled radio/Q6 recovery, peer/VDEV accumulation, wired instability, or meaningful throughput/latency regressions. The initial short diagnostic and packet tests are not a substitute.

## Registration evidence boundary — 2026-12-10

During the no-VIF, no-transmission initialization check, two PHYs plus `ath11k.nss_offload=1` mean only that the driver probe completed. They do not prove WIFILI radio registration. `nss-status` intentionally reports packet evidence as unverified until per-radio WIFILI counters advance; the counters are cumulative since boot, not a live-flow indicator. Collect its JSON and the on-demand diagnostic output before and after each controlled radio test. If counters remain zero, VDEV/radio registration is not confirmed; stop and capture QMI, Q6, WIFILI and ath11k logs rather than treating the configuration flag or heartbeat as success.

## ECM flow-ownership stop condition — 2026-12-10

Keep `firewall.@defaults[0].flow_offloading=0` and `flow_offloading_hw=0`, and do not add custom nft flowtables during the experimental run. The tool preserves existing settings and refuses preparation rather than silently changing them. On the experiment boot it rechecks the settings and active flowtables immediately before ECM registration. If the log reports `failed_flow_ownership` or says ECM was not loaded, stop traffic tests; Wi-Fi NSS may already be initialized, so do not unload ath11k/Q6 or change ownership live. If SSH is available, run `nss-wifi-experiment disable`, verify `wifi_offload=0` and the marker is removed, then reboot. If not reachable, use the prevalidated recovery method for that exact unit.

This check protects the activation sequence at the point ECM is loaded. It cannot stop an administrator or later service from creating a custom nft flowtable after that point. Avoid firewall changes during the experiment; the later `nss-dwmac-up` warning is diagnostic only and does not provide live rollback.

Latest offline check: activation suite **79 checks, 0 failures**, including late-flowtable and pre-ECM ordering cases; fallback **6/6**; host suite **41/41**; final target package compile exit **0**. No hardware test is authorized by this document. Stage 4a gates on the same AX23 must pass before any diagnostic activation.

These final counts supersede the earlier 63/63 activation result in the validation section above.
