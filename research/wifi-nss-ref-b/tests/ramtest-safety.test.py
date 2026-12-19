# SPDX-License-Identifier: GPL-2.0-only
"""Offline validation of the strategy-B RAM-test safety checks. No image is built.

The FITs here carry a dummy payload ("NOT-A-KERNEL" bytes) instead of a kernel,
so nothing produced can boot. Inputs come from a build tree and earlier
research output, none of which is in this repository:

    RAMTEST_TREE=<core>                    # kernel dtc + staging mkimage
    CANDIDATE_DIR=<dir with candidate.dtb, candidate-b.dtb, baseline.dtb, baseline.dts>
    ATH11K_DEBUG_KO=<ATH_DEBUG ath11k.ko>  ATH11K_NODEBUG_KO=<non-debug ath11k.ko>
    NSS_DEFAULTS=<core>/package/nss/nss-tools/files/nss-dwmac.defaults      (-> 99-nss-topology)
    AX23_DEFAULTS=<core>/target/linux/qualcommax/ipq50xx/base-files/etc/uci-defaults/98z-ax23-v08-nss-defaults
        python3 research/wifi-nss-ref-b/tests/ramtest-safety.test.py

Checks:
  1. make_ramtest_fit.sh + validate_ramtest_fit.py accept a candidate-A FIT;
     check-refb-ramtest.py passes A-D on it with a good rootfs and bin dir;
  2. every safety property fails the gate when broken (22 negative controls);
  3. build-refb-ramtest.sh refuses without the approval variable and changes nothing;
  4. ax23-ramboot-check.sh (on-device) fails a writable partition in a
     marked RAM-test DT and passes an all-read-only one (fake sysfs).
"""
import importlib.util, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path

TOP = Path(__file__).resolve().parents[3]
RT = TOP / "tools" / "ramtest"
TREE = Path(os.environ["RAMTEST_TREE"])
CAND = Path(os.environ["CANDIDATE_DIR"])
DBG_KO = Path(os.environ["ATH11K_DEBUG_KO"])
NODBG_KO = Path(os.environ["ATH11K_NODEBUG_KO"])
NSS_DEFAULTS = Path(os.environ["NSS_DEFAULTS"])
AX23_DEFAULTS = Path(os.environ["AX23_DEFAULTS"])
spec = importlib.util.spec_from_file_location("ramtest_checker", RT / "check-refb-ramtest.py")
checker = importlib.util.module_from_spec(spec)
spec.loader.exec_module(checker)
DTC = next(TREE.glob("build_dir/target-*/linux-*/linux-*/scripts/dtc/dtc"))
ENV = dict(os.environ, PATH=f"{DTC.parent}:{TREE}/staging_dir/host/bin:{os.environ['PATH']}")
fails = 0


def ok(cond, msg):
    global fails
    print(("PASS " if cond else "FAIL ") + msg)
    fails += 0 if cond else 1


def run(args, **kw):
    return subprocess.run([str(a) for a in args], capture_output=True, text=True, env=ENV, **kw)


def fit(work, name, kernel, dtb):
    """A FIT with the OpenWrt AX23 layout (kernel-1, fdt-1, config@mp02.1)."""
    its = work / f"{name}.its"
    its.write_text(f"""/dts-v1/;
/ {{
	description = "ARM64 OpenWrt FIT (Flattened Image Tree)";
	#address-cells = <1>;
	images {{
		kernel-1 {{
			description = "ARM64 OpenWrt Linux-6.18.55";
			data = /incbin/("{kernel}");
			type = "kernel"; arch = "arm64"; os = "linux"; compression = "lzma";
			load = <0x41000000>; entry = <0x41000000>;
			hash-1 {{ algo = "crc32"; }}; hash-2 {{ algo = "sha1"; }};
		}};
		fdt-1 {{
			description = "ARM64 OpenWrt tplink_archer-ax23-v2 device tree blob";
			data = /incbin/("{dtb}");
			type = "flat_dt"; arch = "arm64"; compression = "none";
			hash-1 {{ algo = "crc32"; }}; hash-2 {{ algo = "sha1"; }};
		}};
	}};
	configurations {{
		default = "config@mp02.1";
		config@mp02.1 {{ description = "OpenWrt tplink_archer-ax23-v2"; kernel = "kernel-1"; fdt = "fdt-1"; }};
	}};
}};
""")
    out = work / f"{name}.itb"
    r = run(["mkimage", "-q", "-f", its, out])
    assert r.returncode == 0, r.stderr
    return out


