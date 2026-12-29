# Stock firmware extension feasibility

The signed EU 1.1.2 image was inspected offline after RSA-PSS verification. Its kernel is a 32-bit QSDK 4.4.60 build. The vendor rootfs includes per-region board files, and the stock preinit reads per-unit calibration from ART. These files are proprietary and are not part of this deliverable.

The safest extension is external monitoring. Use documented management interfaces available on the owner's installed version, or collect client-side latency and throughput from a Raspberry Pi. Confirm API availability and read-only permissions on that version before relying on them. A separate service can analyze observations and suggest channels without changing regulatory settings.

An OpenWrt Xiaomi access point can provide a separate roaming cell on a wired LAN. Match SSID, security and VLAN design where appropriate, keep DHCP ownership unambiguous, and measure client roaming. EasyMesh interoperability with an unrelated OpenWrt AP is unverified. A Pi can collect metrics and run a controller outside the router.

Stock image signing and boot verification constrain persistent modifications. Do not replace the OEM image, bypass signature checks, downgrade or change security controls. Availability of a supported local API or plugin interface is unverified. No stock modification or flash was performed.
