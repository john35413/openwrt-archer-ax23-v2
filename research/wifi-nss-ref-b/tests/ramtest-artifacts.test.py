# SPDX-License-Identifier: GPL-2.0-only
"""RAM-test build output: the AX23 initramfs-factory.ubi artifact and the bin/ gate.

No image is built and no build tree is needed: the recipe is a synthetic copy
of the AX23 v2 / AX55 v1 shape in ipq50xx.mk, evaluated by GNU make the way
include/image.mk evaluates a device. Needs sh, make, awk, find, diff.

    python3 research/wifi-nss-ref-b/tests/ramtest-artifacts.test.py

Checks:
  1. prevent: only the two AX23 ARTIFACT lines go, AX55 untouched, original kept,
     idempotent; make then evaluates the AX23 ARTIFACTS to empty (before: the .ubi)
  2. prevent refuses any other recipe shape and leaves the file unchanged
  3. precheck: stale installable images in bin/ are refused and not deleted
  4. postcheck: the expected artifact is removed; unexpected factory images,
     sysupgrade images, stale artifacts and a failed removal are refused
  5. check-refb-ramtest.py part D uses the same pattern and rejects every
     installable name while passing the normal initramfs outputs
  6. build-refb-ramtest.sh runs precheck, prevent, postcheck in that order
"""
import contextlib, importlib.util, io, os, re, shutil, subprocess, sys, tempfile, time
sys.dont_write_bytecode = True
from pathlib import Path

TOP = Path(__file__).resolve().parents[3]
RT = TOP / "tools" / "ramtest"
HELPER = RT / "ramtest-artifacts.sh"
fails = 0


def ok(cond, msg):
    global fails
    print(("PASS " if cond else "FAIL ") + msg)
    fails += 0 if cond else 1


def helper(*args, env=None):
    return subprocess.run(["sh", str(HELPER)] + [str(a) for a in args], capture_output=True, text=True, env=env)


AX23 = """define Device/tplink_archer-ax23-v2
\t$(call Device/FitImageLzma)
\t$(call Device/UbiFit)
\tDEVICE_VENDOR := TP-Link
\tDEVICE_DTS_CONFIG := config@mp02.1
\tBLOCKSIZE := 128k
ifneq ($(CONFIG_TARGET_ROOTFS_INITRAMFS),)
ifeq ($(IB),)
\tARTIFACTS := initramfs-factory.ubi
\tARTIFACT/initramfs-factory.ubi := append-image-stage initramfs-uImage.itb | ubinize-kernel
endif
endif
endef
TARGET_DEVICES += tplink_archer-ax23-v2
"""
AX55 = AX23.replace("ax23-v2", "ax55-v1").replace("mp02.1", "mp03.3")
RECIPE = "define Device/other\n\tSOC := ipq5018\nendef\n\n" + AX23 + "\n" + AX55

EVAL = """CONFIG_TARGET_ROOTFS_INITRAMFS := y
IB :=
define Device/FitImageLzma
endef
define Device/UbiFit
endef
include $(MK)
show = $(eval ARTIFACTS :=)$(eval $(call Device/$(1)))[$(strip $(ARTIFACTS))]
all: ; @echo "ax23=$(call show,tplink_archer-ax23-v2) ax55=$(call show,tplink_archer-ax55-v1)"
"""


def tree(root, text=RECIPE):
    mk = root / "target/linux/qualcommax/image/ipq50xx.mk"
    mk.parent.mkdir(parents=True, exist_ok=True)
    mk.write_text(text)
    return mk


def artifacts(root, mk):
    (root / "eval.mk").write_text(EVAL)
    r = subprocess.run(["make", "-s", "-f", str(root / "eval.mk"), f"MK={mk}"], capture_output=True, text=True)
    return r.stdout.strip() or r.stderr.strip()


