#!/usr/bin/env python3
"""Bind a source bundle to the build output it describes (Python stdlib only; used by scripts/os_source_bundle.sh).

    source_bundle_identity.py --src-bridge DIR --built-bridge DIR --build-info FILE --version V --compatible C --variant release
                              [--src-ext DIR --out DIR --board B --report FILE]

--src-bridge    the bridge/ tree exported from the SOURCE commit (git archive), --built-bridge the tree Buildroot synced into
                $OUT/build/hifi-bridge-<version>/ from the working tree at build time.
Passes only if every source file exists in the build with identical bytes, the build has no other files than Buildroot's own
bookkeeping (dot files at the top level, empty tmp.* files) and build-info.json carries the stated version, compatible string and
variant. A commit that does not match the real build output is refused, never re-declared.

With --src-ext (os/br2-external exported from the SOURCE commit), --out (the Buildroot output directory) and --board the other build inputs are
bound to the real build output as far as the output retains them (Opus review F3/F4), each a hard failure on mismatch:
  * .config contains every BR2_ line of <board> defconfig + fragments/release-build.fragment (BR2_JLEVEL and ccache lines excepted),
  * the rootfs overlay named by .config is the commit's overlay: every file/symlink of it is in out/target with the same bytes, mode (git's 644/755)
    and symlink target (symlinks are compared with lstat/readlink, never followed),
  * firmware config.txt/cmdline.txt, fw_env.config, the official release CA (keyring.pem), boot.cmd (inside images/boot.scr), the U-Boot
    config fragment (inside the U-Boot .config) and the patches of os/br2-external/patches (in legal-info/sources and the applied-patch
    lists) equal the commit's files,
  * legal-info's bridge tarball equals the commit's bridge/ tree.
The report lists which tracked files of os/br2-external have NO such counterpart (post-build.sh, post-image.sh, package .mk/Config.in,
genimage.cfg.in, rauc/system.conf.in, ... are templates or scripts whose effect is only indirectly visible): they are not bound by this
check and the bundle says so. Nothing is written to the build output."""
import argparse
import hashlib
import json
import glob
import os
import re
import sys
import tarfile


def tree(root):
    out = {}
    for dp, _dns, fns in os.walk(root):
        for fn in fns:
            p = os.path.join(dp, fn)
            out[os.path.relpath(p, root)] = p
    return out


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def check(src, built, info, version, compatible, variant):
    problems = []
    s, b = tree(src), tree(built)
    for rel, p in sorted(s.items()):
        if rel not in b:
            problems.append(f"missing in the build: {rel}")
        elif sha(p) != sha(b[rel]):
            problems.append(f"differs from the build: {rel}")
    for rel, p in sorted(b.items()):
        if rel in s or ("/" not in rel and rel.startswith(".")):
            continue
        if "/" not in rel and rel.startswith("tmp.") and os.path.getsize(p) == 0:
            continue
        problems.append(f"only in the build: {rel}")
    try:
        bi = json.load(open(info))
    except (OSError, ValueError) as e:
        return problems + [f"build-info.json unreadable: {e}"]
    for key, want in (("version", version), ("compatible", compatible), ("variant", variant)):
        if bi.get(key) != want:
            problems.append(f"build-info {key} is {bi.get(key)!r}, expected {want!r}")
    return problems


# ---- the other build inputs (F3/F4) -----------------------------------------------------------------------------------------------

EXT_VAR = "$(BR2_EXTERNAL_HIFI_BRIDGE_PATH)"


def read_config(path):
    """({symbol: raw value}, set of lines) of a Buildroot .config."""
    lines = open(path, errors="replace").read().splitlines()
    vals = {}
    for ln in lines:
        m = re.match(r"(BR2_[A-Za-z0-9_]+)=(.*)$", ln)
        if m:
            vals[m.group(1)] = m.group(2)
    return vals, set(lines)


def cfg_path(vals, sym, ext):
    """Value of a string option with $(BR2_EXTERNAL_HIFI_BRIDGE_PATH) mapped into the exported commit tree; None if unset/outside."""
    v = vals.get(sym, "").strip('"')
    if not v.startswith(EXT_VAR + "/"):
        return None
    rel = os.path.normpath(v[len(EXT_VAR) + 1:])
    return None if rel.startswith("..") or os.path.isabs(rel) else os.path.join(ext, rel)


def same_file(a, b):
    return os.path.isfile(a) and os.path.isfile(b) and not os.path.islink(b) and sha(a) == sha(b)


