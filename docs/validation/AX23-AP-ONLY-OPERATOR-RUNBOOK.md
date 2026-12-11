# AP-only operator runbook: unchanged ramtest-2, Wi-Fi NSS off

| Item | Value |
|---|---|
| For | Veraxis (AX21 v5, family D), or any owner-authorized UART tester |
| Image | the published `v0.8.1-refb-ramtest-2` FIT, unchanged; check its SHA-256 against the release `SHA256SUMS` before booting |
| Boot | RAM-only (UART + TFTP + `bootm`) |
| Never | `saveenv`, `nand`, `sf`, `mtd`, `ubiformat`, `sysupgrade`, `fw_setenv` |
| Wi-Fi NSS | stays off: `wifi_offload=0`, ath11k `nss_offload=0` |
| `debug_mask` | `0x60`, read back as 96; never bit 0x01 on ramtest-2 |

An AX21 pass here is an AX21 result. It is **not** evidence that the AX23 v2 family-C bootloop is fixed.

## 0. Prepare (PC)

- **Topology:**
  - PC-WAN: a wired iperf3 server on the router's WAN port, the "WAN endpoint", with a static address that serves DHCP to the router, or an upstream router you control;
  - PC-LAN: a wired iperf3 server on lan1;
  - one Wi-Fi client (Linux with `iperf3` and `ping`) at a fixed, recorded distance and position.

  Internet speed tests are not evidence.
- Copy `ax23-ramboot-check.sh`, `ax23-stage-capture.sh` and `ax23-validate.sh` to the PC.
- Record:

  ```sh
  export AX23_TEST_IMAGE_SHA256=<sha256 of the FIT>
  export AX23_HARDWARE_REVISION="AX21 v5 family D RTL8367S-VB"
  ```

- **Country and channel:** use the tester's **legal** regulatory country, with channels and widths permitted there: 2.4 GHz, a 20 MHz non-overlapping channel; 5 GHz, a non-DFS 80 MHz channel (DFS adds CAC delays and confounds the timing). The QCN6122 reported a self-managed `US: DFS-FCC` domain in Run #3. After setting the country, record `iw reg get` and stop if the effective rules do not match the tester's country.

## 1. Boot and safety gates (stop on any FAIL)

1. Interrupt U-Boot. `setenv serverip …; setenv bootfile …; tftpboot; bootm`. Nothing is saved.
2. Copy the tools to `/tmp` (paste them over UART, or `scp` from PC-LAN), keeping `tools/ramtest/` next to `tools/validation/`.
3. Run `sh /tmp/ramtest/ax23-ramboot-check.sh early`. It must report 0 failures: marker verified, all 16 MTDs `ro`, UBI only `data`/`tp_data` with `ro_mode=1`, RAM root.
4. Run `sh /tmp/ramtest/ax23-stage-capture.sh A`. It must report `STAGE RESULT: PASS`.

## 2. Wired NSS baseline (profile A)

```sh
sh /tmp/validation/ax23-validate.sh steps A      # prints the commands below
uci -q set nss.general.manual_activation='0'     # do NOT 'uci commit'
/etc/init.d/nss start
/etc/init.d/network restart
sleep 20
sh /tmp/validation/ax23-validate.sh A a-wired > a-wired.txt     # capture on the PC side
```

- The result must be `PROFILE RESULT: PASS`, which means M1 ≥ 37 MiB.
- Run #3 measured 85,952 kB at this point; record your own value.
- Then **wired WAN throughput** from PC-LAN to PC-WAN: `ax23-bench.py run --conditions lan-to-wan-tcp4,wan-to-lan-tcp4 --confirm-traffic …` (3 reps each). Take `ax23-validate.sh E a-before` and `E a-after` snapshots around the set. ECM `accelerated_count` must rise. Run #3 showed 0 accelerated flows because no traffic was run.

## 3. Radios loaded, APs off (profile B)

```sh
modprobe ath11k
echo 0x60 > /sys/module/ath11k/parameters/debug_mask
cat /sys/module/ath11k/parameters/debug_mask     # 96, else STOP
cat /sys/module/ath11k/parameters/nss_offload    # 0, else STOP
modprobe ath11k_ahb
sleep 60
sh /tmp/validation/ax23-validate.sh B b-radios > b-radios.txt
```

