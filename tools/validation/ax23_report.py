#!/usr/bin/env python3
"""AX21/AX23 validation evidence analysis and report generator (host side, offline).

Subcommands (all read files only, never contact a router):
  uart LOG              structure a RAM-test UART log: stages, memory, QMI, radios
  qmi LOG DTS           check every logged QMI segment against the DTS reservations
  memory CSV            classify a soak CSV from `ax23-validate.sh soak`
  memtrace CSV [TOL]    classify an idle/burst/idle series from `ax23-memtrace.sh sample`
  memdelta LOG          meminfo deltas between dumps of a console log, unclassified remainder
  r1compare OFF ON      ramtest-3 R1 OFF/ON evidence dirs: throughput, latency, memory, CPU, stability
  r1analyze OFF ON      R1 OFF/ON console logs or dirs: acceleration, iperf3 throughput, CPU/IRQ, memory,
                        NSS buffers, DHCP, stability; outcome SUCCESS/PARTIAL/FAILED/INCONCLUSIVE
  bench DIR             median/range/outliers of ax23-ab-client.py summaries
  offload BEFORE AFTER  counter deltas between two `ax23-validate.sh E` snapshots
  report DIR            Markdown report over every *.txt/*.csv/*.log in DIR
  redact FILE           print FILE with MACs, IPs, SSIDs and keys masked

Rules: missing data is reported as UNAVAILABLE/UNKNOWN, never inferred. Values
are labelled "measured" only when read from a log line that printed them.
"""
import json
import ipaddress
import re
import statistics
import subprocess
import sys
from pathlib import Path

MAC = re.compile(r"\b([0-9a-fA-F]{1,2}:){5}[0-9a-fA-F]{1,2}\b")
IPV4 = re.compile(r"\b(?!0\.0\.0\.0\b)(\d{1,3}\.){3}\d{1,3}\b")
IPV6_CANDIDATE = re.compile(r"(?<![A-Za-z0-9_])[0-9a-fA-F:.]*:[0-9a-fA-F:.]+(?:%[A-Za-z0-9_.-]+)?(?![A-Za-z0-9_])")
SECRET = re.compile(r"^(\s*\S*\.(?:ssid|key|password|sae_password|wpa_psk|auth_secret)\s*[=:]\s*).*$", re.I | re.M)
TS = re.compile(r"^\[\s*(\d+\.\d+)\]\s*")
ATH = re.compile(r"ath11k (\S+): (.*)$")