def check_inputs(ext, out, board, defconfig, fragment):
    """(problems, covered relative paths of ext, list of what was verified). `defconfig`/`fragment` are the commit's file contents."""
    problems, covered, ok = [], set(), []

    def need(cond, msg):
        if not cond:
            problems.append(msg)
        return cond

    cfgfile = os.path.join(out, ".config")
    if not need(os.path.isfile(cfgfile), f"no .config in {out}"):
        return problems, covered, ok
    vals, cfglines = read_config(cfgfile)
    # 1. configuration
    want = [ln for ln in (defconfig + "\n" + fragment).splitlines()
            if (ln.startswith("BR2_") or re.match(r"# BR2_\w+ is not set$", ln)) and not re.match(r"(# )?BR2_(JLEVEL|CCACHE)", ln)]
    lost = [ln for ln in want if ln not in cfglines]
    if need(bool(want) and not lost, f".config lacks {len(lost)} line(s) of the commit's defconfig/fragment: {lost[:5]}"):
        ok.append(f"config: {len(want)} defconfig+fragment lines are in .config")
    covered |= {f"configs/hifi_bridge_{board}_defconfig", "fragments/release-build.fragment"}
    # 2. rootfs overlay
    ovs = vals.get("BR2_ROOTFS_OVERLAY", "").strip('"').split()
    ovdir = cfg_path({"X": ovs[0] if len(ovs) == 1 else ""}, "X", ext)
    if need(ovdir is not None and os.path.isdir(ovdir), f"BR2_ROOTFS_OVERLAY is not exactly one directory of os/br2-external: {ovs}"):
        n = 0
        for dp, dns, fns in os.walk(ovdir):
            for name in sorted(dns + fns):
                sp = os.path.join(dp, name)
                rel = os.path.relpath(sp, ovdir)
                tp = os.path.join(out, "target", rel)
                covered.add(os.path.relpath(sp, ext))
                if os.path.islink(sp):
                    need(os.path.islink(tp) and os.readlink(tp) == os.readlink(sp), f"overlay symlink {rel} differs in the target")
                elif os.path.isdir(sp):
                    need(os.path.isdir(tp) and not os.path.islink(tp), f"overlay directory {rel} missing in the target")
                    continue
                else:
                    if not need(os.path.isfile(tp) and not os.path.islink(tp) and sha(sp) == sha(tp), f"overlay file {rel} differs from / is missing in the target"):
                        continue
                    # git records only 644/755: the export's own mode depends on the extracting umask, so compare with the normalised one
                    exp = 0o755 if os.lstat(sp).st_mode & 0o111 else 0o644
                    need((os.lstat(tp).st_mode & 0o7777) == exp, f"overlay file {rel}: mode {oct(os.lstat(tp).st_mode & 0o7777)} in the target, {oct(exp)} in the commit")
                n += 1
        ok.append(f"overlay: {n} files/symlinks of the commit's overlay equal out/target (bytes, mode, symlink targets)")
    # 3. single files whose copy the output retains
    pairs = [("BR2_PACKAGE_RPI_FIRMWARE_CONFIG_FILE", "images/rpi-firmware/config.txt"), ("BR2_PACKAGE_RPI_FIRMWARE_CMDLINE_FILE", "images/rpi-firmware/cmdline.txt")]
    for sym, dst in pairs:
        src = cfg_path(vals, sym, ext)
        if need(src is not None and same_file(src, os.path.join(out, dst)), f"{sym}: the commit's file differs from out/{dst}"):
            covered.add(os.path.relpath(src, ext))
    src = os.path.join(ext, "board/hifi-bridge/uboot/fw_env.config")
    if need(same_file(src, os.path.join(out, "target/etc/fw_env.config")), "board/hifi-bridge/uboot/fw_env.config differs from out/target/etc/fw_env.config"):
        covered.add("board/hifi-bridge/uboot/fw_env.config")
    ca = cfg_path(vals, "BR2_PACKAGE_HIFI_BRIDGE_OFFICIAL_UPDATE_CA", ext)
    if need(ca is not None and same_file(ca, os.path.join(out, "target/etc/rauc/keyring.pem")), "the official release CA of the commit is not out/target/etc/rauc/keyring.pem"):
        covered.add(os.path.relpath(ca, ext))
    bc = cfg_path(vals, "BR2_PACKAGE_HOST_UBOOT_TOOLS_BOOT_SCRIPT_SOURCE", ext)
    try:
        scr = open(os.path.join(out, "images/boot.scr"), "rb").read()
        bcd = open(bc, "rb").read() if bc else None
    except OSError as e:
        scr, bcd = b"", None
        problems.append(f"boot.cmd / boot.scr unreadable: {e}")
    if need(bcd is not None and len(scr) > 72 and scr[72:] == bcd, "boot.cmd of the commit is not the script inside out/images/boot.scr"):
        covered.add(os.path.relpath(bc, ext))
    frag = cfg_path(vals, "BR2_TARGET_UBOOT_CONFIG_FRAGMENT_FILES", ext)
    ubc = glob.glob(os.path.join(out, "build", "uboot-*", ".config"))
    if need(frag is not None and len(ubc) == 1, "U-Boot fragment or exactly one build/uboot-*/.config missing"):
        have = set(open(ubc[0], errors="replace").read().splitlines())
        fl = [ln for ln in open(frag).read().splitlines() if ln.strip() and not ln.startswith("#")]
        if need(bool(fl) and all(ln in have for ln in fl), "the commit's U-Boot config fragment is not contained in the build's U-Boot .config"):
            covered.add(os.path.relpath(frag, ext))
    # 4. patches of the external tree
    pdir = os.path.join(ext, "patches")
    npatch = 0
    for dp, _d, fns in os.walk(pdir):
        for fn in sorted(fns):
            sp = os.path.join(dp, fn)
            pkg = os.path.basename(dp)
            covered.add(os.path.relpath(sp, ext))
            hits = [q for q in glob.glob(os.path.join(out, "legal-info", "sources", pkg + "-*", fn)) if same_file(sp, q)]
            applied = [q for q in glob.glob(os.path.join(out, "build", pkg + "-*", ".applied_patches_list"))
                       if any(l.strip().endswith("/" + os.path.join("patches", pkg, fn)) for l in open(q, errors="replace"))]
            if need(len(hits) == 1 and len(applied) == 1, f"patch {pkg}/{fn}: not (exactly once) in legal-info/sources with the same bytes and in an applied-patch list"):
                npatch += 1
    if npatch:
        ok.append(f"patches: {npatch} patch(es) of os/br2-external/patches are in legal-info and were applied")
    return problems, covered, ok


