#!/usr/bin/env python3
"""AX21/AX23 validation evidence analysis and report generator (host side, offline).

Subcommands (all read files only, never contact a router):
  uart LOG              structure a RAM-test UART log: stages, memory, QMI, radios
  qmi LOG DTS           check every logged QMI segment against the DTS reservations
  memory CSV            classify a soak CSV from `ax23-validate.sh soak`
  bench DIR             median/range/outliers of ax23-ab-client.py summaries
  offload BEFORE AFTER  counter deltas between two `ax23-validate.sh E` snapshots
  report DIR            Markdown report over every *.txt/*.csv/*.log in DIR
  redact FILE           print FILE with MACs, IPs, SSIDs and keys masked

Rules: missing data is reported as UNAVAILABLE/UNKNOWN, never inferred. Values
are labelled "measured" only when read from a log line that printed them.
"""
import json
import re
import statistics
import subprocess
import sys
from pathlib import Path

MAC = re.compile(r"\b([0-9a-fA-F]{1,2}:){5}[0-9a-fA-F]{1,2}\b")
IPV4 = re.compile(r"\b(?!0\.0\.0\.0\b)(\d{1,3}\.){3}\d{1,3}\b")
IPV6 = re.compile(r"\b(?:[0-9a-fA-F]{1,4}:){2,7}[0-9a-fA-F]{1,4}\b")
SECRET = re.compile(r"^(\s*\S*\.(?:ssid|key|password|sae_password|wpa_psk|auth_secret)\s*[=:]\s*).*$", re.I | re.M)
TS = re.compile(r"^\[\s*(\d+\.\d+)\]\s*")
ATH = re.compile(r"ath11k (\S+): (.*)$")


def redact(text):
    text = SECRET.sub(r"\1<redacted>", text)
    text = MAC.sub("xx:xx:xx:xx:xx:xx", text)
    text = IPV6.sub("x:x::x", text)
    return IPV4.sub("x.x.x.x", text)


def strip(line):
    line = line.rstrip("\r\n")
    i = line.find("[")
    if i > 0 and TS.match(line[i:]):  # console prompt interleaved before a kernel line
        line = line[i:]
    return line


# ------------------------------------------------------------------ uart
MEMKEYS = ("MemTotal", "MemFree", "MemAvailable", "Shmem", "Slab", "SReclaimable", "SUnreclaim", "VmallocUsed", "Cached")


def meminfo_blocks(lines):
    """Every /proc/meminfo dump: the command line that preceded it and its values."""
    out, cur, ctx = [], None, ""
    for n, raw in enumerate(lines, 1):
        line = raw.rstrip("\r\n")
        if line.startswith("root@") and "#" in line:
            ctx = line.split("#", 1)[1].strip()
        m = re.match(r"^(\w[\w()]*):\s+(\d+) kB$", line)
        if m and m.group(1) == "MemTotal":
            cur = {"line": n, "command": ctx, "values": {}}
            out.append(cur)
        if m and cur is not None and m.group(1) in MEMKEYS:
            cur["values"][m.group(1)] = int(m.group(2))
    return out


def buddy(lines):
    return [(n, [int(x) for x in l.split()[4:]]) for n, l in enumerate(lines, 1) if l.startswith("Node 0, zone")]


def qmi_segments(lines):
    req, alloc, notes = {}, {}, {}
    seen = set()
    for raw in lines:
        line = strip(raw)
        m = ATH.search(line)
        if not m:
            continue
        dev, msg = m.groups()
        key = (dev, msg)
        if key in seen:  # the UART log repeats dmesg dumps; count each line once
            continue
        seen.add(key)
        r = re.match(r"qmi mem seg type (\d+) size (\d+)$", msg)
        if r:
            req.setdefault(dev, []).append((int(r[1]), int(r[2])))
        a = re.match(r"qmi req mem_seg\[(\d+)\] 0x([0-9a-f]+) (\d+) (\d+)$", msg)
        if a:
            alloc.setdefault(dev, []).append((int(a[1]), int(a[2], 16), int(a[3]), int(a[4])))
        if "ignore invalid mem req type" in msg or "failed to get reserved memory region" in msg:
            notes.setdefault(dev, []).append(msg)
    return req, alloc, notes


