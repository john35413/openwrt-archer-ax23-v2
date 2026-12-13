# ramtest-3 R1: reading the results and choosing the next step

**Scope:** what to do after Veraxis's `v0.8.1-refb-ramtest-3` OFF/ON run on the AX21 v5 (family D). Every branch below starts from evidence that `ax23_report.py r1analyze OFF ON` prints. None of it changes firmware parameters, rebuilds the released FITs or touches NAND. Where a step would need a new image, it says so and leaves that decision to Sply.

**Evidence labels:** **HW** (from the R1 logs), **SRC** (pinned source), **OFFLINE** (host analysis), **HYPOTHESIS** (not yet tested).

## 1. Before analysing: what the logs must contain

`r1analyze` reports a missing input as *Missing evidence* and returns **INCONCLUSIVE**. It never guesses a missing value. Per boot:

| needed for | capture | how it is recognised |
|---|---|---|
| comparability | `cat /sys/module/ath11k/parameters/{nss_offload,debug_mask}`, `sysctl vm.percpu_pagelist_high_fraction` | prompt line plus the value, or `ath11k.*=` from stage E |
| CPU/IRQ | `grep -E 'ce[0-9]\|nss_' /proc/interrupts` **before and after** traffic; `grep . /proc/irq/*/smp_affinity_list` | two snapshots give per-CPU deltas, one gives totals |
| acceleration | `ax23-validate.sh E <side>-<band>-wan-r<N>-before/after` for each repetition | `### evidence identity` blocks with `label=`, inline or as files |
| throughput | iperf3 **client output saved as text or `-J`**, ≥3 runs per band and direction | receiver summary lines; label from the file name, e.g. `on-5g-down-r1.txt`, or a nearby `5g`/`2.4g` and `-R` line |
| memory, NSS buffers, CPU busy | `ax23-memtrace.sh sample 5 400` CSV with phases `idle0`, `burst1`, `idle1`, `burst2`, `idle2` … | CSV header `uptime_s,phase,` anywhere in the files |
| DHCP | `ax23-dhcp-diag.sh watch 5 720 /tmp/ax23-dhcp` (`watch.csv`), plus `snapshot fail1` if a timeout occurs | CSV header `uptime_s,dnsmasq_pid,`, `signals=` lines |
| stability | the UART log from power-on to the end of the run | kernel lines; repeated dmesg dumps are counted once |

Two practical notes:
- Veraxis's ramtest-2 AP-only log (pastebin `Djqp6iyE`) had speed-test figures but no iperf3 output. `r1analyze` would rate its throughput INSUFFICIENT.
- `ax23-dhcp-diag.sh watch … &` also echoes each CSV row to the console every 5 s. Appending `> /dev/null` keeps the UART log readable, and `watch.csv` still records everything.

Run:

```sh
python3 ax23_report.py r1analyze off/ on/ > r1-analysis.md   # exit 0 SUCCESS/PARTIAL, 1 FAILED, 2 INCONCLUSIVE
python3 ax23_report.py redact <raw log>                       # before anything is posted
```

## 2. How the outcome is decided

These are reading criteria, not new firmware gates. The runbook's M1/M2 gates and stop rules stay as they are.

| outcome | condition (all from HW logs) |
|---|---|
| **FAILED** | Any of the following. **On ON:** an oops/BUG/panic, a soft lockup/RCU stall/hung task, a radio firmware crash or recovery, OOM or page-allocation failure, or a second kernel boot in one log; `nbuf_alloc_errors` rising; a memtrace `STOP:`; MemAvailable below 16 MiB; LEAK-SUSPECT; a throughput regression of 5 % or more with non-overlapping ranges. **On OFF:** WIFILI packet activity, or `nss_offload=1` (the control is contaminated). |
| **INCONCLUSIVE** | No FAILED condition, but evidence is missing (fewer than 3 runs per condition, no ON stage-E pairs, no memtrace, no ce* lines on both boots, `nss_offload=1` not shown on ON), **or** copy-engine IRQs served on different CPUs OFF vs ON |
| **SUCCESS** | None of the above. ON shows WIFILI counter activity, every tested band improves (median +10 % or more, ranges not overlapping), and ON memory is RECOVERED or RETAINED-POOL |
| **PARTIAL** | Everything else: stable and comparable, but only some bands improve, there is no clear change, or memory is MIXED |

