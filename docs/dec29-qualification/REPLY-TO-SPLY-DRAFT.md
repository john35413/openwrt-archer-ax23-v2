# Draft only

Hi Sply,

Thanks for the NAND test2 work and the corrected OEM Q6 documentation. I checked the published digest and packaged scripts. The original checker passes, while a stricter local checker remains incomplete on the two board-input provenance hashes. The selected payloads differ from the signed EU 1.1.2 templates by 25 and 93 bytes. Could you confirm the input-to-release hash match and the non-sensitive source/packing record? No ART or raw board files are needed.

I committed two host checker fixes and a separate optional watchdog freshness correction locally. The watchdog change passed 12 isolated ARP cases after correcting an initial reconnect failure. The full host suite passed 315/315, with no skips. These changes are absent from test2. A rebuild is only needed to include the watchdog correction or if the existing image cannot meet the test prerequisites.

For now I would hold the family-C NAND test until the exact slot, effective radio-disabled configuration and a recovery path for early resets are independently established. Your earlier HTTP recovery and A/B results are useful evidence, but the test2 watchdog can still falsely confirm a stale neighbour and cannot recover an early reset. Once the gates are met, a supervised wired-only test with a communicating wired client and routed traffic counters is the next step. Please keep host Wi-Fi separate until board provenance and own-unit calibration are verified. Wi-Fi NSS on family C remains unqualified.

The stock Q6 layout differs from the port, and the corrected boot-args interpretation does not justify changing carveouts. No physical rollback or new throughput result was established in this review.

Best,
Giannis
