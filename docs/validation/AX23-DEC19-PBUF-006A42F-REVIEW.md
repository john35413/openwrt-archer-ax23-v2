# Review of Sply's AX23 single-owner pbuf fix (006a42f)

**Date:** 19 December 2026  
**Upstream:** [Sply-Dev/openwrt-archer-ax23-v2](https://github.com/Sply-Dev/openwrt-archer-ax23-v2/tree/fix/ax23-pbuf-single-owner), commit `006a42ffc347f8a51199b0688cdc926232837c3a`.  
**Scope:** static review of all three changed files and reproduction of the readiness predicate in isolated POSIX-shell fixtures. **This is not a full execution of upstream `ax23-pbuf.test.sh`**, not a firmware compilation or hardware result. The pristine mac80211 init input needed to execute the *full* upstream suite was not available in the local test runtime.

## Primary finding — the readiness predicate is permissive (P2, fix recommended before new RAM-test)

Current `nss-dwmac-up`:

```sh
nss_core_ready() {
  [ -r /sys/kernel/debug/qca-nss-drv/stats/n2h ] || return 1
  [ "$WIFI_BOARD" = tplink,archer-ax23-v2 ] || return 0
  [ ! -e "$GLUE_STATUS" ] || grep -q '^phys_if [0-9]*: started' "$GLUE_STATUS" 2>/dev/null
}
```

With a readable `n2h`, the AX23 branch returns **success when the glue status file is absent**. The upstream test explicitly codifies this behavior as `ax23:no-status:0`. That contradicts the stated aim of requiring a started DWMAC port. It is not necessarily a failure in supported deployments if debugfs is truly optional, but no hardware evidence was provided that an absent `GLUE_STATUS` implies a ready NSS core. The fresh `AX23-pbuf: writes-complete` marker/readbacks do protect against a *false success* in the final experimental gate; this is a readiness false positive, not proof of unsafe DMA or completed pool sizing.

Additionally, `grep -q '^phys_if [0-9]*: started'` matches `phys_if 1: startedness` and even `phys_if : started`. The real status format should be tested with a complete status token.

### Reproduced with real dash and BusyBox ash

An isolated host script using the **exact functional predicate above**, with system path substitutions for fixtures, passed 7/7 checks in both shells, including these **negative controls for desired strict behavior**:

- `n2h` readable, glue status absent → **current result ready (rc=0)**.
- `n2h` readable, glue status `phys_if 1: startedness dev=eth0` → **current result ready (rc=0)**.

This is not a claim that the full upstream test suite passed BusyBox ash.

A stricter candidate predicate uses:

```sh
nss_core_ready() {
  [ -r /sys/kernel/debug/qca-nss-drv/stats/n2h ] || return 1
  [ "$WIFI_BOARD" = tplink,archer-ax23-v2 ] || return 0
  [ -r "$GLUE_STATUS" ] || return 1
  grep -Eq '^phys_if [0-9]+: started([[:space:]]|$)' "$GLUE_STATUS" 2>/dev/null
}
```

The proposed predicate passed **8/8 targeted checks under dash and 8/8 under BusyBox ash**: missing n2h, absent glue status, armed, started, unstarted, startedness prefix, started at end of line and other-board unaffected. Before applying, confirm that `GLUE_STATUS` is indeed guaranteed present on the AX23 in the intended environment; otherwise choose an alternative verified non-optional readiness signal, rather than silently accepting missing evidence. The kernel's actual readiness remains proven by fresh pool allocation/readbacks, not by the `started` token alone.

## Architectural review

**Positive**
- Moving automatic pbuf sizing to `nss-dwmac-up` on AX23 eliminates the original overlapping **automatic** callers during boot, without inventing timing sleeps.
- The `boot()` override preserves scaling/stats initialization, and `start()` still sizes the pools after NSS arm.
- An early `pbuf_tune()` after firmware arm and a subsequent call are idempotent in the same `nss-dwmac-up` process via `PBUF_TUNED`; the pool writer itself checks the exact allocated size.
- Experimental Wi-Fi NSS still requires the exact fresh completion marker and independent pbuf-check before radio probe. Cached zero Wi-Fi pool value is not a firmware ACK.

**Open / worth testing**
- `boot()` skips early sizing **only if** `/usr/sbin/nss-dwmac-up` exists and is executable. A missing executable silently restores the earlier boot-time `start` behavior. This is safe only if the package dependency and recovery semantics guarantee the expected layout; add a negative host fixture (AX23 with DWMAC executable missing) and decide whether to explicitly defer/fail instead of starting too early.
- In wired-only mode, if pbuf tuning is never confirmed, the script logs `AX23-pbuf: degraded` but proceeds to VLAN/ECM setup. This may be intentional to preserve connectivity, yet release diagnostics must not report full acceleration without flagging degraded pool sizing. Confirm intended failure policy; don't turn it into an unconditional exit that strands a router without a proven host fallback.
- Full `ax23-pbuf.test.sh` under BusyBox ash, with the SHA-pinned pristine mac80211 init, remains unexecuted in this review.
- Runtime race safety and a unique instance lock are not proven by a boot-only single-owner design. A separately invoked manual `start()` or service restarts could still race. The exact allocation/readback prevents a second successful request but is not an inter-process lock; decide whether this matters to the actual boot lifecycle before adding complexity.

## Recommendation

**Conditional review pass for the single-owner design; hold hardware candidate until the readiness test is tightened or its optional-status contract explicitly justified, and until complete dash/BusyBox-ash host tests pass.** Retain 4096 TX descriptor default, accepted baseline and RAM-only safety rules. Do not merge this review branch to production and do not NAND flash.

Next upstream tests should include the two readiness counterexamples, missing DWMAC executable, degraded wired-only reporting, multiple valid phys_if records, and complete current-invocation marker verification.
