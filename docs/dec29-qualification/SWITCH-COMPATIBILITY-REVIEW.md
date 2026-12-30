# Switch compatibility review

Sply reports RTL8367S on the family-C unit. Patch
`777-02-net-dsa-realtek-rtl8365mb-add-chip-family-infrastructure.patch`
maps RTL8367S, chip 0x6367 revision 0x00a0, to family C.
Patch 777-10 adds RTL8367S-VB 0x6642 revision 0x0010 as family D.
The family-specific driver paths handle different SerDes and VLAN registers.

The AX23 DTS uses `realtek,rtl8365mb` on MDIO address 29, reset GPIO39,
and DSA port labels for WAN and LAN. The NAND configuration includes the
Realtek DSA driver and RTL8_4 tagging; test2's checked configuration has the
switch stack built in. The 802.1Q tagger and patches 777-01..10 remain
required for the selected NSS topology. Do not change the reset GPIO.

The new identification matches the intended family-C driver selection and
does not validate the port mapping, link negotiation, VLAN isolation or
NSS takeover on the published image. The test2 artifact has not been
hardware-verified on family C. Family-D RAM tests cannot establish this.
Qualification requires the owner's wired port and VLAN checks on this unit.
