# Watchdog and boot safety

Test2's `etc/init.d/ax23-boot-watchdog` sets `AX23_WD_REQUIRE_LAN_CLIENT=1` for the supervised test only. The underlying program defaults to 0. Removing the test-only setting before release is an explicit policy decision. The confirmed marker in /etc persists across boots, so later failures need not rearm the watchdog.

The program waits 60 seconds, requires 30 seconds of stable local checks, and times out at 300 seconds. Local checks cover LAN up, Dropbear listening on port 22, HTTP on loopback and MemAvailable >= 25600 KiB. With the test option, it remembers non-permanent IPv4 neighbours, deletes entries, probes them and checks for REACHABLE. ICMP echo blocking does not prevent ARP. Static-address clients can qualify after communicating. IPv6-only, silent, disconnected or not-yet-discovered clients do not qualify. Multiple candidates are probed concurrently.

The packaged-script stub tests passed 8/8. Twelve isolated Linux network-namespace cases passed, including stale entries, dead LAN, delayed initialization, unplug/reconnect, ICMP blocking and IPv6-only limitations. The namespace test stubs environment writes and reboot. It does not test the physical switch, bootloader or actual slot selection.

The published REACHABLE check is a neighbour-table observation, not an authenticated end-to-end test. A Wi-Fi client on br-lan can satisfy it, and it cannot prove the WAN, every port or NSS datapath. The published script does not check deletion success, which weakens freshness. Treat this as a test guard, not a production proof.

The local research correction requires successful deletion of a present entry and accepts REACHABLE only for a candidate subsequently probed. An absent entry may be probed directly after a successful scoped lookup. Permanent entries are skipped. The old implementation falsely confirmed both a failed deletion and an unrelated reachable entry in focused fixtures. The first correction also failed the unplug/reconnect namespace case, so the absent-entry path was added. This is not in the published image and does not change the default client-check policy. Physical validation remains necessary.

No client is a legitimate healthy installation. A production policy should allow an operator-confirmed external check or a bounded local-health-only policy with its weaker guarantee explicitly visible. Do not silently force a connected client on unattended devices.

Rollback reads `tp_boot_idx`, accepts only 0 or 1, writes the opposite index with fw_setenv and requests reboot. It requires a valid environment configuration and a writable environment. A confirmed marker bypasses automatic checks until rearmed. Power loss during confirmation or environment update and actual A/B selection remain unverified. Failure before userspace, a kernel reset loop, damaged environment, or no usable recovery slot cannot be repaired by this process. U-Boot header fallback does not prove a running kernel is healthy.
