#!/usr/bin/env python3
"""Host tests for tools/ramtest/compare_ramtest_fits.py on synthetic FIT pairs.

FITs are built here from scratch (FDT writer, newc cpio, xz/zstd initramfs
inside an lzma kernel) so the tests need no firmware and contain none.
"""
import json
import lzma
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
TOOL = REPO / "tools/ramtest/compare_ramtest_fits.py"
ARM = b"#!/bin/sh\nuci set nss.general.wifi_offload=1\nuci set nss.general.manual_activation=0\nexit 0\n"


def fdt(root):
    """root = (name, {prop: bytes}, [children])"""
    strings, offs, st = bytearray(), {}, bytearray()

    def soff(n):
        if n not in offs:
            offs[n] = len(strings)
            strings.extend(n.encode() + b"\0")
        return offs[n]

    def pad():
        while len(st) % 4:
            st.append(0)

    def node(n):
        name, props, kids = n
        st.extend(struct.pack(">I", 1) + name.encode() + b"\0")
        pad()
        for k, v in props.items():
            st.extend(struct.pack(">III", 3, len(v), soff(k)) + v)
            pad()
        for c in kids:
            node(c)
        st.extend(struct.pack(">I", 2))

    node(root)
    st.extend(struct.pack(">I", 9))
    so = 40 + 16
    total = so + len(st) + len(strings)
    hdr = struct.pack(">10I", 0xd00dfeed, total, so, so + len(st), 40, 17, 16, 0, len(strings), len(st))
    return hdr + b"\0" * 16 + bytes(st) + bytes(strings)


def cpio(files):
    out = bytearray()

    def ent(name, mode, body):
        nb = name.encode() + b"\0"
        h = "070701" + "".join(f"{x:08x}" for x in (1, mode, 0, 0, 1, 0, len(body), 0, 0, 0, 0, len(nb), 0))
        out.extend(h.encode() + nb)
        while len(out) % 4:
            out.append(0)
        out.extend(body)
        while len(out) % 4:
            out.append(0)

    for name, (mode, body) in files.items():
        ent(name, mode, body)
    ent("TRAILER!!!", 0, b"")
    return bytes(out)


BASE = {".": (0o40755, b""), "etc": (0o40755, b""), "etc/uci-defaults": (0o40755, b""),
        "usr/sbin/nss-dwmac-up": (0o100755, b"#!/bin/sh\necho up\n"), "etc/config/nss": (0o100644, b"config nss general\n")}


def kernel(files, banner=b"Linux version 6.18.55 (test) #0 SMP\n", comp="xz"):
    ramfs = cpio(files)
    if comp == "xz":
        blob = lzma.compress(ramfs, format=lzma.FORMAT_XZ)
    else:
        blob = subprocess.run(["zstd", "-q", "-c"], input=ramfs, capture_output=True, check=True).stdout
    image = b"MZ" + b"\0" * 62 + banner + b"\0" * 100 + blob + b"\0" * 64 + b"tail"
    return lzma.compress(image, format=lzma.FORMAT_ALONE)


def _adrp(rd, pc, target):
    imm = ((target & ~0xFFF) - (pc & ~0xFFF)) >> 12
    return 0x90000000 | ((imm & 3) << 29) | (((imm >> 2) & 0x7FFFF) << 5) | rd


def _add(rd, rn, imm):
    return 0x91000000 | (imm << 10) | (rn << 5) | rd


