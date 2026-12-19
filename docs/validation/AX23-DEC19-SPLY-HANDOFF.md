# Handoff to Sply (draft, 19 December 2026)

**Not sent.** Branch `research/dec19-pbuf-fix` on the john35413 fork, based on `fix/ax23-pbuf-single-owner` at `006a42f`.

## Please review

1. `b3ae2f3` — `nss_core_ready()` in `nss-dwmac-up`: absent glue status is now "not ready", and the match is `^phys_if [0-9]+: started([[:space:]]|$)`. Basis: `dwmac_nss_status_show` always prints `phys_if <n>: <state> dev=...` and the debugfs file is created at module init. In the normal flow `fw_started` already gates earlier, so behaviour does not change; it only closes the early/out-of-order path. Five readiness cases added to `ax23-pbuf.test.sh`.
2. Full `ax23-pbuf.test.sh` now runs here: the pristine mac80211 init is `package/kernel/mac80211/files/qca-nss-pbuf.init` at `13b4ecf` (sha256 matches the pin). 38/38 under dash and BusyBox ash; the new cases fail on the old predicate.

## Decide

- Keep `fw_started` (`grep -q started`, line 345) as is, or give it the same token match? No false positive is reachable today.
- DTS comment above `&gmac1` says the pause bits were not re-verified; your Dec 15 data (CPU-port pause matching `mmc_rx_pause_frames` 1:1) shows they are, on family D. Worth updating.

## Needs a build or hardware (not done)

- Build with `b3ae2f3`, then one attended RAM boot using [the test package](AX23-DEC19-HW-TEST-PACKAGE.md) section 2: no `additional pbufs of size 0`, one 802816 allocation.
- `tests/host/check_*.py` and the `RAMTEST_TREE` tests need a patched build tree; not run here.
- Family C hardware.

## Findings that are not code changes

- WAN `dot1dTpPortInDiscards`: also present on ON-3b, so not the 4096/8192 choice. Leading hypothesis is switch buffer pressure from the 2.5G to 1G mismatch during upload; one read-only measurement set decides it ([analysis](AX23-DEC19-WAN-DISCARDS-AND-OCM-ANALYSIS.md)).
- OCM minimum 34/1500: at 5 s sampling it does not show depletion (the image with the lower failure count had the lower sampled minimum). Needs a 1 s sampler.

---

**Draft email (for approval, not sent)**

Subject: AX23 pbuf single-owner: review result and one readiness fix

Hi Sply,

I ran the full `ax23-pbuf.test.sh` against `006a42f` with the pristine mac80211 init from `13b4ecf` (sha256 matches your pin): it passes under dash and BusyBox ash.

Your readiness concern is confirmed, and I found a second gap. `nss_core_ready()` on the AX23 accepted an absent DWMAC status and matched `started` as a prefix. I checked the glue (`dwmac_nss_status_show`): the status file always exists once the module is loaded and every line is `phys_if <n>: <state> dev=...`, so I made absent status "not ready" and anchored the token. That is one commit (`b3ae2f3`) plus five test cases that fail on the old predicate and pass on the new one (38/38, dash and ash). In the normal boot flow nothing changes because `fw_started` already gates earlier.

Branch: research/dec19-pbuf-fix on my fork. Also there: a hardware test package for the next RAM boot (pbuf confirmation lines first), an analysis of the WAN discards and the 34/1500 OCM minimum, and a status matrix. Short version: the discards also appear on ON-3b, so they are not the descriptor count; one read-only counter set during up/down/bidir plus a wired-only upload should settle it.

I did not touch descriptors (4096 stays), reserved memory or any switch setting. Nothing here is hardware-validated.

Thanks,
[your name]
