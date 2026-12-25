#!/usr/bin/env python3
"""Fetch the corresponding source and licence files of the Bootlin toolchain's RUNTIME components (Python stdlib only; network needed).

    bootlin_sources.py --summary summary.csv --dest DIR [--buildroot DIR] [--base URL]

The toolchain tarball's summary.csv names every component with version and source archive. The image takes its runtime files from
glibc (LGPL-2.1+) and gcc-final (libgcc_s, libstdc++, libatomic, libgomp: GPL-3.0+ with the GCC Runtime Library Exception 3.1), so exactly
those two components are mirrored from Bootlin's published directories `sources/<package>-<version>/` and `licenses/<package>-<version>/`
into DIR/sources/... and DIR/licenses/...: the source archive, the `series` file and the patches it lists (not the other files of the
directory, e.g. the xtensa overlay, which no aarch64 build uses), and the licence files the summary names.

Safety (Opus review F1/F2):
 * every name taken from the remote index or from summary.csv must be a plain base name ([A-Za-z0-9._+~-], first character not `.`):
   no separators, no `..`, no URL/query/fragment, no percent/HTML-encoded or Unicode variants. One bad link refuses the whole run.
 * files are written through directory file descriptors (no symlink is followed, no existing file is replaced), first to a `.name.part`
   file that is removed on any error and renamed only after all checks passed.
 * downloads must be https; a redirect is not followed at all (HTTPError, no second request); _check_https remains a second line of defence.
Integrity (what is and is not independent):
 * with --buildroot, each file is checked against the pins that really exist in that (commit-pinned) Buildroot checkout: the hash file
   entry of the source archive (gcc: sha512 copied by Buildroot from gcc.gnu.org), patches byte-equal to Buildroot's package/gcc/<version>/
   patches, licence hashes. Everything without such a pin is recorded as "none" (trust on first use: only our own sha256).
 * completeness: Content-Length when announced, the archive read to the end (tar + gzip/xz CRC), the pin; a plain file without
   Content-Length and without a pin is refused.
DIR/bootlin-provenance.json records url, size, sha256 and pin status of every file. Exit 1 on any error."""
import argparse
import bz2
import csv
import hashlib
import io
import json
import lzma
import os
import re
import sys
import tarfile
import urllib.parse
import urllib.request
import zlib

BASE = "https://toolchains.bootlin.com/downloads/releases"
RUNTIME_PACKAGES = ("glibc", "gcc-final")
# Buildroot package directory and hash file of the runtime packages
BUILDROOT_PKG = {"glibc": ("package/glibc", "glibc.hash", None), "gcc-final": ("package/gcc", "gcc.hash", "package/gcc/{version}")}
SAFE_NAME = re.compile(r"[A-Za-z0-9_+~-][A-Za-z0-9._+~-]*")      # ASCII only, not starting with "."


def safe_name(name):
    """A plain base name or ValueError. Rejects separators, "." / "..", encoded/Unicode/URL forms, empty and over-long names."""
    if not isinstance(name, str) or len(name) > 200 or not SAFE_NAME.fullmatch(name) or name in (".", ".."):
        raise ValueError(f"unsafe file name {name!r}")
    return name


def plan(summary_text):
    """[(directory name, source archive, [licence files])] for the runtime packages, from summary.csv (rows of one package are merged)."""
    out = {}
    for row in csv.DictReader(io.StringIO(summary_text)):
        pkg = row["PACKAGE"]
        if pkg not in RUNTIME_PACKAGES:
            continue
        key = safe_name(f"{pkg}-{row['VERSION']}")
        archive = safe_name(row["SOURCE ARCHIVE"])
        ent = out.setdefault(key, {"archive": archive, "licences": [], "package": pkg, "version": row["VERSION"]})
        if ent["archive"] != archive:
            raise ValueError(f"{key}: two different source archives in summary.csv")
        for lic in row["LICENSE FILES"].split():
            safe_name(lic)
            if lic not in ent["licences"]:
                ent["licences"].append(lic)
    missing = [p for p in RUNTIME_PACKAGES if not any(k.startswith(p + "-") for k in out)]
    if missing:
        raise ValueError("summary.csv has no row for " + ", ".join(missing))
    return [(k, v["archive"], sorted(v["licences"])) for k, v in sorted(out.items())]


