# AX23 Wi-Fi NSS: smallest decisive hardware test set (RAM boot only)

**Date:** 19 December 2026. **For:** Sply or Veraxis. **Rules:** attended UART + TFTP RAM boot only; no flash, no MTD write, no `sysupgrade`, no register or flow-control change. Rollback for every step is a power cycle (the flash image was never touched). Stop on any gate in section 6.

This package adds to, and does not replace, [the Dec 15 runbook](../../AX23-DEC15-HARDWARE-TEST-RUNBOOK.md) (run order, per-run capture checklist, 4a directional sampler) and [the A/B runbook](AX23-WIFI-NSS-AB-RUNBOOK.md). Use the image built from the branch that contains `b3ae2f3`; record its sha256 and the FIT hash.

## 1. Boot and safety gates (all must hold before any traffic)

1. `ax23-ramboot-check` reports `failures=0`; all 16 MTD partitions read-only; UBI not attached read-write.
2. Boot log shows the board and switch ID. Record it: AX21 v5 family D and AX23 v2 family C are different results.
3. The firmware ready line, then `qca-dwmac-nss` status: `cat /sys/kernel/debug/qca-dwmac-nss/status` shows a line `phys_if 1: started dev=eth0 ...`.

## 2. Pbuf single-owner confirmation (new, the point of `006a42f` + `b3ae2f3`)

```sh
logread | grep -E 'AX23-pbuf|additional pbufs'
dmesg   | grep 'additional pbufs'
for f in extra_pbuf_core0 n2h_high_water_core0 n2h_wifi_pool_buf; do echo $f=$(cat /proc/sys/dev/nss/n2hcfg/$f); done
```

| Must see | Must not see |
|---|---|
| `AX23-pbuf: deferred, nss-dwmac-up sizes the pools` (the boot call stands down) | `additional pbufs of size 0` (the old early call; it appeared on both RAMTEST-4 boots) |
| exactly one `additional pbufs` line, size 802816 | `AX23-pbuf: degraded`, `NSS core not ready`, `pbuf init returned without confirmation` |
| `AX23-pbuf: completed extra=802816 high_water=16336` | a second sizing request |
| `extra_pbuf_core0=802816`, `n2h_high_water_core0=16336`, `n2h_wifi_pool_buf=0` | |

Then `/etc/init.d/qca-nss-pbuf restart` once: readbacks unchanged, no new `additional pbufs` allocation. Capture the full boot `logread` this time (it was missing on the Dec 18 retest).

## 3. Wi-Fi NSS activation evidence (experimental gate, fresh boot only)

Per the A/B runbook sections 2 and 4: the experiment state file ends at the armed/probe state, `pbuf-check` passes, and both radios register on the NSS path. Record the QCN6122 WIFILI namespace and any `RADIO_BUF_CFG` reply. A missing positive reply stays "no ACK", never inferred from silence.

## 4. Traffic set (one wired iperf3 server, receiver-side JSON at 1 s)

Order, with `echo <name> > /tmp/phase` before each and the 4a sampler running (use a 1 s period for this pass):

| Phase | Traffic |
|---|---|
| `idle` 60 s | none |
| `down`, `up`, `bidir` 120 s each | one 5 GHz client; then repeat with **4 clients in parallel** (descriptor-pressure case; the single-client run never exceeded 740 of 4096) |
| recovery 120 s after each | none |
| `wired-up` 60 s | PC on lan1 to the WAN server, TCP and 900 Mbit/s UDP, **no Wi-Fi client** (isolates the `wan` discards from Wi-Fi) |

Repeat three times with `up` before `down` once. Keep 4096 TX descriptors for every run; 8192 only as a later A/B if the 4-client run shows `tx_desc_alloc_fail` above zero.

## 5. Read-only switch and memory captures (nothing is changed)

Before traffic: `ethtool wan; ethtool -a wan; ethtool -a eth0; ethtool eth0`. During: `ethtool -S eth0 wan lan1` every second. Per phase, report deltas of `dot1dTpPortInDiscards` (wan), `s00_p06_dot3OutPauseFrames`, `eth0 mmc_rx_pause_frames` and `mmc_tx_pause_frames`, wan in/out octets. For memory: `n2h` OCM/DDR failure and free counters each second, `MemAvailable`, slab and `/proc/buddyinfo`. Analysis rules are in [the WAN/OCM analysis](AX23-DEC19-WAN-DISCARDS-AND-OCM-ANALYSIS.md).

## 6. Stop and fail conditions

Stop and power-cycle on: oops or panic, Q6 or NSS recovery event, watchdog reset, management lost, `MemAvailable` below the M1/M2 floors (37 MiB before the radio probe, 16 MiB diagnostic), any unexpected MTD write, ath11k probed before the pbuf marker. A pbuf line from the "must not see" column is a fail of the pbuf candidate, not of the hardware.

## 7. Family C (AX23 v2, RTL8367S) additions

Needs an owner-approved family C unit with UART and a working RAM boot. Before anything else follow [the family C boot-loop notes](AX23-FAMILY-C-BOOTLOOP-HYPOTHESES.md) and run the plain non-NSS RAM boot to 5 minutes idle. Then repeat sections 1, 2 and 5 only, with an extra step: `ethtool -S` must show the CPU-port pause counters moving, which has not been measured on family C. Patch `787` (EFID 0 under the 8021q tagger) applies to family C only; confirm no unicast flooding with a slow (100 Mbit/s) client on one LAN port and a gigabit client on another. Do not run any diagnostic image as an ordinary access point (published test credentials, `US` region).

## 8. Return to Sply

Boot `logread` and `dmesg`, section 2 output, the 1 s counter files, receiver JSON per run, the run table (run ID, UTC, uptime, board/switch ID, image sha256), and a one-line verdict per section.
