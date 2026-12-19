# AX23 Dec 19 validation record (host and RAM-test tree)

**Date:** 19 December 2026. **HOST TESTED only; nothing here is hardware evidence.** Tested heads: `da1f7c060eb271e2f9a1160c1e33f643f87f85d6` (`research/dec19-pbuf-fix`) for the tree-dependent suites, and the analysis commit on `research/dec19-wan-ocm-directional` for the host suite. Logs are kept locally (not in Git).

## Results

| Suite | Inputs | Result |
|---|---|---|
| `ax23-pbuf.test.sh` | pristine `qca-nss-pbuf.init` from `13b4ecf` (`PBUF_INIT_REF`) | 38/38 under dash, 38/38 under BusyBox ash |
| Host unittest discovery (`tests/host`, clean `git archive` export under Linux `/tmp`) | `PBUF_INIT_REF` as above | 237 run: 236 OK, 0 FAIL, 1 skipped (the fw4 integration group) |
| fw4 ownership guard, the skipped group | `root/sbin/fw4` from firewall4 `b6e5157527d361f99ad52eaa6da273cb0f2dfd59`, Git blob `d9ac8a19fb6247661b5b8bc73e8c73fb91c6b826` (verified with `git hash-object`) via `AX23_FW4_SOURCE` | 30/30 |
| `ramtest-safety.test.py` | stand-in tree (system `dtc`, staged `mkimage`), Dec 10 candidate DTBs, ATH_DEBUG `ath11k.ko` from each Dec 16-verified image, non-debug Dec 15 `ath11k.ko` as the negative, branch `nss-dwmac.defaults`, core `98z-ax23-v08-nss-defaults` | 36/36 for each of the correctness and experiment image modules (includes the 22 negative controls) |
| `ramtest-config.test.py` | cached core tree `98b1185` (`tmp/.config-package.in`, seed `.config`) | ALL PASS (6 checks): no LuCI/uhttpd after resolution, tree `.config` unchanged |
| `check_ath11k_ring_alloc.py`, `check_ath11k_cleanup.py`, `check_ax23_tx_resources.py` | patched `dp.c` and `dp_tx.c` from the Dec 15 compiled trees (`ath11k-src-correctness.tar`, `-experiment.tar`) | PASS on both trees (6/6 runs) |
| `check_mpd_recovery.py` | `qcom_q6v5_mpd.c` rebuilt by applying the series 0805, 0806, 0807, 0813, 0814, 0815, 0821 (filtered to that file) in order | PASS (S1-S10) |
| `test_ramtest4_directional.py` | synthetic samples | PASS; fails when the direction test is inverted |

## Negative controls

| Control | Result |
|---|---|
| `check_ath11k_ring_alloc.py` on `dp.c.orig` with `--expect-fail` | detected (exit 0) |
| `check_mpd_recovery.py` on the source without patch 0821, `--expect-fail` | detected: FAIL S2 onward (exit 0) |
| `check_ath11k_cleanup.py` | **mutation control**, not a pristine input: the patched `dp.c` with the single `ath11k_dp_srng_common_cleanup(ab);` call removed from the `ath11k_dp_alloc()` error unwind. Unmutated copy: PASS (exit 0). Mutated copy: abort in the host harness (exit 1, SIGABRT on the ownership assertions). The pristine `dp.c.orig` is not a control: the harness does not compile against it (different function set), which is a build failure, not a detection |
| `check_ax23_tx_resources.py` | Two controls. (1) **Pristine input**, events-only (`--expect-publication-race`) on the pre-patch `dp_tx.c.orig` from the tar: this file already counts the pending TX before the doorbell but dumps the skb after it (the order `999-999-04` reverses), so the harness stops on `inspect_skb: Assertion 'skb_live' failed`, not on the `pending == 1` the flag expects: the dump-after-doorbell race **is detected**; the flag's own claim (accounting after the doorbell) is not exercised by this file, which I called "not a valid control" earlier for that reason only. (2) **Mutation**: the patched `dp_tx.c` with `atomic_inc(&ar->dp.num_tx_pending)` moved after the final `ath11k_hal_srng_access_end()`. Unmutated copy: PASS. Mutated copy: fails `complete_from_peer_cpu: Assertion 'skb_live && pending == 1'` (exit 1) |