def index_files(html):
    """File names linked from an Apache directory index. Sort links (`?C=N;O=D`) and directory links (parent, sub-directories: end in "/")
    are not files and skipped; every other link must be a plain base name, otherwise ValueError (nothing is silently "cleaned")."""
    names = []
    for h in re.findall(r'href="([^"]*)"', html):
        if h.startswith("?") or h.endswith("/"):
            continue
        n = safe_name(h)
        if n in names:
            raise ValueError(f"index lists {n!r} twice")
        names.append(n)
    return names


def series_patches(text):
    """Patch names of a quilt `series` file (one per line; comments and blank lines ignored; no options such as -p1 are used)."""
    out = []
    for ln in text.splitlines():
        ln = ln.strip()
        if ln and not ln.startswith("#"):
            out.append(safe_name(ln))
    return out


# ---- pins from the commit-pinned Buildroot checkout -------------------------------------------------------------------------------

def parse_hash_file(text):
    """{file name: [(algorithm, hex)]} of a Buildroot .hash file."""
    out = {}
    for ln in text.splitlines():
        f = ln.split()
        if len(f) == 3 and not ln.lstrip().startswith("#") and f[0] in ("sha256", "sha512", "sha1", "md5"):
            out.setdefault(f[2], []).append((f[0], f[1].lower()))
    return out


def load_pins(buildroot, package, version, archive):
    """Pin information for one component: {"hashes": {name: [(algo, hex)]}, "strict": bool, "patch_dir": path or None, "source": text}.
    `strict`: the hash file has an entry for exactly this archive (same version) - then its licence hashes apply to this version too;
    otherwise (glibc: Buildroot pins another snapshot) licence hashes are informational only."""
    if not buildroot or package not in BUILDROOT_PKG:
        return {"hashes": {}, "strict": False, "patch_dir": None, "source": None}
    d, hf, pd = BUILDROOT_PKG[package]
    path = os.path.join(buildroot, d, hf)
    with open(path, errors="replace") as f:
        hashes = parse_hash_file(f.read())
    pdir = os.path.join(buildroot, pd.format(version=version)) if pd else None
    if pdir and not os.path.isdir(pdir):
        pdir = None
    return {"hashes": hashes, "strict": archive in hashes, "patch_dir": pdir, "source": f"{d}/{hf} of the pinned Buildroot checkout"}


# ---- download -----------------------------------------------------------------------------------------------------------------

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A 3xx answer is an error (urllib raises HTTPError): no second request is ever made. Opus R4 N1: urlopen used to follow up to 10 hops
    (also to http/ftp) before _check_https could look at the result."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _build_opener(https_handler=None):
    """An opener that speaks https only (no http, ftp, file, data handlers) and follows no redirect."""
    op = urllib.request.OpenerDirector()          # not build_opener(): that would add the http, ftp, file and data handlers
    for h in (urllib.request.UnknownHandler(), https_handler or urllib.request.HTTPSHandler(), urllib.request.HTTPDefaultErrorHandler(),
              _NoRedirect(), urllib.request.HTTPErrorProcessor()):
        op.add_handler(h)
    return op


_OPENER = _build_opener()


def _open(url):
    """Opener wrapper (tests replace it). Only https URLs are ever opened (no file:, ftp:, http:, custom schemes) and a redirect is not followed
    (HTTPError). _check_https stays as a second line of defence."""
    if urllib.parse.urlsplit(url).scheme != "https":
        raise IOError(f"{url}: only https URLs are opened")
    return _OPENER.open(url, timeout=120)


def _check_https(url, r):
    final = r.geturl() if hasattr(r, "geturl") else url
    a, b = urllib.parse.urlsplit(url), urllib.parse.urlsplit(final)
    if b.scheme != "https" or b.hostname != a.hostname or b.port != a.port or b.path != a.path:
        raise IOError(f"{url}: redirected to {final} (only https on the same host, port AND path is accepted)")


