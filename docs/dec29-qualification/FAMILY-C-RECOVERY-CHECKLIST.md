# Family C recovery qualification

Decision: HOLD for persistent wired-only testing. The owner reports AX23 v2
family C, RTL8367S, Qualcomm U-Boot 2016, no UART, slot 0 active and slot 1
inactive, running v0.7-4-pr7. These are owner reports, not a live inspection.
Secure-boot fuse state is inferred and remains unverified.

## Before any owner-authorized flash

1. Verify the unit, hardware revision, actual running release, current boot
   index, attached UBI and partition map agree. Verify the intended destination
   is inactive. Preserve the working slot, configuration and factory data.
   Never assume the reported slot values still apply.
2. Verify test2's SHA-256 and the exact device compatibility and image type.
   Obtain stable power, physical access and a wired client. Confirm the
   known-good stock 1.1.2 recovery image is signed, for the exact regional
   hardware, locally available and accepted by the unit's recovery path.
   The reported v0.7-4-pr7 sysupgrade SHA-256 is
   `7af7d258c4691a38af12978dda1a9279912e4096cc175d48dfadc5f4b65eb37c`.
   Check its compatibility and availability independently.
3. Confirm recovery entry, expected HTTP address, target slot and a way to
   recover the other slot after stock recovery. Sply reports reset at power-on
   and HTTP 192.168.0.1, with stock recovery writing slot 0 and selecting index
   0. Previous successful HTTP recovery is reported for two units. Confirm
   this applies now to this exact unit. There is no UART fallback here.
   If a reliable recovery path for an early boot failure cannot be established,
   stop. Manual HTTP recovery and automatic watchdog rollback are separate.
4. Inspect the running release's platform.sh and sysupgrade behavior.
   The v0.7-4-pr7 source at
   `b10649b9957ff09d7d72441ee993e9f3ac2396a7` adds AX23 to the MR80X
   A/B case in patch 0021. That path guesses a slot on an unreadable index
   and sets tp_boot_idx after flashing but before
   nand_do_upgrade_success restores kept settings. The newer 0029 fixes
   slot agreement and restore ordering for future builds. It cannot change
   the currently running image's upgrade code.
5. A clean upgrade with no kept settings avoids the normal
   /tmp/sysupgrade.tgz restore path in the pinned OpenWrt scripts
   (`sysupgrade -n` sets SAVE_CONFIG=0). Confirm the actual running scripts
   and absence of an injected backup before relying on that assumption.
   This does not fix unsafe slot selection or power loss. A clean setup
   also loses configuration and needs local access for reconfiguration.
6. Confirm effective radio and Wi-Fi NSS inactivity, including any retained
   settings and autoload paths. The published test2 watchdog can falsely
   confirm stale neighbours. Verify its activation and confirmation state;
   never rely on it as the sole recovery path. If these conditions cannot
   be independently established, remain on the working image.

## Only after an authorized boot

Check wired client reachability, actual routed LAN/WAN traffic, NSS counter
deltas and watchdog confirmation, then inspect logs and memory. Stop for
repeated resets, loss of LAN, unexpected radio activation or partial NSS
takeover. Internal checks cannot prove external LAN connectivity. A userspace
watchdog cannot recover failures before it starts. Physical watchdog rollback
on this unit remains UNVERIFIED. Validate host Wi-Fi separately later;
family-C Wi-Fi NSS remains NO-GO.
