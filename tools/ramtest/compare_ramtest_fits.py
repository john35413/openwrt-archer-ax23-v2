#!/usr/bin/env python3
"""Offline artifact-equivalence check for a ramtest-3 R1 pair (OFF FIT vs ON FIT).

Usage: compare_ramtest_fits.py OFF.itb ON.itb [--allow GLOB]... [--json FILE] [--zstd PATH]
                               [--allow-kernel-relocation]

R1 promises two FITs that differ only in the arm overlay. This proves it from
the bytes, independently of how the pair was built:
  1. FIT tree: every node and property equal except the image timestamp,
     descriptions and kernel-1 data/hash values
  2. fdt-1 (the read-only RAM-test DTB) byte-identical, RAM-test marker present
  3. kernel: same compression, same "Linux version" banner; the decompressed
     Image before AND after the embedded initramfs is compared and reported.
     A different-sized initramfs moves __initramfs_size and the small tables
     linked after it, so a few references change with it. By default any such
     byte is a failure. --allow-kernel-relocation accepts a difference only if
     it decodes as one of: the NT_GNU_BUILD_ID descriptor; an AArch64
     ADRP/ADD/LDR reference whose target moves by exactly the size-field
     shift into the moved block; a 32-bit word (kallsyms offset) that moves by
     the same shift onto that block; the moved block itself (size value plus
     s32 self-relative entries lowered by the shift). Anything else still fails.
  4. embedded initramfs (newc cpio, optionally zstd/xz/gzip/lzma compressed):
     file-level diff by path, mode, owner, size and SHA-256 (mtime ignored);
     only paths matching --allow (default etc/uci-defaults/*) may differ
  5. the allowed files are printed (text, first 80 lines) so the arm settings
     are reviewed from the artifact, not from a description
Exit: 0 equivalent, 1 a difference outside the allowance, 2 cannot parse/decompress.
"""
import fnmatch
import gzip
import hashlib
import json
import lzma
import os
import shutil
import struct
import subprocess
import sys
import zlib
from pathlib import Path

MARKER = "ax23,ram-test-read-only"
ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"
XZ_MAGIC = b"\xfd7zXZ\x00"
GZ_MAGIC = b"\x1f\x8b\x08"


# Same parser as validate_ramtest_fit.py (that file runs its checks at import).
def parse_fdt(d):
    """Return {path: {prop: bytes}} for an FDT blob."""
    magic, tot, so, stro, _, ver, _, _, ss, sz = struct.unpack_from('>10I', d)
    assert magic == 0xd00dfeed, 'bad FDT magic'
    strs = d[stro:stro + ss]
    nodes, path, pos = {}, [], so
    while True:
        tag, = struct.unpack_from('>I', d, pos); pos += 4
        if tag == 1:
            e = d.index(b'\0', pos); path.append(d[pos:e].decode()); pos = (e + 4) & ~3
            nodes.setdefault('/' + '/'.join(path[1:]), {})
        elif tag == 2:
            path.pop()
        elif tag == 3:
            ln, no = struct.unpack_from('>II', d, pos); pos += 8
            name = strs[no:strs.index(b'\0', no)].decode()
            nodes['/' + '/'.join(path[1:])][name] = d[pos:pos + ln]
            pos = (pos + ln + 3) & ~3
        elif tag == 4:
            continue
        elif tag == 9:
            break
        else:
            raise ValueError('bad tag %d' % tag)
    return nodes, tot


class Unparsable(Exception):
    pass


def fit_images(path):
    data = Path(path).read_bytes()
    nodes, _ = parse_fdt(data)
    return data, nodes


def decompress_kernel(node):
    comp = node.get("compression", b"none\0").rstrip(b"\0").decode()
    raw = node["data"]
    if comp == "none":
        return comp, raw
    if comp == "gzip":
        return comp, gzip.decompress(raw)
    if comp in ("lzma", "xz"):
        return comp, lzma.decompress(raw)
    raise Unparsable(f"kernel compression {comp} not supported")


def zstd_frames(blob, zstd):
    """Decompress the zstd stream starting at blob[0]; trailing non-zstd bytes are tolerated."""
    if not zstd:
        raise Unparsable("initramfs is zstd-compressed and no zstd tool was found (use --zstd PATH)")
    p = subprocess.run([zstd, "-d", "-c", "-q"], input=blob, capture_output=True, timeout=300)
    return p.stdout


