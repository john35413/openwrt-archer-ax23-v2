# Wi-Fi NSS activation readiness audit

**Scope:** the six published `pub/ax23-*` branches (`f92dea4`, `f032f6b`, `4c8b31a`, `f7cf086`, `d167495`, `52408be`), read on 2026-12-12 against Sply `nss` `6e5774c`. Sply has pushed no new commits, tags or releases since publication; the latest release is still `v0.8.1-refb-ramtest-2`. His Issue #10 comment 7629368004 says he is auditing the branches and has his own root-PD fix (`999-999-06` post-`999-976`, plus an upstream variant). That fix is not duplicated here.

**Runtime files reviewed:**
- `nss-dwmac.init`, `nss-dwmac-up`, `nss-wifi-experiment`, `nss.init` (ipq807x path, not installed on IPQ50xx);
- `nss-dwmac.defaults`, the Stage 4a overlay `zz-stage4a-manual`;
- the fw4 guard `100-nss-ecm-flowtable-guard.patch`;
- the pinned `qca-nss-pbuf.init` (via `pbuf-ecm-owner.test.py`), and ath11k `core.c`, `ahb.c` and `mac.c`.

## Activation sequence as implemented (experimental, AX23 board name)

1. **UCI:** `nss.general.enabled=1`, `wifi_offload=1`, `wifi_activation=experimental`, `manual_activation=0`, `wifi_autoload=1`. These are written only by `nss-wifi-experiment prepare`, which first verifies all of the following:
   - board name;
   - no pending Stage 4a defaults;
   - software and hardware flow offload off and no live nft flowtable;
   - no `type=script` firewall include;
   - fw4 guard installed;
   - 256 MiB/auto memory profiles;
   - a Stage 4a gate record (PASS, board, 64-hex artifact SHA, M1 ≥ 37,888 and M2 ≥ 16,384);
   - NSS.FW.12.2, wired glue `started`, DT Wi-Fi NSS capabilities, both radios at memory mode 2;
   - `nss_offload=0`, two PHYs, MemAvailable ≥ 16 MiB.

   It saves the previous values under a lock, restores them on any failed step, and states that a reboot is required.
2. **Boot, `nss-dwmac.init` (START=19):**
   - the manual gate is checked before any switch/tagger work;
   - the experimental arm refuses any early host-path `wifi_load` fallback;
   - the state goes to `preparing`.
3. **`nss-dwmac-up`, after the firmware is `started`:**
   - state `armed`, then `boot-preflight` (config, gate record, firmware, glue, DT, memory modes, M1 ≥ 37 MiB, `ath11k_ahb` not yet loaded);
   - in `wifi_load_now 1`: `modprobe ath11k`, then `nss_offload=1` (failure is fatal on the experimental path), then `frame_mode=2`, then the memory profile, then `pbuf_tune` (waits for the NSS core), then `pbuf-check` (extra 800000 / high-water 16336 / wifi-pool 0), then `boot-preflight` again (M1 after the pools), then `modprobe ath11k_ahb`, and finally a check that `ath11k_ahb` is resident.
4. `wifi_sync_netifd`: on the experimental path both radios must be enabled in wireless config and come up.
5. After that: `qca-nss-vlan`, `qca-nss-pppoe`, `qca-dsa-nss`; wait for the bridge; `flow-arm` under the fw4 lock (re-verifies flow ownership, writes `/run/nss-ecm-flow-owner`); `modprobe ecm front_end_selection=1`; `accel_delay_pkts=1`.
6. Operator: `nss-wifi-experiment verify` (`nss_offload=1`, `ath11k_ahb`, two PHYs, M2 ≥ 16 MiB, state `initialized_waiting_for_traffic`), then `status` or `diagnostics`. "Verified" needs per-radio wifili counters to advance.
7. Rollback: `nss-wifi-experiment disable` restores the saved UCI and requires a reboot. No live unload is ever attempted.

## Findings

### Confirmed issues (demonstrated from source and evidence)

| # | Finding | Evidence | Impact | Action |
|---|---|---|---|---|
| C1 | **On a RAM boot, "prepare then reboot" cannot work as written.** `prepare` writes `/etc/config/nss` and `/etc/nss/wifi-experiment-config.backup`, and the next boot runs the armed path. On the initramfs those files live in tmpfs and are lost on the reboot, which also reloads the unchanged FIT over TFTP. `RAMBOOT-VALIDATION-DESIGN.md` step 5 says "wifi_offload=1 in the RAM rootfs only, reload Wi-Fi". A live reload is exactly what the guard refuses (`ath11k_ahb already probed`), and the toolkit forbids module reloads. | `nss-wifi-experiment` `prepare()`/`save_prepare_config()`; Run #3 rootfs `tmpfs`; `nss-dwmac-up` duplicate-probe guard | ramtest-3 cannot test the reboot-only activation unless the armed state is in the image, or the arm happens in-session before the first ath11k load. | **Procedure and design, not a runtime bug.** No runtime change. Documented two compliant options for Sply in [AX23-WIFI-NSS-AB-RUNBOOK.md](AX23-WIFI-NSS-AB-RUNBOOK.md) §2. The design doc's step 5 is superseded there. |
| C2 | Checker false positive on the two driver fallbacks | Run #3 log | Every 0x60 run would report FAIL | **Fixed in `b8cf58e`** (per-radio evidence; 23 cases × 2 shells) |
| C3 | `sed: write error` noise in the checker | Run #3 log | cosmetic | **Fixed in `af14a22`** |