def dtb_edit(work, name, src_dtb, fn):
    dts = work / f"{name}.dts"
    run([DTC, "-q", "-I", "dtb", "-O", "dts", "-o", dts, src_dtb])
    dts.write_text(fn(dts.read_text()))
    out = work / f"{name}.dtb"
    r = run([DTC, "-q", "-I", "dts", "-O", "dtb", "-o", out, dts])
    assert r.returncode == 0, r.stderr
    return out


def rootfs(base, **broken):
    root = base / "root"
    (root / "etc/modules.d").mkdir(parents=True)
    (root / "etc/modules-boot.d").mkdir(parents=True)
    (root / "etc/uci-defaults").mkdir(parents=True)
    (root / "etc/config").mkdir(parents=True)
    module = broken.get("autoload_module", "ath11k_ahb")
    line = f"{module}\n" if broken.get("autoload") else "# RAM test: loaded by hand\n"
    (root / "etc/modules.d/ath11k-ahb").write_text(line)
    if broken.get("rc_local"):
        (root / "etc/rc.local").write_text("/sbin/modprobe ath11k\n")
    if broken.get("bootautoload"):
        (root / "etc/modules-boot.d/ath11k-pci").write_text("ath11k_pci\n")
    (root / "etc/modules.d/mac80211").write_text("mac80211\n")
    mods = root / "lib/modules/6.18.55"
    mods.mkdir(parents=True)
    (mods / "modules.builtin").write_text(
        "drivers/net/wireless/ath/ath11k/ath11k_pci.ko\n" if broken.get("builtin") else ""
    )
    for chip, files in (("IPQ5018", ("q6_fw", "m3_fw")), ("QCN6122", ("m3_fw",))):
        d = root / "lib/firmware/ath11k" / chip / "hw1.0"
        d.mkdir(parents=True)
        for f in files:
            (d / f"{f}.mdt").write_bytes(b"dummy header, not firmware")
            if not (broken.get("nolink") and chip == "QCN6122"):
                (d / f"{f}.mbn").symlink_to(f"./{f}.mdt")
    shutil.copy(NODBG_KO if broken.get("nodebug") else DBG_KO, mods / "ath11k.ko")
    if broken.get("nodebug") and checker.elf_has_defined_symbol((mods / "ath11k.ko").read_bytes(), "__ath11k_dbg",
                                                                      allow_local_function=True):
        raise AssertionError("non-debug fixture unexpectedly contains the defined ATH_DEBUG symbol")
    (mods / "ath11k_ahb.ko").write_bytes(b"mock module")
    ax23 = AX23_DEFAULTS.read_text()
    if broken.get("offload"):
        ax23 = ax23.replace("wifi_offload='0'", "wifi_offload='1'")
    if not broken.get("no98z"):
        (root / "etc/uci-defaults/98z-ax23-v08-nss-defaults").write_text(ax23)
    (root / "etc/uci-defaults/98-nss-offload").write_text(
        (TOP / "package/nss/nss-tools/files/nss-offload.defaults").read_text()
    )
    topo = NSS_DEFAULTS.read_text()
    if broken.get("no98z"):
        # The reference NSS default also has an AX23-specific zero under its
        # own fill-only guard; remove that branch to make this a real negative
        # control for absence of every AX23-specific default.
        topo = topo.replace("tplink,archer-ax23-v2", "tplink,other-ipq50xx-board")
        if "tplink,archer-ax23-v2" in topo:
            raise AssertionError("no-AX23-default fixture still contains the AX23 board branch")
    if broken.get("unguarded"):
        topo += "\nuci set nss.general.wifi_offload='1'\n"
    (root / "etc/uci-defaults/99-nss-topology").write_text(topo)
    if broken.get("no98z") and checker.wifi_offload_default(root)[0]:
        raise AssertionError("no-AX23-default fixture unexpectedly satisfies the wifi_offload gate")
    if not broken.get("no_manual"):
        manual = (TOP / "tools/ramtest/overlays/stage4a/zz-stage4a-manual").read_text()
        if broken.get("manual_off"):
            manual = manual.replace("manual_activation='1'", "manual_activation='0'")
        if broken.get("no_quarantine"):
            manual = manual.replace('uci -q set "wireless.$section.disabled=1"', "# quarantine removed")
        (root / "etc/uci-defaults/zz-stage4a-manual").write_text(manual)
    init = (TOP / "package/nss/nss-tools/files/nss-dwmac.init").read_text()
    if broken.get("no_service_gate"):
        init = init.replace("if manual_activation_enabled; then", "if manual_activation_gate_removed; then", 1)
    (root / "etc/init.d").mkdir(parents=True)
    (root / "etc/init.d/nss").write_text(init)
    fw = "config defaults\n\toption input 'REJECT'\n" + ("\toption flow_offloading '1'\n" if broken.get("flow") else "")
    (root / "etc/config/firewall").write_text(fw)
    return root