## Not run, and why

- Anything on hardware, and every item the [qualification matrix](AX23-DEC19-RELEASE-QUALIFICATION.md) marks BLOCKED.
- The `ramtest-safety` stand-in tree uses the system `dtc` and the ATH_DEBUG modules from the Dec 16-verified images, not a freshly built tree. The RAM-only build below produces the first in-tree run of `check-refb-ramtest.py` for this branch.
- A pristine `dp_tx.c` with accounting after the doorbell (the state `0026` fixes) and a pristine pre-unwind `dp.c`: not in the cached material (the tars hold the patched trees and `.orig` files from before the first patch that touched each file). The cleanup check therefore has only the mutation control, which shows it can fail, not that the published pre-fix source fails.

## RAM-only firmware build (local; the FIT is not published and never flashed)

Procedure: `tools/ramtest/build-refb-ramtest.sh` from `da1f7c0` on the cached Ubuntu WSL core (`98b1185`, strategy B staged) and ref (`13b4ecf`) trees, under the project's `BUILD-LOCK.txt`, `AX23_RAMTEST_BUILD_APPROVED` set to the 19 December instruction. C: had 50-56 GB free (floor 40 GB); the two runs took about 21 and 17 minutes.

| Run | Result |
|---|---|
| Attempt 1 | Stopped at step 2 (before any compile): the script pins the AX23 DTS at sha256 `e7a59e65…` (commit `91ead84`) but the cached core held the research-staged DTS `dc2738d9…` (commit `c0478bd`), which already drops the `&nss0` delete-properties block that candidate patch `0001` removes. Fix: restore the pinned DTS in the core (staged copy backed up) and remove the stale `.pre-ramtest` |
| Run 1 | Built, gate `RESULT: PASS` (A to D), but **does not contain the branch's `nss-dwmac-up`**: the script stages `research/wifi-nss-ref-b` but not `package/`, so the core kept its Dec 15 copy (`7ffa28c3…`). FIT `701d8d96…`. Not a candidate for this branch |
| Run 2 | After copying the branch's `package/nss/nss-tools/files/nss-dwmac-up` (`7bc71575…`) into the core: built, gate `RESULT: PASS`, 20 PASS, 0 FAIL. FIT `ax23-refb-ramtest.itb`, 12,730,760 bytes, **SHA-256 `57f8003fdda1635922681c6c0e871cf3ebe07a1ebcdad67a3f74f124c179cc4e`**. The installed `/usr/sbin/nss-dwmac-up` is byte-identical to the branch file and contains the anchored `^phys_if [0-9]+: started([[:space:]]|$)` match. No installable image in `bin/` (gate D) |

What the gate proves, per `check-refb-ramtest.py`: kernel unchanged, all NAND partitions read-only and the RAM-test marker (A); candidate-A DTB (B); Stage 4a overlay with `manual_activation=1`, `wifi_autoload=0`, `wifi_offload=0`, every radio disabled, no `ath11k` autoload, ATH_DEBUG module present, firmware links, no flow offloading in firewall defaults (C); no flashable image (D). It is an offline artefact check. **No boot, no flash and no hardware use occurred.**

**What this image is not:** not byte-identical to Sply's RAMTEST-4 FITs (the initramfs embeds a different rootfs and the kernel hashes differ), and the RAM-test candidate DTS is the pinned `e7a59e65` AX23 DTS plus patch `0001`, not the research-staged DTS on this branch. Build-script gap for Sply to decide: `build-refb-ramtest.sh` does not sync `package/` from the repository; a fresh core needs the repository's `package/` and `target/` overlay applied first, or the script should refuse when `nss-dwmac-up` in the core differs from the repository's.

