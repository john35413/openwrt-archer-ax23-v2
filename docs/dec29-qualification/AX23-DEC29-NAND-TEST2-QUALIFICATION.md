# NAND test2 packaged qualification

## Inputs and result

The [test2 release](https://github.com/Sply-Dev/openwrt-archer-ax23-v2/releases/tag/v0.8.1-nand-test2) publishes the sysupgrade file with SHA-256 `9e26b15b49bbc93b13ffdc85d2642843ce524df898e2259ead4c99ca0132105c`. Downloaded file and GitHub asset digest agree. Test1 SHA-256 is `98a3936f2f602b13dfb9edaabf9440ef535b9b0b60495e56a2e789cc29e7c196`. Both files were inspected directly.

The checker at `bc77092` passed test2 with staged `platform.sh`, `nand.sh`, and pbuf init. The AHB module digest `2027b43d92b9dda36719e960932dd92e7619376898c468637904dc411d1158bd` is identical to test1 and the prior independently checked expectation in the Dec 24 log. This is continuity evidence, not a fresh source-to-binary rebuild.

Checks cover exact tar members, board metadata, FIT data hashes, kernel release 6.18.55, SquashFS extraction, DTB compatibility, non-overlapping reservations, mode 2 on both radios, 16 NAND partitions, built-in Realtek/tagger entries, required modules, autoload paths, installed scripts and first-boot settings. The sysupgrade image intentionally has writable upgrade partitions. It is not a read-only RAM-test FIT.

## Differences

The two compiled DTBs are byte-identical, SHA-256 `906bd1023d0941d1ab52c53705d2965a06e45fb42a8ccf4d2fcfd43c146f8db4`. Decompressed kernel hashes differ, `436f338d1fe26797c019668628283ef2273743b5cc9a0515b3b8dd2d455bf64b` and `3ba9b2a5b15b2fce2af20208c4b1b03939baab08bcda1a5f5b704d939ec383a2`. No embedded IKCONFIG was found. Kernel package build identifiers also differ.

Rootfs inventory shows removal of `mt7915e`, `mt76` and `mt76-connac-lib` modules, their package lists and the mt7915e autoload entry. Watchdog init and program changed. APK world, installed database and scripts archive reflect packaging changes. `qca-nss-netlink.ko` differs only in the `.rodata.str1.8` section among ELF section payloads compared; its .text, .rodata and .data are identical. Its precise build-time string difference is not attributed to a source change. See inventories and `netlink-sections.log`.

The source delta from `d264a49` to `bc77092` contains stage capture changes, packaged-image checking, removal of MediaTek autoload, optional client validation and test-only activation of that validation. Test1 fails the test2 checker for the older watchdog scripts and the transitive mt7915e NSS autoload. This is an expected negative control.

The local checker fix rejects a first-boot script that commits settings and then fails. A failing-first test demonstrated the previous false PASS. The pinned topology script intentionally exits 1 when the AX23 switch is unbound, so that one exact deferral is preserved. A separate local watchdog correction is described in the watchdog review. The published image is unchanged.

The local checker now also requires both board containers and independently supplied hashes. The original checker did not establish their provenance. The published test2 is INCOMPLETE under the strengthened gate until trusted build-input hashes are available. See board-provenance.log and board-scopes.log. A hash computed from the image itself cannot satisfy the provenance question.

## Scope and limitations

The image includes NSS modules and firmware. Installed boot scripts match the committed files and the staged pbuf init. Static inspection does not prove that NSS starts successfully or that hardware forwarding works. A complete source-to-binary reproduction and actual kernel .config remain unavailable under the local disk-space constraint. No flash, router access or firmware compilation was performed.
