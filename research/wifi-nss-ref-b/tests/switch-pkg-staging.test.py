# SPDX-License-Identifier: GPL-2.0-only
"""stage-wifi-nss-ref-b.sh step 6: the nss-tools-dwmac switch dependencies.

package/nss/nss-tools/Makefile depends on +kmod-qca8337-nss and
+kmod-rtl8367s-nss for ipq50xx. They exist only in the pinned reference
(kuncy7/openwrt-nss-edma 13b4ecf, package/kernel/). Step 6 runs here on its
own (core = an empty directory), against the real pinned ref, read-only:

    REF=<kuncy7 13b4ecf checkout> [OLD_STAGE=<d30a451 stage script>] python3 research/wifi-nss-ref-b/tests/switch-pkg-staging.test.py

Checks:
  1. every ipq50xx kmod nss-tools-dwmac depends on is staged by step 6
  2. step 6 stages both packages byte-identical to the ref commit's tree
     (not the worktree: a dirty worktree file is not copied), idempotently
  3. a ref whose committed package tree differs is refused, nothing staged
  4. without step 6 (the d30a451 script) neither package is staged
"""
import os, re, subprocess, sys, tempfile
from pathlib import Path

TOP = Path(__file__).resolve().parents[3]
STAGE = TOP / "tools" / "stage-wifi-nss-ref-b.sh"
REF = Path(os.environ["REF"])
fails = 0


def ok(cond, msg):
    global fails
    print(("PASS " if cond else "FAIL ") + msg)
    fails += 0 if cond else 1


def git(*a, cwd=REF):
    return subprocess.run(["git", "-c", "safe.directory=*", "-C", str(cwd), *a], capture_output=True, text=True)


src = STAGE.read_text()
step6 = src[src.index("# 6. The switch re-arm modules"):src.index("printf '%s\\n' 'Staged strategy-B")]


def run_step6(core, ref):
    core.mkdir(parents=True, exist_ok=True)
    sh = f'set -eu\ncore="{core}"\nref="{ref}"\n' + step6
    return subprocess.run(["sh", "-c", sh], capture_output=True, text=True,
                          env=dict(os.environ, GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="safe.directory", GIT_CONFIG_VALUE_0="*"))


def tree_files(root, name):
    d = root / "package" / "kernel" / name
    return {str(p.relative_to(root)).replace(os.sep, "/"): p.read_bytes() for p in d.rglob("*") if p.is_file()} if d.is_dir() else {}


def ref_files(ref, name):
    out = {}
    for line in git("ls-tree", "-r", "HEAD", f"package/kernel/{name}", cwd=ref).stdout.splitlines():
        path = line.split("\t", 1)[1]
        out[path] = subprocess.run(["git", "-c", "safe.directory=*", "-C", str(ref), "show", f"HEAD:{path}"], capture_output=True).stdout
    return out


ok(git("rev-parse", "HEAD").stdout.strip() == "13b4ecfdaf944be08f4bc467b88ef5744e155f4d", "REF is the pinned kuncy7 13b4ecf")

# 1. dependency coverage
mk = (TOP / "package" / "nss" / "nss-tools" / "Makefile").read_text()
deps = set(re.findall(r"\+TARGET_qualcommax_ipq50xx:kmod-([\w-]+)", mk))
staged = set(re.findall(r"for p in ([^;]+);", step6)[0].replace(":", " ").split()[::2])
ok({"qca8337-nss", "rtl8367s-nss"} <= deps, f"nss-tools ipq50xx kmod deps include both switch modules ({sorted(deps)})")
ok({"qca8337-nss", "rtl8367s-nss"} == staged, f"step 6 stages exactly those two ({sorted(staged)})")

with tempfile.TemporaryDirectory() as d:
    w = Path(d)

    # 2. staged from the committed tree; dirty worktree ignored; idempotent
    clone = w / "ref"
    # This fixture intentionally clones the pinned build tree, whose owner may
    # differ from the current host-test user (e.g. root in WSL). Git clone's
    # upload-pack child does not inherit command-line -c settings, so scope a
    # temporary global config to this one process tree.
    safe_config = w / "gitconfig"
    safe_config.write_text("[safe]\n\tdirectory = *\n")
    clone_env = dict(os.environ, GIT_CONFIG_GLOBAL=str(safe_config))
    subprocess.run(["git", "clone", "-q", "--shared", "--no-checkout", str(REF), str(clone)],
                   check=True, env=clone_env)
    git("checkout", "-q", "HEAD", "--", "package/kernel/qca8337-nss", "package/kernel/rtl8367s-nss", cwd=clone)
    c = clone / "package/kernel/qca8337-nss/src/qca8337_nss.c"
    c.write_bytes(c.read_bytes() + b"\n/* DIRTY WORKTREE */\n")
    core = w / "core"
    r = run_step6(core, clone)
    ok(r.returncode == 0, "step 6 runs against the pinned ref (" + r.stderr.strip()[-200:] + ")")
    for name in ("qca8337-nss", "rtl8367s-nss"):
        want = ref_files(REF, name)
        ok(want and tree_files(core, name) == want, f"{name}: staged files == pinned commit tree ({len(want)} files)")
    ok(b"DIRTY WORKTREE" not in tree_files(core, "qca8337-nss").get("package/kernel/qca8337-nss/src/qca8337_nss.c", b""),
       "a dirty ref worktree file is not copied")
    (core / "package/kernel/rtl8367s-nss/stale.txt").write_text("x")
    r = run_step6(core, clone)
    ok(r.returncode == 0 and tree_files(core, "rtl8367s-nss") == ref_files(REF, "rtl8367s-nss"), "re-run replaces each directory whole (idempotent)")

    # 3. a different committed tree is refused
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-am", "mutate", cwd=clone)
    core2 = w / "core2"
    r = run_step6(core2, clone)
    ok(r.returncode != 0 and not (core2 / "package/kernel/qca8337-nss").exists(), "ref with a changed package tree: refused, nothing staged")

    # 4. before the fix
    if os.environ.get("OLD_STAGE"):  # the d30a451 stage-wifi-nss-ref-b.sh
        old = Path(os.environ["OLD_STAGE"]).read_text()
        ok("# 6. The switch re-arm modules" not in old and "qca8337-nss" not in old and "rtl8367s-nss" not in old,
           "the d30a451 script stages neither package (the defect)")

print("RESULT:", "ALL PASS" if fails == 0 else f"{fails} FAILED")
sys.exit(1 if fails else 0)
