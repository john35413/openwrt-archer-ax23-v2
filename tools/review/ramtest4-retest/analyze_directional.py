#!/usr/bin/env python3
"""Directional WAN/OCM analysis of the RAMTEST-4 retest ocm-phases.gz files.

usage: python -I analyze_directional.py <ocm-phases.gz> <label> <out-prefix>
Parses every concatenated gzip member (one ~5 s sample each), derives per-interval
counter deltas, classifies each interval by WAN byte direction, and writes
<out-prefix>.csv (per interval) plus <out-prefix>.json (per-class totals and checks).
Read-only; stdlib only. Never subtracts across non-monotonic counters (flags them).
"""
import csv, json, re, sys, zlib

KV = re.compile(r'^\s*([A-Za-z0-9_\[\]\.]+)\s*[:=]\s*(-?\d+)\b')
MBPS = 8 / 1e6
DIR_MIN_MBPS = 50.0   # shortcut: fixed threshold, retune if client rates change
DOM_RATIO = 3.0       # dominant direction must exceed the other by this factor


def members(path):
    d = open(path, 'rb').read()
    out = []
    while d:
        z = zlib.decompressobj(31)
        out.append(z.decompress(d).decode('utf8', 'replace'))
        d = z.unused_data
    return out


def parse(sample):
    head = re.search(r'### uptime=([\d.]+) phase=(\S+)', sample)
    sec, cur = {}, None
    for line in sample.splitlines():
        if line.startswith('== '):
            cur = line[3:].strip()
            sec[cur] = {}
            continue
        m = KV.match(line)
        if m and cur:
            sec[cur][m.group(1)] = int(m.group(2))
    return float(head.group(1)), head.group(2), sec


# (column, section, key)
COLS = [
    ('wan_in_oct', 'ethtool wan', 'ifInOctets'),
    ('wan_out_oct', 'ethtool wan', 'ifOutOctets'),
    ('wan_in_ucast', 'ethtool wan', 'ifInUcastPkts'),
    ('wan_out_ucast', 'ethtool wan', 'ifOutUcastPkts'),
    ('wan_in_discard', 'ethtool wan', 'dot1dTpPortInDiscards'),
    ('wan_out_pause', 'ethtool wan', 'dot3OutPauseFrames'),
    ('wan_in_pause', 'ethtool wan', 'dot3InPauseFrames'),
    ('lan1_in_oct', 'ethtool lan1', 'ifInOctets'),
    ('lan1_out_oct', 'ethtool lan1', 'ifOutOctets'),
    ('lan1_in_discard', 'ethtool lan1', 'dot1dTpPortInDiscards'),
    ('lan1_out_pause', 'ethtool lan1', 'dot3OutPauseFrames'),
    ('lan1_in_pause', 'ethtool lan1', 'dot3InPauseFrames'),
    ('eth0_tx_oct', 'ethtool eth0', 'mmc_tx_octetcount_gb'),
    ('eth0_rx_oct', 'ethtool eth0', 'mmc_rx_octetcount_gb'),
    ('eth0_rx_pause', 'ethtool eth0', 'mmc_rx_pause_frames'),
    ('eth0_tx_pause', 'ethtool eth0', 'mmc_tx_pause_frame'),
    ('eth0_rx_fifo_ovf', 'ethtool eth0', 'mmc_rx_fifo_overflow'),
    ('ocm_fail_payload', '/sys/kernel/debug/qca-nss-drv/stats/n2h', 'n2h_pbuf_ocm_alloc_fail_payload'),
    ('ocm_fail_nopayload', '/sys/kernel/debug/qca-nss-drv/stats/n2h', 'n2h_pbuf_ocm_alloc_fail_nopayload'),
    ('def_fail_payload', '/sys/kernel/debug/qca-nss-drv/stats/n2h', 'n2h_pbuf_def_alloc_fail_payload'),
    ('n2h_rx_pkts', '/sys/kernel/debug/qca-nss-drv/stats/n2h', 'n2h_rx_pkts'),
    ('n2h_tx_pkts', '/sys/kernel/debug/qca-nss-drv/stats/n2h', 'n2h_tx_pkts'),
]
GAUGES = [
    ('ocm_free', '/sys/kernel/debug/qca-nss-drv/stats/n2h', 'n2h_pbuf_ocm_free_count'),
    ('def_free', '/sys/kernel/debug/qca-nss-drv/stats/n2h', 'n2h_pbuf_def_free_count'),
]
# wifili counters summed over PDEV 0/1 where present
WIFILI = [('wifili_tx_desc_alloc_fail', 'tx_desc_alloc_fail'), ('wifili_tcl_ring_full', 'tcl_ring_full'),
          ('wifili_tx_enqueue_drop', 'tx_enqueue_drop'), ('wifili_tx_sent', 'tx_sent_count')]