def cpio_entries(buf, start=0):
    """Parse concatenated newc archives; return ({path: entry}, end offset) or None if no archive."""
    out, pos, seen = {}, start, False
    while pos + 110 <= len(buf) and buf[pos:pos + 6] == b"070701":
        h = buf[pos:pos + 110]
        f = [int(h[6 + 8 * i:14 + 8 * i], 16) for i in range(13)]
        mode, uid, gid, size, namesize = f[1], f[2], f[3], f[6], f[11]
        name = buf[pos + 110:pos + 110 + namesize - 1].decode(errors="replace")
        dpos = (pos + 110 + namesize + 3) & ~3
        body = buf[dpos:dpos + size]
        pos = (dpos + size + 3) & ~3
        seen = True
        if name == "TRAILER!!!":
            while pos < len(buf) and buf[pos] == 0:  # padding between concatenated archives
                pos += 1
            continue
        out[name.lstrip("./") or "."] = {"mode": f"{mode:o}", "uid": uid, "gid": gid, "size": size,
                                         "sha256": hashlib.sha256(body).hexdigest(), "body": body}
    return (out, pos) if seen else None


def find_initramfs(image, zstd):
    """Locate the embedded initramfs inside a decompressed kernel Image."""
    cands = []
    for magic, kind in ((ZSTD_MAGIC, "zstd"), (XZ_MAGIC, "xz"), (GZ_MAGIC, "gzip"), (b"070701", "cpio")):
        i = image.find(magic)
        while i != -1 and len(cands) < 64:
            cands.append((i, kind))
            i = image.find(magic, i + 1)
    for off, kind in sorted(cands):
        try:
            if kind == "cpio":
                r = cpio_entries(image, off)
                if r and len(r[0]) > 3:
                    return {"kind": "cpio", "offset": off, "end": r[1], "length": r[1] - off, "files": r[0]}
                continue
            if kind == "zstd":
                raw = zstd_frames(image[off:], zstd)
                length = zstd_length(image, off)
            elif kind == "xz":
                d = lzma.LZMADecompressor(format=lzma.FORMAT_XZ)
                raw = d.decompress(image[off:])
                length = len(image) - off - len(d.unused_data)
            else:
                d = zlib.decompressobj(31)
                raw = d.decompress(image[off:])
                length = len(image) - off - len(d.unused_data)
            r = cpio_entries(raw)
            if r and len(r[0]) > 3:
                return {"kind": kind, "offset": off, "end": None, "length": length, "files": r[0]}
        except (lzma.LZMAError, OSError, EOFError, ValueError, zlib.error):
            continue
    raise Unparsable("no embedded initramfs (newc cpio) found in the kernel Image")


def zstd_length(buf, off):
    """Byte length of the consecutive zstd frames at buf[off] (RFC 8878 frame/block headers)."""
    pos = off
    while buf[pos:pos + 4] == ZSTD_MAGIC:
        fhd = buf[pos + 4]
        single = (fhd >> 5) & 1
        fcs = (1 if single else 0, 2, 4, 8)[fhd >> 6]
        pos += 5 + (0 if single else 1) + (0, 1, 2, 4)[fhd & 3] + fcs
        while True:
            if len(buf) < pos + 3:
                raise Unparsable("truncated zstd frame")
            h = int.from_bytes(buf[pos:pos + 3], "little")
            last, btype, bsize = h & 1, (h >> 1) & 3, h >> 3
            if btype == 3:
                raise Unparsable("reserved zstd block type")
            pos += 3 + (1 if btype == 1 else bsize)
            if last:
                break
        pos += 4 if (fhd >> 2) & 1 else 0
    if pos == off:
        raise Unparsable("no zstd frame")
    return pos - off


def _u32(b, o):
    return struct.unpack_from("<I", b, o)[0]


def _adrp(insn, pc):
    if insn & 0x9F000000 != 0x90000000:
        return None
    imm = (((insn >> 5) & 0x7FFFF) << 2) | ((insn >> 29) & 3)
    imm = (imm - (1 << 21) if imm & (1 << 20) else imm) << 12
    return insn & 0x1F, (pc & ~0xFFF) + imm


def _lo12(insn):
    """(rd, rn, byte offset) of ADD Xd, Xn, #imm or LDR Xt, [Xn, #imm]; else None."""
    if insn & 0xFFC00000 == 0x91000000:
        return insn & 0x1F, (insn >> 5) & 0x1F, (insn >> 10) & 0xFFF
    if insn & 0xFFC00000 == 0xF9400000:
        return insn & 0x1F, (insn >> 5) & 0x1F, ((insn >> 10) & 0xFFF) * 8
    return None