with tempfile.TemporaryDirectory() as d:
    w = Path(d)

    # 1. prevent
    core = w / "core"
    mk = tree(core)
    ok(artifacts(w, mk) == "ax23=[initramfs-factory.ubi] ax55=[initramfs-factory.ubi]",
       "baseline: make evaluates AX23 ARTIFACTS to initramfs-factory.ubi (" + artifacts(w, mk) + ")")
    r = helper("prevent", core)
    new = mk.read_text()
    ok(r.returncode == 0 and (mk.parent / "ipq50xx.mk.pre-ramtest").read_text() == RECIPE, "prevent: exit 0, original kept as .pre-ramtest")
    gone = [l for l in RECIPE.splitlines() if l not in new.splitlines()]
    ok(len(RECIPE.splitlines()) - len(new.splitlines()) == 2 and all("ARTIFACT" in l and "ax23" not in l for l in gone)
       and AX55 in new, "prevent: exactly the two AX23 ARTIFACT lines removed, AX55 recipe untouched")
    ok(artifacts(w, mk) == "ax23=[] ax55=[initramfs-factory.ubi]", "after prevent: AX23 ARTIFACTS empty, AX55 unchanged (" + artifacts(w, mk) + ")")
    r = helper("prevent", core)
    ok(r.returncode == 0 and mk.read_text() == new, "prevent is idempotent (re-derived from .pre-ramtest)")

    # 2. refusals
    for tag, text in (("no AX23 artifact", RECIPE.replace(AX23, AX23.replace("\tARTIFACTS := initramfs-factory.ubi\n", ""))),
                      ("extra AX23 artifact", RECIPE.replace(AX23, AX23.replace("initramfs-factory.ubi\n", "initramfs-factory.ubi sysupgrade.bin\n", 1))),
                      ("different AX23 artifact", RECIPE.replace(AX23, AX23.replace("initramfs-factory.ubi", "factory.bin"))),
                      ("second AX23 ARTIFACT/ rule", RECIPE.replace(AX23, AX23.replace("endif\nendif", "\tARTIFACT/x := y\nendif\nendif", 1))),
                      ("AX23 recipe missing", RECIPE.replace(AX23, ""))):
        c = w / ("bad-" + tag.replace(" ", "_"))
        m = tree(c, text)
        r = helper("prevent", c)
        ok(r.returncode == 3 and m.read_text() == text, f"prevent refuses {tag}, file unchanged")

    # 3. precheck (stale outputs)
    def bindir(name, files):
        b = w / name
        for f in files:
            p = b / f
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"x")
        return b

    T = "targets/qualcommax/ipq50xx/openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-"
    NORMAL = [T + "initramfs-uImage.itb", "targets/qualcommax/ipq50xx/sha256sums", "targets/qualcommax/ipq50xx/profiles.json",
              "targets/qualcommax/ipq50xx/openwrt-qualcommax-ipq50xx.manifest", "targets/qualcommax/ipq50xx/config.buildinfo",
              "targets/qualcommax/ipq50xx/packages/kmod-ath11k_6.6-r1_aarch64_cortex-a53.ipk", "packages/aarch64_cortex-a53/base/dropbear.apk"]
    ok(helper("precheck", bindir("pre-ok", NORMAL)).returncode == 0, "precheck: normal initramfs outputs only -> ok")
    ok(helper("precheck", w / "pre-missing").returncode == 0, "precheck: no bin/ yet -> ok")
    for tag, f in (("stale sysupgrade", T + "squashfs-sysupgrade.bin"), ("stale factory.ubi", T + "squashfs-factory.ubi"),
                   ("stale initramfs-factory.ubi", T + "initramfs-factory.ubi")):
        b = bindir("pre-" + tag.replace(" ", "_"), NORMAL + [f])
        r = helper("precheck", b)
        ok(r.returncode == 5 and (b / f).exists() and f.split("/")[-1] in r.stderr, f"precheck refuses {tag}, lists it, deletes nothing")

    # 4. postcheck
    def post(name, old, new_files, env=None):
        b = bindir(name, old)
        past = time.time() - 3600
        for p in b.rglob("*"):
            os.utime(p, (past, past))
        stamp = w / (name + ".stamp")
        stamp.write_text("")
        os.utime(stamp, (past + 60, past + 60))
        for f in new_files:
            p = b / f
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"x")
        return b, helper("postcheck", b, stamp, env=env)

    b, r = post("post-ok", [], NORMAL)
    ok(r.returncode == 0, "postcheck: fresh normal initramfs outputs -> ok")
    b, r = post("post-expected", [], NORMAL + [T + "initramfs-factory.ubi"])
    ok(r.returncode == 0 and not (b / (T + "initramfs-factory.ubi")).exists() and (b / (T + "initramfs-uImage.itb")).exists(),
       "postcheck: fresh AX23 initramfs-factory.ubi removed (only it), FIT kept, exit 0")
    for tag, f in (("unexpected squashfs factory image", T + "squashfs-factory.ubi"),
                   ("unexpected factory.bin", T + "factory.bin"),
                   ("other device initramfs-factory.ubi", T.replace("ax23-v2", "ax55-v1") + "initramfs-factory.ubi"),
                   ("sysupgrade image", T + "squashfs-sysupgrade.bin"),
                   ("raw .ubi", T + "ubi-root.ubi"), (".img", T + "ext4-combined.img.gz")):
        b, r = post("post-" + re.sub(r"\W", "_", tag), [], NORMAL + [T + "initramfs-factory.ubi", f])
        ok(r.returncode == 5 and (b / f).exists(), f"postcheck refuses {tag} (left in place)")
    b, r = post("post-stale", NORMAL[1:] + [T + "initramfs-factory.ubi"], [NORMAL[0]])
    ok(r.returncode == 5 and (b / (T + "initramfs-factory.ubi")).exists(), "postcheck refuses a stale (pre-build) initramfs-factory.ubi and does not delete it")
    fake = w / "fakebin"
    fake.mkdir()
    (fake / "rm").write_text("#!/bin/sh\nexit 0\n")
    (fake / "rm").chmod(0o755)
    b, r = post("post-rmfail", [], NORMAL + [T + "initramfs-factory.ubi"], env=dict(os.environ, PATH=f"{fake}:{os.environ['PATH']}"))
    ok(r.returncode == 6 and (b / (T + "initramfs-factory.ubi")).exists() and "could not remove" in r.stderr,
       "postcheck: failed removal -> exit 6, refused")
    ok(helper("postcheck", w / "post-ok", w / "no-stamp").returncode == 64, "postcheck: missing stamp -> usage error")

    # 5. check-refb-ramtest.py part D
    spec = importlib.util.spec_from_file_location("crr", RT / "check-refb-ramtest.py")
    crr = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(crr)
    sh_pat = re.search(r"INSTALLABLE='([^']*)'", HELPER.read_text()).group(1)
    ok(sh_pat == crr.INSTALLABLE, "part D pattern == ramtest-artifacts.sh pattern")

    def part_d(files):
        crr.FAIL.clear()
        b = bindir("d-" + str(len(list(w.iterdir()))), files)
        with contextlib.redirect_stdout(io.StringIO()):
            crr.part_d(b)
        return not crr.FAIL

    ok(part_d(NORMAL), "part D passes the normal initramfs outputs")
    for f in ("initramfs-factory.ubi", "squashfs-factory.ubi", "squashfs-sysupgrade.bin", "squashfs-sysupgrade.itb",
              "ubifs-root.ubifs", "kernel.bin", "ext4-combined.img", "ext4-combined.img.gz", "x.trx", "x.chk"):
        ok(not part_d(NORMAL + [T + f]), f"part D rejects ...-{f}")

    # 6. build script order
    s = (RT / "build-refb-ramtest.sh").read_text()
    s = s[s.index("\nset -eu"):]  # code only, not the header comment
    pos = [s.find(k) for k in ("ramtest-artifacts.sh\" precheck", "ramtest-artifacts.sh\" prevent", "touch \"$tmp/stamp\"",
                                "\nmake -j", "ramtest-artifacts.sh\" postcheck", "make_ramtest_fit.sh", "check-refb-ramtest.py\" --dtc")]
    ok(all(p > 0 for p in pos) and pos == sorted(pos), "build-refb-ramtest.sh: precheck < prevent < stamp < make < postcheck < FIT < part D")
    ok("--bin bin" in s and not re.search(r"\brm\b[^\n]*\bbin\b", s), "build script keeps part D on bin/ and deletes nothing in bin/ itself")

    # 7. minimal-config fragment: only unsets packages, never a required one
    frag = (TOP / "configs" / "ramtest-minimal.fragment").read_text().splitlines()
    sets = [l for l in frag if l and not l.startswith("#")]
    unset = {m.group(1) for l in frag for m in [re.match(r"# (CONFIG_PACKAGE_\S+) is not set$", l)] if m}
    required = set(re.findall(r"'(CONFIG_[^'=]+)=y'", s))
    ok(not sets and len(unset) >= 20, f"ramtest-minimal.fragment only unsets packages ({len(unset)})")
    ok(not (unset & required) and {"CONFIG_PACKAGE_dropbear", "CONFIG_PACKAGE_wpad-basic-mbedtls", "CONFIG_PACKAGE_kmod-ath11k-ahb"} <= required,
       "no unset package is one the build script requires =y after defconfig")

print("RESULT:", "ALL PASS" if fails == 0 else f"{fails} FAILED")
sys.exit(1 if fails else 0)