def reloc_kernel(files, build_id=b"A" * 20, extra_code=0, data_tail=b"DATA"):
    """Image laid out like arm64 + embedded initramfs: code referencing
    __initramfs_size and a runtime table linked after the payload, a kallsyms-style
    u32 offset table, a GNU build-ID note, and .data at a fixed aligned offset."""
    blob = lzma.compress(cpio(files), format=lzma.FORMAT_XZ)
    start, data_off, size = 0x3000, 0x40000, 0x48000
    img = bytearray(size)
    img[0:2] = b"MZ"
    img[0x40:0x40 + 36] = b"Linux version 6.18.55 (test) #0 SMP\n"
    end = start + len(blob)
    p = (end + 7) & ~7
    img[start:end] = blob
    struct.pack_into("<Q", img, p, len(blob))            # __initramfs_size
    tab = p + 8                                          # __start_runtime_* (2 entries), pad, 2nd table
    for i, site in enumerate((0x1000, 0x1008)):
        struct.pack_into("<i", img, tab + 4 * i, site - (tab + 4 * i))
    tab2 = tab + 12
    struct.pack_into("<i", img, tab2, 0x1010 - tab2)
    code = [(1, p), (2, tab), (3, tab2 + 4)]             # ADRP+ADD pairs onto size, start, stop
    for n, (r, t) in enumerate(code):
        pc = 0x1000 + 8 * n
        struct.pack_into("<II", img, pc, _adrp(r, pc, t), _add(r, r, t & 0xFFF))
    struct.pack_into("<I", img, 0x1100, 0xD503201F + extra_code)  # nop (or a changed insn)
    struct.pack_into("<III", img, 0x1200, 0x1000, tab - 0x2000, tab2 + 4 - 0x2000)  # kallsyms offsets
    img[0x1300:0x1310] = struct.pack("<III", 4, 20, 3) + b"GNU\0"
    img[0x1310:0x1324] = build_id
    img[data_off:data_off + len(data_tail)] = data_tail
    return lzma.compress(bytes(img), format=lzma.FORMAT_ALONE)


def dtb(marker=True, extra=b""):
    props = {"compatible": b"tplink,archer-ax23-v2\0"}
    if marker:
        props["ax23,ram-test-read-only"] = b""
    return fdt(("", props, [("partitions", {"x": extra or b"\0"}, [])]))


def fit(files=BASE, banner=b"Linux version 6.18.55 (test) #0 SMP\n", dt=None, conf_fdt=b"fdt-1\0", ts=1, comp="xz",
        k=None):
    k = k or kernel(files, banner, comp)
    d = dt if dt is not None else dtb()
    return fdt(("", {"timestamp": struct.pack(">I", ts), "description": b"ramtest\0"}, [
        ("images", {}, [
            ("kernel-1", {"data": k, "compression": b"lzma\0", "type": b"kernel\0"},
             [("hash-1", {"value": b"k" * 20, "algo": b"sha1\0"}, [])]),
            ("fdt-1", {"data": d, "type": b"flat_dt\0"}, [("hash-1", {"value": b"d" * 20, "algo": b"sha1\0"}, [])])]),
        ("configurations", {"default": b"config-1\0"}, [("config-1", {"kernel": b"kernel-1\0", "fdt": conf_fdt}, [])])]))


