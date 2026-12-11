# SPDX-License-Identifier: GPL-2.0-only
"""Static checks of a decompiled AX23 DTB against the strategy-B Q6 gates.

    python3 check-candidate.py [--layout=a|b] <candidate.dts> [<baseline.dts>]

--layout=a (default): the AX23-address-preserving layout (QCN6122 BDF at the
hardware-proven 0x4d100000, no IPQ5018 M3 dump).
--layout=b: the reference layout (QCN6122 BDF 0x4d200000, IPQ5018 M3 dump
0x4d100000), as on every wcss-sec board of the reference tree.

Both files are `dtc -I dtb -O dts` output. The baseline is the current AX23
(q6v5_mpd) DTB; when given, the reserved-memory total and boot-args are
compared against it.

The firmware load spans below are the ELF program-header spans of
WLAN.HK.2.7.0.1-01744 (the image both trees ship), measured with
a local ELF program-header script (not published). Addresses only; no firmware
content is used here.
"""
import re
import sys

MIB = 1 << 20
WCSS = (0x4b000000, 0x4e000000)          # wcss@4b000000, 48 MiB, today
ROOT_FW = (0x4b000000, 0x4c247000)       # q6_fw.mdt
M3_FW = {'ipq5018': (0x4c440000, 0x4c480000), 'qcn6122': (0x4c4a0000, 0x4c4e0000)}
BOARD_SIZE = 256 * 1024                  # hw_params.fw.board_size, both chips
LAYOUTS = {
    'a': ({'wifi': 0x4c400000, 'wifi1': 0x4d100000},     # AX23 q6v5_mpd, hardware-proven
          {'wifi': None, 'wifi1': 0x4df00000}),
    'b': ({'wifi': 0x4c400000, 'wifi1': 0x4d200000},     # reference wcss-sec boards
          {'wifi': 0x4d100000, 'wifi1': 0x4df00000}),
}
LAYOUT = next((a.split('=', 1)[1] for a in sys.argv[1:] if a.startswith('--layout=')), 'a')
ARGS = [a for a in sys.argv[1:] if not a.startswith('--layout=')]
EXPECT_BDF, EXPECT_M3_DUMP = LAYOUTS[LAYOUT]
EXPECT_BOOT_ARGS = [0x2, 0x4, 0x2, 0x1b, 0x0, 0x0]
EXPECT_UPD = {'wifi': 1, 'wifi1': 2}


def parse(path):
    text = open(path, encoding='utf-8').read()
    nodes, stack, cur = {}, [], None
    for line in text.splitlines():
        s = line.strip()
        m = re.match(r'^([\w,.@+-]+|/)\s*\{$', s)
        if m:
            stack.append(m.group(1))
            path_ = '/'.join(stack).replace('//', '/')
            cur = nodes.setdefault(path_, {})
            continue
        if s == '};':
            stack.pop()
            cur = nodes.get('/'.join(stack).replace('//', '/')) if stack else None
            continue
        m = re.match(r'^([\w,.#+-]+)(?:\s*=\s*(.*))?;$', s)
        if m and cur is not None:
            cur[m.group(1)] = m.group(2) if m.group(2) is not None else True
    return nodes


def cells(v):
    return [int(x, 16) for x in re.findall(r'0x[0-9a-f]+', v or '')]


def strings(v):
    return re.findall(r'"([^"]*)"', v or '')


def by_phandle(nodes):
    return {cells(p['phandle'])[0]: path for path, p in nodes.items() if 'phandle' in p}


def find(nodes, suffix):
    hits = [p for p in nodes if p.endswith(suffix)]
    return hits[0] if hits else None


def reserved(nodes):
    regs = []
    for path, p in nodes.items():
        if '/reserved-memory/' in path and 'reg' in p:
            c = cells(p['reg'])
            regs.append((c[1], c[1] + c[3], path.rsplit('/', 1)[1], 'no-map' in p))
    return sorted(regs)