def _target(img, o):
    """Absolute target (as an Image offset) of the ADD/LDR at o, paired with its ADRP."""
    lo = _lo12(_u32(img, o))
    if not lo:
        return None
    for back in range(4, 260, 4):
        a = _adrp(_u32(img, o - back), o - back) if o - back >= 0 else None
        if a and a[0] == lo[1]:
            return a[1] + lo[2]
    return None


def _adrp_users(img, o):
    """Targets of the ADD/LDR instructions that consume the ADRP at o (next 16 insns)."""
    a = _adrp(_u32(img, o), o)
    if not a:
        return None
    out = []
    for fwd in range(4, 68, 4):
        lo = _lo12(_u32(img, o + fwd)) if o + fwd + 4 <= len(img) else None
        if lo and lo[1] == a[0]:
            out.append(a[1] + lo[2])
    return out or None


BUILD_ID_HDR = struct.pack("<III", 4, 20, 3) + b"GNU\0"


def kernel_relocation(ia, ib, ra, rb):
    """Classify every Image byte outside the two initramfs payloads (see module doc, step 3)."""
    rep = {"applicable": False, "explained": {"build_id": 0, "code": 0, "data": 0, "moved_block": 0},
           "unexplained": [], "tail_identical": None}
    start, la, lb = ra["offset"], ra.get("length"), rb.get("length")
    if len(ia) != len(ib) or start != rb["offset"] or la is None or lb is None:
        rep["reason"] = "Image length, initramfs offset or payload length differs/unknown"
        return rep
    ea, eb = start + la, start + lb
    pa, pb = (ea + 7) & ~7, (eb + 7) & ~7
    size_ok = (pa + 8 <= len(ia) and pb + 8 <= len(ib) and struct.unpack_from("<Q", ia, pa)[0] == la
               and struct.unpack_from("<Q", ib, pb)[0] == lb)
    rep.update(size_field=[pa, pb], payload_length=[la, lb], shift=pb - pa)
    if not size_ok:
        rep["reason"] = "no __initramfs_size (u64 payload length at align8(end)) after the payload"
        return rep
    rep["applicable"] = True
    shift = pb - pa
    # moved block: size field + following non-zero words (runtime tables), in OFF coordinates
    # (alignment words inside it may be zero; it ends at 64 zero bytes in both Images)
    n = k = 8
    while k < 4096 and pb + k + 4 <= len(ib) and k - n < 64:
        if _u32(ia, pa + k) or _u32(ib, pb + k):
            n = k + 4
        k += 4
    rel_ok = all((_u32(ia, pa + k) - shift) & 0xFFFFFFFF == _u32(ib, pb + k) or _u32(ia, pa + k) == _u32(ib, pb + k)
                 for k in range(8, n, 4))
    moved = set(range(pa, pa + n)) | set(range(pb, pb + n)) if rel_ok else set()
    lo_tail = max(ea, eb)
    diff_pre = [i for i in range(start) if ia[i] != ib[i]]
    diff_tail = [i for i in range(lo_tail, len(ia)) if ia[i] != ib[i]]
    rep["tail_identical"] = not diff_tail
    rep["explained"]["moved_block"] = len([i for i in diff_tail if i in moved])
    bad = [i for i in diff_tail if i not in moved]
    ids, o = [], ia.find(BUILD_ID_HDR)
    while o != -1:
        if ib[o:o + len(BUILD_ID_HDR)] == BUILD_ID_HDR:
            ids.append(o + len(BUILD_ID_HDR))
        o = ia.find(BUILD_ID_HDR, o + 1)
    in_block = lambda t: t is not None and pa <= t <= pa + n  # __stop_* symbols point one past the end
    words, targets = sorted({i & ~3 for i in diff_pre}), set()
    code, data = set(), []
    for w in words:
        if any(d <= w < d + 20 for d in ids):
            rep["explained"]["build_id"] += sum(1 for i in range(w, w + 4) if ia[i] != ib[i])
            continue
        ta, tb = _target(ia, w), _target(ib, w)
        if in_block(ta) and tb == ta + shift:
            code.add(w)
            targets.add(ta)
            continue
        ua, ub = _adrp_users(ia, w), _adrp_users(ib, w)
        if ua and ub and len(ua) == len(ub) and all(in_block(x) and y == x + shift for x, y in zip(ua, ub)):
            code.add(w)
            targets.update(ua)
            continue
        data.append(w)
    # data words: same page-aligned bias for all, value moves by the shift onto the moved block
    bias = None
    for w in data:
        va, vb = _u32(ia, w), _u32(ib, w)
        if (vb - va) & 0xFFFFFFFF != shift:
            continue
        cands = [t - va for t in targets | {pa} if (t - va) % 4096 == 0]
        if bias is None and cands:
            bias = cands[0]
    for w in data:
        va, vb = _u32(ia, w), _u32(ib, w)
        if bias is not None and (vb - va) & 0xFFFFFFFF == shift and in_block(va + bias):
            rep["explained"]["data"] += sum(1 for i in range(w, w + 4) if ia[i] != ib[i])
        else:
            bad += [i for i in range(w, w + 4) if ia[i] != ib[i]]
    rep["explained"]["code"] = sum(1 for w in code for i in range(w, w + 4) if ia[i] != ib[i])
    rep["kallsyms_bias"] = bias
    bad = sorted(bad)
    rep["unexplained_count"] = len(bad)
    rep["unexplained"] = bad[:64]
    return rep


