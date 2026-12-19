#!/usr/bin/env python3
"""Header-aware per-radio/PDEV wifili deltas and ath11k soc_dp_stats counters per WAN-direction class.
usage: python -I radio_split.py <ocm-phases.gz> <directional.csv>"""
import csv, re, sys, zlib, collections
def members(p):
    d = open(p, 'rb').read(); o = []
    while d:
        z = zlib.decompressobj(31); o.append(z.decompress(d).decode('utf8', 'replace')); d = z.unused_data
    return o
def flat(s):
    up = float(re.search(r'uptime=([\d.]+)', s).group(1)); radio = pdev = None; c = {}; sec = None
    for l in s.splitlines():
        if l.startswith('== '): sec = l[3:]; continue
        m = re.search(r'(INTERNAL|ATTACH \d+): (\w+)', l)
        if m: radio = m.group(2); pdev = None
        m = re.search(r'PDEV (\d+)', l)
        if m: pdev = m.group(1)
        if sec and sec.endswith('stats/wifili'):
            m = re.match(r'\s*wifili\[\d+\]_(\w+)\s*=\s*(\d+)', l)
            if m: c[f'wifili/{radio}/p{pdev}/{m.group(1)}'] = int(m.group(2))
        elif sec and 'soc_dp_stats' in sec:
            m = re.match(r'\s*(FCS|Overflow|Frame OOR|Decrypt|err ring pkts|Max Transmit Failures|NSS Transmit Failures):\s*(\d+)', l)
            if m: c[f'ath11k/{sec.split("/")[-2][4:14]}/{m.group(1)}'] = int(m.group(2))
    return up, c
S = [flat(s) for s in members(sys.argv[1])]
D = {round(float(r['t1']), 2): r['dir'] for r in csv.DictReader(open(sys.argv[2])) if r['contig'] == 'True'}
acc = collections.defaultdict(lambda: collections.Counter())
for (u0, a), (u1, b) in zip(S, S[1:]):
    d = D.get(round(u1, 2))
    if d not in ('up', 'down'): continue
    for k in b:
        if k in a and b[k] >= a[k]: acc[d][k] += b[k] - a[k]
for d in ('down', 'up'):
    print('=====', d)
    for k, v in sorted(acc[d].items(), key=lambda kv: -kv[1]):
        if v: print(f'{v:12d} {k}')