def open_dir(parent_fd, name):
    """Create (if needed) and open a sub-directory without following symlinks."""
    safe_name(name)
    try:
        os.mkdir(name, 0o755, dir_fd=parent_fd)
    except FileExistsError:
        pass
    return os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent_fd)


def _decompressor(kind):
    if kind == "xz":
        return lzma.LZMADecompressor(format=lzma.FORMAT_XZ)
    if kind == "bz2":
        return bz2.BZ2Decompressor()
    return zlib.decompressobj(wbits=31)         # gzip only


def _kind(head):
    """Compression of an archive by its magic bytes (the same way tarfile's r:* decides), None for a plain tar."""
    if head.startswith(b"\xfd7zXZ\x00"):
        return "xz"
    if head.startswith(b"\x1f\x8b"):
        return "gz"
    if head.startswith(b"BZh"):
        return "bz2"
    return None


def decompressed(fd, kind):
    """Yield the decompressed bytes of the file (<= 1 MiB at a time) and raise on anything but complete streams: truncation, trailing garbage,
    zero padding (gzip/bzip2). Concatenated streams are accepted. For xz, STREAM PADDING between and after streams is accepted exactly as the xz
    file format defines it (only null bytes, a multiple of 4 in total, after at least one complete stream); python's lzma reader cannot read such
    files at all, xz(1) can. Anything else after a stream ends is refused. Python's lzma/bz2 readers would silently ignore a garbage tail."""
    os.lseek(fd, 0, os.SEEK_SET)
    dec, streams, pad, data = None, 0, 0, b""
    while True:
        if not data:
            data = os.read(fd, 1 << 20)
            if not data:
                break
        if dec is None:
            if kind == "xz" and streams:
                rest = data.lstrip(b"\0")
                pad, data = pad + len(data) - len(rest), rest
                if not data:
                    continue
                if pad % 4:
                    raise ValueError(f"xz stream padding of {pad} bytes is not a multiple of 4")
                pad = 0
            dec = _decompressor(kind)
        zlib_like = hasattr(dec, "unconsumed_tail")
        out = dec.decompress(data, 1 << 20)
        data = dec.unconsumed_tail if zlib_like else b""
        while True:
            if out:
                yield out
            if dec.eof or zlib_like or dec.needs_input:
                break
            out = dec.decompress(b"", 1 << 20)
        if dec.eof:
            streams += 1
            data, dec = dec.unused_data, None
    if dec is not None:
        raise EOFError(f"{kind} stream is truncated")
    if streams == 0:
        raise ValueError(f"no complete {kind} stream")
    if pad % 4:
        raise ValueError(f"xz stream padding of {pad} bytes is not a multiple of 4")


class _Reader:
    """Minimal file object over decompressed(): enough for tarfile's streaming mode."""

    def __init__(self, gen):
        self.gen, self.buf = gen, b""

    def read(self, n=-1):
        while n < 0 or len(self.buf) < n:
            try:
                self.buf += next(self.gen)
            except StopIteration:
                break
        if n < 0:
            n = len(self.buf)
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def drain(self):
        for _ in self.gen:
            pass
        self.buf = b""


def verify_archive(fd, name=""):
    """Read a tar archive (optionally gzip/xz/bz2) to the end; TarError/OSError/EOFError if it is damaged, truncated or has anything but complete
    compressed streams in the file."""
    os.lseek(fd, 0, os.SEEK_SET)
    kind = _kind(os.read(fd, 8))
    os.lseek(fd, 0, os.SEEK_SET)
    if kind is None:
        with os.fdopen(os.dup(fd), "rb") as f, tarfile.open(fileobj=f, mode="r:") as t:
            for member in t:
                if member.isreg():
                    m = t.extractfile(member)
                    while m.read(1 << 20):
                        pass
        return
    reader = _Reader(decompressed(fd, kind))
    try:
        with tarfile.open(fileobj=reader, mode="r|") as t:
            for member in t:
                if member.isreg():
                    m = t.extractfile(member)
                    while m.read(1 << 20):
                        pass
        reader.drain()                       # the rest of the compressed file: trailers, further streams, garbage
    except (lzma.LZMAError, zlib.error, ValueError) as e:
        raise IOError(f"{name}: not a clean sequence of complete {kind} streams (trailing garbage or damage): {e}")


