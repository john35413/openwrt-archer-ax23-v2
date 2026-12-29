# Offline evidence

The published test2 artifact is pinned by SHA-256 `9e26b15b49bbc93b13ffdc85d2642843ce524df898e2259ead4c99ca0132105c`. Its source is `bc770922f587a6c5eb0005b889a021e4db58c105`. The two watchdog changes and the checker changes in this branch are absent from that artifact.

The final host suite used a disposable native Linux checkout with Git tree `da6d31fbb4b753bc0b6df643ac981573f5eb8192`, identical to the local source tree before this documentation commit. The validation checkout has separate temporary commits. Run `python3 -m unittest discover -s tests/host -p 'test_*.py'` with `AX23_FW4_SOURCE` pointing to the verified firewall4 source blob `d9ac8a19fb6247661b5b8bc73e8c73fb91c6b826`. The tests also need the referenced Git objects and normal host tools, including squashfs-tools. The suite passed 315 tests without skips.

The original packaged-image gate passed with staged OpenWrt scripts and the independently recorded AHB module digest. The hardened gate on the published source returns 2, INCOMPLETE, without independent board-container expectations. Supply `--expect lib/firmware/ath11k/IPQ5018/hw1.0/board-2.bin=FILE|HEX` and the corresponding QCN6122 argument only from trusted build inputs. Hashing files extracted from the tested image does not establish provenance.

The packaged NSS and watchdog tests ran against the unpacked test2 rootfs. The watchdog network-namespace harness runs the source script with environment writes and reboots stubbed. Its initial reconnect failure motivated the absent-neighbour correction. The final result is recorded in the accompanying local evidence directory.

The local output directory `outputs/dec29-nand-test2-qualification/` contains the complete logs, public release digests, extracted DTBs, package inventories and reference-input staging scripts. These are local evidence, outside this repository. No OEM firmware, ART data or board payloads are committed. No target build, physical boot or rollback was performed.