def check_legal_bridge(out, src_bridge):
    """Problems if legal-info's bridge tarball does not equal the commit's bridge/ tree (members compared by sha256)."""
    tars = glob.glob(os.path.join(out, "legal-info", "sources", "hifi-bridge-*", "hifi-bridge-*.tar.gz"))
    if len(tars) != 1:
        return [f"expected exactly one legal-info hifi-bridge tarball, found {len(tars)}"]
    want = {rel: sha(p) for rel, p in tree(src_bridge).items()}
    got = {}
    with tarfile.open(tars[0]) as t:
        for m in t:
            if m.isreg():
                parts = m.name.split("/", 1)
                h = hashlib.sha256()
                f = t.extractfile(m)
                for b in iter(lambda: f.read(1 << 20), b""):
                    h.update(b)
                got[parts[1] if len(parts) == 2 else m.name] = h.hexdigest()
    got = {k: v for k, v in got.items() if not ("/" not in k and k.startswith("."))}
    diff = sorted(k for k in set(want) | set(got) if want.get(k) != got.get(k))
    return [f"legal-info bridge tarball differs from the commit's bridge/ tree: {diff[:5]} ({len(diff)} files)"] if diff else []


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    for k in ("src-bridge", "built-bridge", "build-info", "version", "compatible", "variant"):
        ap.add_argument("--" + k, required=True)
    for k in ("src-ext", "out", "board", "report"):
        ap.add_argument("--" + k)
    a = ap.parse_args(argv)
    probs = check(a.src_bridge, a.built_bridge, a.build_info, a.version, a.compatible, a.variant)
    report = None
    if a.src_ext or a.out or a.board:
        if not (a.src_ext and a.out and a.board):
            print("source_bundle_identity: --src-ext, --out and --board belong together", file=sys.stderr)
            return 2
        read = lambda rel: open(os.path.join(a.src_ext, rel), errors="replace").read()  # noqa: E731
        try:
            p2, covered, ok = check_inputs(a.src_ext, a.out, a.board, read(f"configs/hifi_bridge_{a.board}_defconfig"),
                                           read("fragments/release-build.fragment"))
            p2 += check_legal_bridge(a.out, a.src_bridge)
        except (OSError, tarfile.TarError) as e:
            p2, covered, ok = [f"build inputs unreadable: {e}"], set(), []
        probs += p2
        tracked = sorted(os.path.relpath(p, a.src_ext) for p in tree(a.src_ext).values())
        report = {"verified": ok + ["legal-info: the bridge tarball kept by Buildroot equals the commit's bridge/ tree"] if not p2 else ok,
                  "not_bound_to_the_build_output": [t for t in tracked if t not in covered]}
    for p in probs[:40]:
        print("source_bundle_identity: " + p, file=sys.stderr)
    if probs:
        return 1
    print(f"source_bundle_identity: the bridge tree of the source commit equals the built tree ({len(tree(a.src_bridge))} files)")
    if report:
        for v in report["verified"]:
            print("source_bundle_identity: " + v)
        print(f"source_bundle_identity: {len(report['not_bound_to_the_build_output'])} tracked file(s) of os/br2-external have no counterpart in the "
              "build output and are NOT bound (listed in the report)")
        if a.report:
            import json
            with open(a.report, "x") as f:
                json.dump(report, f, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
