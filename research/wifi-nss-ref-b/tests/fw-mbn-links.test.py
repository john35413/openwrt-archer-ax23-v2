# SPDX-License-Identifier: GPL-2.0-only
"""Firmware .mbn links (files-patches/0002) and stage step 5.

The AX23 and reference firmware Makefiles are not part of this repository:

    FW_MAKEFILE=<core>/package/firmware/ath11k-firmware/Makefile \
    FW_MAKEFILE_REF=<ref>/package/firmware/ath11k-firmware/Makefile \
        python3 research/wifi-nss-ref-b/tests/fw-mbn-links.test.py

Checks, on temporary copies only:
  1. the pristine Makefile has the sha256 the stage script expects;
  2. 0002 applies and yields the patched sha256 the stage script expects;
  3. the ipq5018-qcn6122 install section then equals the reference's;
  4. exactly three relative links, each to an .mdt in the same directory;
  5. stage step 5, run on its own: pristine -> patched, patched -> unchanged
     (idempotent), anything else -> refused with the file untouched.
"""
import hashlib, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
STAGE = HERE.parents[1] / "tools" / "stage-wifi-nss-ref-b.sh"
PATCH = HERE / "files-patches" / "0002-ath11k-firmware-ipq5018-qcn6122-mbn-links.patch"
fails = 0


def ok(cond, msg):
    global fails
    print(("PASS " if cond else "FAIL ") + msg)
    fails += 0 if cond else 1


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def section(text):
    m = re.search(r"define Package/ath11k-firmware-ipq5018-qcn6122/install\n.*?\nendef\n", text, re.S)
    return m.group(0) if m else None


stage = STAGE.read_text()
step5 = stage[stage.index("# 5. Firmware package"):stage.index("printf '%s\\n' 'Staged strategy-B")]
pristine_sha, patched_sha = re.findall(r"^([0-9a-f]{64})\)", step5, re.M)
pristine = Path(os.environ["FW_MAKEFILE"])
ref = Path(os.environ["FW_MAKEFILE_REF"])
ok(sha(pristine) == pristine_sha, f"pristine Makefile sha256 matches stage step 5 ({pristine_sha[:12]})")

with tempfile.TemporaryDirectory() as d:
    core = Path(d) / "core"
    mk = core / "package/firmware/ath11k-firmware/Makefile"
    mk.parent.mkdir(parents=True)
    shutil.copy(pristine, mk)
    r = subprocess.run(["patch", "-p1", "-d", str(core), "--no-backup-if-mismatch", "-i", str(PATCH)],
                       capture_output=True, text=True)
    ok(r.returncode == 0, "0002 applies to the pristine Makefile")
    ok(sha(mk) == patched_sha, f"patched sha256 matches stage step 5 ({patched_sha[:12]})")
    new = mk.read_text()
    ok(section(new) is not None and section(new) == section(ref.read_text()),
       "ipq5018-qcn6122 install section identical to the reference")
    links = re.findall(r"^\t\$\(LN\) (\S+) \$\(1\)(/lib/firmware/ath11k/\S+)$", new, re.M)
    ok(links == [("./m3_fw.mdt", "/lib/firmware/ath11k/IPQ5018/hw1.0/m3_fw.mbn"),
                 ("./q6_fw.mdt", "/lib/firmware/ath11k/IPQ5018/hw1.0/q6_fw.mbn"),
                 ("./m3_fw.mdt", "/lib/firmware/ath11k/QCN6122/hw1.0/m3_fw.mbn")],
       f"exactly the three relative links: {[l[1].rsplit('/', 3)[1] + '/' + l[1].rsplit('/', 1)[1] for l in links]}")

    # stage step 5 on its own, with $core/$here set as the stage script sets them
    script = Path(d) / "step5.sh"
    script.write_text("set -eu\ncore=$1\nhere=$2\n" + step5)

    def step(target_core):
        return subprocess.run(["sh", str(script), str(target_core), str(HERE)], capture_output=True, text=True)

    shutil.copy(pristine, mk)
    r = step(core)
    ok(r.returncode == 0 and sha(mk) == patched_sha, "step 5: pristine -> patched")
    r = step(core)
    ok(r.returncode == 0 and sha(mk) == patched_sha, "step 5: second run leaves it patched (idempotent)")
    mk.write_text(pristine.read_text() + "# local change\n")
    before = sha(mk)
    r = step(core)
    ok(r.returncode != 0 and sha(mk) == before and "unexpected" in r.stderr,
       "step 5: unexpected Makefile refused and untouched")

print("RESULT:", "ALL PASS" if fails == 0 else f"{fails} FAILED")
sys.exit(1 if fails else 0)