## Module provenance against Sply's RAMTEST-4 images (new, host-only)

The Dec 16 report left open that the `ath11k` and `ath11k_ahb` in the maintainer's FITs were "ATH_DEBUG builds, not byte-proven". The local build above allows a direct comparison with the modules extracted from the Dec 16-verified images (`6.18.55`, 70 modules each):

| Comparison | Result |
|---|---|
| All 70 modules, our run-2 rootfs against the correctness image rootfs | **69 identical** (`cmp`); only `ath11k_ahb.ko` differs |
| `ath11k_ahb` difference | One string: the maintainer's build prints `%s Root PD is UP` through `_dev_printk`, ours prints `Root PD is UP`. His `999-999-06` (SHA-256 `ecaece59075b8112a7187dbe65eda83a9400191099b946e552986a21bfcb6493`, reviewed Dec 16) is not in the cached core |
| Package-only rebuild with `999-999-06` added (then removed again) | `ath11k.ko` `9ed61426456226f4299633b182c838be55972182e35b96bae538cbc8d7d6d999` and `ath11k_ahb.ko` `8ae29fc2dcab36a35d1f99b4f42d464ac145b3881e1d8253cfe0a4192629bc29`: **both byte-identical to the correctness image's modules** |
| Same with `999-999-06` and `999-999-11` (the QCN6122 descriptor experiment) | `ath11k.ko` `a109eef1726030c819d676cda527406a782acc04c4725f3868f4550398d36947` and the same `ath11k_ahb.ko`: **both byte-identical to the experiment image's modules** |

Scope: kernel modules only, built with our toolchain and `.config` from the cached tree, which differ from the maintainer's `.config` (`af3475fa…`) yet produce the same bytes. It supports, but does not prove, that the FITs came from the published patch set. It says nothing about the kernel image (the initramfs embeds a different rootfs), userland, or any runtime behaviour. The cached core was returned to its pre-experiment patch set and the mac80211 package build was cleaned.

## Build-input hardening (this branch: `research/dec19-build-provenance`)

| Problem on Dec 19 | Fix | Test |
|---|---|---|
| The core tree's `package/nss/nss-tools/files/nss-dwmac-up` was the old copy (`prepare-openwrt.sh` copies `package/nss` once); the FIT passed the gate without the readiness fix | `tools/ramtest/required-sources.txt` lists the files that must be in the image (one line today: `nss-dwmac-up`). `check_build_inputs.py packages` refuses before staging if a core file differs from the repo file or the repo file is not committed; `AX23_RAMTEST_SYNC=1` copies exactly the listed files, keeping the old copy as `.pre-sync.<sha12>`, with a fresh mtime so `make` rebuilds the package. `check_build_inputs.py rootfs` after the gate refuses unless the built rootfs holds the repo's bytes | `tests/host/test_ramtest_build_inputs.py`: stale core, missing core, dirty repo file, sync with backup and no other file touched, stale and missing rootfs, usage. Negative control: with the two comparisons disabled, 4 of 13 tests fail |
| The core held the research-staged AX23 DTS (`dc2738d9`, commit `c0478bd`); the script failed in step 2 after staging, because `make-candidate.sh` pins the DTS at `e7a59e65` (the file committed in `91ead84`) | `check_build_inputs.py dts` runs first, checks the file the build will actually start from (`.pre-ramtest` when present, else the live DTS), changes nothing, and prints the recovery commands. Step 2 now also saves a live DTS that is not the preserved original as `.replaced.<sha12>` before candidate A overwrites it. The pin itself is untouched; a test asserts it equals the one in `make-candidate.sh` | same file: wrong DTS refused and untouched, missing DTS, `.pre-ramtest` takes precedence both ways, repo-HEAD DTS refused (needs `91ead84` in the checkout, else skipped) |

