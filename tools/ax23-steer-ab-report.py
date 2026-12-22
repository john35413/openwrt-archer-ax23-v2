#!/usr/bin/env python3
"""Summarize an ax23-steer-ab.sh run (router samples + optional client results).

Reads OUTDIR/samples.txt and OUTDIR/phases.txt written by ax23-steer-ab.sh and,
with --client-dir, the *-summary.json files written by ax23-ab-client.py whose
"variant" equals a phase name. Prints one Markdown table per metric group and
writes OUTDIR/report.json.

It reports measurements only. A variant is called "better" only when every one
of its repetitions beats every repetition of the baselines (phases whose name
starts with the baseline prefix) on client goodput, without more host drops
(softnet plus NSS N2H queue) or a higher loaded p95 latency; everything else is "inconclusive". Balanced
NET_RX counts on their own are never treated as an improvement.
"""

import argparse
import json
from collections import defaultdict
from pathlib import Path
import statistics
import sys


def parse_samples(path):
    """Return {phase: {"t": [...], "stat": {t: {cpu: fields}}, ...}} in file order."""
    phases = {}
    order = []
    for line in path.read_text().splitlines():
        f = line.split()
        if len(f) < 4:
            continue
        t, phase, kind = int(f[0]), f[1], f[2]
        if phase not in phases:
            phases[phase] = defaultdict(dict)
            order.append(phase)
        bucket = phases[phase]
        if kind == "stat":
            bucket["stat"].setdefault(t, {})[f[3]] = [int(x) for x in f[4:11]]
        elif kind == "softirq":
            bucket["softirq"].setdefault(t, {})[f[3]] = [int(x) for x in f[4:]]
        elif kind == "irq":
            bucket["irq"].setdefault(t, {})[f[3]] = ([int(x) for x in f[4:6]], f[6])
        elif kind == "softnet":
            bucket["softnet"].setdefault(t, {})[int(f[3])] = [int(x, 16) for x in f[4:8]]
        elif kind == "mem":
            bucket["mem"].setdefault(t, {})[f[3]] = int(f[4])
        elif kind == "n2hdrop":
            bucket["n2hdrop"].setdefault(t, {})[f[3]] = int(f[4])
        elif kind == "net":
            bucket["net"].setdefault(t, {})[(f[3], f[4])] = int(f[5])
    return order, phases


def first_last(series):
    keys = sorted(series)
    return (keys[0], keys[-1]) if len(keys) >= 2 else (None, None)


def phase_metrics(bucket):
    m = {}
    t0, t1 = first_last(bucket["stat"])
    if t0 is None:
        return {"error": "fewer than two samples"}
    dt = max(1, t1 - t0)
    m["seconds"] = dt
    # /proc/stat: user nice system idle iowait irq softirq
    cpus = {}
    for cpu, end in bucket["stat"][t1].items():
        start = bucket["stat"][t0].get(cpu)
        if not start:
            continue
        d = [b - a for a, b in zip(start, end)]
        total = sum(d) or 1
        cpus[cpu] = {"busy_pct": round(100 * (total - d[3] - d[4]) / total, 1),
                     "softirq_pct": round(100 * d[6] / total, 1),
                     "irq_pct": round(100 * d[5] / total, 1)}
    m["cpu"] = cpus
    s0, s1 = first_last(bucket["softirq"])
    if s0 is not None:
        m["softirq_delta"] = {name: [b - a for a, b in zip(bucket["softirq"][s0][name], vals)]
                              for name, vals in bucket["softirq"][s1].items()}
        rx = m["softirq_delta"].get("NET_RX", [])
        if rx and sum(rx):
            m["net_rx_cpu0_share_pct"] = round(100 * rx[0] / sum(rx), 1)
    i0, i1 = first_last(bucket["irq"])
    if i0 is not None:
        m["irq_delta"] = {}
        for irq, (vals, name) in bucket["irq"][i1].items():
            if irq in bucket["irq"][i0]:
                start = bucket["irq"][i0][irq][0]
                m["irq_delta"][f"{irq}:{name}"] = [b - a for a, b in zip(start, vals)]
    n0, n1 = first_last(bucket["softnet"])
    if n0 is not None:
        m["softnet_delta"] = {cpu: dict(zip(("processed", "dropped", "squeezed", "received_rps"),
                                            [b - a for a, b in zip(bucket["softnet"][n0][cpu], vals)]))
                              for cpu, vals in bucket["softnet"][n1].items() if cpu in bucket["softnet"][n0]}
    # Packets the NSS firmware dropped because the host did not drain an N2H queue.
    # They never reach softnet_stat.
    h0, h1 = first_last(bucket["n2hdrop"])
    if h0 is not None:
        m["n2h_dropped"] = {q: v - bucket["n2hdrop"][h0].get(q, v) for q, v in bucket["n2hdrop"][h1].items()}
    mem = [v.get("MemAvailable") for v in bucket["mem"].values() if "MemAvailable" in v]
    if mem:
        m["mem_available_kb"] = {"min": min(mem), "mean": round(statistics.mean(mem))}
    slab = [v.get("Slab") for v in bucket["mem"].values() if "Slab" in v]
    if slab:
        m["slab_kb_max"] = max(slab)
    q0, q1 = first_last(bucket["net"])
    if q0 is not None:
        rates = {}
        for (dev, counter), val in bucket["net"][q1].items():
            start = bucket["net"][q0].get((dev, counter))
            if start is None:
                continue
            if counter.endswith("_bytes"):
                rates.setdefault(dev, {})[counter.replace("_bytes", "_mbps")] = round((val - start) * 8 / dt / 1e6, 1)
            elif counter.endswith("_dropped"):
                rates.setdefault(dev, {})[counter] = val - start
        m["net"] = {d: r for d, r in rates.items() if any(v for v in r.values())}
    return m