def uart(path):
    lines = Path(path).read_text(errors="replace").splitlines()
    res = {"file": str(path), "lines": len(lines)}
    res["meminfo"] = meminfo_blocks(lines)
    res["buddyinfo"] = buddy(lines)
    req, alloc, notes = qmi_segments(lines)
    res["qmi"] = {d: {"requested": req.get(d, []), "allocated": alloc.get(d, []), "notes": notes.get(d, [])}
                  for d in sorted(set(req) | set(alloc))}
    text = "\n".join(lines)
    res["remoteproc"] = re.findall(r"\[\s*([\d.]+)\] remoteproc remoteproc0: (powering up q6wcss|remote processor q6wcss is now up)", text)
    res["fw_build"] = sorted(set(re.findall(r"fw_build_id (\S+)", text)))
    res["nss_fw"] = sorted(set(re.findall(r"firmware (NSS\.FW\.[\w.-]+)", text)))
    res["phys"] = sorted(set(re.findall(r"^(phy\d+): (\S+\.wifi)$", text, re.M)))
    res["switch"] = sorted(set(re.findall(r"found an (RTL\w+-?\w*) switch", text)))
    res["mtd_ro"] = len(re.findall(r"^mtd\d+ \S+ flags=0x0 ro$", text, re.M))
    res["oops"] = len(re.findall(r"Oops|BUG:|Kernel panic|Call trace", text))
    return res


def memory_stages(res):
    """Label meminfo dumps: before ath11k (M1 candidate) and after (M2 candidate)."""
    blocks = [b for b in res["meminfo"] if b["command"].startswith("cat /proc/meminfo")]
    return blocks


def cmd_uart(args):
    res = uart(args[0])
    blocks = memory_stages(res)
    print(json.dumps({k: v for k, v in res.items() if k != "meminfo"}, indent=1, default=str))
    print("meminfo dumps (measured, in log order):")
    for b in blocks:
        v = b["values"]
        print(f"  line {b['line']}: " + ", ".join(f"{k}={v[k]}" for k in MEMKEYS if k in v))
    if len(blocks) >= 2:
        a, b = blocks[0]["values"], blocks[1]["values"]
        print("delta second-first (kB): " + ", ".join(f"{k}={b[k]-a[k]:+d}" for k in MEMKEYS if k in a and k in b))
    return 0


# ------------------------------------------------------------------ qmi
def dts_regions(dts_text):
    regs, ph = {}, {}
    for m in re.finditer(r"\n\s*([\w-]+)@([0-9a-f]+) \{(.*?)\n\s*\};", dts_text, re.S):
        name, body = m.group(1), m.group(3)
        r = re.search(r"reg = <0x0+ (0x[0-9a-f]+) 0x0+ (0x[0-9a-f]+)>", body)
        if not r or "no-map" not in body:
            continue
        start, size = int(r[1], 16), int(r[2], 16)
        regs[name] = (start, size)
        p = re.search(r"phandle = <(0x[0-9a-f]+)>", body)
        if p:
            ph[int(p[1], 16)] = name
    return regs, ph


def dts_wifi(dts_text, ph):
    out = {}
    for m in re.finditer(r"\n\s*wifi@([0-9a-f]+) \{(.*?)\n\t\t\};", dts_text, re.S):
        body = m.group(2)
        if 'status = "okay"' not in body:
            continue
        mr = re.search(r"memory-region = <([^>]*)>", body)
        nm = re.search(r"memory-region-names = ([^;]*);", body)
        if not mr or not nm:
            continue
        handles = [int(x, 16) for x in mr[1].split()]
        names = re.findall(r'"([^"]+)"', nm[1])
        out[m.group(1) + ".wifi"] = dict(zip(names, (ph.get(h, f"phandle-{h:#x}") for h in handles)))
    return out


TYPE_REGION = {2: "q6-region", 3: "m3-dump", 1: "HOST_DDR (region 0)", 4: "CALDB"}


