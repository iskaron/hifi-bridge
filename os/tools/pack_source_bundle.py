#!/usr/bin/env python3
"""Pack a finished source-bundle directory into ONE public tar with safe, consistent modes (Python stdlib only; Opus final review L5).

    pack_source_bundle.py --src BUNDLE_DIR --out FILE.tar [--name TOP]      (also writes FILE.tar.sha256: "<sha256>  <basename>")

The bundle directory is private (0700, files as the tools created them: some 0600). The public archive must not inherit that:
  * one top directory TOP (default: the name of BUNDLE_DIR), members sorted by path, nothing else (no pax/global headers, no devices);
  * directories 0755, regular files 0644 - or 0755 only if the source file is executable for its owner; no setuid/setgid/sticky, no group/other write;
  * owner/group 0/0 and empty names (no host user name leaks), original mtimes kept;
  * only directories and regular files are accepted in BUNDLE_DIR: a symlink, hard-linked file or special file stops the run (exit 2);
  * file bytes are copied unchanged - in particular the inner upstream archives (*.tar.gz, *.tar.xz, ...) are NOT re-compressed or re-packed.
The output must not exist (never overwritten). After writing, the tar is read back and compared with the directory: same set of paths, same
bytes (sha256) per file, safe modes, one top directory, no duplicates; any difference removes the new files and exits 1.
Exit 0 ok, 1 verification failed, 2 bad input."""
import argparse
import hashlib
import os
import stat
import sys
import tarfile

BLOCK = 1 << 20


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(BLOCK), b""):
            h.update(b)
    return h.hexdigest()


def public_mode(st):
    """0755 for directories, 0755/0644 for regular files depending on the OWNER execute bit of the source."""
    if stat.S_ISDIR(st.st_mode):
        return 0o755
    return 0o755 if st.st_mode & stat.S_IXUSR else 0o644


def collect(src):
    """[(relative path, lstat)] sorted; ValueError for anything but directories and regular files with link count 1."""
    items = []
    for dp, dns, fns in os.walk(src, followlinks=False):
        dns.sort()
        for n in dns + fns:
            p = os.path.join(dp, n)
            st = os.lstat(p)
            rel = os.path.relpath(p, src)
            if stat.S_ISDIR(st.st_mode):
                pass
            elif stat.S_ISREG(st.st_mode):
                if st.st_nlink != 1:
                    raise ValueError(f"{rel}: hard-linked file (link count {st.st_nlink})")
            else:
                raise ValueError(f"{rel}: not a directory or regular file (symlink, device, ...)")
            items.append((rel, st))
    items.sort(key=lambda t: t[0])
    return items


class HashingWriter:
    def __init__(self, f):
        self.f, self.h = f, hashlib.sha256()

    def write(self, b):
        self.h.update(b)
        return self.f.write(b)

    def tell(self):
        return self.f.tell()

    def flush(self):
        self.f.flush()


_CREATED = {}     # path -> (dup of the fd, st_dev, st_ino) of the files THIS run created with O_EXCL; only these may be removed again (Opus R4 N2)


def _remember(path, fd):
    """The duplicated fd keeps our inode alive until _release(): a file that someone creates under the same name afterwards cannot reuse
    the inode number, so (dev, ino) identifies our file reliably."""
    st = os.fstat(fd)
    _CREATED[path] = (os.dup(fd), st.st_dev, st.st_ino)


def _release():
    while _CREATED:
        os.close(_CREATED.popitem()[1][0])


def _remove_own(path):
    """Unlink `path` only if it is still the very regular file this run created (same device+inode, inode kept alive by our fd). A file that
    someone else created or swapped in after our existence check (or instead of ours) is never touched. Residual: a swap between the lstat
    and the unlink."""
    ent = _CREATED.pop(path, None)
    if ent is None:
        return False
    try:
        try:
            st = os.lstat(path)
        except FileNotFoundError:
            return False
        if not stat.S_ISREG(st.st_mode) or (st.st_dev, st.st_ino) != ent[1:]:
            print(f"pack_source_bundle: {path} is no longer the file this run created - left in place", file=sys.stderr)
            return False
        os.unlink(path)
        return True
    finally:
        os.close(ent[0])