def banner(image):
    i = image.find(b"Linux version ")
    return image[i:image.find(b"\n", i)].decode(errors="replace") if i != -1 else None


def fit_tree_diff(a, b):
    diffs = []
    for path in sorted(set(a) | set(b)):
        if path not in a or path not in b:
            diffs.append(f"node {path} only in {'ON' if path in b else 'OFF'}")
            continue
        for prop in sorted(set(a[path]) | set(b[path])):
            if a[path].get(prop) == b[path].get(prop):
                continue
            allowed = (prop in ("timestamp", "description")
                       or (path.startswith("/images/kernel") and (prop == "data" or (path.count("/") == 3 and prop == "value"))))
            if not allowed:
                diffs.append(f"{path}:{prop}")
    return diffs


def text_preview(body, lines=80):
    if b"\0" in body[:4096]:
        return [f"<binary, {len(body)} bytes>"]
    return body.decode(errors="replace").splitlines()[:lines]


def compare(off_path, on_path, allow, zstd, relocation=False):
    rep = {"off": str(off_path), "on": str(on_path), "allow": allow, "problems": [], "notes": []}
    for k, p in (("off", off_path), ("on", on_path)):
        rep[k + "_sha256"] = hashlib.sha256(Path(p).read_bytes()).hexdigest()
    _, a = fit_images(off_path)
    _, b = fit_images(on_path)
    rep["fit_tree_disallowed"] = fit_tree_diff(a, b)
    rep["problems"] += [f"FIT difference outside kernel data: {d}" for d in rep["fit_tree_disallowed"]]

    fdt = [p for p in a if p.startswith("/images/fdt") and p.count("/") == 2 and "data" in a[p]]
    if not fdt:
        rep["problems"].append("no fdt image node")
    for p in fdt:
        if a[p].get("data") != b.get(p, {}).get("data"):
            rep["problems"].append(f"{p} data differs (R1 pair must share the RAM-test DTB)")
        dt, _ = parse_fdt(a[p]["data"])
        if not any(MARKER in props for props in dt.values()):
            rep["notes"].append(f"{p}: RAM-test marker {MARKER} not found (run validate_ramtest_fit.py on each FIT)")

    kern = [p for p in a if p.startswith("/images/kernel") and p.count("/") == 2 and "data" in a[p]]
    if not kern:
        raise Unparsable("no kernel image node")
    ca, ia = decompress_kernel(a[kern[0]])
    cb, ib = decompress_kernel(b[kern[0]])
    rep["kernel_compression"] = [ca, cb]
    rep["banner"] = [banner(ia), banner(ib)]
    if ca != cb:
        rep["problems"].append(f"kernel compression differs: {ca} vs {cb}")
    if rep["banner"][0] != rep["banner"][1] or rep["banner"][0] is None:
        rep["problems"].append("kernel version banner differs or is missing")
    ra, rb = find_initramfs(ia, zstd), find_initramfs(ib, zstd)
    pre = ia[:ra["offset"]] == ib[:rb["offset"]]
    rep["image_prefix_identical"] = pre
    rep["initramfs"] = {"kind": [ra["kind"], rb["kind"]], "offset": [ra["offset"], rb["offset"]],
                        "files": [len(ra["files"]), len(rb["files"])]}
    la, lb = ra.get("length"), rb.get("length")
    tail = (la is not None and lb is not None and
            (ia[ra["offset"] + la:] == ib[rb["offset"] + lb:]
             or (len(ia) == len(ib) and ia[max(ra["offset"] + la, rb["offset"] + lb):] ==
                 ib[max(ra["offset"] + la, rb["offset"] + lb):])))
    rep["image_tail_identical"] = tail
    rel = kernel_relocation(ia, ib, ra, rb) if not (pre and tail) else None
    rep["kernel_relocation"] = rel
    if pre and tail:
        pass
    elif relocation and rel and rel["applicable"] and not rel["unexplained"]:
        e = rel["explained"]
        rep["notes"].append(
            f"kernel Images differ only by build ID ({e['build_id']} B) and the initramfs-size relocation "
            f"(shift {rel['shift']} B: code {e['code']} B, kallsyms {e['data']} B, moved block {e['moved_block']} B)")
    else:
        if not pre:
            rep["problems"].append("decompressed kernel Image differs before the embedded initramfs (different kernel build)")
        if not tail:
            rep["problems"].append("decompressed kernel Image differs after the embedded initramfs")
        if rel and rel["applicable"] and rel["unexplained"]:
            u = rel["unexplained"]
            rep["notes"].append(f"{rel['unexplained_count']} differing byte(s) not explained by build ID or initramfs relocation, "
                                f"first at Image+{u[0]:#x}")
        elif rel and rel["applicable"]:
            rep["notes"].append("every kernel Image difference decodes as build ID or initramfs relocation; "
                                "--allow-kernel-relocation accepts exactly these")
        elif rel and not rel["applicable"]:
            rep["notes"].append(f"relocation analysis not applicable: {rel.get('reason')}")
    fa, fb = ra["files"], rb["files"]
    changes = []
    for path in sorted(set(fa) | set(fb)):
        x, y = fa.get(path), fb.get(path)
        if x and y and all(x[k] == y[k] for k in ("mode", "uid", "gid", "size", "sha256")):
            continue
        kind = "added" if x is None else "removed" if y is None else "changed"
        ok = any(fnmatch.fnmatch(path, g) for g in allow)
        changes.append({"path": path, "change": kind, "allowed": ok,
                        "off": None if x is None else {k: x[k] for k in ("mode", "size", "sha256")},
                        "on": None if y is None else {k: y[k] for k in ("mode", "size", "sha256")},
                        "preview": text_preview((y or x)["body"]) if ok else None})
    rep["rootfs_changes"] = changes
    bad = [c for c in changes if not c["allowed"]]
    rep["problems"] += [f"rootfs {c['change']} outside the allowance: {c['path']}" for c in bad]
    if not any(c["allowed"] for c in changes):
        rep["notes"].append("no allowed (overlay) difference at all: the two FITs carry the same rootfs")
    return rep