def gate(work, orig, ramtest, root=None, bindir=None, baseline=True):
    args = [sys.executable, "-I", RT / "check-refb-ramtest.py", "--dtc", DTC, "--orig", orig, "--ramtest", ramtest]
    if root:
        args += ["--rootfs", root]
    if bindir:
        args += ["--bin", bindir]
    if baseline:
        args += ["--baseline-dts", CAND / "baseline.dts"]
    r = run(args)
    output = r.stdout
    if r.stderr:
        output += "\n[stderr]\n" + r.stderr
    return r.returncode, output


with tempfile.TemporaryDirectory() as d:
    w = Path(d)
    kernel = w / "kernel.bin"
    kernel.write_bytes(b"NOT-A-KERNEL" * 87382)     # ~1 MiB dummy payload
    orig = fit(w, "orig", kernel, CAND / "candidate.dtb")
    out = w / "ramtest.itb"
    r = run(["bash", RT / "make_ramtest_fit.sh", TREE, orig, out])
    ok(r.returncode == 0 and "RESULT: PASS" in r.stdout,
       "make_ramtest_fit.sh + validate_ramtest_fit.py accept the candidate-A FIT")
    ok("partitions: 16 read-only: 16" in r.stdout, "all 16 NAND partitions marked read-only")
    if r.returncode:
        print(r.stdout[-2500:], r.stderr[-2500:])
        sys.exit(1)
    good_root = rootfs(w / "good")
    good_bin = w / "bin-good"
    (good_bin / "targets").mkdir(parents=True)
    (good_bin / "targets" / "openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-initramfs-uImage.itb").write_bytes(b"x")
    rc, txt = gate(w, orig, out, good_root, good_bin)
    ok(rc == 0 and txt.strip().endswith("RESULT: PASS"), "check-refb-ramtest.py: A, B, C and D all pass")
    if rc:
        print(txt)

    rt_dtb = w / "ramtest-fdt.dtb"
    rt_dtb.write_bytes(Path(str(out)[:-4] + ".dtb").read_bytes())

    def neg(name, expect, rc_txt):
        rc, txt = rc_txt
        failed = [l for l in txt.splitlines() if l.startswith("FAIL")]
        passed = rc != 0 and any(l.startswith("FAIL " + expect) for l in failed)
        ok(passed, f"negative {name}: gate fails at {expect} ({len(failed)} FAIL lines)")
        if not passed:
            print(txt)

    # A: kernel changed, one partition writable, marker missing
    k2 = w / "kernel2.bin"
    k2.write_bytes(kernel.read_bytes()[:-1] + b"Y")
    neg("kernel changed", "A.", gate(w, orig, fit(w, "n1", k2, rt_dtb)))
    rw = dtb_edit(w, "n2", rt_dtb, lambda s: s.replace("read-only;", "", 1))
    neg("one partition writable", "A.", gate(w, orig, fit(w, "n2", kernel, rw)))
    nomark = dtb_edit(w, "n3", rt_dtb, lambda s: re.sub(r"\tax23,ram-test-read-only = [^;]*;\n", "", s, count=1))
    neg("RAM-test marker missing", "A.", gate(w, orig, fit(w, "n3", kernel, nomark)))
    # B: wrong DT model (layout B, and today's mpd DTB), each wrapped as a valid read-only RAM-test FIT
    for tag, src in (("candidate layout B", "candidate-b.dtb"), ("mpd baseline DTB", "baseline.dtb")):
        o = fit(w, f"o-{tag[:4]}", kernel, CAND / src)
        rt = w / f"rt-{tag[:4]}.itb"
        run(["bash", RT / "make_ramtest_fit.sh", TREE, o, rt])
        neg(tag, "B.", gate(w, o, rt))
    # C: rootfs properties
    for tag, kw in (("ath11k_ahb autoloaded", {"autoload": 1}),
                    ("ath11k core autoloaded", {"autoload": 1, "autoload_module": "ath11k"}),
                    ("ath11k_pci autoloaded from modules-boot.d", {"bootautoload": 1}),
                    ("ath11k PCI built in", {"builtin": 1}),
                    ("manual Stage 4a overlay missing", {"no_manual": 1}),
                    ("manual Stage 4a option disabled", {"manual_off": 1}),
                    ("manual wireless quarantine missing", {"no_quarantine": 1}),
                    ("NSS service manual gate missing", {"no_service_gate": 1}),
                    ("rc.local loads ath11k", {"rc_local": 1}),
                    ("QCN6122 m3_fw.mbn link missing", {"nolink": 1}),
                    ("non-debug ath11k.ko", {"nodebug": 1}), ("AX23 default sets wifi_offload=1", {"offload": 1}),
                    ("no AX23 wifi_offload default", {"no98z": 1}),
                    ("later unguarded wifi_offload=1", {"unguarded": 1}),
                    ("firewall flow offload on", {"flow": 1})):
        neg(tag, "C.", gate(w, orig, out, rootfs(w / tag.replace(" ", "_"), **kw)))
    # D: a flashable image in bin/
    bad_bin = w / "bin-bad"
    shutil.copytree(good_bin, bad_bin)
    (bad_bin / "targets" / "openwrt-qualcommax-ipq50xx-tplink_archer-ax23-v2-squashfs-sysupgrade.bin").write_bytes(b"x")
    neg("sysupgrade image in bin", "D.", gate(w, orig, out, good_root, bad_bin))

    # 3. procedure guard
    fake = w / "core"
    fake.mkdir()
    r = run(["sh", RT / "build-refb-ramtest.sh", fake, fake, w / "o"])
    ok(r.returncode == 64 and "refused" in r.stderr and not (w / "o").exists() and not any(fake.iterdir()),
       "build-refb-ramtest.sh refuses without AX23_RAMTEST_BUILD_APPROVED and changes nothing")

    # 4. on-device check in strict mode, against a fake sysfs/procfs
    MARKER = "all flash partitions read-only (RAM test image, not for installation)\0"

    def device(writable, tag=None, marker=MARKER, ubi=(), mounts=""):
        # ubi: (name, mtd_index, ro_mode) per attached device
        f = w / (tag or ("dev-rw" if writable else "dev-ro"))
        (f / "proc/device-tree").mkdir(parents=True)
        (f / "proc/device-tree/ax23,ram-test-read-only").write_text(marker)
        (f / "proc/mounts").write_text("rootfs / rootfs rw 0 0\n" + mounts)
        (f / "proc/mtd").write_text("dev: size erasesize name\n")
        for i, n in enumerate(("0:SBL1", "0:APPSBLENV", "rootfs", "data", "tp_data", "0:MIBIB", "0:BOOTCONFIG", "0:BOOTCONFIG1",
                               "0:QSEE", "0:DEVCFG", "0:CDT", "0:APPSBL", "0:ART", "0:TRAINING", "rootfs_1", "radio")):
            m = f / f"sys/class/mtd/mtd{i}"
            m.mkdir(parents=True)
            (m / "name").write_text(n + "\n")
            (m / "flags").write_text("0x400\n" if writable and n in ("rootfs", writable) else "0x0\n")
        (f / "sys/class/ubi").mkdir(parents=True)
        (f / "sys/class/ubi/version").write_text("1\n")
        for num, (_, mtd, ro) in enumerate(ubi):
            u = f / f"sys/class/ubi/ubi{num}"
            u.mkdir()
            (u / "mtd_num").write_text(f"{mtd}\n")
            if ro is not None:
                (u / "ro_mode").write_text(f"{ro}\n")
            (f / f"sys/class/ubi/ubi{num}_0").mkdir()
        bindir = f / "bin"
        bindir.mkdir()
        for tool in ("dmesg", "iw", "uname"):
            (bindir / tool).write_text("#!/bin/sh\nexit 0\n")
            (bindir / tool).chmod(0o755)
        s = (RT / "ax23-ramboot-check.sh").read_text()
        for p in ("/proc/device-tree", "/proc/mounts", "/proc/mtd", "/proc/cmdline", "/sys/class/mtd", "/sys/class/ubi"):
            s = s.replace(p, str(f) + p)
        (f / "check.sh").write_text(s)
        e = dict(ENV, PATH=f"{bindir}:{ENV['PATH']}")
        return subprocess.run(["busybox", "sh", str(f / "check.sh"), "early"], capture_output=True, text=True, env=e)

    r = device(False)
    ok(r.returncode == 0 and "RAM-test read-only image: 1" in r.stdout and "early checks done, failures=0" in r.stdout,
       "ax23-ramboot-check.sh early: marked DT, all partitions read-only -> 0 failures")
    r = device(True)
    ok(r.returncode != 0 and "FAIL: rootfs must be read-only in the RAM-test image" in r.stdout,
       "ax23-ramboot-check.sh early: one writable partition in a marked DT -> FAIL")

    # 4b. narrow read-only UBI exception (data auto-attach, tp_data preinit)
    TP = "ubi1:tp_data /tmp/tp_data ubifs ro,relatime 0 0\n"
    r = device(False, "ubi-ok", ubi=(("data", 3, "1"), ("tp_data", 4, "1")), mounts=TP)
    ok(r.returncode == 0 and "PASS: ubi0 on data is attached read-only" in r.stdout
       and "PASS: ubi1 on tp_data is attached read-only" in r.stdout and "failures=0" in r.stdout,
       "ax23-ramboot-check.sh early: read-only data + tp_data UBI with verified marker -> PASS")
    for tag, kw, want in (
        ("ubi-ro0", dict(ubi=(("tp_data", 4, "0"),)), "ro_mode is '0', not 1"),
        ("ubi-romissing", dict(ubi=(("tp_data", 4, None),)), "ro_mode is 'missing', not 1"),
        ("ubi-rootfs", dict(ubi=(("rootfs", 2, "1"),)), "attached to unexpected MTD rootfs"),
        ("ubi-badmtd", dict(ubi=(("tp_data", "x", "1"),)), "mtd_num missing or malformed"),
        ("ubi-dup", dict(ubi=(("tp_data", 4, "1"), ("tp_data", 4, "1"))), "more than one UBI device on tp_data"),
        ("ubi-marker", dict(marker="x", ubi=(("tp_data", 4, "1"),)), "attached without the verified RAM-test marker"),
        ("ubi-rwmount", dict(ubi=(("tp_data", 4, "1"),), mounts="ubi0:tp_data /tmp/tp_data ubifs rw 0 0\n"),
         "writable UBI-backed mount ubi0:tp_data"),
    ):
        r = device(False, tag, **kw)
        ok(r.returncode != 0 and want in r.stdout, f"ax23-ramboot-check.sh early: UBI negative control {tag} -> FAIL")
    r = device("tp_data", "ubi-rwmtd", ubi=(("tp_data", 4, "1"),))
    ok(r.returncode != 0 and "underlying tp_data is writable" in r.stdout,
       "ax23-ramboot-check.sh early: UBI on a writable MTD -> FAIL")

print("RESULT:", "ALL PASS" if fails == 0 else f"{fails} FAILED")
sys.exit(1 if fails else 0)