def qmi_check(log, dts):
    text = Path(dts).read_text()
    regs, ph = dts_regions(text)
    wifi = dts_wifi(text, ph)
    req, alloc, notes = qmi_segments(Path(log).read_text(errors="replace").splitlines())
    rows, fails = [], 0
    names = sorted(regs, key=lambda n: regs[n][0])
    for a, b in zip(names, names[1:]):
        if regs[a][0] + regs[a][1] > regs[b][0]:
            rows.append(f"FAIL: reserved regions {a} and {b} overlap")
            fails += 1
    for dev in sorted(set(req) | set(alloc)):
        mapping = wifi.get(dev)
        if mapping is None:
            rows.append(f"FAIL: {dev}: no enabled wifi node with memory-region-names in the DTS")
            fails += 1
            continue
        got = {t: (pa, sz) for _, pa, sz, t in alloc.get(dev, [])}
        for t, sz in req.get(dev, []):
            rname = TYPE_REGION.get(t)
            label = mapping.get(rname) if rname in ("q6-region", "m3-dump") else None
            if t not in got:
                why = ("intentionally ignored by the driver (not a handled type)" if t not in TYPE_REGION
                       else f"not allocated: DT has no '{rname}' for this device" if label is None
                       else "requested but not allocated")
                status = "NOTE" if (t not in TYPE_REGION or (t == 3 and label is None)) else "FAIL"
                fails += status == "FAIL"
                rows.append(f"{status}: {dev}: type {t} size {sz}: {why}")
                continue
            pa, asz = got[t]
            if label is None or label not in regs:
                rows.append(f"FAIL: {dev}: type {t} at {pa:#x} has no named DT region to check against")
                fails += 1
                continue
            rs, rsz = regs[label]
            ok = rs <= pa and pa + asz <= rs + rsz and asz == sz
            align = "4 KiB-aligned" if pa % 4096 == 0 else "UNALIGNED"
            rows.append(f"{'PASS' if ok and pa % 4096 == 0 else 'FAIL'}: {dev}: type {t} size {sz} at {pa:#x}..{pa+asz-1:#x} "
                        f"inside {label} {rs:#x}..{rs+rsz-1:#x} ({rsz} bytes), {align}, offset {pa-rs:#x}")
            fails += not (ok and pa % 4096 == 0)
        for n in notes.get(dev, []):
            rows.append(f"NOTE: {dev}: {n}")
    lo = min(s for s, _ in regs.values() if s >= 0x4b000000) if regs else 0
    span = [n for n in names if regs[n][0] >= 0x4b000000]
    if span:
        end = max(regs[n][0] + regs[n][1] for n in span)
        gaps = [(a, b) for a, b in zip(span, span[1:]) if regs[a][0] + regs[a][1] != regs[b][0]]
        rows.append(f"INFO: WCSS/Q6 reservations {lo:#x}..{end-1:#x} = {(end-lo)//(1<<20)} MiB, "
                    + ("contiguous" if not gaps else f"gaps between {gaps}"))
    return rows, fails


def cmd_qmi(args):
    rows, fails = qmi_check(args[0], args[1])
    print("\n".join(rows))
    print(f"SUMMARY: failures={fails}")
    return 1 if fails else 0


# ------------------------------------------------------------------ memory soak
def slope(xs, ys):
    if len(xs) < 2 or len(set(xs)) < 2:
        return None
    mx, my = statistics.mean(xs), statistics.mean(ys)
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)


def cmd_memory(args):
    rows = [l.split(",") for l in Path(args[0]).read_text().splitlines() if l and l[0].isdigit()]
    hdr = "utc,uptime_s,MemAvailable,MemFree,Shmem,Slab,SReclaimable,SUnreclaim,VmallocUsed,order10_free,temp_max_mC".split(",")
    data = [dict(zip(hdr, r)) for r in rows if len(r) == len(hdr)]
    if len(data) < 3:
        print("UNKNOWN: fewer than 3 complete samples; no trend is reported")
        return 2
    t = [float(d["uptime_s"]) / 3600 for d in data]
    out = {}
    for k in ("MemAvailable", "Shmem", "SReclaimable", "SUnreclaim", "VmallocUsed", "order10_free"):
        try:
            ys = [float(d[k]) for d in data]
        except ValueError:
            out[k] = None
            continue
        out[k] = slope(t, ys)
    hours = t[-1] - t[0]
    print(f"samples={len(data)} span_h={hours:.2f} (slopes in kB/h, order10 in blocks/h; least squares, measured inputs)")
    for k, v in out.items():
        print(f"  {k}: {'UNAVAILABLE' if v is None else f'{v:+.1f}'}")
    verdict = []
    su = out.get("SUnreclaim")
    if hours < 2:
        verdict.append("SHORT: under 2 h; trend is indicative only, not a leak verdict")
    if su is not None and su > 256 and hours >= 2:
        verdict.append("SUSPECT-LEAK: unreclaimable slab grows >256 kB/h over >=2 h; confirm with slabinfo")
    if out.get("SReclaimable") and out["SReclaimable"] > 0 and (su or 0) <= 256:
        verdict.append("CACHE: growth is reclaimable slab, not a leak by itself")
    if out.get("Shmem") and out["Shmem"] > 256:
        verdict.append("SHMEM-GROWTH: tmpfs/initramfs usage grows (logs or captures written to RAM?)")
    if out.get("order10_free") is not None and out["order10_free"] < 0:
        verdict.append("FRAGMENTATION: free 4 MiB blocks decline")
    print("VERDICT: " + ("; ".join(verdict) if verdict else "no sustained growth beyond thresholds in this window"))
    return 0