def main(argv):
    args, allow, js, zstd, reloc = [], [], None, shutil.which("zstd"), False
    it = iter(argv[1:])
    for a in it:
        if a == "--allow":
            allow.append(next(it, ""))
        elif a == "--json":
            js = next(it, None)
        elif a == "--zstd":
            zstd = next(it, None)
        elif a == "--allow-kernel-relocation":
            reloc = True
        else:
            args.append(a)
    if len(args) != 2 or "" in allow:
        print(__doc__, file=sys.stderr)
        return 64
    allow = allow or ["etc/uci-defaults/*"]
    try:
        rep = compare(args[0], args[1], allow, zstd, reloc)
    except (Unparsable, AssertionError, ValueError, KeyError, IndexError, OSError, lzma.LZMAError, struct.error) as e:
        print(f"UNKNOWN: {e}")
        return 2
    print(f"OFF {rep['off']} sha256={rep['off_sha256']}")
    print(f"ON  {rep['on']} sha256={rep['on_sha256']}")
    print(f"kernel: {rep['kernel_compression'][0]} / {rep['banner'][0]}")
    print(f"initramfs: {rep['initramfs']['kind'][0]} at Image+{rep['initramfs']['offset'][0]}, "
          f"{rep['initramfs']['files'][0]} vs {rep['initramfs']['files'][1]} entries; "
          f"Image prefix before it identical: {rep['image_prefix_identical']}, "
          f"after it identical: {rep['image_tail_identical']}")
    for c in rep["rootfs_changes"]:
        print(f"  {'ALLOWED' if c['allowed'] else 'DISALLOWED'} {c['change']}: {c['path']}")
        for line in c["preview"] or []:
            print(f"      | {line}")
    for n in rep["notes"]:
        print(f"NOTE: {n}")
    for p in rep["problems"]:
        print(f"FAIL: {p}")
    if js:
        for c in rep["rootfs_changes"]:
            c.pop("preview", None)
        Path(js).write_text(json.dumps(rep, indent=1) + "\n")
    print("RESULT: " + ("EQUIVALENT except the allowed overlay" if not rep["problems"] else "NOT EQUIVALENT"))
    return 0 if not rep["problems"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
