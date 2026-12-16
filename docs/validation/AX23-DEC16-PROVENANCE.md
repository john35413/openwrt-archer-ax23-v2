# Dec 16 ramtest-4 provenance register

Supplied by Sply-Dev in Issue #10 comment 7770245287; checksums computed independently. Neither file is copied into this repository.

| Item | SHA256 | Class |
|---|---|---|
| [`999-999-06-...-root-pd-notifier.patch`](https://github.com/user-attachments/files/36436971/999-999-06-ax23-ath11k-ahb-avoid-null-ab-in-root-pd-notifier.patch) | `ecaece59075b8112a7187dbe65eda83a9400191099b946e552986a21bfcb6493` | FILE VERIFIED, SOURCE REVIEWED |
| [`openwrt-config.txt`](https://github.com/user-attachments/files/36436972/openwrt-config.txt) | `af3475fa9c2c1a80fa8dcaf3dd733b47501cdf60a8862be6ad8a8000b786b16e` | FILE VERIFIED, CONTENTS REVIEWED |
| Both files being the ones used to build both images | - | MAINTAINER REPORTED (not reproduced by a build) |

**Patch.** One hunk in `ahb.c`; applies cleanly to the pinned source. It replaces `ath11k_dbg(NULL, ...)`, which can dereference a NULL `ab` in `__ath11k_dbg()` and its trace event, with `dev_printk` on the root PD's remoteproc device. The reference is taken (`rproc_get_by_phandle`) before the notifier is registered and put after it is unregistered; unregistration is an SRCU chain unregister, which waits for running callbacks. `ath11k_dbg_str` and `ath11k_debug_mask` are declared outside `CPTCFG_ATH11K_DEBUG`, so both configurations type-check. Code lines equal our earlier proposal. Only behaviour change: this one message no longer emits the ath11k trace event. Not recompiled.

**Config.** `qualcommax/ipq50xx`, Linux 6.18, ZSTD initramfs, `ATH_DEBUG=y`, ath11k AHB with NSS and the 256M profile, NSS LOW profile, ECM, RTL8365MB DSA, `qca-dwmac-nss`, `ethtool`, `ip-full`, `iw`. All 19 lines required by `build-refb-ramtest.sh` present; no LuCI/uhttpd. Every installed package in all three images (ON-3b, correctness, experiment) is selected; ON-3b and correctness have the same package names and versions. `iperf3` and `tcpdump` are not in the images. No ON-3b `.config` of our own exists to diff, so "same as ON-3b" stays MAINTAINER REPORTED. `ATH_DEBUG=y` explains why the image `ath11k` modules differ from our Dec 15 compile.

**Part A.** Not run: it compares each image with its unarmed original. The correctness original was overwritten. The other two would add little: the published images' kernels, rootfs and DTBs were inspected directly, and their read-only state is verified without the originals. Not requested.