def write_tar(src, out, top, items):
    with open(out, "xb") as raw:           # O_EXCL: if this fails nothing was created by us and nothing is remembered
        _remember(out, raw.fileno())
        w = HashingWriter(raw)
        with tarfile.open(fileobj=w, mode="w", format=tarfile.GNU_FORMAT) as t:
            for name, st in [("", os.lstat(src))] + items:
                ti = tarfile.TarInfo(top + ("/" + name if name else ""))
                ti.mtime, ti.uid, ti.gid, ti.uname, ti.gname = int(st.st_mtime), 0, 0, "", ""
                ti.mode = public_mode(st)
                if stat.S_ISDIR(st.st_mode):
                    ti.type = tarfile.DIRTYPE
                    t.addfile(ti)
                else:
                    ti.size = st.st_size
                    with open(os.path.join(src, name), "rb") as f:
                        if os.fstat(f.fileno()).st_ino != st.st_ino:
                            raise ValueError(f"{name}: replaced while packing")
                        t.addfile(ti, f)
        raw.flush()
        os.fsync(raw.fileno())
        return w.h.hexdigest()


def verify(tar_path, src, top, items):
    """List of problems of the written tar against the directory (empty = identical and safe)."""
    problems, seen = [], set()
    want = {top: None, **{f"{top}/{n}": st for n, st in items}}
    with tarfile.open(tar_path, "r") as t:
        for m in t:
            n = m.name
            if n in seen:
                problems.append(f"duplicate member {n}")
            seen.add(n)
            parts = n.split("/")
            if n.startswith("/") or ".." in parts or "" in parts or parts[0] != top:
                problems.append(f"unsafe or foreign member name {n!r}")
                continue
            if n not in want:
                problems.append(f"member not in the directory: {n}")
                continue
            if (m.uid, m.gid, m.uname, m.gname) != (0, 0, "", ""):
                problems.append(f"{n}: owner {m.uid}:{m.gid} {m.uname!r}:{m.gname!r}")
            if m.isdir():
                if m.mode != 0o755:
                    problems.append(f"{n}: directory mode {oct(m.mode)}")
            elif m.isreg():
                if m.mode not in (0o644, 0o755):
                    problems.append(f"{n}: file mode {oct(m.mode)}")
                h = hashlib.sha256()
                f = t.extractfile(m)
                for b in iter(lambda: f.read(BLOCK), b""):
                    h.update(b)
                if h.hexdigest() != sha256_file(os.path.join(src, n[len(top) + 1:])):
                    problems.append(f"{n}: bytes differ from the directory")
            else:
                problems.append(f"{n}: member type {m.type!r} (only directories and regular files)")
    problems += [f"missing in the tar: {n}" for n in sorted(set(want) - seen)]
    return problems


def main(argv=None):
    try:
        return _main(argv)
    finally:
        _release()


def _main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--name")
    a = ap.parse_args(argv)
    src = os.path.abspath(a.src)
    top = a.name or os.path.basename(src)
    sidecar = a.out + ".sha256"
    if not os.path.isdir(src) or os.path.islink(a.src) or not top or "/" in top or top in (".", "..") or not a.out.endswith(".tar"):
        print("pack_source_bundle: --src must be a real directory, --name one path component, --out end in .tar", file=sys.stderr)
        return 2
    if os.path.lexists(a.out) or os.path.lexists(sidecar):
        print(f"pack_source_bundle: {a.out} or its .sha256 exists - nothing is overwritten", file=sys.stderr)
        return 2
    if os.path.commonpath([src, os.path.abspath(a.out)]) == src:
        print("pack_source_bundle: --out must be outside --src", file=sys.stderr)
        return 2
    _CREATED.clear()
    try:
        items = collect(src)
    except (ValueError, OSError) as e:
        print(f"pack_source_bundle: {e}", file=sys.stderr)
        return 2
    try:
        digest = write_tar(src, a.out, top, items)
        problems = verify(a.out, src, top, items)
        if sha256_file(a.out) != digest:
            problems.append("sha256 of the written file differs from the one computed while writing")
    except (ValueError, OSError, tarfile.TarError) as e:
        problems = [str(e)]
        digest = None
    if problems:
        for p in problems[:40]:
            print("pack_source_bundle: " + p, file=sys.stderr)
        _remove_own(a.out)                               # only the file this run created (identity checked); the sidecar was not created yet
        return 1
    try:
        with open(sidecar, "x") as f:
            _remember(sidecar, f.fileno())
            f.write(f"{digest}  {os.path.basename(a.out)}\n")
    except OSError as e:
        print(f"pack_source_bundle: sidecar {sidecar}: {e}", file=sys.stderr)
        _remove_own(sidecar)
        _remove_own(a.out)
        return 1
    print(f"pack_source_bundle: {a.out} {digest} ({len(items) + 1} members, modes 0755/0644, owner 0:0, verified against {src})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
