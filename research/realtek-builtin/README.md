# AX23 v2 built-in Realtek DSA alternative

This is a compile-only discriminator for the reported family-C AX23 v2 bootloop. It is not a proposed fix and does not establish that the Realtek module transition caused the reset.

## Pinned inputs and scope

- Parent candidate: `research/dec10-final-integrated` at `b10f3305cbdc6e9a81f82def5ac9d4ed0deae9a0`.
- OpenWrt core: `98b1185d039344553aaf8270d0661cfad4f0a54d`.
- NSS reference: `13b4ecfdaf944be08f4bc467b88ef5744e155f4d`.
- Kernel: Linux 6.18.55, GCC 14.4.0, ARM64 OpenWrt target toolchain.
- Hardware hypothesis: AX23 family-C RTL8367S. The same RTL8365MB driver lists RTL8367S-VB support, but this experiment isolates the reported family-C reset.

The only intentional runtime difference is moving the native Realtek DSA core, RTL8365MB switch driver, RTL8_4 tagger and Realtek PHY from modules to built-in initialization. SMI is disabled because the AX23 v2 DTS uses the MDIO interface and has no matching SMI switch node. Do not infer causation from a boot difference alone.

## Configuration and package staging

Apply `linux.config.fragment` to the Linux 6.18.55 configuration. The resolved clean-copy `.config` must contain:

```text
CONFIG_NET_DSA=y
CONFIG_NET_DSA_REALTEK=y
CONFIG_NET_DSA_REALTEK_MDIO=y
CONFIG_NET_DSA_REALTEK_RTL8365MB=y
CONFIG_NET_DSA_TAG_RTL8_4=y
CONFIG_REALTEK_PHY=y
CONFIG_REGMAP=y
# CONFIG_NET_DSA_REALTEK_SMI is not set
```

Apply `openwrt.config.fragment` and `target-profile.patch` to the prepared AX23 OpenWrt tree. The resolved `make defconfig` result was `dc089973433521e1892310599f0b609244c2ce05624db88346c2fe78a9be235c`; it leaves `kmod-dsa`, `kmod-dsa-realtek`, `kmod-dsa-rtl8365mb` and `kmod-phy-realtek` unset and removes `kmod-dsa-rtl8365mb` from the AX23 device package list. This resolves package selection only; no rootfs/package archive was built for the variant. Keep `kmod-libphy` and `kmod-regmap-core` if other selected packages need them; do not remove them globally without resolving package dependencies.

Source evidence at the pinned OpenWrt tree:

- `drivers/net/dsa/realtek/Kconfig`: `NET_DSA_REALTEK` depends on `NET_DSA`, selects `REALTEK_PHY` and `REGMAP`; RTL8365MB depends on MDIO or SMI and selects `NET_DSA_TAG_RTL8_4`.
- `package/kernel/linux/modules/netdevices.mk`: `kmod-dsa-realtek` forces both MDIO and SMI when packaged; `kmod-dsa-rtl8365mb` packages the driver/tagger modules and autoloads `rtl8365mb` at priority 42; `kmod-phy-realtek` packages `realtek.ko`.
- `target/linux/qualcommax/dts/ipq5018-archer-ax23-v2.dts`: the native switch topology is MDIO-based.

## Compile status

A clean-copy Linux target build completed `make clean`, `olddefconfig`, then `make Image modules`. The clean resolved `.config` has the values above. `vmlinux` contains `realtek_mdio_probe`, `rtl8365mb_get_family`, `rtl8365mb_8021q_rcv`, `rtl8365mb_init`, and the RTL8365MB initcall; Realtek driver modules are absent from `modules.order` and from the Realtek module output directories. `verify-built-artifacts.sh BUILD_TREE` checks these properties and prints SHA-256 values.

Artifact SHA-256 values from the verified clean-copy build:

| Artifact | SHA-256 |
|---|---|
| `arch/arm64/boot/Image` | `6f9ddaf6290f0070b0436c9f6d45960a70cc22e273470ad1812620bf58bca896` |
| `vmlinux` | `dbe51152b512c6f1e854712cbb7f6bffac67fdf94cd4bd46bbce8591d0f349ec` |
| `Module.symvers` | `21b3880a6efd9116fc7379496a0f3d83805a244865e60433bfd075749a12d0e` |
| `.config` | `c064e3cbab3fc5f8e091b858e367b57818bde3fdabc7ce6934dcd015462660ec` |

The configuration-resolution SHA above belongs to the separate OpenWrt `make defconfig` result. No OpenWrt target package, rootfs, DTB, FIT, installable image or hardware probe was produced by this variant. Native MDIO/DSA probe order, NSS switch takeover and family-C operation remain unverified.

## Controlled A/B

After the same-device Stage 4a RAM-only gates pass and a family-C AX23 with UART is available, compare the known module configuration with this built-in configuration using identical NSS source, firmware, kernel options outside the Realtek group, radios disabled initially, network and boot sequence. Capture UART from reset through native DSA and NSS takeover. Record switch MDIO probe/bind, family detection, LAN/SSH, NSS switch handoff, M1/M2, warnings and reset cause. Do not install either experiment persistently; stop on an unexpected reset, switch mismatch, loss of recovery access, or any failed Stage 4a gate.