### Verified sound (no change)

| Area | Why |
|---|---|
| Initialization order | The manual gate comes before topology changes. NSS firmware is `started` before ath11k. `nss_offload` is set before `pbuf_tune`, and `qca-nss-pbuf` self-gates on it (Run #3: extra=0 with offload 0). The pbuf check and M1 come before `ath11k_ahb`. VLAN/DSA managers load after the arm, and ECM after `flow-arm`. |
| Premature ath11k | Stage 4a `wifi_autoload=0` plus no module autoload: Run #3 `lsmod` was empty until the operator ran `modprobe`. On the armed path `nss-dwmac.init` refuses the host fallback, and `wifi_load_now` refuses if `ath11k_ahb` is already resident. |
| Duplicate ECM ownership | ECM is loaded once, after `flow-arm`. Under the fw4 lock it checks that software and hardware flow offload are 0, that nft has no flowtable, and that no `type=script` include exists. The patched fw4 refuses flowtables while the marker exists (fw4 guard suite 12/12). |
| Firewall reload races | `flow-arm` holds `/var/run/fw4.lock` (`flock -x`) and the guarded fw4 serializes start, reload and restart on the same lock. Remaining gap, documented: a direct `nft` command bypasses fw4. |
| Stale UCI | A partial arm state is refused. `wifi_offload=1` without `wifi_activation=experimental` is forced to host Wi-Fi for that boot (`nss-dwmac-up` WARN). A preserved `wifi_offload=1` from an old config cannot arm. |
| Restore safe defaults | Restore is verified after commit, and the backup is kept if verification fails. The AX23 defaults keep `wifi_offload=0` (preserve-disable tests). |
| Partial NSS takeover | Experimental path: firmware not started leads to `failed_firmware`, exit, Wi-Fi left unloaded. Non-experimental path: host fallback. |
| Q6 / radio ownership | The probe happens once per boot. No rebind or unload path exists in the scripts. |
| Module dependencies | `pbuf-ecm-owner` and `verify-ecm-stack` tests; `qca_nss_drv` is used by ecm, dsa_nss and nss_vlan (Run #3 lsmod). |

### Theoretical risks (not demonstrated; tracked, no code change)

| # | Risk | Why it is not fixed now | Where it is caught |
|---|---|---|---|
| T1 | Memory exhaustion after Wi-Fi NSS. The 37/16 MiB gates are diagnostic. Wi-Fi NSS adds the pbuf extension (`extra_pbuf_core0=800000`), wifili rings and vdev state on top of the measured −29.9 MiB radio cost. | No measurement exists yet. | Profile D M2, soak stop conditions, M2 floor in `verify` |
| T2 | `flow-arm` fails after the Wi-Fi NSS probe, leaving radios on NSS without ECM. | The script stops with `failed_flow_ownership` and tells the operator to reboot with `wifi_offload=0`. Moving `flow-arm` earlier would be a redesign. | State file plus `status` |
| T3 | `disable` without a backup file resets only `wifi_offload` and `wifi_activation`, not `manual_activation` or `wifi_autoload`. | The resulting state is a safe host-Wi-Fi boot. | — |
| T4 | Type-10 QMI memory is not provided. The effect on Wi-Fi NSS or AP traffic is unknown. | No evidence of harm. | Re-capture QMI lines in profile D |
| T5 | Q6 or firmware crash with NSS offload. Recovery with wifili and NSS VAPs registered is untested. | Must not be provoked automatically. | `fw_recovery_events` in snapshots; soak STOP on repeats |
| T6 | ECM connection limit "memory profile low … 512 connections per IP family" (Run #3). | Throughput tests with many flows may hit it. | Bench conditions with 4 streams; record ECM counters |
| T7 | `wifi_sync_netifd` on the experimental path requires both radios enabled. A 2.4-only or 5-only Wi-Fi NSS test is therefore not possible without a code change. | It is a deliberate guard. | Runbook |

## Readiness verdict

- **Code:** ready for a guarded ramtest-3, provided C1 is resolved in how the image is built or the session is run. That decision belongs to Sply.
- **Not ready to claim:** any Wi-Fi NSS function or benefit. Nothing in Run #3 exercised `nss_offload=1`.
