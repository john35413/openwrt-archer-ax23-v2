#!/usr/bin/env python3
"""Per-run view: group contiguous same-direction intervals of the speedtest phases into runs and
print counters per run plus Pearson correlations. usage: python -I segment_runs.py <csv> [openspeedtest Mbps list for 'up'] [for 'down']"""
import csv, sys, statistics as st
rows = list(csv.DictReader(open(sys.argv[1])))
runs, cur = [], None
for r in rows:
    d = r['dir'] if r['phase'] == 'speedtestx3' and r['contig'] == 'True' else None
    if d in ('up', 'down', 'mixed'):
        if cur and cur['dir'] == d and float(r['t0']) - cur['t1'] < 0.5:
            cur['rows'].append(r); cur['t1'] = float(r['t1'])
        else:
            cur = {'dir': d, 't0': float(r['t0']), 't1': float(r['t1']), 'rows': [r]}; runs.append(cur)
def S(c, rs): return sum(float(r[c] or 0) for r in rs)
def pr(a, b):
    if len(a) < 3 or st.pstdev(a) == 0 or st.pstdev(b) == 0: return float('nan')
    ma, mb = st.mean(a), st.mean(b)
    return sum((x-ma)*(y-mb) for x, y in zip(a, b)) / (len(a)*st.pstdev(a)*st.pstdev(b))
print('dir   t0     secs  Mbps(avg) discards  ucast_in disc/(in+disc)  eth0_rxP  ocmF   ocm_free_min')
for r in runs:
    rs = r['rows']; secs = S('dt', rs)
    mb = S('wan_out_oct' if r['dir']=='up' else 'wan_in_oct', rs)*8/1e6/secs
    disc = S('wan_in_discard', rs); inp = S('wan_in_ucast', rs)
    print(f"{r['dir']:5s} {r['t0']:6.1f} {secs:5.1f} {mb:8.1f} {disc:9.0f} {inp:9.0f} {disc/(inp+disc) if inp+disc else 0:8.4f} {S('eth0_rx_pause', rs):10.0f} {S('ocm_fail_payload', rs):7.0f} {min(float(x['ocm_free_min']) for x in rs):6.0f}")
# interval-level correlations inside up and down intervals
up = [r for r in rows if r['dir']=='up' and r['contig']=='True']
dn = [r for r in rows if r['dir']=='down' and r['contig']=='True']
f = lambda rs, c: [float(r[c] or 0) for r in rs]
print('\ninterval-level Pearson inside up intervals (n=%d): discards~eth0_rxPause %.3f ; discards~wan_up_mbps %.3f ; discards~wan_in_ucast %.3f' % (len(up), pr(f(up,'wan_in_discard'),f(up,'eth0_rx_pause')), pr(f(up,'wan_in_discard'),f(up,'wan_up_mbps')), pr(f(up,'wan_in_discard'),f(up,'wan_in_ucast'))))
print('interval-level Pearson inside down intervals (n=%d): ocmFail~wan_down_mbps %.3f ; ocmFail~n2h_rx_pkts %.3f ; ocmFail~eth0_tx_oct %.3f' % (len(dn), pr(f(dn,'ocm_fail_payload'),f(dn,'wan_down_mbps')), pr(f(dn,'ocm_fail_payload'),f(dn,'n2h_rx_pkts')), pr(f(dn,'ocm_fail_payload'),f(dn,'eth0_tx_oct'))))
tf = S('ocm_fail_payload', dn); pk = S('n2h_rx_pkts', dn)
print('ocm failures per n2h_rx_pkt in down intervals: %.4f (fail %.0f / pkts %.0f)' % (tf/pk if pk else 0, tf, pk))
