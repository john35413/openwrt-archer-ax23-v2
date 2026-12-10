#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Offline safety gate for a strategy-B RAM-test FIT (EXPERIMENTAL, research only).

    check-refb-ramtest.py --dtc DTC --orig ORIG.itb --ramtest RAMTEST.itb
                          [--rootfs ROOTDIR] [--bin BINDIR] [--baseline-dts AX23.dts]

Exit 0 only if every check passes:
  A. validate_ramtest_fit.py ORIG RAMTEST: kernel byte-identical, every NAND
     partition read-only, the RAM-test marker, nothing else changed, fits the
     TFTP buffer below reserved memory.
  B. the RAM-test DTB is the strategy-B candidate, layout A:
     dts-candidate/check-candidate.py --layout=a on its decompiled text
     (wcss-sec root PD, SMP2P bits, boot-args, BDF/M3 addresses, 48 MiB
     window, reserved total unchanged when --baseline-dts is given).
  C. --rootfs (the image's staged root): the Stage 4a manual UCI overlay is
     present after NSS defaults, the installed nss service has its manual gate,
     configured radios/APs are quarantined, ath11k and ath11k_ahb are each
     present exactly once as modules, ath11k_pci is optional but unique, and
     none of the three is built in or autoloaded from modules.d,
     modules-boot.d or an early-userspace/hotplug/udev MODALIAS module-loader
     hook (excluding the separately gate-checked NSS init service); firmware links
     and the ATH_DEBUG module symbol is present; Wi-Fi offload and firewall software flow
     offload remain disabled by default.
  D. --bin (the build's bin directory): no installable image exists
     (sysupgrade, factory, squashfs, ubifs, .ubi, .img, .bin, .trx, .chk;
     INSTALLABLE, kept equal to ramtest-artifacts.sh), i.e. nothing
     flashable was produced or left behind.
"""
import argparse
import re
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
CANDIDATE_CHECK = HERE.parents[1] / "research" / "wifi-nss-ref-b" / "dts-candidate" / "check-candidate.py"
# Exported only by the ATH_DEBUG implementation in the pinned mac80211 tree.
# QMI/debug text strings can remain in non-debug objects and are not a reliable
# build-configuration discriminator.
# ATH_DEBUG defines and exports this function. Non-debug modules may contain
# the text in tracepoint strings, so require a defined global ELF symbol.
ATH_DEBUG_SYMBOL = "__ath11k_dbg"
LINKS = ("IPQ5018/hw1.0/q6_fw.mbn", "IPQ5018/hw1.0/m3_fw.mbn", "QCN6122/hw1.0/m3_fw.mbn")
INSTALLABLE = r"(sysupgrade|factory|squashfs|ubifs|\.ubi$|\.ubifs$|\.img$|\.img\.gz$|\.bin$|\.trx$|\.chk$)"
FAIL = []


def check(ok, msg):
    print(("PASS " if ok else "FAIL ") + msg)
    if not ok:
        FAIL.append(msg)


def elf_has_defined_symbol(blob, wanted, allow_local_function=False):
    """Check ELF symbol tables without depending on host binutils/pyelftools.

    By default only GLOBAL/WEAK definitions count. With allow_local_function, a
    defined LOCAL STT_FUNC symbol also counts: OpenWrt's scripts/strip-kmod.sh
    (`objcopy -x -G __this_module --strip-unneeded`, used unless
    CONFIG_KERNEL_PROFILING sets KEEP_SYMBOLS) localizes every global except
    __this_module in packaged/staged modules, so an ATH_DEBUG ath11k.ko in
    root-<target> carries `t __ath11k_dbg`, while the non-debug build has no
    such symbol at all. The export itself survives via __ksymtab relocations.
    """
    if len(blob) < 64 or blob[:4] != b"\x7fELF":
        return False
    elf_class, encoding = blob[4], blob[5]
    if elf_class not in (1, 2) or encoding not in (1, 2):
        return False
    endian = "<" if encoding == 1 else ">"
    try:
        if elf_class == 2:
            shoff = struct.unpack_from(endian + "Q", blob, 40)[0]
            shentsize, shnum = struct.unpack_from(endian + "HH", blob, 58)
            shfmt = endian + "IIQQQQIIQQ"
            symfmt = endian + "IBBHQQ"
        else:
            shoff = struct.unpack_from(endian + "I", blob, 32)[0]
            shentsize, shnum = struct.unpack_from(endian + "HH", blob, 46)
            shfmt = endian + "IIIIIIIIII"
            symfmt = endian + "IIIBBH"
        if shentsize < struct.calcsize(shfmt) or shoff + shentsize * shnum > len(blob):
            return False
        sections = [struct.unpack_from(shfmt, blob, shoff + i * shentsize) for i in range(shnum)]
        for section in sections:
            sec_type, sec_off, sec_size, str_index, ent_size = (
                (section[1], section[4], section[5], section[6], section[9])
                if elf_class == 2 else
                (section[1], section[4], section[5], section[6], section[9])
            )
            if sec_type not in (2, 11) or str_index >= len(sections):
                continue
            strsec = sections[str_index]
            str_off, str_size = strsec[4], strsec[5]
            sym_size = struct.calcsize(symfmt)
            if ent_size < sym_size or sec_off + sec_size > len(blob) or str_off + str_size > len(blob):
                continue
            strings = blob[str_off:str_off + str_size]
            for offset in range(sec_off, sec_off + sec_size - sym_size + 1, ent_size):
                symbol = struct.unpack_from(symfmt, blob, offset)
                if elf_class == 2:
                    name_off, info, shndx = symbol[0], symbol[1], symbol[3]
                else:
                    name_off, info, shndx = symbol[0], symbol[4], symbol[5]
                bind, sym_type = info >> 4, info & 0xF
                if not name_off or shndx == 0:
                    continue
                if bind not in (1, 2) and not (allow_local_function and bind == 0 and sym_type == 2):
                    continue
                if name_off >= len(strings):
                    continue
                end = strings.find(b"\0", name_off)
                if end >= 0 and strings[name_off:end].decode("ascii", errors="ignore") == wanted:
                    return True
    except (struct.error, IndexError, OverflowError):
        return False
    return False


def fit_fdt(blob):
    """Return the fdt-1 data of a FIT, using validate_ramtest_fit's own FDT parser.

    The validator is a script that runs its checks at import, so only its
    definitions above the first check (imports and parse_fdt) are executed."""
    src = (HERE / "validate_ramtest_fit.py").read_text()
    ns = {}
    exec(compile(src.split("FAIL = []")[0], "validate_ramtest_fit.py", "exec"), ns)
    nodes, _ = ns["parse_fdt"](blob)
    return nodes["/images/fdt-1"]["data"]


def part_a(orig, ramtest):
    r = subprocess.run([sys.executable, "-I", str(HERE / "validate_ramtest_fit.py"), str(orig), str(ramtest)],
                       capture_output=True, text=True)
    for line in r.stdout.splitlines():
        if line.startswith(("FAIL", "RESULT")):
            print("   A:", line)
    check(r.returncode == 0, "A. validate_ramtest_fit: kernel identical, all partitions read-only, marker, fits")


def part_b(dtc, ramtest, baseline):
    with tempfile.TemporaryDirectory() as d:
        dtb = Path(d) / "ramtest.dtb"
        dts = Path(d) / "ramtest.dts"
        dtb.write_bytes(fit_fdt(Path(ramtest).read_bytes()))
        r = subprocess.run([dtc, "-q", "-I", "dtb", "-O", "dts", "-o", str(dts), str(dtb)], capture_output=True, text=True)
        if r.returncode:
            check(False, "B. RAM-test DTB decompiles: " + r.stderr.strip()[:200])
            return
        args = [sys.executable, "-I", str(CANDIDATE_CHECK), "--layout=a", str(dts)]
        if baseline:
            args.append(str(baseline))
        r = subprocess.run(args, capture_output=True, text=True)
        for line in r.stdout.splitlines():
            if line.startswith("FAIL"):
                print("   B:", line)
        check(r.returncode == 0, "B. RAM-test DTB passes the candidate-A gate (check-candidate.py --layout=a)")


SET0 = re.compile(r"^\s*uci\s+(?:-q\s+)?set nss\.general\.wifi_offload='0'\s*$", re.M)
SETS = re.compile(r"uci (?:-q )?set nss\.general\.wifi_offload=")
GUARD_SAME_LINE = '[ -n "$(uci -q get nss.general.wifi_offload)" ] ||'
GUARD_IF = 'if [ -z "$(uci -q get nss.general.wifi_offload)" ]; then'


def fill_only(text):
    """True if every wifi_offload setter only fills an empty value."""
    lines = text.splitlines()
    # Track shell if/else scope. The pinned NSS topology has a nested board
    # selection inside an outer "if unset" guard: its AX23 arm sets 0 and its
    # other-board arm sets 1. Both are safe because neither runs after 98z has
    # initialized the option. A line-adjacent check misses that nesting.
    guards = []
    for i, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("if ") and re.search(r";\s*then\s*$", stripped):
            guards.append([stripped == GUARD_IF, True])
        elif stripped == "else" or stripped.startswith("elif "):
            if guards:
                guards[-1][1] = False
        elif stripped == "fi" or stripped.startswith("fi #"):
            if guards:
                guards.pop()

        if not SETS.search(line) or line.lstrip().startswith("#"):
            continue
        # A later explicit disable is safe and must not be mistaken for an
        # unconditional enable/override. Keep the match exact: values such as
        # 1, $variable, or an unquoted 1 remain subject to the fill-only rules.
        if SET0.match(line):
            continue
        if line.lstrip().startswith(GUARD_SAME_LINE):
            continue
        if any(is_fill_guard and in_then for is_fill_guard, in_then in guards):
            continue
        return False
    return True


def wifi_offload_default(root):
    """Static check of the first-boot order (uci-defaults run sorted by name).

    Needed: an AX23-gated script sets wifi_offload='0' unconditionally, and
    every script sorted after it only fills an empty value; no script sorted
    before it sets the option; /etc/config/nss does not ship 1. In a RAM boot
    the uci-defaults run on every boot, so this holds for each boot."""
    files = sorted(p for p in (root / "etc" / "uci-defaults").glob("*") if p.is_file())
    setters = [(p.name, p.read_text(errors="replace")) for p in files if SETS.search(p.read_text(errors="replace"))]
    ax23 = [i for i, (n, t) in enumerate(setters) if "tplink,archer-ax23-v2" in t and SET0.search(t)]
    if not ax23:
        return False, f"C. wifi_offload: no AX23-gated uci-defaults sets 0 (setters: {[n for n, _ in setters]})"
    first = ax23[0]
    before = [n for n, _ in setters[:first]]
    after_bad = [n for n, t in setters[first + 1:] if not fill_only(t)]
    cfg = root / "etc" / "config" / "nss"
    cfg1 = bool(cfg.is_file() and re.search(r"option\s+wifi_offload\s+'?1'?", cfg.read_text()))
    good = not before and not after_bad and not cfg1
    return good, (f"C. wifi_offload starts at 0: {setters[first][0]} sets it first; later setters fill only "
                  f"({[n for n, _ in setters[first + 1:]]}); before={before} unconditional-after={after_bad} config1={cfg1}")


def stage4a_manual_gate(root):
    root = Path(root)
    defaults = root / "etc" / "uci-defaults"
    overlay = defaults / "zz-stage4a-manual"
    text = overlay.read_text(errors="replace") if overlay.is_file() else ""
    settings = {
        "manual_activation": "1",
        "wifi_autoload": "0",
        "wifi_offload": "0",
    }
    correct = bool(text)
    for key, value in settings.items():
        pattern = rf"^\s*uci\s+-q\s+set\s+nss\.general\.{key}=['\"]{value}['\"]\s*$"
        correct = correct and bool(re.search(pattern, text, re.M))
    check(correct, "C. Stage 4a overlay sets manual_activation=1, wifi_autoload=0 and wifi_offload=0")
    names = sorted(p.name for p in defaults.glob("*") if p.is_file())
    required = ("98-nss-offload", "99-nss-topology", "zz-stage4a-manual")
    ordered = all(n in names for n in required) and names.index(required[2]) > names.index(required[1]) > names.index(required[0])
    check(ordered, "C. Stage 4a overlay runs after NSS UCI defaults")
    later_manual_setters = []
    if required[2] in names:
        for name in names[names.index(required[2]) + 1:]:
            path = defaults / name
            content = path.read_text(errors="replace") if path.is_file() else ""
            if re.search(r"\buci\b.*\bset\b.*\bnss\.general\.manual_activation\s*=", content):
                later_manual_setters.append(name)
    check(not later_manual_setters,
          f"C. no later UCI default overrides manual_activation ({later_manual_setters or 'none'})")
    quarantine = 'uci -q set "wireless.$section.disabled=1"' in text
    no_wireless_ok = "[ ! -e /etc/config/wireless ] && exit 0" in text
    check(quarantine and no_wireless_ok,
          "C. Stage 4a overlay disables every configured radio/AP and tolerates absent wireless config")


def ath11k_load_safety(root):
    root = Path(root)
    modules = ("ath11k", "ath11k_ahb", "ath11k_pci")
    loads = []
    for directory in ("etc/modules.d", "etc/modules-boot.d"):
        for f in sorted((root / directory).glob("*")):
            if f.is_file():
                for line in f.read_text(errors="replace").splitlines():
                    words = line.split("#", 1)[0].split()
                    if words and words[0] in modules:
                        loads.append(f"{f.relative_to(root)}: {words[0]}")
    check(not loads, f"C. no ath11k module is autoloaded from modules.d/modules-boot.d ({loads or 'none'})")

    builtins = []
    names = {f"{m}.ko" for m in modules}
    for f in sorted((root / "lib/modules").glob("*/modules.builtin")):
        for line in f.read_text(errors="replace").splitlines():
            if Path(line.strip()).name in names:
                builtins.append(f"{f.relative_to(root)}: {line.strip()}")
    check(not builtins, f"C. ath11k core/AHB/PCI are not built into the kernel ({builtins or 'none'})")

    # AX23 uses AHB for both radios. PCI is optional, but if packaged it must
    # still be unique and must never be built in or loaded before M1.
    for module in ("ath11k", "ath11k_ahb"):
        found = list(root.glob(f"lib/modules/*/{module}.ko"))
        check(len(found) == 1, f"C. {module}.ko is present as a loadable module (found {len(found)})")
    pci = list(root.glob("lib/modules/*/ath11k_pci.ko"))
    check(len(pci) <= 1, f"C. optional ath11k_pci.ko is absent or unique (found {len(pci)})")

    init = root / "etc/init.d/nss"
    body = ""
    manual_helper = ""
    if init.is_file():
        source = init.read_text(errors="replace")
        helper_start = source.find("manual_activation_enabled() {")
        helper_end = source.find("\n}", helper_start)
        if helper_start >= 0 and helper_end > helper_start:
            manual_helper = source[helper_start:helper_end]
        start = source.find("start_service() {")
        end = source.find("\n}", start)
        if start >= 0 and end > start:
            body = source[start:end]
    gate = body.find("if manual_activation_enabled; then")
    first_action = body.find("\n\t. /lib/nss/functions.sh")
    # Make sure no service action can run before the gate, or inside the
    # manual branch before it returns. Checking only that the gate text occurs
    # before the helper include would miss a newly added modprobe/switch call
    # inserted earlier (or into the gated branch itself).
    action = re.compile(
        r"\b(?:modprobe|insmod|rmmod|switch_to_trunk|switch_to_8021q|"
        r"wifi_load|procd_open_instance|procd_set_param|procd_close_instance)\b"
    )
    manual_end = body.find("\n\tfi", gate) if gate >= 0 else -1
    before_gate = body[:gate] if gate >= 0 else body
    manual_branch = body[gate:manual_end] if gate >= 0 and manual_end > gate else ""
    before_gate = re.sub(r"(?m)^\s*#.*$", "", before_gate)
    manual_branch = re.sub(r"(?m)^\s*#.*$", "", manual_branch)
    no_early_action = not action.search(before_gate)
    no_manual_branch_action = not action.search(manual_branch)
    guard = (gate >= 0 and first_action >= 0 and gate < first_action
             and "wifi_quarantine" in manual_branch
             and "/etc/uci-defaults/zz-stage4a-manual" in manual_helper
             and no_early_action and no_manual_branch_action)
    check(guard, "C. installed nss service fails closed while the Stage 4a UCI-default overlay is pending")


def ath11k_early_userspace_load_safety(root):
    root = Path(root)
    candidates = []
    for relative in (
        "etc/rc.local",
        "etc/hotplug.json",
        "etc/hotplug.json.d",
        "etc/hotplug.d",
        "lib/hotplug.json.d",
        "lib/hotplug.d",
        "etc/udev/rules.d",
        "lib/udev/rules.d",
        "usr/lib/udev/rules.d",
        "etc/modules-load.d",
        "lib/modules-load.d",
        "usr/lib/modules-load.d",
        "etc/uci-defaults",
        "lib/preinit",
        "etc/init.d",
    ):
        path = root / relative
        if path.is_file():
            candidates.append(path)
        elif path.is_dir():
            candidates.extend(
                f for f in path.rglob("*")
                if f.is_file() and f.relative_to(root).as_posix() != "etc/init.d/nss"
            )

    unsafe = []
    loader = re.compile(r"\b(?:modprobe|insmod|kmodloader)\b", re.I)
    trigger = re.compile(r"\b(?:ath11k(?:_ahb|_pci)?|modalias|request_module)\b", re.I)
    for path in candidates:
        text = path.read_text(errors="replace")
        # Shell comments are not executable; JSON configuration has no comment
        # syntax, so the same conservative line filter is harmless there.
        active_lines = []
        for line in text.splitlines():
            if line.lstrip().startswith("#"):
                continue
            active_lines.append(re.sub(r"\s+#.*$", "", line))
        active = "\n".join(active_lines)
        if loader.search(active) and trigger.search(active):
            unsafe.append(str(path.relative_to(root)))
    check(not unsafe,
          f"C. no ath11k or MODALIAS module loader is configured in early userspace ({unsafe or 'none'})")


def part_c(root):
    root = Path(root)
    stage4a_manual_gate(root)
    ath11k_load_safety(root)
    ath11k_early_userspace_load_safety(root)
    fw = root / "lib" / "firmware" / "ath11k"
    for l in LINKS:
        p = fw / l
        target = p.resolve() if p.is_symlink() else None
        good = (p.is_symlink() and target.parent == p.parent.resolve() and target.suffix == ".mdt"
                and target.is_file())
        check(good, f"C. {l} -> {p.readlink() if p.is_symlink() else 'not a link'}"
                    f"{' (target present)' if good else ''}")
    kos = list(root.glob("lib/modules/*/ath11k.ko"))
    data = kos[0].read_bytes() if len(kos) == 1 else b""
    check(len(kos) == 1 and elf_has_defined_symbol(data, ATH_DEBUG_SYMBOL, allow_local_function=True),
          f"C. ath11k.ko is the ATH_DEBUG build (defined {ATH_DEBUG_SYMBOL} function, global or "
          f"strip-kmod-localized; modules found {len(kos)})")
    check(*wifi_offload_default(root))
    fwc = root / "etc" / "config" / "firewall"
    flow = fwc.is_file() and re.search(r"option\s+flow_offloading(_hw)?\s+'?1'?", fwc.read_text())
    check(not flow, "C. firewall defaults do not enable SW/HW flow offloading (ECM must not coexist with it)")


def part_d(bindir):
    found = [str(p) for p in Path(bindir).rglob("*") if p.is_file()
             and re.search(INSTALLABLE, p.name)]
    check(not found, f"D. no flashable image in {bindir} ({found or 'none'})")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dtc", required=True)
    ap.add_argument("--orig", required=True, type=Path)
    ap.add_argument("--ramtest", required=True, type=Path)
    ap.add_argument("--rootfs", type=Path)
    ap.add_argument("--bin", type=Path)
    ap.add_argument("--baseline-dts", type=Path)
    a = ap.parse_args()
    part_a(a.orig, a.ramtest)
    part_b(a.dtc, a.ramtest, a.baseline_dts)
    if a.rootfs:
        part_c(a.rootfs)
    if a.bin:
        part_d(a.bin)
    print("RESULT:", "PASS" if not FAIL else f"FAIL ({len(FAIL)})")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