# ------------------------------------------------------------------ bench
def cmd_bench(args):
    groups = {}
    for f in sorted(Path(args[0]).glob("*-summary.json")):
        d = json.loads(f.read_text())
        p = d.get("parameters", {})
        key = (p.get("variant"), p.get("path"), p.get("streams"), p.get("reverse"), p.get("udp_bps"))
        groups.setdefault(key, []).append(d)
    print("| variant | path | streams | dir | udp | n | median Mbit/s | range | outliers | loaded p50 ms | loss % |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    rc = 0
    for key, runs in sorted(groups.items(), key=lambda kv: str(kv[0])):
        ok = [r for r in runs if r.get("iperf_exit") == 0 and not r.get("iperf_error")]
        v = sorted(r["receiver_goodput_mbps"] for r in ok)
        if len(v) < 3:
            print(f"| {key[0]} | {key[1]} | {key[2]} | {'down' if key[3] else 'up'} | {key[4] or '-'} | {len(v)} | INSUFFICIENT (<3 valid runs) | | | | |")
            rc = 2
            continue
        med = statistics.median(v)
        q = statistics.quantiles(v, n=4) if len(v) >= 4 else [v[0], med, v[-1]]
        iqr = q[2] - q[0]
        outl = [x for x in v if (len(v) >= 4 and (x < q[0] - 1.5 * iqr or x > q[2] + 1.5 * iqr)) or abs(x - med) > 0.2 * med]
        lat = [r["loaded_latency"]["p50_ms"] for r in ok if r.get("loaded_latency", {}).get("p50_ms") is not None]
        loss = [r["loaded_latency"]["loss_percent"] for r in ok if r.get("loaded_latency", {}).get("loss_percent") is not None]
        print(f"| {key[0]} | {key[1]} | {key[2]} | {'down' if key[3] else 'up'} | {key[4] or '-'} | {len(v)} | {med:.1f} | "
              f"{v[0]:.1f}-{v[-1]:.1f} | {', '.join(f'{x:.1f}' for x in outl) or 'none'} | "
              f"{statistics.median(lat) if lat else 'n/a'} | {max(loss) if loss else 'n/a'} |")
    return rc


# ------------------------------------------------------------------ offload verdict
def counters(text):
    out, sec = {}, ""
    for line in text.splitlines():
        m = re.match(r"^\[(/[^\]]+)\]$", line)
        if m:
            sec = "/".join(m.group(1).rsplit("/", 2)[-2:]) + "."
            sec = sec.split("/", 1)[1] if sec.startswith("stats/") else sec
            continue
        if sec and re.match(r"^\s*\d+\s*$", line):  # single-value debugfs file
            out[sec.rstrip(".")] = int(line)
            continue
        if line.startswith("### "):
            sec = ""
        for k, v in re.findall(r"([A-Za-z_][\w./-]*)\s*(?:=|:)\s*(\d+)\b", line):
            out[sec + k] = int(v)
        m = re.match(r"^\s*(\S+)\s+linux_tx_packets=(\d+) linux_rx_packets=(\d+)", line)
        if m:
            out[f"host.{m[1]}.tx"], out[f"host.{m[1]}.rx"] = int(m[2]), int(m[3])
    return out


def offload_verdict(before, after):
    b, a = counters(before), counters(after)
    d = {k: a[k] - b[k] for k in a if k in b and a[k] != b[k]}
    wifili = {k: v for k, v in d.items() if k.startswith("wifili.") and re.search(r"(rx|tx).*pkts|packets", k)}
    ecm = {k: v for k, v in d.items() if k.startswith("accelerated_count") or "accelerated_count" in k}
    host = {k: v for k, v in d.items() if k.startswith("host.")}
    if not any(k.startswith("wifili.") for k in a):
        return "UNKNOWN", "no wifili counters in the snapshots (Wi-Fi NSS not registered or stats unavailable)", d
    if not any("accelerated_count" in k for k in a):
        return "UNKNOWN", "no ECM accelerated_count in the snapshots", d
    if any(v < 0 for v in wifili.values()):
        return "UNKNOWN", "a wifili counter decreased (reset or reboot between snapshots)", d
    if sum(v for v in wifili.values() if v > 0) == 0:
        return "HOST-PATH", "wifili packet counters did not advance during the flow", d
    if sum(ecm.values()) <= 0:
        return "HOST-PATH", "wifili moved but ECM accelerated no new connection", d
    hostpk = sum(v for v in host.values() if v > 0)
    nsspk = sum(v for v in wifili.values() if v > 0)
    if hostpk > nsspk:
        return "MIXED", f"host netdev packets ({hostpk}) exceed wifili packets ({nsspk}); traffic largely on the host path", d
    return "ACCELERATED", f"wifili +{nsspk} packets and ECM +{sum(ecm.values())} accelerated during the flow", d


def cmd_offload(args):
    v, why, d = offload_verdict(Path(args[0]).read_text(), Path(args[1]).read_text())
    print(f"VERDICT: {v}: {why}")
    for k in sorted(d):
        print(f"  {k}: {d[k]:+d}")
    return 0 if v == "ACCELERATED" else (2 if v == "UNKNOWN" else 1)


# ------------------------------------------------------------------ report
def cmd_report(args):
    root = Path(args[0])
    out = ["# AX23/AX21 validation evidence report", "",
           "Generated offline from files in the evidence directory. Every value is copied from a capture;",
           "missing items are listed as UNAVAILABLE. Identifiers are redacted.", ""]
    for f in sorted(root.iterdir()):
        if f.suffix not in (".txt", ".log", ".csv"):
            continue
        text = f.read_text(errors="replace")
        out.append(f"## {f.name}")
        res = re.findall(r"^PROFILE RESULT: (\w+)", text, re.M)
        if res:
            out.append(f"- profile result: **{res[-1]}**")
            for line in re.findall(r"^(FAIL|UNKNOWN): (.*)$", text, re.M):
                out.append(f"  - {line[0]}: {redact(line[1])}")
            mem = {k: v for k, v in re.findall(r"^(MemAvailable|MemFree|Slab|SUnreclaim|Shmem|VmallocUsed):\s+(\d+) kB", text, re.M)}
            if mem:
                out.append("- memory (kB, measured): " + ", ".join(f"{k} {v}" for k, v in mem.items()))
            un = re.findall(r"^UNAVAILABLE: (.*)$", text, re.M)
            if un:
                out.append("- unavailable interfaces: " + ", ".join(sorted(set(un))))
        elif "U-Boot" in text or "Booting Linux" in text:
            res = uart(f)
            blocks = memory_stages(res)
            out.append(f"- UART log: {res['lines']} lines, switch {res['switch'] or 'UNAVAILABLE'}, "
                       f"{res['mtd_ro']} read-only MTD lines, oops/BUG lines {res['oops']}")
            for b in blocks:
                out.append(f"  - meminfo at line {b['line']}: MemAvailable {b['values'].get('MemAvailable')} kB")
            for dev, q in res["qmi"].items():
                out.append(f"  - {dev}: requested {q['requested']}, allocated {[(i, hex(a), s, t) for i, a, s, t in q['allocated']]}")
        elif text.startswith("utc,uptime_s"):
            out.append("- soak CSV: run `ax23_report.py memory` for the trend verdict")
        out.append("")
    print(redact("\n".join(out)))
    return 0


def main(argv):
    cmds = {"uart": (cmd_uart, 1), "qmi": (cmd_qmi, 2), "memory": (cmd_memory, 1), "bench": (cmd_bench, 1),
            "offload": (cmd_offload, 2), "report": (cmd_report, 1),
            "redact": (lambda a: print(redact(Path(a[0]).read_text(errors="replace")), end="") or 0, 1)}
    if len(argv) < 2 or argv[1] not in cmds or len(argv) - 2 != cmds[argv[1]][1]:
        print(__doc__, file=sys.stderr)
        return 64
    return cmds[argv[1]][0](argv[2:])


if __name__ == "__main__":
    sys.exit(main(sys.argv))