class CompareFits(unittest.TestCase):
    def run_pair(self, off, on, *extra):
        with tempfile.TemporaryDirectory() as td:
            a, b = Path(td) / "off.itb", Path(td) / "on.itb"
            a.write_bytes(off)
            b.write_bytes(on)
            j = Path(td) / "r.json"
            r = subprocess.run([sys.executable, str(TOOL), str(a), str(b), "--json", str(j), *extra],
                               capture_output=True, text=True, timeout=120)
            rep = json.loads(j.read_text()) if j.exists() else None
            return r, rep

    def test_identical_pair_notes_missing_overlay(self):
        r, rep = self.run_pair(fit(), fit(ts=2))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("NOTE: no allowed (overlay) difference", r.stdout)
        self.assertTrue(rep["image_prefix_identical"])
        self.assertEqual(rep["initramfs"]["kind"], ["xz", "xz"])

    def test_arm_overlay_only_is_equivalent_and_previewed(self):
        on = dict(BASE, **{"etc/uci-defaults/99-ax23-wifi-nss-arm": (0o100644, ARM)})
        r, rep = self.run_pair(fit(), fit(on))
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("ALLOWED added: etc/uci-defaults/99-ax23-wifi-nss-arm", r.stdout)
        self.assertIn("| uci set nss.general.wifi_offload=1", r.stdout)
        self.assertIn("RESULT: EQUIVALENT", r.stdout)
        self.assertNotIn("preview", json.dumps(rep))

    def test_change_outside_overlay_fails(self):
        on = dict(BASE, **{"etc/uci-defaults/99-arm": (0o100644, ARM),
                           "usr/sbin/nss-dwmac-up": (0o100755, b"#!/bin/sh\necho patched\n")})
        r, rep = self.run_pair(fit(), fit(on))
        self.assertEqual(r.returncode, 1)
        self.assertIn("DISALLOWED changed: usr/sbin/nss-dwmac-up", r.stdout)
        on2 = dict(BASE)
        on2["etc/config/nss"] = (0o100600, BASE["etc/config/nss"][1])  # mode only
        r, _ = self.run_pair(fit(), fit(on2))
        self.assertEqual(r.returncode, 1)
        self.assertIn("DISALLOWED changed: etc/config/nss", r.stdout)

    def test_custom_allowance(self):
        on = dict(BASE, **{"etc/nss/gate": (0o100644, b"gate\n")})
        self.assertEqual(self.run_pair(fit(), fit(on))[0].returncode, 1)
        r, _ = self.run_pair(fit(), fit(on), "--allow", "etc/nss/*")
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_dtb_banner_and_fit_tree_differences_fail(self):
        r, _ = self.run_pair(fit(), fit(dt=dtb(extra=b"\1")))
        self.assertEqual(r.returncode, 1)
        self.assertIn("/images/fdt-1 data differs", r.stdout)
        r, _ = self.run_pair(fit(), fit(banner=b"Linux version 6.18.56 (test) #0 SMP\n"))
        self.assertEqual(r.returncode, 1)
        self.assertIn("banner differs", r.stdout)
        r, _ = self.run_pair(fit(), fit(conf_fdt=b"fdt-2\0"))
        self.assertEqual(r.returncode, 1)
        self.assertIn("FIT difference outside kernel data: /configurations/config-1:fdt", r.stdout)
        r, _ = self.run_pair(fit(dt=dtb(marker=False)), fit(dt=dtb(marker=False)))
        self.assertEqual(r.returncode, 0)
        self.assertIn("RAM-test marker", r.stdout)

    def test_unparsable_and_usage(self):
        r, _ = self.run_pair(b"not a fit", fit())
        self.assertEqual(r.returncode, 2)
        self.assertIn("UNKNOWN", r.stdout)
        self.assertEqual(subprocess.run([sys.executable, str(TOOL), "x"], capture_output=True).returncode, 64)

    @unittest.skipUnless(shutil.which("zstd"), "zstd CLI not installed")
    def test_zstd_initramfs_like_openwrt(self):
        on = dict(BASE, **{"etc/uci-defaults/99-arm": (0o100644, ARM)})
        r, rep = self.run_pair(fit(comp="zstd"), fit(on, comp="zstd"))
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(rep["initramfs"]["kind"], ["zstd", "zstd"])
        r, _ = self.run_pair(fit(comp="zstd"), fit(comp="zstd"), "--zstd", "/nonexistent/zstd")
        self.assertEqual(r.returncode, 2)

    def test_relocation_only_pair_needs_the_flag(self):
        on = dict(BASE, **{"etc/uci-defaults/99-arm": (0o100644, ARM + b"#" * 300)})
        off_fit, on_fit = fit(k=reloc_kernel(BASE)), fit(on, k=reloc_kernel(on, build_id=b"B" * 20))
        r, rep = self.run_pair(off_fit, on_fit)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("decodes as build ID or initramfs relocation", r.stdout)
        r, rep = self.run_pair(off_fit, on_fit, "--allow-kernel-relocation")
        self.assertEqual(r.returncode, 0, r.stdout)
        rel = rep["kernel_relocation"]
        self.assertGreater(rel["shift"], 0)
        self.assertEqual(rel["explained"]["build_id"], 20)
        self.assertGreater(rel["explained"]["code"], 0)
        self.assertGreater(rel["explained"]["data"], 0)
        self.assertEqual(rel["unexplained_count"], 0)

    def test_relocation_flag_rejects_other_kernel_changes(self):
        on = dict(BASE, **{"etc/uci-defaults/99-arm": (0o100644, ARM + b"#" * 300)})
        off_fit = fit(k=reloc_kernel(BASE))
        for k in (reloc_kernel(on, extra_code=1),               # one changed instruction
                  reloc_kernel(on, data_tail=b"DATB")):          # .data after the initramfs
            r, rep = self.run_pair(off_fit, fit(on, k=k), "--allow-kernel-relocation")
            self.assertEqual(r.returncode, 1, r.stdout)
            self.assertIn("not explained", r.stdout)

    def test_difference_after_initramfs_is_detected(self):
        r, rep = self.run_pair(fit(k=reloc_kernel(BASE)), fit(k=reloc_kernel(BASE, data_tail=b"DATB")))
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertTrue(rep["image_prefix_identical"])
        self.assertFalse(rep["image_tail_identical"])
        self.assertIn("differs after the embedded initramfs", r.stdout)


if __name__ == "__main__":
    unittest.main()
