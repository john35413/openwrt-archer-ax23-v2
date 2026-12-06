# SPDX-License-Identifier: GPL-2.0-only
"""ECM ownership in the staged reference qca-nss-pbuf.init.

The reference file is not part of this repository, so pass it in:

    PBUF_INIT_REF=<ref>/package/kernel/mac80211/files/qca-nss-pbuf.init \
        python3 research/wifi-nss-ref-b/tests/pbuf-ecm-owner.test.py

It must be the copy pinned in tools/stage-wifi-nss-ref-b.sh. The test applies
files-patches/0001 to a temporary copy, sources it with sysctl, logger and the
two absolute paths stubbed, and runs apply_sysctl():

  1. nss-dwmac-up installed, redirect=0: ECM is not started, the hand-off is
     logged, and the pbuf/n2h sysctls are still written.
  2. nss-dwmac-up absent, redirect=0: ECM is started (reference behaviour).
  3. nss-dwmac-up absent, redirect=1: ECM is not started.

Negative control: the unpatched reference file must fail case 1, which proves
the case can see an early ECM start.
"""
from pathlib import Path
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile

PINNED = '5e3721c7061876a4f994a5feda07038728078311d2b78a3f1b31ba823d6e2d4e'
here = Path(__file__).resolve().parent
patch = here.parent / 'files-patches/0001-qca-nss-pbuf-leave-ecm-to-nss-dwmac-up.patch'
shells = os.environ.get('NSS_TEST_SH', 'sh').split()

HARNESS = r'''
# no set -u: the init runs without it (and reads $board unset here)
ROOT="$1"; SCRIPT="$2"; REDIRECT="$3"
sysctl() {
  case "$1" in
    -n) case "$3" in
          dev.nss.general.redirect) echo "$REDIRECT" ;;
          *) echo 0 ;;
        esac ;;
    -w) echo "$2" >> "$ROOT/sysctl.log" ;;
  esac
}
logger() { echo "$*" >> "$ROOT/logger.log"; }
. "$SCRIPT"
extra_pbuf_core0=800000 n2h_high_water_core0=16336 n2h_wifi_pool_buf=0 apply_sysctl
'''


def run_case(shell, script, dwmac, redirect):
    with tempfile.TemporaryDirectory() as t:
        root = Path(t)
        (root / 'etc/init.d').mkdir(parents=True)
        (root / 'usr/sbin').mkdir(parents=True)
        ecm = root / 'etc/init.d/qca-nss-ecm'
        ecm.write_text(f'#!/bin/sh\necho "$1" >> "{root}/ecm.log"\n')
        ecm.chmod(0o755)
        if dwmac:
            up = root / 'usr/sbin/nss-dwmac-up'
            up.write_text('#!/bin/sh\n')
            up.chmod(0o755)
        text = script.read_text(encoding='utf-8')
        text = text.replace('/usr/sbin/nss-dwmac-up', f'{root}/usr/sbin/nss-dwmac-up')
        text = text.replace('/etc/init.d/qca-nss-ecm', f'{root}/etc/init.d/qca-nss-ecm')
        sourced = root / 'pbuf.sh'
        sourced.write_text(text, encoding='utf-8')
        harness = root / 'harness.sh'
        harness.write_text(HARNESS)
        rc = subprocess.run([shell, str(harness), str(root), str(sourced), str(redirect)],
                            capture_output=True, text=True)
        read = lambda n: (root / n).read_text() if (root / n).exists() else ''
        return rc.returncode, read('ecm.log'), read('logger.log'), read('sysctl.log'), rc.stderr


def check(shell, script):
    fails = []
    rc, ecm, log, sysctl, err = run_case(shell, script, dwmac=True, redirect=0)
    if ecm:
        fails.append('case 1: ECM started although nss-dwmac-up owns it')
    if 'ECM start left to nss-dwmac-up' not in log:
        fails.append('case 1: hand-off not logged')
    for key in ('dev.nss.n2hcfg.extra_pbuf_core0=800000',
                'dev.nss.n2hcfg.n2h_high_water_core0=16336',
                'dev.nss.n2hcfg.n2h_wifi_pool_buf=0'):
        if key not in sysctl:
            fails.append(f'case 1: {key} not written')
    rc, ecm, log, sysctl, err = run_case(shell, script, dwmac=False, redirect=0)
    if ecm.strip() != 'start':
        fails.append(f'case 2: ECM not started on a board without nss-dwmac-up ({ecm!r} {err!r})')
    rc, ecm, log, sysctl, err = run_case(shell, script, dwmac=False, redirect=1)
    if ecm:
        fails.append('case 3: ECM started with redirect=1')
    return fails


def main():
    ref = Path(os.environ['PBUF_INIT_REF'])
    if hashlib.sha256(ref.read_bytes()).hexdigest() != PINNED:
        sys.exit(f'{ref}: not the pinned reference file')
    ok = True
    with tempfile.TemporaryDirectory() as t:
        tree = Path(t)
        (tree / 'files').mkdir()
        shutil.copy(ref, tree / 'files/qca-nss-pbuf.init')
        subprocess.run(['patch', '-p1', '-s', '-d', str(tree), '-i', str(patch)], check=True)
        patched = tree / 'files/qca-nss-pbuf.init'
        for shell in shells:
            fails = check(shell, patched)
            print(f'[{shell}] patched: {"PASS 3/3 cases" if not fails else "FAIL"}')
            for f in fails:
                print('   ', f)
            ok &= not fails
            control = check(shell, ref)
            sensitive = any(f.startswith('case 1: ECM started') for f in control)
            print(f'[{shell}] negative control (unpatched): '
                  f'{"fails case 1 as expected" if sensitive else "DID NOT FAIL - test is blind"}')
            ok &= sensitive
    sys.exit(0 if ok else 1)


main()
