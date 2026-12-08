# SPDX-License-Identifier: GPL-2.0-only
"""build-refb-ramtest.sh step 3 config, resolved by the real Kconfig on a copy.

The config block of build-refb-ramtest.sh (from the compile fragment to
`make defconfig`) runs on a COPY of a full seed .config with luci-ssl and
luci-app-nss forced on, then scripts/config/conf --olddefconfig resolves it
(KCONFIG_CONFIG points at the copy; the tree's .config is not touched).
No package is built.

    RAMTEST_TREE=<core with tmp/.config-package.in> [OLD_TOP=<export of an earlier commit>] \
        python3 research/wifi-nss-ref-b/tests/ramtest-config.test.py

Checks: no luci*/uhttpd* package is =y/=m after resolution; every package the
script requires =y still is; the script's own post-defconfig LuCI refusal
agrees; the tree .config is unchanged. With OLD_TOP, reports what the
earlier block left selected from the same seed (expected: the defect).
"""
import hashlib, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path

TOP = Path(__file__).resolve().parents[3]
TREE = Path(os.environ["RAMTEST_TREE"])
fails = 0
SEED_ON = ("luci-ssl", "luci-app-nss", "luci", "luci-base", "uhttpd")
LUCI = re.compile(r"^CONFIG_PACKAGE_(luci|uhttpd)[^=]*=[ym]$", re.M)


def ok(cond, msg):
    global fails
    print(("PASS " if cond else "FAIL ") + msg)
    fails += 0 if cond else 1


def block(script):
    s = script.read_text()
    a = s.index('cat "$top/configs/v081-wifi-nss-compile.fragment" >> .config')
    return s[a:s.index("make defconfig", a)]


def resolve(script, w, tag, top=TOP):
    d = w / tag
    d.mkdir()
    cfg = d / ".config"
    seed = (TREE / ".config").read_text()
    for p in SEED_ON:
        seed = re.sub(rf"^(# )?CONFIG_PACKAGE_{re.escape(p)}( is not set|=.*)$\n?", "", seed, flags=re.M)
        seed += f"CONFIG_PACKAGE_{p}=y\n"
    cfg.write_text(seed)
    r = subprocess.run(["sh", "-c", "set -eu\n" + block(script)], cwd=d, env=dict(os.environ, top=str(top)), capture_output=True, text=True)
    if r.returncode:
        return None, r.stderr
    r = subprocess.run(["./scripts/config/conf", "--olddefconfig", "Config.in"], cwd=TREE,
                       env=dict(os.environ, KCONFIG_CONFIG=str(cfg)), capture_output=True, text=True)
    return (cfg.read_text() if r.returncode == 0 else None), r.stdout[-500:] + r.stderr[-500:]


before = hashlib.sha256((TREE / ".config").read_bytes()).hexdigest()
known = (TREE / "tmp" / ".config-package.in").read_text()
present = [p for p in ("luci-ssl", "luci-app-nss") if f"config PACKAGE_{p}\n" in known]
print("seeded =y:", ", ".join(SEED_ON), "| known to this tree's Kconfig:", present or "none of luci-ssl/luci-app-nss")

with tempfile.TemporaryDirectory() as d:
    w = Path(d)
    script = TOP / "tools" / "ramtest" / "build-refb-ramtest.sh"
    out, log = resolve(script, w, "new")
    ok(out is not None, "config block + conf --olddefconfig succeed (" + (log.strip()[-200:] if out is None else "ok") + ")")
    if out:
        left = re.findall(r"^CONFIG_PACKAGE_(?:luci|uhttpd)[^=]*=[ym]$", out, re.M)
        ok(not left, f"no luci*/uhttpd* selected after resolution ({left or 'none'})")
        for p in present:
            ok(f"# CONFIG_PACKAGE_{p} is not set" in out, f"{p}: not set")
        want = re.findall(r"'((?:# )?CONFIG_[^']+)'", script.read_text().split("for want in", 1)[1].split("; do", 1)[0])
        miss = [x for x in want if x not in out.splitlines()]
        ok(not miss, f"every required line of the script's check holds ({len(want)}; missing {miss or 'none'})")
    ok(hashlib.sha256((TREE / ".config").read_bytes()).hexdigest() == before, "tree .config unchanged")

    if os.environ.get("OLD_TOP"):  # an export of the earlier commit (its script and its fragment)
        ot = Path(os.environ["OLD_TOP"])
        old, log = resolve(ot / "tools" / "ramtest" / "build-refb-ramtest.sh", w, "old", ot)
        ok(old is not None, "earlier block resolves (" + ("ok" if old else log.strip()[-200:]) + ")")
        left = re.findall(r"^CONFIG_PACKAGE_(?:luci|uhttpd)[^=]*=[ym]$", old or "", re.M)
        print(f"INFO earlier block + its own fragment, same seed: {len(left)} luci*/uhttpd* still selected: {left}")
        ok(bool(left), "the earlier block leaves LuCI selected from this seed (the defect reproduces)")

print("RESULT:", "ALL PASS" if fails == 0 else f"{fails} FAILED")
sys.exit(1 if fails else 0)
