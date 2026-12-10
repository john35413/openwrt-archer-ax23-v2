# AX23 staged RAM-test diagnostics

`ax23-stage-capture.sh` is a passive, one-stage-at-a-time evidence collector
for the Stage 4a RAM-only diagnostic image. It never runs service commands,
loads or unloads modules, writes UCI, changes wireless state, writes NAND,
attaches/detaches UBI, or saves a file on the router. Redirect its output to
the operator PC. It does not replace the artifact checker or physical safety
review.

Each capture includes UTC time, the OpenWrt revision, board identifier, the
operator-supplied image SHA-256, and hardware family/revision. Do not supply a
serial number, MAC address, SSID, public IP, or credentials. Only the aggregate
lines from `nss-status` are emitted; selected kernel log lines are sanitized.

## Invocation

From the PC, provide the exact image hash and the physical board revision (for
example, `AX23-EU-V2-family-C`). Transfer the script over SSH stdin so it is
not installed on the router:

```sh
ssh root@192.168.1.1 \
  "AX23_TEST_IMAGE_SHA256='<64-hex-image-sha256>' AX23_HARDWARE_REVISION='AX23-EU-V2-family-C' sh -s A" \
  < ax23-stage-capture.sh > stage-A.txt
```

Use the same image hash and hardware revision for every stage. Exit status 0
means PASS, 1 means FAIL, and 2 means UNKNOWN; only PASS permits the operator
to consider the next stage. A capture command tests exactly one stage and
never automatically advances. Preserve before/after output on the PC and
compare stages from the same boot.

Stages E onward also require the directly captured M1 data to be copied into
the command environment: `AX23_M1_KIB`, `AX23_M1_IMAGE_SHA256`,
`AX23_M1_HARDWARE_REVISION`, and `AX23_M1_CAPTURED_UTC`. Stage I additionally
requires `AX23_M2_KIB`, `AX23_M2_IMAGE_SHA256`,
`AX23_M2_HARDWARE_REVISION`, and `AX23_M2_CAPTURED_UTC`. This explicit handoff
prevents a value from a different image, device, or boot from satisfying a
later gate. The evidence files remain on the PC.

## Stages and operator actions

| Stage | What the capture verifies | Separate operator action, if any |
| --- | --- | --- |
| A | RAM root, the RAM-test DT marker, exactly 16 MTD partitions with the Linux `MTD_WRITEABLE` flag clear, no attached UBI, no ath11k module loaded, and manual NSS/Wi-Fi-offload defaults | Initial observation only. Do not continue if a partition is writable or UBI is attached. Linux MTD flags do not establish stock bootloader TFTP, RAM execution, bootcount, or environment-write behavior. |
| B | Live NSS 12.2 identity, advancing heartbeat, started firmware ports, VLAN/DSA NSS nodes, ECM loaded, active datapath verdict, nonzero extra pbuf configuration, and `manual_activation=0` for this boot | With UART/recovery console attached, explicitly clear only the volatile flag, start NSS, then restart networking. Never run `uci commit`. These commands can disrupt Ethernet; the tool only prints them. |
| C | Software and hardware software-flow-offload UCI settings explicitly zero, and no current nft flowtable | Keep firewall/flowtable configuration fixed. Direct administrative nft changes can add a table after this snapshot; that unsupported operation remains outside this protection model. |
| D | Rechecks B/C, verifies no ath11k/ath11k_ahb/ath11k_pci module is loaded, requires Wi-Fi NSS disabled, then directly reads pre-ath11k `MemAvailable` | This is M1. Proceed only at or above **37 MiB (37,888 kB)**. The tool withholds M1 if the wired plane or any prerequisite is incomplete. |
| E | ath11k core loaded while `ath11k_ahb` has not probed; checks the recorded M1 is from this image and hardware | After D passes, operator runs `modprobe ath11k`. Tool does not load it. |
| F | Reads back `debug_mask=0x61` (97) and `nss_offload=0` while AHB is still absent | If needed, operator runs `echo 0x61 > /sys/module/ath11k/parameters/debug_mask`, reads the value back (97 or `0x61`) and checks `nss_offload` reads 0. Stop on mismatch. Do not probe AHB before this stage passes. |
| G | ath11k AHB loaded, two PHYs registered, and selected QSEE/Q6/QMI/ath11k error logs | Operator runs `modprobe ath11k_ahb` only after F passes. Two PHYs and clean selected logs are not proof of recovery or long-term stability. |
| H | Two PHYs remain, runtime/configured Wi-Fi offload is zero, and directly reads post-radio `MemAvailable` | This is M2. Proceed only at or above **16 MiB (16,384 kB)**. This diagnostic floor is not a production Wi-Fi NSS memory guarantee. |
| I | Checks the operator-recorded M1/M2 values match this image and hardware | Reports NOT APPLICABLE for activation. Wi-Fi NSS activation is a separate reviewed next-boot experiment; this tool will never arm it. |
| J | Emits aggregate wired/Wi-Fi NSS status for a named before/after traffic capture | Compare both captures. A positive per-radio counter delta during controlled traffic is required; configured `wifi_offload=1` or cumulative nonzero counters alone are not proof. |

The AX21 v5 evidence can validate the diagnostic procedure on that device, but
does not validate the AX23 family-C boot path or its switch/QSEE behavior.
Keep those hardware results separate.

## Wired NSS M1 interpretation

M1 is valid only after the wired NSS plane is fully initialized, including
network restart and live DSA/VLAN nodes, ECM, advancing NSS heartbeat and
pbuf setup. Stage B checks those current-state signatures. If any are absent,
the result is not M1. M1 must be captured before `ath11k` loads. The prior
84.7 MiB estimate is a projection and must never be entered as a measured M1.

For Stage B, the printed operator sequence is `uci -q set
nss.general.manual_activation='0'`, `/etc/init.d/nss start`, then
`/etc/init.d/network restart`. Do not commit UCI. Use the recovery console:
DSA takeover can interrupt Ethernet/SSH. OpenWrt removes the Stage 4a UCI-
defaults file after it succeeds; if it is still present, startup remains
fail-closed. On failure after takeover, do not detach NSS live; return to the
bootloader and restart the disposable RAM test only after the board's
bootloader recovery path has been confirmed.

The collector does not run `network restart`, `modprobe`, `uci`, `nft`,
`sysctl`, service stop/start, or an activation script. These commands can
change live state and remain explicit operator actions under the handoff.

## Safety limitations

* The read-only marker and all-16-partition check establish Linux-side MTD
  protection for this booted DT. They do not prove stock U-Boot behavior.
* An initramfs consumes RAM. Stage D/H measurements from the RAM-test image
  are not installed-firmware memory measurements.
* The UBI check is observational. If a UBI device is present, stop; do not
  ask the tool to detach it.
* The script does not maintain a persistent state file. Stages after D require
  the operator to carry the timestamped, same-image M1 record forward.
* Stage J counter snapshots are cumulative. Only a before/after delta during a
  controlled workload can provide packet-path evidence.
* `nss-status` and debugfs availability vary with image configuration. Missing
  evidence is UNKNOWN, never silently PASS.

## Host regression tests

Run the sanitized workflow fixtures from the repository root:

```sh
python3 tests/host/test_ax23_stage_capture.py
```

The fixtures cover valid read-only boot, writable NAND and UBI negative
controls, incomplete NSS/M1 rejection, M1 ordering, nft flowtable conflict,
ath11k/debug-mask ordering, radio count, M2 floors, non-activating Stage I,
and the distinction between cumulative counters and measured deltas.