Real tree check (cached core, read only): `packages` OK (`7bc715758ceb`), `dts` refused with `dc2738d9` against `e7a59e65`: the Dec 19 failure now stops before any step.

What `c0478bd` changed in that DTS: it replaces the `&nss0 { /delete-property/ ... }` block with a comment. Candidate patch `0001` removes that block from the pinned file anyway, so the built DTBs are unaffected; the pinned file and the staged file differ only there. The pin stays on `91ead84`.

Limits: `rootfs` compares the staged root the initramfs is packed from, not the unpacked FIT cpio (`compare_ramtest_fits.py` has a cpio reader to reuse); only listed files are covered; no firmware was rebuilt for this change (the script edits are syntax-checked with `sh -n` and the checker is tested, the build path itself is not re-run). A comment in the generated `/etc/modules.d/ath11k-ahb` now says `debug_mask=0x60`: the old text said `0x61`, which sets the AHB bit that oopses the root-PD notifier unless `999-999-06` is applied; the harness (`ax23-stage-capture.sh`) already refuses anything but `0x60`.

## Kernel-module provenance: the two out-of-repo patches

| Patch | Role | Pinned identity | In the repo? | Needed by |
|---|---|---|---|---|
| `999-999-06-ax23-ath11k-ahb-avoid-null-ab-in-root-pd-notifier.patch` (author Andre Alves, supplied by Sply in Issue #10 comment 7770245287) | One hunk in `ahb.c`: replaces `ath11k_dbg(NULL, ...)` in the root-PD notifier by a `dev_printk` on the root PD's rproc device, gated on `ATH11K_DEBUG` and the AHB bit. Without it, `debug_mask` with `0x01` dereferences a NULL `ab` in `__ath11k_dbg()` | SHA-256 `ecaece59075b8112a7187dbe65eda83a9400191099b946e552986a21bfcb6493`, download URL in [the Dec 16 register](AX23-DEC16-PROVENANCE.md) | No, by choice: the register says it is not copied here | Both of his images (`ath11k_ahb.ko` differs by the one string without it); not needed to boot at `debug_mask=0x60` |
| `999-999-11-ax23-ath11k-nss-qcn6122-tx-desc-experiment.patch` | Module parameter `ath11k.nss_tx_desc_qcn6122` for the QCN6122 TX descriptor pool (default 4096) | our own, branch `research/dec15-qcn6122-txdesc-experiment` (`c069168`/`a28c960`), isolated, hardware unverified | Only on that branch | His experiment image only (`ath11k.ko` `a109eef1...` reproduces with 06 + 11) |

Decision: **`999-999-06` stays a separately reviewed external dependency** (pinned by hash and source in the register), not a file in our series. It is Sply's published attachment and his authorship; copying it into our build path would make our image claim a patch we do not maintain, and a reproducible build should name the dependency instead. The clean fix is on his side: publish it in his repository, or say where it lives (asked in the handoff). Until then a build from the repository alone reproduces 69 of 70 modules. `999-999-11` is not needed for the correctness image and must not enter the correctness branch (the runner fails if it does).

## `fw_started` review (`nss-dwmac-up`)

`fw_started() { grep -q started $GLUE_STATUS; }` (line 346) is an unanchored substring match, while `nss_core_ready()` uses `^phys_if [0-9]+: started([[:space:]]|$)`. Against the glue's real status format (`qca_dwmac_nss.c`, `dwmac_nss_state_names` = idle, armed, overridden, started; lines `phys_if N: <state> dev=...` and `phys_if N: idle dev=X (in fw_mask, netdev not up yet)`) the loose form is correct today: "started" appears only as a state name. It would mis-fire if a future status line contained the word elsewhere (for example "not started"). It runs on every board and no test exercises it directly (the `started=1` fixture belongs to `nss-status`), so I did not change it: anchoring it is a runtime change to the maintainer's script and belongs with his review. No defect found.
