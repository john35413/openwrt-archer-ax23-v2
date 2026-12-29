# Draft only

Hi Sply,

Thanks for the NAND test2 and the OEM clarification. I independently checked the published sysupgrade digest and packaged scripts. The original test2 checker passes, the two DTBs are identical, and the MediaTek autoload removal explains the relevant package change. The packaged watchdog also passed 12 isolated ARP namespace cases with reboot and environment writes stubbed.

I found and locally fixed a checker false-positive path where a first-boot script could commit values and then fail. This is a host-tool correction only. The PAGE_POOL symbol names remain in the kernel; RELAY's observed consumer disappeared with mt7915e. The exact resolved kernel config is not embedded, so I cannot certify the entire configuration.

I also isolated a watchdog correction for failed neighbour deletion and unrelated REACHABLE entries. The initial correction failed the unplug/reconnect case; the revised version passes all 12 isolated ARP cases. The final host suite passed 315 tests. These local changes are absent from test2, and physical rollback remains unverified.

I verified the EU 1.1.2 signature and inspected mp02.1. The v1 fields are PCIe index, length, user-PD ID and reset GPIO. The internal radio is absent from that boot-args list. The stock and OpenWrt memory maps differ, and I recommend no carveout changes.

The packaged board containers are structurally valid, but the selected payloads differ from the signed OEM templates. Could you confirm the trusted build-input hashes or derivation? Runtime ART calibration remains device-specific. The strengthened local checker requires independent board-input hashes.

Family C wired-only testing is conditional on your recovery prerequisites and a communicating LAN client. Real rollback and early boot remain unverified. Wi-Fi NSS on family C stays NO-GO. The next useful evidence is a supervised boot and routed wired benchmarks with counter deltas; host Wi-Fi should be tested separately.

Best,
Giannis