def is_archive(name):
    return bool(re.search(r"\.(tar(\.(gz|xz|bz2))?|tgz)$", name))


def fetch(url, dirfd, name, pin=None):
    """Download url to <dirfd>/<name>; returns {"size", "sha256", "completeness", ...}. Never replaces a file, removes its temp file on error.
    pin: None or (algorithm, hex)."""
    safe_name(name)
    try:
        os.lstat(name, dir_fd=dirfd)
        raise IOError(f"{name}: exists already - nothing is replaced")
    except FileNotFoundError:
        pass
    tmp = f".{name}.part"
    fd = os.open(tmp, os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644, dir_fd=dirfd)
    try:
        h256 = hashlib.sha256()
        hp = hashlib.new(pin[0]) if pin else None
        n = 0
        with _open(url) as r:
            _check_https(url, r)
            cl = r.headers.get("Content-Length")
            want = int(cl) if cl is not None and cl.isdigit() else None
            while True:
                b = r.read(1 << 20)
                if not b:
                    break
                os.write(fd, b)
                h256.update(b)
                if hp:
                    hp.update(b)
                n += len(b)
        os.fsync(fd)
        if n == 0:
            raise IOError(f"{url}: empty")
        how = []
        if want is not None:
            if n != want:
                raise IOError(f"{url}: got {n} bytes, announced {want}")
            how.append("content-length")
        if is_archive(name):
            try:
                verify_archive(fd, name)
            except (tarfile.TarError, OSError, EOFError) as e:
                raise IOError(f"{url}: archive damaged or truncated: {e}")
            how.append("archive-read-to-end")
        if pin:
            if hp.hexdigest() != pin[1]:
                raise IOError(f"{url}: {pin[0]} {hp.hexdigest()} differs from the pin {pin[1]}")
            how.append("pin-" + pin[0])
        if not how:
            raise IOError(f"{url}: completeness cannot be established (no Content-Length, no archive, no pin)")
        try:                                       # link() fails if `name` exists: atomic no-clobber, unlike rename() after the lstat above
            os.link(tmp, name, src_dir_fd=dirfd, dst_dir_fd=dirfd, follow_symlinks=False)
        except FileExistsError:
            raise IOError(f"{name}: appeared while downloading - nothing is replaced")
        return {"size": n, "sha256": h256.hexdigest(), "completeness": how}
    finally:
        os.close(fd)
        if tmp:
            try:
                os.unlink(tmp, dir_fd=dirfd)
            except FileNotFoundError:
                pass


MAX_TEXT = 1 << 22      # 4 MiB: index and series files are far smaller; a larger answer is refused, never cut off silently


def read_text(url):
    with _open(url) as r:
        _check_https(url, r)
        data = r.read(MAX_TEXT + 1)
        if len(data) > MAX_TEXT:
            raise IOError(f"{url}: more than {MAX_TEXT} bytes - refused (would be truncated)")
        return data.decode("utf-8", "replace")


def pin_for(pins, name, own_bytes_sha256, patch_path=None):
    """(pin to enforce while downloading or None, provenance dict). Hash-file entries are enforced; a Buildroot patch is compared afterwards."""
    h = pins["hashes"].get(name)
    if h:
        algo, hexd = sorted(h, key=lambda t: t[0] != "sha512")[0]
        return (algo, hexd), {"pin": "buildroot-hash-file" if pins["strict"] else "informational-other-version", "pin_algorithm": algo,
                              "pin_source": pins["source"]}
    return None, {"pin": "none", "pin_source": None}