- The result must be PASS:
  - the per-radio verdict PASS for `c000000.wifi` and `b00a040.wifi`, which accepts the firmware-2.bin and nvmem fallbacks only with completion evidence;
  - 2 PHYs and no wireless netdev;
  - M2 ≥ 16 MiB.
- Record MemAvailable as `RAM before AP`.

## 4. 2.4 GHz AP alone (profile C)

- Find the 2.4 GHz radio with `uci show wireless | grep -E 'band|path'`. If no wireless config exists, run `wifi config` first; it writes the defaults.
- The Stage 4a quarantine set `disabled=1` in the uncommitted delta. The commands below override that delta. Committing is harmless on the tmpfs root, but unnecessary.

```sh
uci set wireless.radio0.country='<CC>'; uci set wireless.radio0.channel='<ch>'; uci set wireless.radio0.htmode='HE20'
uci set wireless.radio0.disabled='0'
uci set wireless.default_radio0.ssid='ax-test-2g'; uci set wireless.default_radio0.encryption='sae-mixed'
uci set wireless.default_radio0.key='<test key>'; uci set wireless.default_radio0.disabled='0'
logger -t ax23-ap "2g AP start"; date -u; wifi up radio0
```

Then, in order:

1. Wait 60 s. Capture `logread | grep -E 'hostapd|netifd|ax23-ap'` for the AP-start timestamps: from `ax23-ap` through `AP-ENABLED`.
2. Capture `iw dev`, `iw reg get` and `sh ax23-validate.sh C c-2g`.
3. **Client:**
   - associate and authenticate, recording the hostapd `AP-STA-CONNECTED` and EAPOL lines;
   - DHCP lease (`logread | grep dnsmasq`);
   - DNS: `nslookup` of a local name, or a WAN-side resolver you control;
   - IPv4: ping PC-LAN and PC-WAN.
   - IPv6 is **not available** on ramtest-2, because `odhcpd` was removed from the image. Record it as N/A, not as a failure.
4. **Throughput:**
   - local: `ax23-bench.py run --conditions 2g-local-tcp4,2g-local-udp`, client to PC-LAN;
   - routed: `2g-wan-up,2g-wan-down`.

   Take snapshots `E` before and after each set.
5. **Disconnect and reconnect:** disable the client's Wi-Fi for 30 s, re-enable it, and record the time to association and to the DHCP renew.
6. Record MemAvailable as `RAM after 2.4 GHz AP`.
7. `wifi down radio0`.

## 5. 5 GHz AP alone

Repeat §4 with `radio1` and the 5 GHz conditions: `5g-local-*`, `5g-wan-*` and `5g-wan-tcp1`. Use HE80 on a non-DFS channel.

## 6. Both APs together

`wifi up` both radios, then:
- one client per band, or the same client sequentially;
- `2g+5g` and `wired+5g` simultaneous runs (one `ax23-ab-client.py` per client with a common `--start-at-epoch`);
- then a 15-minute smoke soak: `sh ax23-validate.sh soak 60 15 > soak-smoke.csv`.

## 7. Stop conditions

Stop on any of these, and capture `dmesg`, `logread` and an `ax23-validate.sh C stop` snapshot:
- any `FAIL:` or `UNKNOWN:` gate;
- a `STOP:` line from the soak;
- an oops or WARN;
- `firmware crashed` or `recovery`;
- MemAvailable < 16 MiB;
- loss of the UART console or of management;
- a reboot.

Do not unload ath11k, change the watchdog, or trigger a crash. Power off to return to NAND firmware.

## 8. What to send back

Send everything **redacted** with `ax23_report.py redact`: the full UART log, every snapshot, the bench `results/` directory, `soak-smoke.csv`, and `iw reg get`.

## 9. AX23 family-C relevance (interpretation, not proof)

Sply's AX23 reset at 17–20 s with Keep-settings APs enabled. This runbook starts the APs **manually, long after boot**, on family D. A clean pass shows that AP startup by itself does not reset an AX21 v5. It cannot show that the same holds for family C, for AP autostart during early boot, or with QSEE differences. If AP start **does** reset or stall here, note the time from `wifi up` to the event. That would raise the AP-start hypothesis in [AX23-FAMILY-C-BOOTLOOP-HYPOTHESES.md](AX23-FAMILY-C-BOOTLOOP-HYPOTHESES.md).
