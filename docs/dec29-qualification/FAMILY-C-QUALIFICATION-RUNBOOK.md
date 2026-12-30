# Family C qualification runbook

**HOLD.** This is an operator checklist, not authorization to flash. Stop
unless the owner independently establishes every prerequisite below.
No live device was accessed for this review.

## Before any persistent test

- Confirm exact AX23 v2 family C, RTL8367S, running release, active slot,
  attached UBI and intended inactive slot. Confirm the old platform script's
  write/restore ordering and preserve a working slot and settings backup.
- Verify the exact test image digest and device compatibility, stock signed
  recovery image and locally available known-good image. Verify how HTTP
  recovery is entered, what it writes and how to return to the known-good
  slot. Stable power, physical access and a wired IPv4 client are mandatory.
  Without UART, establish a credible recovery route for pre-userspace resets.
- Check the built image's effective radio-disabled defaults, autoload inventory,
  restored settings and Wi-Fi NSS disabled state. Verify watchdog activation,
  confirmation state and test-only LAN-client policy. The shipped test2
  watchdog can falsely confirm stale neighbours. Prefer the corrected next
  revision after artifact verification. Never infer physical rollback.
- Review [recovery details](FAMILY-C-RECOVERY-CHECKLIST.md). If any gate is
  unknown, stop. Do not treat a successful HTTP recovery on another unit as
  proof for this unit.

## Read-only observations on an authorized running system

Run locally on the router. These commands do not change slots or configuration.
Missing commands or data mean UNKNOWN and require manual review.

```sh
cat /etc/openwrt_release
cat /proc/mtd
fw_printenv -n tp_boot_idx
cat /proc/meminfo | grep -E '^(MemAvailable|MemFree|Slab):'
cat /proc/uptime
ax23-confirm-boot --status
uci -q get nss.general.wifi_offload
lsmod | grep -E 'ath11k|qca_nss|qca_dsa_nss|ecm'
ip -s link show
logread -e ax23-watchdog
nss-status -j
```

For wired-only first boot, expect `wifi_offload=0`, no ath11k loaded, and
no unexpected radio activation. Check the actual first-boot scripts and
autoload policy as well as runtime state. Record switch probe, rootfs mount,
NSS/ECM initialization and watchdog log times. A loaded module alone does
not prove acceleration. Check NSS counters before and after routed traffic.

From an independent wired LAN client, ping the router's actual LAN address,
open SSH and verify routed connectivity to a controlled WAN endpoint.
Record counter deltas, link errors, memory and watchdog status. Confirm
that client reachability holds throughout the watchdog window. Local HTTP
and link-up checks alone cannot establish external connectivity.

Only after stable wired operation and a verified recovery route, record
one supervised warm reboot and one cold boot as separate observations.
Capture boot timing, slot, client reachability and confirmation each time.
Do not deliberately trigger rollback on an unqualified unit. A persisted
confirmation may disarm the watchdog on later boots; inspect its status.

## Abort

Stop on ambiguous slot, unexpected radio or NSS Wi-Fi activation, repeated
reset, loss of LAN, failed routed connectivity, unexpected confirmation,
kernel oops, allocation failures or unavailable recovery. Do not attempt
live driver teardown. Use only the independently verified recovery procedure
for this unit. Preserve logs locally and redact addresses and identifiers
before sharing. Never collect ART or raw calibration.