def redact(text):
    def mask_ipv6(match):
        candidate = match.group(0)
        try:
            ipaddress.IPv6Address(candidate)
        except ValueError:
            return candidate
        return "<IPv6>"

    text = SECRET.sub(r"\1<redacted>", text)
    text = MAC.sub("xx:xx:xx:xx:xx:xx", text)
    text = IPV6_CANDIDATE.sub(mask_ipv6, text)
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
        key = (p.get("variant"), p.get("path"), p.get("streams"), p.get("reverse"), p.get("udp_bps"), p.get("family") or "auto")
        groups.setdefault(key, []).append(d)
    print("| variant | family | path | streams | dir | udp | n | median Mbit/s | range | outliers | loaded p50 ms | loss % |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|")
    if not groups:
        print("INSUFFICIENT (no run summaries)")
        return 2
    rc = 0
    for key, runs in sorted(groups.items(), key=lambda kv: str(kv[0])):
        ok = [r for r in runs if r.get("iperf_exit") == 0 and not r.get("iperf_error")]
        v = sorted(r["receiver_goodput_mbps"] for r in ok)
        if len(v) < 3:
            print(f"| {key[0]} | {key[5]} | {key[1]} | {key[2]} | {'down' if key[3] else 'up'} | {key[4] or '-'} | {len(v)} | INSUFFICIENT (<3 valid runs) | | | | |")
            rc = 2
            continue
        med = statistics.median(v)
        q = statistics.quantiles(v, n=4) if len(v) >= 4 else [v[0], med, v[-1]]
        iqr = q[2] - q[0]
        outl = [x for x in v if (len(v) >= 4 and (x < q[0] - 1.5 * iqr or x > q[2] + 1.5 * iqr)) or abs(x - med) > 0.2 * med]
        lat = [r["loaded_latency"]["p50_ms"] for r in ok if r.get("loaded_latency", {}).get("p50_ms") is not None]
        loss = [r["loaded_latency"]["loss_percent"] for r in ok if r.get("loaded_latency", {}).get("loss_percent") is not None]
        print(f"| {key[0]} | {key[5]} | {key[1]} | {key[2]} | {'down' if key[3] else 'up'} | {key[4] or '-'} | {len(v)} | {med:.1f} | "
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
    # Only paired payload counters provide a delta. Error/drop counters also
    # contain "packets" on some firmware versions.
    keys = {"wifili." + k for k in ("rx_pkts", "tx_pkts", "rx_packets", "tx_packets")}
    paired = keys & a.keys() & b.keys()
    gauges = [k for k in a.keys() & b.keys() if k.endswith("/accelerated_count")]
    if not paired or not gauges:
        return "UNKNOWN", "matching packet counters and ECM gauges required in both captures", d
    if any(a[k] < b[k] for k in paired):
        return "UNKNOWN", "packet counter reset between captures", d
    if any(a[k] > b[k] for k in paired):
        return "WIFILI-ACTIVITY", "radio counters advanced; attribute the test flow using its ECM rule and byte deltas", d
    return "UNKNOWN", "no traffic registered by the paired radio counters", d


def cmd_offload(args):
    v, why, d = offload_verdict(Path(args[0]).read_text(), Path(args[1]).read_text())
    print(f"VERDICT: {v}: {why}")
    for k in sorted(d):
        print(f"  {k}: {d[k]:+d}")
    return 2  # snapshots alone cannot establish flow ownership


# ------------------------------------------------------------------ memtrace / memdelta
UNTRACKED_SUB = ("MemFree", "Cached", "Buffers", "AnonPages", "Slab", "KernelStack", "PageTables", "VmallocUsed", "Percpu")
DELTA_KEYS = ("MemAvailable", "MemFree", "untracked", "Slab", "SReclaimable", "SUnreclaim", "AnonPages", "Shmem",
              "KernelStack", "VmallocUsed")


def untracked(v):
    """Pages owned by the kernel that meminfo does not classify (page-backed skbs, page_pool, alloc_page)."""
    if "MemTotal" not in v or any(k not in v for k in UNTRACKED_SUB if k != "Buffers"):
        return None
    return v["MemTotal"] - sum(v.get(k, 0) for k in UNTRACKED_SUB)


def cmd_memdelta(args):
    """Deltas between consecutive /proc/meminfo dumps of a UART/console log, with the unclassified remainder."""
    blocks, cur, ctx = [], None, ""
    for n, raw in enumerate(Path(args[0]).read_text(errors="replace").splitlines(), 1):
        line = raw.rstrip("\r")
        if line.startswith("root@") and "#" in line:
            ctx = line.split("#", 1)[1].strip()
        m = re.match(r"^\s*(\w[\w()]*):\s+(\d+) kB$", line)
        if not m:
            continue
        if m.group(1) == "MemTotal":
            cur = {"line": n, "command": ctx, "v": {}}
            blocks.append(cur)
        if cur is not None:
            cur["v"][m.group(1)] = int(m.group(2))
    if len(blocks) < 2:
        print("UNKNOWN: fewer than two meminfo dumps")
        return 2
    for b in blocks:
        b["v"]["untracked"] = untracked(b["v"])
    print("| dump (line) | " + " | ".join(DELTA_KEYS) + " |")
    print("|---|" + "---|" * len(DELTA_KEYS))
    for b in blocks:
        print(f"| {b['line']} | " + " | ".join('n/a' if b['v'].get(k) is None else str(b['v'][k]) for k in DELTA_KEYS) + " |")
    for a, b in zip(blocks, blocks[1:]):
        d = {k: (b["v"][k] - a["v"][k]) if a["v"].get(k) is not None and b["v"].get(k) is not None else None
             for k in DELTA_KEYS}
        print(f"\nDELTA line {a['line']} -> {b['line']} (kB, measured inputs):")
        for k in DELTA_KEYS:
            print(f"  {k}: {'n/a' if d[k] is None else f'{d[k]:+d}'}")
        if d["MemFree"] is not None and d["untracked"] is not None and d["MemFree"] < 0:
            share = 100.0 * d["untracked"] / -d["MemFree"]
            print(f"  unclassified share of the MemFree drop: {share:.0f}% "
                  "(page-backed buffers outside slab/anon/cache: candidate pools, not a leak verdict)")
    return 0


def _segments(rows):
    segs = []
    for r in rows:
        if not segs or segs[-1]["phase"] != r["phase"]:
            segs.append({"phase": r["phase"], "rows": []})
        segs[-1]["rows"].append(r)
    return segs


def _tail_median(seg, key):
    vals = []
    for r in seg["rows"][-max(1, len(seg["rows"]) // 3):]:
        try:
            vals.append(float(r[key]))
        except (KeyError, TypeError, ValueError):
            pass
    return statistics.median(vals) if vals else None


def cmd_memtrace(args):
    """Classify a load/recovery series from `ax23-memtrace.sh sample` (phases idle0, burstN, idleN)."""
    lines = Path(args[0]).read_text(errors="replace").splitlines()
    try:
        start = next(i for i, l in enumerate(lines) if l.startswith("uptime_s,phase,"))
    except StopIteration:
        print("UNKNOWN: no memtrace header")
        return 2
    hdr = lines[start].split(",")
    rows = [dict(zip(hdr, l.split(","))) for l in lines[start + 1:] if l and l[0].isdigit() and len(l.split(",")) == len(hdr)]
    segs = _segments(rows)
    idles = [s for s in segs if s["phase"].startswith("idle")]
    keys = ("MemAvailable", "untracked_kB", "nss_pool_kB", "Slab", "SUnreclaim", "SReclaimable", "AnonPages", "Shmem",
            "conntrack", "free_o8_up")
    print(f"samples={len(rows)} phases={' '.join(s['phase'] for s in segs)}")
    print("| phase | n | " + " | ".join(keys) + " |")
    print("|---|---|" + "---|" * len(keys))
    for s in segs:
        print(f"| {s['phase']} | {len(s['rows'])} | " + " | ".join(
            "n/a" if _tail_median(s, k) is None else f"{_tail_median(s, k):.0f}" for k in keys) + " |")
    stops = [l for l in lines if l.startswith("STOP:")]
    if stops:
        print("VERDICT: STOPPED: " + stops[-1])
        return 1
    avail = [_tail_median(s, "MemAvailable") for s in idles]
    if len(idles) < 3 or any(a is None for a in avail):
        print("VERDICT: INSUFFICIENT: need idle0 plus at least two post-burst idle phases")
        return 2
    steps = [b - a for a, b in zip(avail, avail[1:])]
    print("idle-to-idle MemAvailable steps (kB): " + ", ".join(f"{x:+.0f}" for x in steps))
    tol = float(args[1]) if len(args) > 1 else 1024.0
    first, later = steps[0], steps[1:]

    def attrib(a, b):
        out = []
        for k in ("untracked_kB", "nss_pool_kB", "Slab", "SUnreclaim", "SReclaimable", "AnonPages", "Shmem"):
            x, y = _tail_median(a, k), _tail_median(b, k)
            if x is not None and y is not None:
                out.append(f"{k} {y - x:+.0f}")
        return ", ".join(out)

    if len(later) >= 2 and all(x < -tol for x in later):
        verdict = f"LEAK-SUSPECT: MemAvailable keeps falling after every cycle (median {statistics.median(later):+.0f} kB/cycle)"
        rc = 1
    elif first < -tol and all(abs(x) <= tol for x in later):
        verdict = f"RETAINED-POOL: one-time {first:+.0f} kB after the first burst, flat (|step| <= {tol:.0f}) afterwards"
        rc = 0
    elif all(abs(x) <= tol for x in steps):
        verdict = "RECOVERED: idle MemAvailable returns within tolerance after each burst"
        rc = 0
    else:
        verdict = "MIXED: steps do not fit a pool or a steady leak; extend the series"
        rc = 2
    print("VERDICT: " + verdict)
    print("first-cycle attribution (kB, tail medians): " + attrib(idles[0], idles[1]))
    print("last-cycle attribution (kB, tail medians): " + attrib(idles[-2], idles[-1]))
    return rc


# ------------------------------------------------------------------ r1compare
STABILITY = {
    "oops/BUG": re.compile(r"Internal error: Oops|\bBUG: |Kernel panic"),
    "WARNING": re.compile(r"\bWARNING: CPU: |------------\[ cut here \]"),
    "firmware crash/recovery": re.compile(r"firmware crashed|start recovery|recovery started|wdog bite|q6v5 fatal error", re.I),
    "OOM/alloc failure": re.compile(r"Out of memory|oom-kill|page allocation failure", re.I),
    "NSS errors": re.compile(r"nss.*(timeout|timed out|failed|error)|nbuf_alloc_errors = [1-9]", re.I),
    "TX resource errors": re.compile(r"\b(full|dma_fail|fifo_full|invalid_release|unknown_fw|unknown_non_fw)=[1-9]"),
}


def _evidence(root):
    """Collect one side's evidence directory: bench summaries, memtrace CSVs, E snapshots, logs."""
    ev = {"bench": {}, "memtrace": [], "offload": [], "stability": {k: 0 for k in STABILITY}, "files": 0}
    for f in sorted(Path(root).rglob("*")):
        if not f.is_file():
            continue
        if f.name.endswith("-summary.json"):
            d = json.loads(f.read_text())
            p = d.get("parameters", {})
            if d.get("iperf_exit") == 0 and not d.get("iperf_error") and d.get("receiver_goodput_mbps") is not None:
                key = f"{p.get('path')} s{p.get('streams')} {'down' if p.get('reverse') else 'up'}" + \
                      (f" udp{p.get('udp_bps')}" if p.get("udp_bps") else "") + (f" v{p.get('family')}" if p.get("family") else "")
                ev["bench"].setdefault(key, []).append(d)
            ev["files"] += 1
            continue
        if f.suffix not in (".txt", ".log", ".csv"):
            continue
        ev["files"] += 1
        text = f.read_text(errors="replace")
        if text.startswith("uptime_s,phase,"):
            ev["memtrace"].append(text)
        for k, rx in STABILITY.items():
            ev["stability"][k] += len(rx.findall(text))
    for b in sorted(Path(root).rglob("*before*.txt")):
        a = b.with_name(b.name.replace("before", "after"))
        if a.exists():
            v, why, _ = offload_verdict(b.read_text(errors="replace"), a.read_text(errors="replace"))
            # Aggregate snapshot counters show activity, never flow ownership.
            v = {"ACCELERATED": "WIFILI+ECM-ACTIVITY", "MIXED": "MIXED-ACTIVITY"}.get(v, v)
            ev["offload"].append(f"{b.stem}: {v} (snapshot counters only)")
    return ev


def _mem_summary(texts):
    rows = []
    for t in texts:
        lines = t.splitlines()
        hdr = lines[0].split(",")
        rows += [dict(zip(hdr, l.split(","))) for l in lines[1:] if l and l[0].isdigit() and len(l.split(",")) == len(hdr)]
    if not rows:
        return None
    num = lambda r, k: float(r[k]) if r.get(k) not in (None, "") else None
    avail = [num(r, "MemAvailable") for r in rows if num(r, "MemAvailable") is not None]
    out = {"samples": len(rows), "min_avail": min(avail) if avail else None,
           "max_untracked": max((num(r, "untracked_kB") or 0) for r in rows)}
    burst = [r for r in rows if not r["phase"].startswith("idle")] or rows
    for c in ("cpu0", "cpu1"):
        b = [num(r, f"{c}_busy") for r in burst]
        t = [num(r, f"{c}_total") for r in burst]
        if len(b) >= 2 and None not in (b[0], b[-1], t[0], t[-1]) and t[-1] > t[0]:
            out[f"{c}_busy_pct"] = 100.0 * (b[-1] - b[0]) / (t[-1] - t[0])
    n0 = [num(r, "net_rx_cpu0") for r in burst]
    n1 = [num(r, "net_rx_cpu1") for r in burst]
    if len(n0) >= 2 and None not in (n0[0], n0[-1], n1[0], n1[-1]):
        d0, d1 = n0[-1] - n0[0], n1[-1] - n1[0]
        out["net_rx_cpu0_share"] = 100.0 * d0 / (d0 + d1) if d0 + d1 > 0 else None
    return out


def cmd_r1compare(args):
    """OFF vs ON evidence directories -> one Markdown comparison; never a pass/fail on its own."""
    off, on = _evidence(args[0]), _evidence(args[1])
    if not off["files"] or not on["files"]:
        print("UNKNOWN: an evidence directory is empty")
        return 2
    fmt = lambda x, u="": "n/a" if x is None else (f"{x:.1f}{u}" if isinstance(x, float) else f"{x}{u}")
    out = ["# ramtest-3 R1 OFF/ON comparison (offline, from captured evidence)", "",
           f"OFF: `{args[0]}` ({off['files']} files) | ON: `{args[1]}` ({on['files']} files)", "",
           "## Throughput and loaded latency (receiver goodput median over valid runs)", "",
           "| condition | OFF n | OFF Mbit/s | ON n | ON Mbit/s | change | OFF p95 ms | ON p95 ms |", "|---|---|---|---|---|---|---|---|"]
    for key in sorted(set(off["bench"]) | set(on["bench"])):
        cells = []
        for side in (off, on):
            runs = side["bench"].get(key, [])
            g = [r["receiver_goodput_mbps"] for r in runs]
            p95 = [r.get("loaded_latency", {}).get("p95_ms") for r in runs]
            p95 = [x for x in p95 if x is not None]
            cells.append((len(g), statistics.median(g) if len(g) >= 3 else None, statistics.median(p95) if len(p95) >= 3 else None))
        ch = f"{100.0 * (cells[1][1] - cells[0][1]) / cells[0][1]:+.1f}%" if cells[0][1] and cells[1][1] else "INSUFFICIENT (<3 runs)"
        out.append(f"| {key} | {cells[0][0]} | {fmt(cells[0][1])} | {cells[1][0]} | {fmt(cells[1][1])} | {ch} | {fmt(cells[0][2])} | {fmt(cells[1][2])} |")
    if not (off["bench"] or on["bench"]):
        out.append("| (no *-summary.json) | | | | | INSUFFICIENT | | |")
    mo, mn = _mem_summary(off["memtrace"]), _mem_summary(on["memtrace"])
    out += ["", "## Memory and CPU (ax23-memtrace.sh series; CPU over non-idle phases)", "",
            "| metric | OFF | ON |", "|---|---|---|"]
    for k, label, u in (("samples", "samples", ""), ("min_avail", "minimum MemAvailable", " kB"),
                        ("max_untracked", "max unclassified kernel pages", " kB"), ("cpu0_busy_pct", "CPU0 busy", " %"),
                        ("cpu1_busy_pct", "CPU1 busy", " %"), ("net_rx_cpu0_share", "NET_RX share on CPU0", " %")):
        out.append(f"| {label} | {fmt((mo or {}).get(k), u)} | {fmt((mn or {}).get(k), u)} |")
    out += ["", "## Acceleration evidence (E snapshot pairs *before*/*after*)", "",
            f"- OFF: {', '.join(off['offload']) or 'no snapshot pairs'}",
            f"- ON: {', '.join(on['offload']) or 'no snapshot pairs'}",
            "- Snapshot counters cannot prove flow ownership; ON acceleration needs the per-flow ECM rule and byte",
            "  deltas required by AX23-WIFI-NSS-AB-RUNBOOK.md.", "",
            "## Stability (matches in every captured .txt/.log/.csv)", "", "| class | OFF | ON |", "|---|---|---|"]
    for k in STABILITY:
        out.append(f"| {k} | {off['stability'][k]} | {on['stability'][k]} |")
    gaps = []
    if not (mo and mn):
        gaps.append("memory/CPU series missing on a side")
    if not any(len(v) >= 3 for v in off["bench"].values()) or not any(len(v) >= 3 for v in on["bench"].values()):
        gaps.append("fewer than 3 valid runs per condition on a side")
    if any(on["stability"][k] > off["stability"][k] for k in ("oops/BUG", "firmware crash/recovery", "OOM/alloc failure")):
        gaps.append("ON shows more critical stability events than OFF: stop rule applies")
    out += ["", "STATUS: " + ("COMPLETE (comparison only; gates are judged by the runbook)" if not gaps else "INCOMPLETE: " + "; ".join(gaps))]
    print(redact("\n".join(out)))
    return 0 if not gaps else 2


# ------------------------------------------------------------------ r1analyze
# Decision thresholds for reading results. They are analysis criteria, not
# firmware parameters; the runbook's own gates (M1/M2, stop rules) are kept.
R1_M2_FLOOR_KB = 16384          # ramtest M2 gate: MemAvailable after both radios
R1_IMPROVE_PCT = 10.0           # ON median must beat OFF by this and the ranges must not overlap
R1_REGRESS_PCT = -5.0           # runbook: reject a repeatable goodput regression above 5 %
R1_RECOVERY_TOL_KB = 1024.0     # idle-to-idle MemAvailable step treated as flat
PROMPT = re.compile(r"^root@[^:#\s]*(?::[^#]*)?#\s?(.*)$")
IRQ_LINE = re.compile(r"^\s*(\d+):\s+(\d+)\s+(\d+)\s+(.*\S)\s*$")
IRQ_NAME = re.compile(r"^(ce\d+|nss_\w+|reo2host\S*|wbm2host\S*|rxdma2host\S*|tcl\S*|ppdu\S*|edma\S*)$")
AFF_LINE = re.compile(r"^/proc/irq/(\d+)/smp_affinity_list:\s*(\S+)\s*$")
IPERF_SUM = re.compile(r"^\[\s*(SUM|\d+)\]\s+[\d.]+-\s*[\d.]+\s+sec\s+[\d.]+\s+\w?Bytes\s+([\d.]+)\s+([KMG]?)bits/sec\b.*\breceiver\b")
CRITICAL = {
    "kernel oops/BUG/panic": re.compile(r"Internal error: Oops|\bBUG: |Kernel panic|Unable to handle kernel"),
    "kernel WARNING": re.compile(r"\bWARNING: CPU: \d"),
    "soft lockup/RCU stall/hung task": re.compile(r"soft lockup|rcu_\w+ (self-)?detected stall|blocked for more than \d+ seconds"),
    "radio firmware crash/recovery": re.compile(r"firmware crashed|start recovery|recovery started|wdog bite|watchdog bite|q6v5.*fatal", re.I),
    "OOM/page allocation failure": re.compile(r"Out of memory|oom-kill|page allocation failure", re.I),
    "unexpected reboot (second kernel boot in one log)": None,
}


def _texts(path):
    p = Path(path)
    files = sorted(f for f in (p.rglob("*") if p.is_dir() else [p]) if f.is_file() and f.suffix in (".txt", ".log", ".csv", ".json"))
    return [(f, f.read_text(errors="replace")) for f in files]


def _blocks(text, header_prefix):
    """CSV blocks (header + rows) found anywhere in a file, e.g. cat'ed on the console."""
    lines, out = text.splitlines(), []
    for i, l in enumerate(lines):
        l = l.rstrip("\r")
        if l.startswith(header_prefix):
            hdr = l.split(",")
            rows = []
            for r in lines[i + 1:]:
                r = r.rstrip("\r")
                if r and r[0].isdigit() and len(r.split(",")) == len(hdr):
                    rows.append(dict(zip(hdr, r.split(","))))
                elif r.startswith(("STOP:", "#", "WATCH:")):
                    continue
                elif rows:
                    break
            out.append({"header": hdr, "rows": rows, "text": "\n".join([l] + [",".join(x.values()) for x in rows]),
                        "stops": [s for s in lines[i + 1:i + 2 + len(rows) + 3] if s.startswith("STOP:")]})
    return out


def _e_blocks(text):
    """`ax23-validate.sh E` captures keyed by their label (one file each or cat'ed in a console log)."""
    out, cur = {}, None
    for line in text.splitlines():
        line = line.rstrip("\r")
        if line == "### evidence identity":
            cur = []
        if cur is not None:
            cur.append(line)
            m = re.match(r"^label=(\S+)$", line)
            if m:
                out[m.group(1)] = cur
    return {k: "\n".join(v) for k, v in out.items()}


def _num(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def _label(context):
    c = context.lower()
    band = "5g" if re.search(r"\b5\s*g(hz)?\b|\b5g\b|ch(annel)?\s*36", c) else "2.4g" if re.search(r"2\.4\s*g|\b2g\b|ch(annel)?\s*1\b", c) else None
    d = "down" if re.search(r"\bdown(load)?\b|-r\b|reverse", c) else "up" if re.search(r"\bup(load)?\b", c) else None
    return f"{band or 'band?'} {d or 'dir?'}"


def _iperf(texts):
    runs = {}
    for f, t in texts:
        if f.suffix == ".json" and '"sum_received"' in t:
            try:
                d = json.loads(t)
                bps = d["end"]["sum_received"]["bits_per_second"]
                rev = d.get("start", {}).get("test_start", {}).get("reverse")
                key = _label(f.stem + (" down" if rev else " up"))
                runs.setdefault(key, []).append(bps / 1e6)
            except (ValueError, KeyError, TypeError):
                pass
            continue
        lines = t.splitlines()
        marker = f.stem
        pending = {}
        for i, line in enumerate(lines):
            line = line.rstrip("\r")
            if re.search(r"(?i)\b(5\s*g|2\.4\s*g|2g|band|iperf3? |download|upload|reverse)\b", line) and not IPERF_SUM.match(line):
                marker = line
            m = IPERF_SUM.match(line)
            if m:
                v = float(m.group(2)) * {"": 1e-6, "K": 1e-3, "M": 1, "G": 1e3}[m.group(3)]
                key = _label(f.stem + " " + marker)
                # a [SUM] line supersedes the per-stream receiver lines of the same run
                if m.group(1) == "SUM":
                    pending = {}
                    runs.setdefault(key, []).append(v)
                else:
                    pending.setdefault(key, []).append(v)
                    nxt = next((l for l in lines[i + 1:i + 4] if IPERF_SUM.match(l.rstrip("\r"))), None)
                    if not nxt:
                        for k, vs in pending.items():
                            runs.setdefault(k, []).append(sum(vs))
                        pending = {}
        for k, vs in pending.items():
            runs.setdefault(k, []).append(sum(vs))
    return runs


def _irqs(texts):
    """Last interrupt snapshot per IRQ, per-CPU delta between first and last, and affinities."""
    snaps, aff = {}, {}
    for _, t in texts:
        for line in t.splitlines():
            line = line.rstrip("\r")
            m = IRQ_LINE.match(line)
            if m and IRQ_NAME.match(m.group(4).split()[-1]):
                name = m.group(4).split()[-1]
                snaps.setdefault((int(m.group(1)), name), []).append((int(m.group(2)), int(m.group(3))))
            a = AFF_LINE.match(line)
            if a:
                aff[int(a.group(1))] = a.group(2)
    out = {}
    for (irq, name), s in snaps.items():
        d0, d1 = s[-1][0] - s[0][0], s[-1][1] - s[0][1]
        delta = len(s) > 1 and d0 + d1 > 0
        if not delta:
            d0, d1 = s[-1]
        if d0 + d1 == 0:
            continue
        out[name] = {"irq": irq, "cpu0": d0, "cpu1": d1, "delta": delta, "affinity": aff.get(irq),
                     "main_cpu": None if d0 + d1 == 0 else (0 if d0 >= d1 else 1)}
    return out


def _kvs(texts, key_rx):
    vals = []
    for _, t in texts:
        vals += re.findall(key_rx, t, re.M)
    return vals


def _cmd_values(texts, cmd_rx):
    """First output line after each prompt whose command matches cmd_rx."""
    vals = []
    for _, t in texts:
        lines = t.splitlines()
        for i, line in enumerate(lines):
            m = PROMPT.match(line.rstrip("\r"))
            if m and re.search(cmd_rx, m.group(1)) and i + 1 < len(lines):
                vals.append(lines[i + 1].strip())
    return vals


def _critical(texts):
    out = {}
    for k, rx in CRITICAL.items():
        seen = set()
        for _, t in texts:
            if rx is None:
                if len(re.findall(r"Booting Linux on physical CPU 0x0", t)) > 1:
                    seen.add(t[:64])
                continue
            for line in t.splitlines():
                if rx.search(line):
                    seen.add(re.sub(r"^.*?\]\s*", "", line.strip())[:160] + line[:16])  # dmesg dumps repeat: count once
        out[k] = len(seen)
    for kv in ("fw_recovery_events", "alloc_failures"):
        v = [int(x) for x in _kvs(texts, rf"^{kv}=(\d+)$")]
        out[f"{kv} (stage E counter, max)"] = max(v) if v else 0
    return out


def _side(path):
    texts = _texts(path)
    s = {"files": len(texts), "texts": texts}
    s["memtrace"] = [b for _, t in texts for b in _blocks(t, "uptime_s,phase,")]
    s["dhcp"] = [b for _, t in texts for b in _blocks(t, "uptime_s,dnsmasq_pid,")]
    s["dhcp_snap"] = _kvs(texts, r"^signals=(.*)$")
    s["e"] = {}
    for _, t in texts:
        s["e"].update(_e_blocks(t))
    s["iperf"] = _iperf(texts)
    s["irq"] = _irqs(texts)
    s["crit"] = _critical(texts)
    s["nss_offload"] = sorted(set(_kvs(texts, r"^ath11k\.nss_offload=(\S+)$") + _cmd_values(texts, r"parameters/nss_offload\b")))
    s["debug_mask"] = _kvs(texts, r"^ath11k\.debug_mask=(\S+)$") + _cmd_values(texts, r"cat \S*parameters/debug_mask\b")
    s["pcp"] = sorted(set(_kvs(texts, r"^vm\.percpu_pagelist_high_fraction\s*=\s*(\d+)")))
    s["nbuf_lines"] = [int(x) for x in _kvs(texts, r"nbuf_alloc_errors\s*[=:]\s*(\d+)")]
    s["verify"] = [l for v in _cmd_values(texts, r"^nss-wifi-experiment verify") for l in [v]]
    return s


def _mem(side):
    rows = [r for b in side["memtrace"] for r in b["rows"]]
    if not rows:
        return None
    av = [_num(r.get("MemAvailable")) for r in rows if _num(r.get("MemAvailable")) is not None]
    nb = [_num(r.get("nss_nbuf_alloc_errors")) for r in rows if _num(r.get("nss_nbuf_alloc_errors")) is not None]
    pool = [_num(r.get("nss_pool_kB")) for r in rows if _num(r.get("nss_pool_kB")) is not None]
    out = {"samples": len(rows), "idle0_avail": None, "min_avail": min(av) if av else None,
           "last_avail": av[-1] if av else None, "nbuf_delta": (nb[-1] - nb[0]) if len(nb) >= 2 else None,
           "nbuf_last": nb[-1] if nb else None, "pool_max_kB": max(pool) if pool else None,
           "stops": [s for b in side["memtrace"] for s in b["stops"]]}
    idle0 = [_num(r["MemAvailable"]) for r in rows if r.get("phase") == "idle0" and _num(r.get("MemAvailable")) is not None]
    out["idle0_avail"] = statistics.median(idle0) if idle0 else None
    out.update({k: v for k, v in (_mem_summary([b["text"] for b in side["memtrace"]]) or {}).items()
                if k in ("cpu0_busy_pct", "cpu1_busy_pct", "net_rx_cpu0_share")})
    import contextlib
    import io
    import tempfile
    buf = io.StringIO()
    with tempfile.TemporaryDirectory() as td:
        f = Path(td) / "m.csv"
        f.write_text("\n".join(b["text"] for b in side["memtrace"][-1:]) + "\n")
        with contextlib.redirect_stdout(buf):
            cmd_memtrace([str(f), str(R1_RECOVERY_TOL_KB)])
    v = [l for l in buf.getvalue().splitlines() if l.startswith("VERDICT:")]
    out["recovery"] = v[-1][9:] if v else "UNKNOWN"
    return out


def _accel(side):
    pairs = []
    for lab, before in sorted(side["e"].items()):
        if not lab.endswith("before"):
            continue
        after = side["e"].get(lab[:-len("before")] + "after")
        if after is None:
            continue
        v, why, d = offload_verdict(before, after)
        wifili = sum(x for k, x in d.items() if k.startswith("wifili.") and re.search(r"(rx|tx)_(pkts|packets)$", k))
        pairs.append({"label": lab[:-len("-before")], "verdict": v, "wifili_pkts": wifili})
    return pairs


def _tput(off, on):
    rows = []
    for key in sorted(set(off["iperf"]) | set(on["iperf"])):
        a, b = sorted(off["iperf"].get(key, [])), sorted(on["iperf"].get(key, []))
        if len(a) < 3 or len(b) < 3:
            rows.append((key, a, b, None, "INSUFFICIENT (<3 runs per side)"))
            continue
        ma, mb = statistics.median(a), statistics.median(b)
        ch = 100.0 * (mb - ma) / ma if ma else None
        if ch is not None and ch >= R1_IMPROVE_PCT and b[0] > a[-1]:
            v = "IMPROVED"
        elif ch is not None and ch <= R1_REGRESS_PCT and b[-1] < a[0]:
            v = "REGRESSED"
        else:
            v = "NO CLEAR CHANGE"
        rows.append((key, a, b, ch, v))
    return rows


def cmd_r1analyze(args):
    """Analyse incoming ramtest-3 R1 OFF/ON logs; classify the outcome for the follow-up strategy."""
    off, on = _side(args[0]), _side(args[1])
    if not off["files"] or not on["files"]:
        print("UNKNOWN: an evidence path is empty")
        return 2
    fmt = lambda x, u="": "n/a" if x is None else (f"{x:.1f}{u}" if isinstance(x, float) else f"{x}{u}")
    fails, gaps, caveats, notes = [], [], [], []
    out = ["# ramtest-3 R1 OFF/ON analysis (offline, from captured logs)", "",
           f"OFF: `{args[0]}` ({off['files']} files) | ON: `{args[1]}` ({on['files']} files)",
           "Evidence classes: every value below is copied from a capture (HW). Verdict words are analysis "
           "criteria from AX23-R1-OUTCOME-STRATEGIES.md, not new firmware gates.", ""]

    # 0. comparability
    out += ["## 0. Conditions and comparability", "", "| item | OFF | ON |", "|---|---|---|",
            f"| ath11k nss_offload | {', '.join(off['nss_offload']) or 'n/a'} | {', '.join(on['nss_offload']) or 'n/a'} |",
            f"| debug_mask (last read) | {(off['debug_mask'] or ['n/a'])[-1]} | {(on['debug_mask'] or ['n/a'])[-1]} |",
            f"| vm.percpu_pagelist_high_fraction | {', '.join(off['pcp']) or 'n/a'} | {', '.join(on['pcp']) or 'n/a'} |"]
    if "1" not in on["nss_offload"]:
        gaps.append("ON boot does not show ath11k nss_offload=1")
    if "1" in off["nss_offload"]:
        fails.append("OFF boot shows nss_offload=1: the control is contaminated")
    dm = [(s["debug_mask"] or [None])[-1] for s in (off, on)]
    if None not in dm and dm[0] != dm[1]:
        caveats.append(f"debug_mask differs at the last read ({dm[0]} vs {dm[1]}); confirm it was reset before traffic")
    if off["pcp"] and on["pcp"] and off["pcp"] != on["pcp"]:
        notes.append("percpu_pagelist_high_fraction differs (expected: ON sets 100, OFF keeps its default); "
                     "pcp_pages in the memory series accounts for it")

    # 3. CPU and IRQ
    out += ["", "## 3. CPU and IRQ distribution", "",
            "| IRQ | OFF affinity | OFF cpu0/cpu1 | ON affinity | ON cpu0/cpu1 |", "|---|---|---|---|---|"]
    for name in sorted(set(off["irq"]) | set(on["irq"]), key=lambda n: (not n.startswith("ce"), n)):
        a, b = off["irq"].get(name), on["irq"].get(name)
        c = lambda x: "n/a" if not x else f"{x['cpu0']}/{x['cpu1']}" + (" (delta)" if x["delta"] else " (total)")
        out.append(f"| {name} | {(a or {}).get('affinity') or 'n/a'} | {c(a)} | {(b or {}).get('affinity') or 'n/a'} | {c(b)} |")
    ce = [n for n in set(off["irq"]) & set(on["irq"]) if re.fullmatch(r"ce\d+", n)]
    moved = [n for n in ce if off["irq"][n]["main_cpu"] is not None and on["irq"][n]["main_cpu"] is not None
             and off["irq"][n]["main_cpu"] != on["irq"][n]["main_cpu"]]
    if not ce:
        gaps.append("no copy-engine (ce*) interrupt lines captured on both boots")
    elif moved:
        caveats.append("copy-engine interrupts are served on different CPUs OFF vs ON (" + ", ".join(sorted(moved)) +
                       "): throughput and NET_RX differences are not attributable to NSS ownership alone")
    mo, mn = _mem(off), _mem(on)
    out += ["", "| burst-phase metric | OFF | ON |", "|---|---|---|"]
    for k, label in (("cpu0_busy_pct", "CPU0 busy %"), ("cpu1_busy_pct", "CPU1 busy %"), ("net_rx_cpu0_share", "NET_RX share on CPU0 %")):
        out.append(f"| {label} | {fmt((mo or {}).get(k))} | {fmt((mn or {}).get(k))} |")

    # 1. acceleration
    po, pn = _accel(off), _accel(on)
    out += ["", "## 1. Wi-Fi NSS acceleration (paired stage-E counters)", ""]
    for nm, pp in (("OFF", po), ("ON", pn)):
        out.append(f"- {nm}: " + ("; ".join(f"{p['label']}: {p['verdict']} (wifili packets {p['wifili_pkts']:+d})" for p in pp)
                                 or "no before/after pairs"))
    on_act = [p for p in pn if p["verdict"] == "WIFILI-ACTIVITY"]
    off_act = [p for p in po if p["verdict"] == "WIFILI-ACTIVITY"]
    if not pn:
        accel = "NOT EVALUATED (no ON before/after pairs)"
        gaps.append("no ON stage-E before/after pairs")
    elif not on_act:
        accel = "NO WIFILI ACTIVITY on ON"
    else:
        accel = f"COUNTER-LEVEL ACTIVITY on ON ({len(on_act)}/{len(pn)} pairs)"
    if off_act:
        fails.append("OFF shows wifili packet activity: the control path is not host-only")
    out += [f"- verdict: **{accel}**. Counter activity is consistent with Wi-Fi NSS ownership but does not prove it "
            "per flow; the per-flow ECM rule and byte deltas remain the proof (AX23-WIFI-NSS-AB-RUNBOOK.md)."]
    if on["verify"]:
        out.append("- `nss-wifi-experiment verify` (first line): " + on["verify"][-1][:160])

    # 2. throughput
    tp = _tput(off, on)
    out += ["", "## 2. Throughput (iperf3 receiver goodput, Mbit/s)", "",
            "| condition | OFF n | OFF median (range) | ON n | ON median (range) | change | verdict |", "|---|---|---|---|---|---|---|"]
    for key, a, b, ch, v in tp:
        r = lambda x: "n/a" if not x else f"{statistics.median(x):.1f} ({x[0]:.1f}-{x[-1]:.1f})"
        out.append(f"| {key} | {len(a)} | {r(a)} | {len(b)} | {r(b)} | {fmt(ch, ' %')} | {v} |")
    if not tp:
        out.append("| (no iperf3 receiver summaries) | | | | | | INSUFFICIENT |")
        gaps.append("no iperf3 results")
    if any(v.startswith("INSUFFICIENT") for *_, v in tp):
        gaps.append("fewer than 3 iperf3 runs for a condition on a side")
    if any(v == "REGRESSED" for *_, v in tp):
        fails.append("ON throughput regressed beyond the 5 % runbook limit with non-overlapping ranges")
    if any("?" in k for k, *_ in tp):
        caveats.append("some iperf3 results could not be labelled by band/direction (name files like on-5g-down-r1.txt)")

    # 4/5. memory and NSS buffers
    out += ["", "## 4. Memory consumption and recovery (ax23-memtrace.sh)", "", "| metric | OFF | ON |", "|---|---|---|"]
    for k, label, u in (("samples", "samples", ""), ("idle0_avail", "idle0 MemAvailable", " kB"), ("min_avail", "minimum MemAvailable", " kB"),
                        ("last_avail", "last MemAvailable", " kB"), ("pool_max_kB", "max NSS empty-buffer pool", " kB"),
                        ("recovery", "recovery verdict", "")):
        out.append(f"| {label} | {fmt((mo or {}).get(k), u)} | {fmt((mn or {}).get(k), u)} |")
    for nm, m in (("OFF", mo), ("ON", mn)):
        if not m:
            gaps.append(f"no memtrace series on {nm}")
            continue
        if m["stops"]:
            fails.append(f"{nm} memtrace stop condition: {m['stops'][-1]}")
        if m["min_avail"] is not None and m["min_avail"] < R1_M2_FLOOR_KB:
            fails.append(f"{nm} MemAvailable fell to {m['min_avail']:.0f} kB, below the 16 MiB M2 floor")
        if str(m.get("recovery", "")).startswith("LEAK-SUSPECT"):
            fails.append(f"{nm} memory keeps falling after every burst ({m['recovery']})")
    out += ["", "## 5. NSS buffer allocation failures", "", "| metric | OFF | ON |", "|---|---|---|",
            f"| nbuf_alloc_errors change over the series | {fmt((mo or {}).get('nbuf_delta'))} | {fmt((mn or {}).get('nbuf_delta'))} |",
            f"| nbuf_alloc_errors max in stats dumps | {max(off['nbuf_lines'], default='n/a')} | {max(on['nbuf_lines'], default='n/a')} |"]
    for nm, m, s in (("OFF", mo, off), ("ON", mn, on)):
        if (m and (m.get("nbuf_delta") or 0) > 0) or (len(s["nbuf_lines"]) >= 2 and s["nbuf_lines"][-1] > s["nbuf_lines"][0]):
            fails.append(f"{nm} nbuf_alloc_errors increased (stop condition on ON)")

    # 6. DHCP
    out += ["", "## 6. DHCP reliability (ax23-dhcp-diag.sh)", ""]
    for nm, s in (("OFF", off), ("ON", on)):
        rows = [r for b in s["dhcp"] for r in b["rows"]]
        sig = sorted({x for r in rows for x in r.get("signals", "none").split() if x != "none"} |
                     {x for v in s["dhcp_snap"] for x in v.split() if x != "none"})
        disc = [_num(r.get("log_discover")) for r in rows]
        offer = [_num(r.get("log_offer")) for r in rows]
        unanswered = (disc[-1] or 0) - (offer[-1] or 0) if rows and None not in (disc[-1], offer[-1]) else None
        state = "NOT CAPTURED" if not rows and not s["dhcp_snap"] else ("FAILURE SIGNALS: " + " ".join(sig) if sig else "no failure signal")
        out.append(f"- {nm}: {len(rows)} watch samples, {len(s['dhcp_snap'])} snapshots; {state}; "
                   f"DISCOVER without OFFER in log: {fmt(unanswered)}")
        if sig:
            caveats.append(f"DHCP failure signal on {nm} ({' '.join(sig)}): map to the hypothesis table "
                           "(AX23-DEC12-RELIABILITY.md section 1) before any fix")
        if not rows and not s["dhcp_snap"]:
            notes.append(f"DHCP watcher output not captured on {nm}")

    # 7. stability
    out += ["", "## 7. Kernel and radio stability (unique lines; dmesg dumps repeat in UART logs)", "",
            "| class | OFF | ON |", "|---|---|---|"]
    for k in off["crit"]:
        out.append(f"| {k} | {off['crit'][k]} | {on['crit'][k]} |")
    hard = ("kernel oops/BUG/panic", "soft lockup/RCU stall/hung task", "radio firmware crash/recovery",
            "OOM/page allocation failure", "unexpected reboot (second kernel boot in one log)",
            "fw_recovery_events (stage E counter, max)", "alloc_failures (stage E counter, max)")
    for k in hard:
        if on["crit"][k] > 0:
            fails.append(f"ON: {k} ({on['crit'][k]})")
        if off["crit"][k] > 0:
            caveats.append(f"OFF also shows {k} ({off['crit'][k]}): not attributable to Wi-Fi NSS")
    if on["crit"]["kernel WARNING"] > off["crit"]["kernel WARNING"]:
        caveats.append("ON has more kernel WARNING splats than OFF: read them before crediting stability")

    # outcome
    improved = [k for k, *_, v in tp if v == "IMPROVED"]
    bands = {k.split()[0] for k, *_ in tp if not k.startswith("band?")}
    if fails:
        outcome = "FAILED"
    elif gaps:
        outcome = "INCONCLUSIVE"
    elif any(c.startswith("copy-engine") for c in caveats):
        outcome = "INCONCLUSIVE"
    elif on_act and bands and all(any(k.startswith(b) for k in improved) for b in bands) and \
            not str((mn or {}).get("recovery", "")).startswith(("MIXED", "UNKNOWN", "INSUFFICIENT")):
        outcome = "SUCCESS"
    else:
        outcome = "PARTIAL"
    out += ["", "## Outcome", "", f"**{outcome}** (strategy: AX23-R1-OUTCOME-STRATEGIES.md, section {outcome})", ""]
    for title, items in (("Stop/failure conditions", fails), ("Missing evidence", gaps), ("Comparability caveats", caveats),
                         ("Notes", notes)):
        if items:
            out.append(f"{title}:")
            out += [f"- {x}" for x in items]
    print(redact("\n".join(out)))
    return {"SUCCESS": 0, "PARTIAL": 0, "FAILED": 1}.get(outcome, 2)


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
    cmds = {"uart": (cmd_uart, 1), "qmi": (cmd_qmi, 2), "memory": (cmd_memory, 1), "memtrace": (cmd_memtrace, 1), "memdelta": (cmd_memdelta, 1), "r1compare": (cmd_r1compare, 2), "r1analyze": (cmd_r1analyze, 2), "bench": (cmd_bench, 1),
            "offload": (cmd_offload, 2), "report": (cmd_report, 1),
            "redact": (lambda a: print(redact(Path(a[0]).read_text(errors="replace")), end="") or 0, 1)}
    if len(argv) >= 2 and argv[1] == "memtrace" and len(argv) == 4:
        return cmd_memtrace(argv[2:])
    if len(argv) < 2 or argv[1] not in cmds or len(argv) - 2 != cmds[argv[1]][1]:
        print(__doc__, file=sys.stderr)
        return 64
    return cmds[argv[1]][0](argv[2:])


if __name__ == "__main__":
    sys.exit(main(sys.argv))