Even SUCCESS is counter-level evidence. Per-flow ownership still needs the matching ECM rule and byte deltas from `AX23-WIFI-NSS-AB-RUNBOOK.md`.

## 3. SUCCESS

What it shows: on this AX21 v5 RAM boot, Wi-Fi NSS mode carried the test traffic with higher goodput and no stability or memory stop condition. It says nothing about AX23 family C, NAND installs or long runs.

1. **Per-flow proof (no rebuild).** On one ON boot, capture the ECM rule for one 5 GHz test flow and the wifili byte deltas for that flow. Without it, the result stays "counter-level".
2. **Order control (no rebuild).** One more boot pair in the order ON then OFF. A repeat in the same order cannot separate the NSS effect from warm-up or RF drift. Use the same channels, client and position.
3. **Memory margin.** Compare ON and OFF at `idle0`, at the minimum, and after the last idle. `nss_pool_kB` and `untracked_kB` attribute the difference. If ON's minimum sits close to the 16 MiB floor, record it as a risk for mixed load. That is not a reason to change `n2h_high_water_core0` without a measured pool trend (section 5.3).
4. **Next hardware scope (Sply decides, needs his R2 build):** simultaneous wired plus Wi-Fi load; client disconnect/reconnect; 2+ clients per band; a 2 h RAM soak on ON with `ax23-validate.sh soak` and `ax23_report.py memory`. Rows: `AX23-RELEASE-READINESS-MATRIX.md` part 1.
5. **Still excluded:** NAND flashing, the AX23 family-C boot path, and the steering branch (`2338ccb`, host-path only).

## 4. PARTIAL

Find which part held back the result, using the sections `r1analyze` prints.

### 4.1 Stable, WIFILI activity, but a band shows no clear gain
- **Is the host path still carrying the traffic?** If ON's ce* or `reo2host`/`wbm2host` deltas are similar to OFF's, packets are still reaching the host. Check the wifili exception counters in stage E, the ECM rule for the flow, and `frame_mode`. **HYPOTHESIS** until the flow's ECM rule is checked.
- **Is a CPU saturated?** Compare CPU0 and CPU1 busy % across the burst phases. One core near 100 % on ON points at host work that remains (exceptions, EAPOL/multicast, the bridge). A low busy % with flat goodput points at the radio link or the NSS core: capture `nss-status -j` for NSS core load.
- **Is the radio the limit?** Capture `iw dev <ap> station dump` (TX/RX bitrate, MCS, NSS) for the client. If OFF and ON both reach the PHY rate the client negotiated, the band is RF-limited, and the result is "no regression" rather than "no gain".
- Re-test only the band that failed, with ≥3 runs. Do not rerun everything.

### 4.2 Throughput gain, but memory is MIXED or close to the floor
- Extend the memtrace series to at least four idle phases. The existing classifier needs at least three idle-to-idle steps to separate a one-time pool from a leak.
- Take `ax23-memtrace.sh detail` at each idle phase, and compare `nss_skb_count` and `nss_nbuf_alloc_errors`.
- Read the result in this order: (a) pool growth that stops (RETAINED-POOL) is the expected demand-driven fill of the empty-buffer pool (SRC: `nss_core.c` L2251–2290); (b) continuing growth needs per-cycle attribution before any sizing work.

### 4.3 DHCP timeout on either boot
It is not an R1 verdict. Map each `signals` value to the hypothesis table (`AX23-DEC12-RELIABILITY.md` section 1) before proposing any fix:
- `DHCP_CHECK_REFUSED` or `DHCP_CHECK_REFUSED_LOG`: H1. Another DHCP server answered on br-lan during the startup probe. Ask whether WAN was cabled at power-on and whether the upstream server is reachable from a LAN port.
- `BRIDGE_NO_IPV4` or `IFACE_DOWN`: H1b and interface ordering. The refusal is temporary, and dnsmasq retries.
- `NO_UDP67_SOCKET`, `UDP67_DROPS` or `DNSMASQ_NOT_RUNNING`: the service or socket path. Read `capture-N.txt`.
- No signal, but DISCOVER without OFFER keeps rising: the requests reach the log but get no answer. Read the pcap metadata (`pcap 60`).