def wifili_sum(sec, suffix):
    s = sec.get('/sys/kernel/debug/qca-nss-drv/stats/wifili', {})
    return sum(v for k, v in s.items() if k.endswith('_' + suffix))


def main(path, label, prefix):
    rows = []
    for s in members(path):
        up, ph, sec = parse(s)
        r = {'uptime': up, 'phase': ph}
        for c, sc, k in COLS + GAUGES:
            r[c] = sec.get(sc, {}).get(k)
        for c, suf in WIFILI:
            r[c] = wifili_sum(sec, suf)
        rows.append(r)
    deltas, flags = [], []
    for a, b in zip(rows, rows[1:]):
        dt = b['uptime'] - a['uptime']
        d = {'t0': a['uptime'], 't1': b['uptime'], 'dt': round(dt, 2), 'phase': b['phase'],
             'contig': a['phase'] == b['phase']}
        for c, _, _ in COLS:
            x, y = a[c], b[c]
            if x is None or y is None:
                d[c] = None
            elif y < x:
                d[c] = None
                flags.append(f'non-monotonic {c} at t={b["uptime"]}')
            else:
                d[c] = y - x
        for c, suf in WIFILI:
            d[c] = max(0, b[c] - a[c])
        d['ocm_free_min'] = min(a['ocm_free'], b['ocm_free'])
        d['def_free_min'] = min(a['def_free'], b['def_free'])
        d['wan_down_mbps'] = round((d['wan_in_oct'] or 0) * MBPS / dt, 1)
        d['wan_up_mbps'] = round((d['wan_out_oct'] or 0) * MBPS / dt, 1)
        up_, dn_ = d['wan_up_mbps'], d['wan_down_mbps']
        if max(up_, dn_) < DIR_MIN_MBPS:
            d['dir'] = 'idle'
        elif dn_ >= DOM_RATIO * up_:
            d['dir'] = 'down'
        elif up_ >= DOM_RATIO * dn_:
            d['dir'] = 'up'
        else:
            d['dir'] = 'mixed'
        deltas.append(d)
    keys = list(deltas[0].keys())
    with open(prefix + '.csv', 'w', newline='') as f:
        w = csv.DictWriter(f, keys)
        w.writeheader()
        w.writerows(deltas)
    # per-direction totals (only intervals whose two samples share a phase label)
    sums = {}
    for d in deltas:
        if not d['contig']:
            continue
        g = sums.setdefault((d['phase'], d['dir']), {'n': 0, 'secs': 0.0})
        g['n'] += 1
        g['secs'] += d['dt']
        for c in [c for c, _, _ in COLS] + [c for c, _ in WIFILI]:
            g[c] = g.get(c, 0) + (d[c] or 0)
        g['ocm_free_min'] = min(g.get('ocm_free_min', 1 << 30), d['ocm_free_min'])
        g['peak_down_mbps'] = max(g.get('peak_down_mbps', 0), d['wan_down_mbps'])
        g['peak_up_mbps'] = max(g.get('peak_up_mbps', 0), d['wan_up_mbps'])
    cross = [d for d in deltas if not d['contig']]
    tot = {c: sum(d[c] or 0 for d in deltas) for c in ('ocm_fail_payload', 'wan_in_discard', 'eth0_rx_pause')}
    out = {'label': label, 'samples': len(rows), 'intervals': len(deltas),
           'phase_boundary_intervals': len(cross),
           'phase_boundary_ocm_fail': sum(d['ocm_fail_payload'] or 0 for d in cross),
           'phase_boundary_discards': sum(d['wan_in_discard'] or 0 for d in cross),
           'whole_capture_totals_all_intervals': tot,
           'whole_capture_first_last': {c: [rows[0][c], rows[-1][c]] for c in
                                        ('ocm_fail_payload', 'wan_in_discard', 'eth0_rx_pause', 'lan1_out_pause')},
           'flags': flags,
           'by_phase_dir': {f'{p}|{dr}': {k: (round(v, 2) if isinstance(v, float) else v) for k, v in g.items()}
                            for (p, dr), g in sorted(sums.items())}}
    json.dump(out, open(prefix + '.json', 'w'), indent=1)
    print(json.dumps(out, indent=1))


if __name__ == '__main__':
    main(*sys.argv[1:4])
