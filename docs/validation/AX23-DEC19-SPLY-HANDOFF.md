# Handoff to Sply (consolidated draft, 19 December 2026)

**Not sent.** Nothing has been posted, emailed or merged. Everything below is host-tested or offline analysis; nothing is hardware-validated, and nothing was booted or flashed.

## Links

| What | Where |
|---|---|
| Your branch under review | `fix/ax23-pbuf-single-owner` at `006a42f` (https://github.com/Sply-Dev/openwrt-archer-ax23-v2/tree/fix/ax23-pbuf-single-owner) |
| Readiness fix, tests, first analysis | https://github.com/john35413/openwrt-archer-ax23-v2/tree/research/dec19-pbuf-fix at `da1f7c060eb271e2f9a1160c1e33f643f87f85d6`; the fix is https://github.com/john35413/openwrt-archer-ax23-v2/commit/b3ae2f3f9ce32ca74db5f7068b63641d103ea665 |
| Directional analysis, test package, matrix, validation record | https://github.com/john35413/openwrt-archer-ax23-v2/tree/research/dec19-wan-ocm-directional (builds on the branch above; analysis commit https://github.com/john35413/openwrt-archer-ax23-v2/commit/4d01d3166bee36fad88f0480d432435514f86337) |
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
| `check-refb-ramtest.py` on a RAM-only FIT built from `da1f7c0` | A-D PASS, 20/20; FIT SHA-256 `57f8003fdda1635922681c6c0e871cf3ebe07a1ebcdad67a3f74f124c179cc4e`; local only, never booted |

Limits: two negative controls could not be run (details in the validation record).

## Findings that are not code changes

- **Module provenance.** An independent rebuild reproduces 69 of the 70 modules of your correctness image byte for byte; `ath11k_ahb` differs by one string until your `999-999-06` is added, after which `ath11k` and `ath11k_ahb` match your correctness image and, with `999-999-11`, your experiment image. This supports that the images came from the published patch set. `999-999-06` is not in the repository, so a build from the repository alone cannot reproduce them.
- **WAN `dot1dTpPortInDiscards`** (from the retest ZIP, per direction): 175,553 and 248,023 discards, all in upload and locked to CPU-port PAUSE (partial r 0.98 after removing upload rate); small ACK-size frames; none in download, idle or recovery; no reverse pause, no link errors. Leading explanation is a 2.5G CPU port feeding a 1G `wan` (H1); a wired-only upload decides it. Not caused by 4096 versus 8192.
- **OCM allocation failures:** 70,171 and 33,316, all in download intervals, bursty, uncorrelated with rate or with the 5 s sampled free minimum (34/1500 sits beside 26,487 failures; a 1,038 minimum beside 21,072). DDR counter flat, DDR pool at least 82% free throughout. Attempts, not drops. 8192 is not shown to help or hurt.
- Both tracks are independent of each other and neither supports changing descriptors, pbuf sizes or any switch setting.

## Decide

- `fw_started` (`grep -q started`, `nss-dwmac-up`): keep or use the same token match. No false positive is reachable today.
- DTS comment above `&gmac1` says the pause bits were not re-verified; on family D they are (CPU-port pause equals `mmc_rx_pause_frames`, Dec 15 and Dec 18).
- Publish `999-999-06` in the repository, or say where it lives.
- `build-refb-ramtest.sh`: it pins the AX23 DTS at `e7a59e65` (a core with the research-staged DTS stops at step 2) and does not sync `package/` from the repository (a core with an older `nss-dwmac-up` builds a FIT without the fix and still passes the gate). A refusal when the core's `nss-dwmac-up` differs from the repository's would close that.

## Remaining blockers

1. Hardware: one attended RAM boot of a FIT with `b3ae2f3` per [the test package](AX23-DEC19-HW-TEST-PACKAGE.md) (pbuf lines first, then the wired-only upload and per-second captures). No such run exists.
2. Family C (AX23 v2): needs an owner-approved unit with UART and RAM boot.
3. Unchanged from before: sustained receiver goodput series, positive `RADIO_BUF_CFG` ACK, 24 h stability, NAND A/B and hand-over items. No NAND install is proposed.

---

**Draft email (for approval, not sent)**

Subject: AX23 pbuf single-owner: readiness fix, per-direction retest analysis, module reproducibility

Hi Sply,

Summary of the 19 December work on top of your `fix/ax23-pbuf-single-owner` (`006a42f`). Everything is host-tested or offline; nothing was booted, flashed or posted anywhere.

1. **One fix for review:** `b3ae2f3` makes an absent DWMAC status count as "not ready" in `nss_core_ready()` and anchors the `started` match. Five new cases fail on the old predicate; `ax23-pbuf.test.sh` is 38/38 under dash and BusyBox ash with the pristine `13b4ecf` init. Behaviour in the normal boot flow is unchanged. https://github.com/john35413/openwrt-archer-ax23-v2/commit/b3ae2f3f9ce32ca74db5f7068b63641d103ea665

2. **Veraxis retest, per direction.** The 5 s samplers carry switch MIBs, so I could split every interval by WAN byte direction. WAN ingress discards and CPU-port PAUSE occur only in upload and move together (partial r 0.98 with rate removed); the OCM allocation failures occur only in download, are bursty, and do not follow rate or the sampled free minimum. They are separate tracks and neither points at the descriptor count. The WAN discards fit a 2.5G CPU port feeding a 1G `wan`; a wired-only upload decides it. Analysis, scripts and counter-only data: https://github.com/john35413/openwrt-archer-ax23-v2/tree/research/dec19-wan-ocm-directional

3. **Reproducibility.** I rebuilt the RAM-test tree locally: 69 of 70 modules match your correctness image byte for byte, and `ath11k_ahb` matches once your `999-999-06` is added (with `999-999-11` also your experiment image). So `999-999-06` is needed to reproduce your images from the repository.

4. **RAM-only build from the branch:** offline gate A-D 20/20, FIT `57f8003f…` (kept local, never booted). Two things in `build-refb-ramtest.sh` bit me: it requires the AX23 DTS pinned at `e7a59e65`, and it does not sync `package/`, so a stale core builds a FIT without the fix and still passes.

5. **Test package** for the next attended RAM boot (pbuf confirmation lines first, wired-only upload, 1 s counters), a qualification matrix and the validation record are on the same branch.

Still open: any hardware run, family C, and the usual long-run items. I did not touch descriptors (4096 stays), reserved memory or any switch setting.

Thanks,
[your name]