### 4.4 Kernel WARNING on ON only, without a crash
Decode the first splat: function, then the source line in the pinned tree. Count how often it repeats. Do not credit stability until it is explained. A WARN in an `ath11k_nss_*` path is a candidate for a source-level reachability check, like the one done for `999-999-07`.

## 5. FAILED

Stop the ON side and keep the log. The steps below are analysis and test design. None of them flashes anything, and a new image is Sply's decision.

### 5.1 Oops, panic or soft lockup on ON
- Map the first faulting function to source. Check it against the fixed root-PD notifier oops: `999-999-06` is in both FITs, so a recurrence would mean that fix is incomplete.
- Check whether `debug_mask` was still non-zero when the fault occurred (Sply's sequence resets it to 0 before APs and traffic).
- Do not repeat ON on an AX23 family-C unit to "see if it happens there too".

### 5.2 Radio firmware crash or recovery on ON
- Collect the Q6/remoteproc crash reason lines and the ath11k recovery sequence, and compare `fw_recovery_events` before and after.
- **Isolation without a rebuild:** on a new ON boot, bring up one radio at a time (`wifi down` for the other radio, or `uci set wireless.radioN.disabled=1` then `wifi reload`). This shows whether the crash follows a band or needs both radios on the NSS path.

### 5.3 `nbuf_alloc_errors` rising, MemAvailable below 16 MiB, or OOM
- This is the risk flagged before the run. `n2h_high_water_core0=16336` allows a pool of up to 63.8 MiB (SRC: `qca-nss-pbuf` L237).
- Attribution first: `nss_pool_kB` against MemAvailable over time, and the burst at which the errors start.
- Only a measured pool trend justifies a parameter study. That study would be a **separate A/B of the high-water mark**, built by Sply as its own pair, with the 16 MiB M2 gate and all other parameters unchanged. It is a proposal for discussion, not a change to make here.

### 5.4 Throughput regression on ON
- Check whether the regression is limited to one band or one direction.
- Check NSS core load (`nss-status -j`), the wifili exception and drop counters, and the CPU busy %. A regression with low CPU and high wifili drops points to the NSS-side datapath (**HYPOTHESIS**), not the host.

### 5.5 Contaminated control (OFF shows WIFILI activity or `nss_offload=1`)
It is a procedure error, not a firmware result. Repeat OFF with the release sequence (Sply's addendum, forum post 133).

## 6. INCONCLUSIVE

- **IRQ placement differs** (`copy-engine interrupts are served on different CPUs`). Repeat OFF with `/usr/sbin/nss-irq-affinity` after `modprobe ath11k_ahb`, then capture interrupts and affinities again. Until then, use only the stability and memory sections. Read no throughput or NET_RX conclusion.
- **Missing captures:** rerun only what is missing (for example the E pairs, the iperf3 text, or the memtrace series) on a fresh boot of the same FIT.
- **Unlabelled iperf3 results:** rename the files (`on-5g-down-r1.txt`) and rerun the analysis. No hardware time is needed.

## 7. In every outcome

- **Read-only `0:QSEE` hash:**
  - **Equal on the AX21 v5 and the AX23 v2:** the TrustZone image is not what separates family C. Keep the boot-loop analysis on the ath11k and debug-mask path.
  - **Different:** a TrustZone version difference becomes a family-C **HYPOTHESIS** to compare against the OEM firmware. It is not a conclusion.
- **Before anything is posted:** redact with the current `ax23_report.py` (it masks compressed IPv6 addresses) and inspect the output manually.
- **Changes always flow from the logs:** a firmware-parameter change can follow only from a specific measured condition (section 5.3), as its own A/B pair, with the M1/M2 gates and watchdog thresholds unchanged.