def load_clients(directory):
    results = defaultdict(list)
    if not directory:
        return results
    for path in sorted(Path(directory).glob("*-summary.json")):
        try:
            data = json.loads(path.read_text())
            results[data["parameters"]["variant"]].append(data)
        except (ValueError, KeyError):
            print(f"skipping unreadable client summary {path}", file=sys.stderr)
    return results


def group_of(name):
    """R1.2 -> R1: repetitions of one experiment share the part before the first dot."""
    return name.split(".", 1)[0]


def host_drops(r):
    return r["metrics"].get("softnet_dropped_total", 0) + sum(r["metrics"].get("n2h_dropped", {}).values())


def verdicts(report, baseline_prefix):
    """Per experiment group; only valid phases count, invalid ones are listed."""
    base = [r for name, r in report.items() if group_of(name).startswith(baseline_prefix) and r["valid"]]
    base_goodput = [c["goodput_mbps"] for r in base for c in r["client"] if c["goodput_mbps"] is not None]
    base_p95 = [c["loaded_p95_ms"] for r in base for c in r["client"] if c["loaded_p95_ms"] is not None]
    base_drops = [host_drops(r) for r in base]
    groups = defaultdict(list)
    for name, r in report.items():
        if not group_of(name).startswith(baseline_prefix):
            groups[group_of(name)].append((name, r))
    out = {}
    for group, members in groups.items():
        valid = [r for _, r in members if r["valid"]]
        good = [c["goodput_mbps"] for r in valid for c in r["client"] if c["goodput_mbps"] is not None]
        p95 = [c["loaded_p95_ms"] for r in valid for c in r["client"] if c["loaded_p95_ms"] is not None]
        drops = max((host_drops(r) for r in valid), default=0)
        name = group
        if not valid:
            out[name] = "invalid (drift or abort in every repetition)"
        elif len(good) < 3 or len(base_goodput) < 3:
            out[name] = "inconclusive (fewer than 3 client repetitions on each side)"
        elif (min(good) > max(base_goodput)
              and drops <= max(base_drops, default=0)
              and (not p95 or not base_p95 or max(p95) <= max(base_p95))):
            out[name] = "better on every repetition"
        elif min(good) > max(base_goodput):
            out[name] = "inconclusive (goodput up, but more host drops or a higher loaded p95)"
        elif max(good) < min(base_goodput):
            out[name] = "worse on every repetition"
        else:
            out[name] = "inconclusive (ranges overlap)"
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("outdir", type=Path)
    ap.add_argument("--client-dir", type=Path)
    ap.add_argument("--baseline-prefix", default="A")
    args = ap.parse_args()
    order, phases = parse_samples(args.outdir / "samples.txt")
    status = {}
    phases_file = args.outdir / "phases.txt"
    if phases_file.exists():
        for line in phases_file.read_text().splitlines():
            f = line.split()
            if len(f) == 3:
                status[f[0]] = (f[1] == "1", f[2])
    clients = load_clients(args.client_dir)
    report = {}
    for name in order:
        metrics = phase_metrics(phases[name])
        metrics["softnet_dropped_total"] = sum(v["dropped"] for v in metrics.get("softnet_delta", {}).values())
        valid, end = status.get(name, (False, "missing"))
        report[name] = {
            "valid": valid and end == "done", "end": end, "metrics": metrics,
            "client": [{"run": c["parameters"]["run"], "path": c["parameters"]["path"],
                        "goodput_mbps": c.get("receiver_goodput_mbps"),
                        "retransmits": c.get("tcp_retransmits"),
                        "loaded_p95_ms": (c.get("loaded_latency") or {}).get("p95_ms")}
                       for c in clients.get(name, [])],
        }
    verdict = verdicts(report, args.baseline_prefix)
    print("| phase | valid | cpu0 busy% | cpu1 busy% | cpu0 si% | cpu1 si% | NET_RX cpu0% | softnet drop | n2h drop | min avail kB | client Mbps | p95 ms | verdict |")
    print("|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for name, r in report.items():
        m = r["metrics"]
        c = m.get("cpu", {})
        good = [x["goodput_mbps"] for x in r["client"] if x["goodput_mbps"] is not None]
        p95 = [x["loaded_p95_ms"] for x in r["client"] if x["loaded_p95_ms"] is not None]
        print("| {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} | {} |".format(
            name, "yes" if r["valid"] else "NO",
            c.get("cpu0", {}).get("busy_pct", "-"), c.get("cpu1", {}).get("busy_pct", "-"),
            c.get("cpu0", {}).get("softirq_pct", "-"), c.get("cpu1", {}).get("softirq_pct", "-"),
            m.get("net_rx_cpu0_share_pct", "-"), m["softnet_dropped_total"],
            sum(m["n2h_dropped"].values()) if "n2h_dropped" in m else "-",
            m.get("mem_available_kb", {}).get("min", "-"),
            "/".join(f"{g:.0f}" for g in good) or "-", "/".join(f"{p:.1f}" for p in p95) or "-",
            "baseline" if group_of(name).startswith(args.baseline_prefix) else verdict.get(group_of(name), "-")))
    (args.outdir / "report.json").write_text(json.dumps({"phases": report, "verdicts": verdict}, indent=2) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
