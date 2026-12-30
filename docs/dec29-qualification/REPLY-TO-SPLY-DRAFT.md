# Draft only

Hi Sply,

Thanks for confirming the board inputs and recovery history. I rechecked the
published test2 digest and extracted both board containers. Their hashes match
your report. Your own-ART derivation is now attested, while independent
reproduction, cross-unit and regional compatibility remain unverified. The
25/93-byte template differences do not establish corruption. No raw ART or
calibration files are needed.

The reported RTL8367S matches the family-C driver table. I also checked the
pr7 upgrade ordering: its running code can switch the boot index before
restoring kept settings. A clean no-keep upgrade avoids the normal restore
path, but please verify the actual running scripts, slot and recovery route
before any persistent test. The later 0029 cannot protect the initial upgrade.

I would hold the wired-only NAND test until the current slot, effective radio
isolation and a recovery path for early resets are confirmed on this unit.
Your HTTP recovery report is valuable, but the test2 watchdog can falsely
confirm a stale neighbour and cannot recover a failure before userspace.
Please verify the stock recovery image, target slot and how to return to the
known-good image. If those gates pass, use a wired client to check actual
routing, NSS counter deltas and watchdog status after boot. Keep host Wi-Fi
separate until local calibration and regional suitability are established.
Family-C Wi-Fi NSS remains NO-GO.

The OEM Q6 comparison supports retaining the current port's reservations.
No new performance or physical rollback result was measured.

Best,
Giannis