def run(summary_text, dest, buildroot=None, base=BASE):
    items = plan(summary_text)
    os.makedirs(dest, mode=0o755, exist_ok=True)
    root_fd = os.open(dest, os.O_RDONLY | os.O_DIRECTORY)
    fds = []                                    # every directory descriptor opened below is closed in the finally block

    def sub(parent, name):
        fd = open_dir(parent, name)
        fds.append(fd)
        return fd
    prov = {"base": base, "buildroot": "pinned checkout given" if buildroot else "not given: no pins checked", "files": []}
    try:
        for key, archive, lics in items:
            pkg = next(p for p in RUNTIME_PACKAGES if key.startswith(p + "-"))
            version = key[len(pkg) + 1:]
            pins = load_pins(buildroot, pkg, version, archive)
            # ---- sources
            url = f"{base}/sources/{key}/"
            names = index_files(read_text(url))
            if archive not in names:
                raise IOError(f"{url} does not list the source archive {archive}")
            wanted = [archive]
            skipped = []
            if "series" in names:
                wanted.append("series")
                patches = series_patches(read_text(url + "series"))
                lost = [p for p in patches if p not in names]
                if lost:
                    raise IOError(f"{url}series lists patches the directory lacks: {lost}")
                wanted += patches
            skipped = [n for n in names if n not in wanted]
            sfd = sub(sub(root_fd, "sources"), key)
            for n in wanted:
                pin, info = pin_for(pins, n, None)
                got = fetch(url + n, sfd, n, pin if (pin and pins["strict"]) else None)
                if n.endswith(".patch") and pins["patch_dir"]:
                    bp = os.path.join(pins["patch_dir"], n)
                    if os.path.isfile(bp):
                        with open(bp, "rb") as f:
                            same = hashlib.sha256(f.read()).hexdigest() == got["sha256"]
                        if not same:
                            raise IOError(f"{n} differs from Buildroot's {os.path.relpath(bp, buildroot)}")
                        info = {"pin": "byte-equal-to-pinned-buildroot-patch", "pin_source": os.path.relpath(bp, buildroot)}
                prov["files"].append({"path": f"sources/{key}/{n}", "url": url + n, **got, **info})
                print(f"bootlin_sources: sources/{key}/{n} {got['size']} bytes, pin: {info['pin']}")
            for n in skipped:
                prov["files"].append({"path": f"sources/{key}/{n}", "url": url + n, "downloaded": False,
                                      "why": "not part of the aarch64 runtime (not the archive, series or a listed patch)"})
                print(f"bootlin_sources: sources/{key}/{n} NOT downloaded (not needed for aarch64)")
            # ---- licences
            url = f"{base}/licenses/{key}/"
            names = index_files(read_text(url))
            lost = [lic for lic in lics if lic not in names]
            if lost:
                raise IOError(f"{url} lacks licence files {lost}")
            lfd = sub(sub(root_fd, "licenses"), key)
            for n in lics:
                pin, info = pin_for(pins, n, None)
                got = fetch(url + n, lfd, n, pin if (pin and pins["strict"]) else None)
                if pin and not pins["strict"]:
                    info["pin_status"] = ("not comparable" if pin[0] != "sha256" else "matches" if got["sha256"] == pin[1]
                                      else "differs (Buildroot pins another version)")
                prov["files"].append({"path": f"licenses/{key}/{n}", "url": url + n, **got, **info})
                print(f"bootlin_sources: licenses/{key}/{n} {got['size']} bytes, pin: {info['pin']}")
    finally:
        for fd in fds:
            os.close(fd)
        os.close(root_fd)
    with open(os.path.join(dest, "bootlin-provenance.json"), "x") as f:
        json.dump(prov, f, indent=1)
    return prov


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--summary", required=True)
    ap.add_argument("--dest", required=True)
    ap.add_argument("--buildroot")
    ap.add_argument("--base", default=BASE)
    a = ap.parse_args(argv)
    if not a.base.startswith("https://"):
        print("bootlin_sources: --base must be https://", file=sys.stderr)
        return 2
    try:
        run(open(a.summary, errors="replace").read(), a.dest, a.buildroot, a.base)
    except (OSError, ValueError, KeyError, tarfile.TarError) as e:
        print(f"bootlin_sources: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
