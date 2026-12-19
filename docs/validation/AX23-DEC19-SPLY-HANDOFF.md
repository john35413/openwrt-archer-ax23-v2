# Handoff to Sply (sent 19 December 2026)

**Sent** on 19 December 2026 by email (Gmail message `1a28eeb363667dce`, reply in thread `1a24926479787d35`) from Giannis to Sply, with user approval; the exact text is at the end of this file. Nothing was posted or merged. The material below is the working record behind it: everything is host-tested or offline analysis; nothing is hardware-validated, and nothing was booted or flashed. The links below that name a branch are to the state when the email was sent (provenance branch tip `77a46fd`); this documentation commit is the only change after it.

## Links

| What | Where |
|---|---|
| Your branch under review | `fix/ax23-pbuf-single-owner` at `006a42f` (https://github.com/Sply-Dev/openwrt-archer-ax23-v2/tree/fix/ax23-pbuf-single-owner) |
| Readiness fix, tests, first analysis | https://github.com/john35413/openwrt-archer-ax23-v2/tree/research/dec19-pbuf-fix at `da1f7c060eb271e2f9a1160c1e33f643f87f85d6`; the fix is https://github.com/john35413/openwrt-archer-ax23-v2/commit/b3ae2f3f9ce32ca74db5f7068b63641d103ea665 |
| Directional analysis, test package, matrix, validation record | https://github.com/john35413/openwrt-archer-ax23-v2/tree/research/dec19-wan-ocm-directional (builds on the branch above; analysis commit https://github.com/john35413/openwrt-archer-ax23-v2/commit/4d01d3166bee36fad88f0480d432435514f86337) |
| Build-input provenance checks, OCM clustering pass, negative controls, module-provenance roles | https://github.com/john35413/openwrt-archer-ax23-v2/tree/research/dec19-build-provenance (builds on the branch above; code commit https://github.com/john35413/openwrt-archer-ax23-v2/commit/9d1c560c42269641c2829099137b7242582fc41a, docs commit https://github.com/john35413/openwrt-archer-ax23-v2/commit/9fd240ffea2c98bef8a8c01d6dc0f17a6fbde833) |
| Earlier review branches | `research/dec19-pbuf-006a42f-review` (`a073d7f`), `research/dec19-ramtest4-retest-review` (`fc762cc`), same fork |
| Veraxis retest archive | https://github.com/Veraxis1/ax23v2-testing-file-transfer/blob/main/ramtest4_retest_12-18-26.zip, SHA-256 `6ff5970defe4200d4f8b47cec7669b0550c3d962ba6babaf0f3b04949fac9d15` |

Documents: [directional analysis](AX23-DEC19-DIRECTIONAL-WAN-OCM-ANALYSIS.md), [validation record](AX23-DEC19-VALIDATION-RECORD.md), [hardware test package](AX23-DEC19-HW-TEST-PACKAGE.md), [qualification matrix](AX23-DEC19-RELEASE-QUALIFICATION.md), [pbuf review](AX23-DEC19-PBUF-006A42F-REVIEW.md).

## Please review

1. `b3ae2f3`: `nss_core_ready()` in `nss-dwmac-up` treated an absent DWMAC status as ready and matched `started` as a prefix. Now absent status is "not ready" and the match is `^phys_if [0-9]+: started([[:space:]]|$)`. `dwmac_nss_status_show` always prints `phys_if <n>: <state> dev=...` and the file exists once the module loads, so behaviour in the normal flow is unchanged (`fw_started` already gates earlier). Five cases added to `ax23-pbuf.test.sh`; they fail on the old predicate.
2. `ax23-pbuf.test.sh` runs in full against the pristine `13b4ecf` init (sha256 matches your pin): 38/38 under dash and BusyBox ash.

## Test results (host only)

| Suite | Result |
|---|---|
| `ax23-pbuf.test.sh` | 38/38 dash, 38/38 BusyBox ash |
| `tests/host` discovery | 237 run, 236 OK, 1 skipped (fw4 group); fw4 group with pinned firewall4 `b6e5157` (blob `d9ac8a19`): 30/30 |
| `ramtest-safety.test.py` | 36/36 with the correctness and with the experiment image's `ath11k.ko` |
| `ramtest-config.test.py` | ALL PASS |
| `check_ath11k_ring_alloc.py`, `check_ath11k_cleanup.py`, `check_ax23_tx_resources.py` | PASS on the patched correctness and experiment sources |
| `check_mpd_recovery.py` | PASS S1-S10 on `qcom_q6v5_mpd.c` rebuilt from 0805-0821; detects the pre-0821 source |
| `tests/host/test_ramtest_build_inputs.py` (new, `9d1c560`) | 13/13 in a checkout; stale core file, missing file, dirty repo file, stale/missing rootfs, wrong or missing DTS all refused; 4 tests fail when the comparisons are disabled. Clean-export discovery with the new file: 250 run, OK, 3 skipped (fw4 group; two DTS cases that need `91ead84` history) |
| Negative controls (new) | `check_ax23_tx_resources.py` detects the pristine pre-`999-999-04` `dp_tx.c.orig` (dump after doorbell) and a mutated accounting order; `check_ath11k_cleanup.py` fails on a mutated unwind. Mutation controls, not pristine pre-fix inputs; details in the record |
| `check-refb-ramtest.py` on a RAM-only FIT built from `da1f7c0` | A-D PASS, 20/20; FIT SHA-256 `57f8003fdda1635922681c6c0e871cf3ebe07a1ebcdad67a3f74f124c179cc4e`; local only, never booted |

Limits: the build path itself was not re-run after the input checks were added; no pristine pre-`0026` `dp_tx.c` or pre-unwind `dp.c` exists in the cached material; the Dec 19 FIT predates the checks.

## Findings that are not code changes

- **Module provenance.** An independent rebuild reproduces 69 of the 70 modules of your correctness image byte for byte; `ath11k_ahb` differs by one string until your `999-999-06` is added, after which `ath11k` and `ath11k_ahb` match your correctness image and, with `999-999-11`, your experiment image. This supports that the images came from the published patch set. `999-999-06` (your root-PD notifier fix, hash `ecaece59…`) is not in the repository, so a build from the repository alone cannot reproduce them. I treat it as an external, hash-pinned dependency and did not copy it; `999-999-11` is only our isolated QCN6122 descriptor experiment (roles and hashes in the validation record).
- **WAN `dot1dTpPortInDiscards`** (from the retest ZIP, per direction): 175,553 and 248,023 discards, all in upload and locked to CPU-port PAUSE (partial r 0.98 after removing upload rate); small ACK-size frames; none in download or recovery (180 discards in one end-of-upload interval classed idle); no reverse pause, no link errors. Leading explanation is a 2.5G CPU port feeding a 1G `wan` (H1); a wired-only upload decides it. Not caused by 4096 versus 8192.
- **OCM allocation failures:** 70,171 and 33,316, all in download intervals, bursty, uncorrelated with rate or with the 5 s sampled free minimum (34/1500 sits beside 26,487 failures; a 1,038 minimum beside 21,072). DDR counter flat, DDR pool at least 82% free throughout. Attempts, not drops. Inside a failing run the failures concentrate in the worst third of the 5 s intervals (50-100%); whether a run fails does not follow its rate (clean runs at 645, 831, 822 Mbit/s, failing runs 618-841); `wifili_tx_desc_alloc_fail`, `tcl_ring_full` and `tx_enqueue_drop` are 0 throughout. No cause found. 8192 is not shown to help or hurt.
- Both tracks are independent of each other and neither supports changing descriptors, pbuf sizes or any switch setting.

## Decide

- `fw_started` (`grep -q started`, `nss-dwmac-up`): reviewed against the glue's real status format; correct today ("started" is only a state name), no test exercises it. Keep, or use the same anchored match as `nss_core_ready`; I did not change it.
- DTS comment above `&gmac1`: on family D the switch does send PAUSE to the GMAC (CPU-port pause equals `mmc_rx_pause_frames`, Dec 15 and Dec 18), which the comment said was unverified. Reworded on `research/dec19-build-provenance` (comment only, evidence limited to family D, family C unmeasured). The pinned build input `91ead84` keeps the old comment; whether to bring the reword into your tree is yours.
- `999-999-06`: publish it in your repository, or say where it lives. Until then it stays an external dependency pinned by hash.
- `build-refb-ramtest.sh`: two problems found and fixed on the provenance branch, for you to take or reject. (1) It does not sync `package/`, so a core with an older `nss-dwmac-up` built a FIT without the fix that still passed the gate. (2) It pins the AX23 DTS at `e7a59e65` (the file in `91ead84`); a core with the research-staged DTS (`dc2738d9`) stopped only at step 2. `tools/ramtest/check_build_inputs.py` now refuses the DTS before any step and refuses stale required files (`required-sources.txt`, one line today); `AX23_RAMTEST_SYNC=1` copies exactly those files and keeps the old copy; after the gate the built rootfs must hold the repo's bytes. The generated `ath11k-ahb` comment said `debug_mask=0x61`; it now says `0x60`, since `0x01` oopses without `999-999-06`.

## Remaining blockers

1. Hardware: one attended RAM boot of a FIT with `b3ae2f3` per [the test package](AX23-DEC19-HW-TEST-PACKAGE.md) (pbuf lines first, then the wired-only upload and per-second captures). No such run exists.
2. Family C (AX23 v2): needs an owner-approved unit with UART and RAM boot.
3. Unchanged from before: sustained receiver goodput series, positive `RADIO_BUF_CFG` ACK, 24 h stability, NAND A/B and hand-over items. No NAND install is proposed.

---

**Email as sent (19 December 2026, plain text, unchanged)**

To: Sply (the maintainer, existing thread)

Subject: Re: AX23 v2: PR #7 merged + v0.8-1-beta branch (wired NSS + 0026/0027) ready for review

Hi Sply,

Thanks for the pbuf review branch (fix/ax23-pbuf-single-owner, 006a42f). Below is the consolidated result of my 19 December pass on top of it.

Scope up front: everything here is host-tested or offline analysis. Nothing was booted or flashed, and nothing is hardware-validated.

What I would like you to review
1. The readiness fix b3ae2f3 on top of your single-owner design.
2. 999-999-06 (root-PD notifier NULL-ab fix, sha256 ecaece59..., the attachment from your Issue #10 comment): could you publish it in your repository, or tell me where it lives? A build from the repository alone cannot reproduce your images without it. I treat it as an external, hash-pinned dependency and did not copy it.
3. The build-provenance improvements on research/dec19-build-provenance, to take or reject.

1. pbuf fix (host-tested only)
nss_core_ready() in nss-dwmac-up treated an absent DWMAC status as ready and matched "started" as a prefix. Absent status now means not ready, and the match is ^phys_if [0-9]+: started([[:space:]]|$). Five new cases fail on the old predicate; ax23-pbuf.test.sh is 38/38 under dash and BusyBox ash against the pristine 13b4ecf init. That is script-level testing: I have not seen this behave on a board.
https://github.com/john35413/openwrt-archer-ax23-v2/commit/b3ae2f3f9ce32ca74db5f7068b63641d103ea665
https://github.com/john35413/openwrt-archer-ax23-v2/tree/research/dec19-pbuf-fix

2. Build provenance (two separate states)
- Earlier RAM-only FIT, built from da1f7c0: offline gate A-D passed 20/20, SHA-256 57f8003f..., kept local, never booted. It exposed two problems in build-refb-ramtest.sh: the script never syncs package/, so a core holding an older nss-dwmac-up built a FIT without the fix that still passed the gate; and the pinned AX23 DTS (e7a59e65, the file in 91ead84) fails only at step 2 when the core holds the research-staged DTS (dc2738d9).
- Newer changes, not yet run in a full firmware build: tools/ramtest/check_build_inputs.py refuses the wrong DTS before any step, refuses stale required files (required-sources.txt, one entry today), AX23_RAMTEST_SYNC=1 copies exactly those files and keeps the old copy, and a rootfs byte check runs after the gate. 13 unit tests on synthetic repos (4 fail when the comparisons are disabled), plus a read-only check of the cached core that reproduced the DTS refusal. The complete build path was not re-run after these changes, and the old FIT predates them.
- Limit: the rootfs check compares the staged root, not the unpacked final FIT. Please treat that as unverified.
- The new tooling should be exercised in the next firmware build before any hardware boot.
https://github.com/john35413/openwrt-archer-ax23-v2/tree/77a46fd57e422037be3a2dbd5830799200a89125
https://github.com/john35413/openwrt-archer-ax23-v2/blob/77a46fd57e422037be3a2dbd5830799200a89125/tools/ramtest/check_build_inputs.py

3. Test status, including what is not covered
- tests/host discovery on a clean export: 250 run, OK, 3 skipped (the fw4 group, no firewall4 source available in that run, it passed 30/30 earlier with the pinned b6e5157; and two DTS cases that need 91ead84 history). ramtest-config, ramtest-artifacts and the stage4a checks pass.
- ramtest-safety (36/36) and ax23-pbuf were not re-run after the provenance changes; inputs unchanged.
- Negative controls are partial: check_ax23_tx_resources.py detects the pristine pre-999-999-04 dp_tx.c.orig, and both it and check_ath11k_cleanup.py fail on mutated inputs. For the 0026 accounting order and the dp.c error unwind I could not recover pristine pre-fix sources, so those two have mutation controls only.

4. Module reproducibility
An independent rebuild reproduces 69 of the 70 modules of your correctness image byte for byte. ath11k_ahb differs by one string until 999-999-06 is added; then ath11k and ath11k_ahb match your correctness image, and with 999-999-11 (our isolated QCN6122 descriptor experiment, not proposed for merging) your experiment image. This supports that the images came from the published patch set.

5. Retest analysis (Veraxis ZIP; AX21 v5, family D data only)
- WAN ingress discards (175,553 / 248,023) occur in upload and the transition intervals next to it and move with CPU-port PAUSE (partial r 0.98 with rate removed); small ACK-size frames, no reverse pause, no link errors. A 2.5G CPU port feeding a 1G wan is the leading hypothesis, not a proven root cause: the mechanism is not demonstrated, and a wired-only upload would decide it.
- OCM allocation failures (70,171 / 33,316) occur only in download intervals, concentrated in the worst third of a failing run, independent of rate and of the sampled free minimum; attempts, not drops; TX descriptor counters stay 0. I found no cause.
- These are separate tracks. Neither supports changing descriptors (4096 stays), pbuf sizes or any switch setting.
- Everything above is measured on family D. AX23 v2 (family C) is unmeasured, so applying it there is an assumption, not evidence. I limited the &gmac1 pause comment in the DTS to family D accordingly (comment only, on my branch; your pinned 91ead84 keeps the old text).
https://github.com/john35413/openwrt-archer-ax23-v2/tree/research/dec19-wan-ocm-directional

6. Small notes
- fw_started (grep -q started) is correct against the real status format but not exercised by any test; I left it unchanged. Anchoring it like nss_core_ready is your call.
- The generated ath11k-ahb comment said debug_mask=0x61, which oopses without 999-999-06; it now says 0x60.

Still open (all need hardware): one attended RAM boot per the test package on the branch (pbuf lines first, then a wired-only upload with 1 s counters), a family C unit with UART, a sustained goodput series, a positive RADIO_BUF_CFG ACK, and 24 h stability.

I will wait for your feedback before deciding the next step.

Thanks,
Giannis