def main():
    cand = parse(ARGS[0])
    base = parse(ARGS[1]) if len(ARGS) > 1 else None
    fails, notes = [], [f'layout {LAYOUT}']
    ph = by_phandle(cand)
    regs = reserved(cand)

    for a, b in zip(regs, regs[1:]):
        if b[0] < a[1]:
            fails.append(f'overlap: {a[2]} [{a[0]:#x},{a[1]:#x}) and {b[2]} [{b[0]:#x},{b[1]:#x})')
    wcss = [r for r in regs if r[0] >= WCSS[0] and r[1] <= WCSS[1]]
    pos = WCSS[0]
    for r in wcss:
        if r[0] != pos:
            fails.append(f'gap in the WCSS window at {pos:#x} (next region {r[2]} at {r[0]:#x})')
        pos = max(pos, r[1])
        if not r[3]:
            fails.append(f'{r[2]} is not no-map')
    if pos != WCSS[1]:
        fails.append(f'WCSS regions end at {pos:#x}, not {WCSS[1]:#x}')
    notes.append('WCSS window: ' + ', '.join(f'{r[2]} {r[0]:#x}+{(r[1]-r[0]) // MIB}MiB' if (r[1]-r[0]) % MIB == 0 else f'{r[2]} {r[0]:#x}+{r[1]-r[0]:#x}' for r in wcss))
    if base:
        tc, tb = sum(r[1] - r[0] for r in regs), sum(r[1] - r[0] for r in reserved(base))
        (notes if tc == tb else fails).append(f'reserved-memory total {tc // 1024} KiB (baseline {tb // 1024} KiB)')

    q6 = find(cand, '/remoteproc@cd00000')
    q = cand.get(q6, {})
    if strings(q.get('compatible')) != ['qcom,ipq5018-wcss-sec-pil']:
        fails.append(f'q6v5_wcss compatible is {strings(q.get("compatible"))}')
    if any(p.startswith(q6 + '/pd-') for p in cand):
        fails.append('q6v5_wcss still has pd-N children')
    if cells(q.get('boot-args')) != EXPECT_BOOT_ARGS:
        fails.append(f'boot-args {cells(q.get("boot-args"))}')
    if base and cells(cand.get(q6, {}).get('boot-args')) != cells(base.get(find(base, '/remoteproc@cd00000'), {}).get('boot-args')):
        fails.append('boot-args differ from the baseline')
    root = [ph[x] for x in cells(q.get('memory-region'))]
    rr = [r for r in regs if root and root[0].endswith(r[2])]
    if not rr or not (rr[0][0] <= ROOT_FW[0] and ROOT_FW[1] <= rr[0][1]):
        fails.append(f'root q6_fw span {ROOT_FW[0]:#x}-{ROOT_FW[1]:#x} not inside the root PD region {rr}')
    else:
        notes.append(f'root q6_fw ends {(rr[0][1] - ROOT_FW[1]) / MIB:.2f} MiB before its region end')
    fwn = strings(q.get('firmware-name'))
    notes.append(f'root firmware-name {fwn} (needs the .mbn links the reference firmware package adds)')

    q6ph = cells(cand.get(q6, {}).get('phandle'))
    for name, chip in (('wifi', 'ipq5018'), ('wifi1', 'qcn6122')):
        w = cand.get(find(cand, '/wifi@c000000' if name == 'wifi' else '/wifi@b00a040'), {})
        if w.get('status') != '"okay"':
            fails.append(f'{name} not enabled')
        if cells(w.get('qcom,rproc')) != q6ph:
            fails.append(f'{name} qcom,rproc does not point at q6v5_wcss')
        for stale in ('qcom,bdf-addr', 'qcom,m3-dump-addr', 'qcom,userpd-subsys-name'):
            if stale in w:
                fails.append(f'{name} still carries {stale} (ignored by the reference ath11k)')
        rn = strings(w.get('memory-region-names'))
        rs = [ph[x].rsplit('/', 1)[1] for x in cells(w.get('memory-region'))]
        region = dict(zip(rn, rs))
        span = {n: next((r for r in regs if r[2] == region[n]), None) for n in region}
        q6r, m3r, dump = span.get('q6-region'), span.get('m3-region'), span.get('m3-dump')
        if not q6r or q6r[0] != EXPECT_BDF[name]:
            fails.append(f'{name} BDF (q6-region start) {q6r and hex(q6r[0])}, expected {EXPECT_BDF[name]:#x}')
        else:
            bdf = (q6r[0], q6r[0] + BOARD_SIZE)
            for c, f in M3_FW.items():
                if bdf[0] < f[1] and f[0] < bdf[1]:
                    fails.append(f'{name} BDF {bdf[0]:#x}+256K overlaps the {c} M3 image')
        if not m3r or not (m3r[0] <= M3_FW[chip][0] and M3_FW[chip][1] <= m3r[1]):
            fails.append(f'{name} m3-region {m3r} does not contain the {chip} M3 image')
        got = dump[0] if dump else None
        if got != EXPECT_M3_DUMP[name]:
            fails.append(f'{name} m3-dump {got and hex(got)}, expected {EXPECT_M3_DUMP[name] and hex(EXPECT_M3_DUMP[name])}')
        sn = strings(w.get('qcom,smem-state-names'))
        sv = cells(w.get('qcom,smem-states'))
        bits = dict(zip(sn, sv[1::2]))
        if 'spawn' not in bits or bits['spawn'] // 8 != EXPECT_UPD[name]:
            fails.append(f'{name} spawn bit {bits.get("spawn")} -> user PD {bits.get("spawn", 0) // 8}, expected {EXPECT_UPD[name]}')
        irqn = strings(w.get('interrupt-names'))
        for need in ('fatal', 'ready', 'spawn', 'stop-ack'):
            if need not in irqn:
                fails.append(f'{name} interrupt-names lacks {need}')
    if EXPECT_UPD['wifi1'] != EXPECT_BOOT_ARGS[2]:
        fails.append('boot-args user PD differs from the QCN6122 spawn bit')

    nss = cand.get(find(cand, '/nss@40000000'), {})
    for prop in ('qcom,wlanredirect-enabled', 'qcom,wlan-dataplane-offload-enabled'):
        if prop not in nss:
            fails.append(f'nss0 lacks {prop}')

    for n in notes:
        print('  note:', n)
    for f in fails:
        print('  FAIL:', f)
    print('RESULT:', 'PASS' if not fails else f'FAIL ({len(fails)})')
    sys.exit(1 if fails else 0)


main()
