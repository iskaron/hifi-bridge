"""os/tools/bootlin_sources.py (UNIT, no network: urlopen is replaced by an in-memory server).

Opus review of the 1.0.0-beta.1 source bundle, F1 (MEDIUM): hrefs of the remote directory index were joined to the destination unchecked, so a
hostile index could write outside the bundle. F2 (LOW): completeness rested on HTTPS and Content-Length alone. These tests pin both."""
import gzip
import hashlib
import io
import os
import sys
import tarfile
import email
import urllib.error
import urllib.request
import urllib.response

import pytest

from oshelpers import REPO

sys.path.insert(0, os.path.join(REPO, "os", "tools"))
import bootlin_sources as BS  # noqa: E402

BASE = "https://toolchains.bootlin.com/downloads/releases"
SUMMARY = ('"PACKAGE","VERSION","LICENSE","LICENSE FILES","SOURCE ARCHIVE"\n'
           '"gcc-final","14.3.0","x","COPYING.RUNTIME","gcc-14.3.0.tar.xz"\n'
           '"glibc","2.41-70-gabc","x","COPYING COPYING.LIB","glibc-2.41-70-gabc.tar.gz"\n'
           '"gdb","15.2","x","COPYING","gdb-15.2.tar.xz"\n')


def targz(files):
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w:gz") as t:
        for n, d in files.items():
            ti = tarfile.TarInfo(n)
            ti.size = len(d)
            t.addfile(ti, io.BytesIO(d))
    return raw.getvalue()


def index(*hrefs):
    return ("<html><body><a href=\"?C=N;O=D\">Name</a><a href=\"/downloads/releases/sources/\">Parent</a>"
            + "".join(f'<a href="{h}">x</a>' for h in hrefs) + "</body></html>").encode()


GCC_TAR = targz({"gcc-14.3.0/README": b"gcc"})
GLIBC_TAR = targz({"glibc/README": b"glibc"})
PATCH = b"--- a\n+++ b\n"


class Server:
    """url -> bytes; special entries: headers[url] overrides, final[url] = redirect target."""

    def __init__(self, files):
        self.files, self.headers, self.final, self.calls = dict(files), {}, {}, []

    def __call__(self, url):
        self.calls.append(url)
        if url not in self.files:
            raise IOError(f"404 {url}")
        srv = self

        class R:
            def __init__(s):
                s.b = io.BytesIO(srv.files[url])
                s.headers = srv.headers.get(url, {"Content-Length": str(len(srv.files[url]))})

            def read(s, n=-1):
                return s.b.read(n)

            def geturl(s):
                return srv.final.get(url, url)

            def __enter__(s):
                return s

            def __exit__(s, *a):
                return False
        return R()


def good_files():
    g, gl = f"{BASE}/sources/gcc-final-14.3.0/", f"{BASE}/sources/glibc-2.41-70-gabc/"
    return {g: index("0001-a.patch", "gcc-14.3.0.tar.xz", "series", "xtensa_dc233c.tar.gz"), g + "series": b"0001-a.patch\n",
            g + "0001-a.patch": PATCH, g + "gcc-14.3.0.tar.xz": GCC_TAR, g + "xtensa_dc233c.tar.gz": b"x",
            f"{BASE}/licenses/gcc-final-14.3.0/": index("COPYING.RUNTIME"), f"{BASE}/licenses/gcc-final-14.3.0/COPYING.RUNTIME": b"lic",
            gl: index("glibc-2.41-70-gabc.tar.gz"), gl + "glibc-2.41-70-gabc.tar.gz": GLIBC_TAR,
            f"{BASE}/licenses/glibc-2.41-70-gabc/": index("COPYING", "COPYING.LIB"), f"{BASE}/licenses/glibc-2.41-70-gabc/COPYING": b"c",
            f"{BASE}/licenses/glibc-2.41-70-gabc/COPYING.LIB": b"cl"}


@pytest.fixture
def srv(monkeypatch):
    s = Server(good_files())
    monkeypatch.setattr(BS, "_open", s)
    return s


def tree_of(root):
    return sorted(os.path.relpath(os.path.join(d, f), root) for d, _, fs in os.walk(root) for f in fs)


def sandbox(tmp):
    """tmp/outside holds a canary; the destination is tmp/dest. Returns (dest, outside)."""
    (tmp / "outside").mkdir()
    (tmp / "outside" / "canary").write_text("untouched")
    return str(tmp / "dest"), tmp / "outside"


# ---- names ------------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["gcc-14.3.0.tar.xz", "glibc-2.41-70-g1502c248d58cb99a203731707987a4342926e830.tar.gz", "COPYING3.LIB",
                                  "0001-disable-split-stack-for-non-thread-builds.patch", "series", "libstdc++-v3.tar", "a_b+c~d"])
def test_legitimate_names_are_accepted(name):
    assert BS.safe_name(name) == name


@pytest.mark.parametrize("name", ["..", ".", "../x", "../../etc/passwd", "a/b", "/abs", "a\\b", "..\\x", "%2e%2e%2fx", "%2E%2E", "..%2f", "x%2fy", "%00",
                                  "x%00y", "x?y", "x#y", "?C=N;O=D", "http://evil/x", "//evil/x", "C:foo", ".hidden", "a b", "a\nb", "a\x00b", "",
                                  "．．", "‥", "x∕y", "x&amp;y", "a" * 300, "x;y", "x:y", "x\ty", "~root/../x"])
def test_unsafe_names_are_refused(name):
    with pytest.raises(ValueError):
        BS.safe_name(name)


def test_index_skips_sort_and_directory_links_but_refuses_any_other_odd_link():
    assert BS.index_files(index("a.tar.gz", "subdir/", "../").decode()) == ["a.tar.gz"]
    for bad in ("../../x", "..%2f..%2fx", "/etc/passwd", "sub/file", "http://evil/x", "%2e%2e/x", "x?y=1", "a.tar.gz#frag", "..", "."):
        with pytest.raises(ValueError):
            BS.index_files(index("ok.tar.gz", bad).decode())


def test_index_with_the_same_name_twice_is_refused():
    with pytest.raises(ValueError):
        BS.index_files(index("a.tar", "a.tar").decode())


def test_series_names_are_checked_too():
    assert BS.series_patches("# c\n\n0001-a.patch\n0002-b.patch\n") == ["0001-a.patch", "0002-b.patch"]
    with pytest.raises(ValueError):
        BS.series_patches("0001-a.patch\n../../x.patch\n")


def test_summary_names_are_checked():
    bad = SUMMARY.replace("gcc-14.3.0.tar.xz", "../gcc.tar.xz")
    with pytest.raises(ValueError):
        BS.plan(bad)
    with pytest.raises(ValueError):
        BS.plan(SUMMARY.replace('"COPYING.RUNTIME"', '"../../COPYING"'))


# ---- no write outside the destination ---------------------------------------------------------------------------------------------

@pytest.mark.parametrize("evil", ["../../outside/pwn", "..%2f..%2foutside%2fpwn", "/tmp/pwn", "sub/../../x", "..", "%2e%2e%2foutside%2fpwn"])
def test_a_hostile_index_writes_nothing_outside_the_destination(tmp_path, srv, evil):
    dest, outside = sandbox(tmp_path)
    g = f"{BASE}/sources/gcc-final-14.3.0/"
    srv.files[g] = index("0001-a.patch", "gcc-14.3.0.tar.xz", "series", evil)
    srv.files[g + evil] = b"PWNED"
    with pytest.raises(ValueError):
        BS.run(SUMMARY, dest, None, BASE)
    assert tree_of(outside) == ["canary"] and (outside / "canary").read_text() == "untouched"
    assert not any(c.endswith(evil) for c in srv.calls)                      # the hostile link was never even requested
    assert not os.path.exists(tmp_path / "pwn") and not os.path.exists("/tmp/pwn")


def test_a_hostile_series_entry_is_refused_before_any_download_of_it(tmp_path, srv):
    dest, outside = sandbox(tmp_path)
    srv.files[f"{BASE}/sources/gcc-final-14.3.0/series"] = b"0001-a.patch\n../../../outside/pwn\n"
    with pytest.raises(ValueError):
        BS.run(SUMMARY, dest, None, BASE)
    assert tree_of(outside) == ["canary"]


def test_a_symlinked_destination_directory_is_not_followed(tmp_path, srv):
    dest, outside = sandbox(tmp_path)
    os.makedirs(dest)
    os.symlink(outside, os.path.join(dest, "sources"))
    with pytest.raises(OSError):
        BS.run(SUMMARY, dest, None, BASE)
    assert tree_of(outside) == ["canary"]


def test_a_symlinked_package_directory_is_not_followed(tmp_path, srv):
    dest, outside = sandbox(tmp_path)
    os.makedirs(os.path.join(dest, "sources"))
    os.symlink(outside, os.path.join(dest, "sources", "gcc-final-14.3.0"))
    with pytest.raises(OSError):
        BS.run(SUMMARY, dest, None, BASE)
    assert tree_of(outside) == ["canary"]


def test_a_symlink_at_the_target_file_is_not_written_through_and_not_replaced(tmp_path, srv):
    dest, outside = sandbox(tmp_path)
    d = os.path.join(dest, "sources", "gcc-final-14.3.0")
    os.makedirs(d)
    os.symlink(outside / "canary", os.path.join(d, "series"))
    with pytest.raises(OSError, match="exists already"):
        BS.run(SUMMARY, dest, None, BASE)
    assert (outside / "canary").read_text() == "untouched" and os.path.islink(os.path.join(d, "series"))


def test_a_symlinked_part_file_is_not_written_through(tmp_path, srv):
    dest, outside = sandbox(tmp_path)
    d = os.path.join(dest, "sources", "gcc-final-14.3.0")
    os.makedirs(d)
    os.symlink(outside / "canary", os.path.join(d, ".series.part"))
    with pytest.raises(OSError):
        BS.run(SUMMARY, dest, None, BASE)
    assert (outside / "canary").read_text() == "untouched"


def test_an_existing_file_is_never_replaced(tmp_path, srv):
    dest, _ = sandbox(tmp_path)
    d = os.path.join(dest, "licenses", "glibc-2.41-70-gabc")
    os.makedirs(d)
    open(os.path.join(d, "COPYING"), "w").write("mine")
    with pytest.raises(OSError, match="exists already"):
        BS.run(SUMMARY, dest, None, BASE)
    assert open(os.path.join(d, "COPYING")).read() == "mine"


# ---- legitimate run ---------------------------------------------------------------------------------------------------------------

def test_a_legitimate_run_downloads_exactly_the_needed_files_and_records_provenance(tmp_path, srv):
    dest, _ = sandbox(tmp_path)
    prov = BS.run(SUMMARY, dest, None, BASE)
    got = tree_of(dest)
    assert got == sorted(["bootlin-provenance.json", "licenses/gcc-final-14.3.0/COPYING.RUNTIME", "licenses/glibc-2.41-70-gabc/COPYING",
                          "licenses/glibc-2.41-70-gabc/COPYING.LIB", "sources/gcc-final-14.3.0/0001-a.patch", "sources/gcc-final-14.3.0/gcc-14.3.0.tar.xz",
                          "sources/gcc-final-14.3.0/series", "sources/glibc-2.41-70-gabc/glibc-2.41-70-gabc.tar.gz"])
    assert not any(c.endswith("xtensa_dc233c.tar.gz") for c in srv.calls)           # not needed for aarch64: never requested
    x = [f for f in prov["files"] if f["path"].endswith("xtensa_dc233c.tar.gz")][0]
    assert x["downloaded"] is False
    rec = {f["path"]: f for f in prov["files"] if f.get("downloaded", True)}
    assert rec["sources/gcc-final-14.3.0/series"]["sha256"] == hashlib.sha256(b"0001-a.patch\n").hexdigest()
    assert all(f["pin"] == "none" for f in rec.values())                             # no Buildroot given: honest "none"
    assert not [n for n in os.listdir(os.path.join(dest, "sources", "gcc-final-14.3.0")) if n.endswith(".part")]


# ---- integrity and completeness ---------------------------------------------------------------------------------------------------

def buildroot(tmp, gcc_sha512, patch=PATCH, lic_sha256=None):
    b = tmp / "br"
    (b / "package" / "gcc" / "14.3.0").mkdir(parents=True)
    (b / "package" / "glibc").mkdir(parents=True)
    (b / "package" / "gcc" / "14.3.0" / "0001-a.patch").write_bytes(patch)
    lic = f"sha256  {lic_sha256 or hashlib.sha256(b'lic').hexdigest()}  COPYING.RUNTIME\n"
    (b / "package" / "gcc" / "gcc.hash").write_text(f"# c\nsha512  {gcc_sha512}  gcc-14.3.0.tar.xz\n\n{lic}")
    (b / "package" / "glibc" / "glibc.hash").write_text(f"sha256  {'0' * 64}  glibc-2.42-67-gx-git4.tar.gz\nsha256  {'1' * 64}  COPYING\n")
    return str(b)


def test_pins_from_the_buildroot_checkout_are_enforced_and_recorded(tmp_path, srv):
    dest, _ = sandbox(tmp_path)
    br = buildroot(tmp_path, hashlib.sha512(GCC_TAR).hexdigest())
    prov = BS.run(SUMMARY, dest, br, BASE)
    rec = {f["path"]: f for f in prov["files"] if f.get("downloaded", True)}
    assert rec["sources/gcc-final-14.3.0/gcc-14.3.0.tar.xz"]["pin"] == "buildroot-hash-file"
    assert rec["sources/gcc-final-14.3.0/gcc-14.3.0.tar.xz"]["pin_algorithm"] == "sha512"
    assert rec["sources/gcc-final-14.3.0/0001-a.patch"]["pin"] == "byte-equal-to-pinned-buildroot-patch"
    assert rec["licenses/gcc-final-14.3.0/COPYING.RUNTIME"]["pin"] == "buildroot-hash-file"
    # glibc: Buildroot pins another snapshot -> the archive is NOT claimed as pinned, licence hashes are informational and a mismatch is not fatal
    assert rec["sources/glibc-2.41-70-gabc/glibc-2.41-70-gabc.tar.gz"]["pin"] == "none"
    c = rec["licenses/glibc-2.41-70-gabc/COPYING"]
    assert c["pin"] == "informational-other-version" and c["pin_status"].startswith("differs")


def test_a_wrong_archive_pin_refuses_and_leaves_no_file(tmp_path, srv):
    dest, _ = sandbox(tmp_path)
    with pytest.raises(OSError, match="differs from the pin"):
        BS.run(SUMMARY, dest, buildroot(tmp_path, "0" * 128), BASE)
    d = os.path.join(dest, "sources", "gcc-final-14.3.0")
    assert not os.path.exists(os.path.join(d, "gcc-14.3.0.tar.xz")) and not [n for n in os.listdir(d) if n.endswith(".part")]


def test_a_wrong_licence_pin_for_the_pinned_version_refuses(tmp_path, srv):
    dest, _ = sandbox(tmp_path)
    with pytest.raises(OSError, match="differs from the pin"):
        BS.run(SUMMARY, dest, buildroot(tmp_path, hashlib.sha512(GCC_TAR).hexdigest(), lic_sha256="f" * 64), BASE)


def test_a_patch_that_differs_from_the_buildroot_patch_refuses(tmp_path, srv):
    dest, _ = sandbox(tmp_path)
    with pytest.raises(OSError, match="differs from Buildroot"):
        BS.run(SUMMARY, dest, buildroot(tmp_path, hashlib.sha512(GCC_TAR).hexdigest(), patch=b"other"), BASE)


def test_a_short_download_is_refused_and_cleaned_up(tmp_path, srv):
    dest, _ = sandbox(tmp_path)
    srv.headers[f"{BASE}/sources/gcc-final-14.3.0/series"] = {"Content-Length": "9999"}
    with pytest.raises(OSError, match="announced"):
        BS.run(SUMMARY, dest, None, BASE)
    d = os.path.join(dest, "sources", "gcc-final-14.3.0")
    assert not os.path.exists(os.path.join(d, "series")) and not [n for n in os.listdir(d) if n.endswith(".part")]


def test_a_truncated_archive_without_content_length_is_refused(tmp_path, srv):
    dest, _ = sandbox(tmp_path)
    u = f"{BASE}/sources/gcc-final-14.3.0/gcc-14.3.0.tar.xz"
    srv.files[u] = GCC_TAR[:-10]
    srv.headers[u] = {}
    with pytest.raises(OSError, match="damaged or truncated"):
        BS.run(SUMMARY, dest, None, BASE)
    assert not [n for n in os.listdir(os.path.join(dest, "sources", "gcc-final-14.3.0")) if n.startswith(".") or n == "gcc-14.3.0.tar.xz"]


def test_an_intact_archive_without_content_length_is_accepted(tmp_path, srv):
    dest, _ = sandbox(tmp_path)
    u = f"{BASE}/sources/glibc-2.41-70-gabc/glibc-2.41-70-gabc.tar.gz"
    srv.headers[u] = {}
    prov = BS.run(SUMMARY, dest, None, BASE)
    rec = [f for f in prov["files"] if f["path"].endswith("gabc.tar.gz")][0]
    assert rec["completeness"] == ["archive-read-to-end"]


def test_a_plain_file_without_content_length_and_without_pin_is_refused(tmp_path, srv):
    dest, _ = sandbox(tmp_path)
    srv.headers[f"{BASE}/sources/gcc-final-14.3.0/series"] = {}
    with pytest.raises(OSError, match="completeness cannot be established"):
        BS.run(SUMMARY, dest, None, BASE)


def test_a_plain_file_without_content_length_but_with_a_pin_is_accepted(tmp_path, srv):
    dest, _ = sandbox(tmp_path)
    srv.headers[f"{BASE}/licenses/gcc-final-14.3.0/COPYING.RUNTIME"] = {}
    BS.run(SUMMARY, dest, buildroot(tmp_path, hashlib.sha512(GCC_TAR).hexdigest()), BASE)


def test_an_empty_download_is_refused(tmp_path, srv):
    dest, _ = sandbox(tmp_path)
    srv.files[f"{BASE}/licenses/glibc-2.41-70-gabc/COPYING"] = b""
    with pytest.raises(OSError, match="empty"):
        BS.run(SUMMARY, dest, None, BASE)


def test_a_redirect_to_plain_http_or_another_host_is_refused(tmp_path, srv):
    dest, _ = sandbox(tmp_path)
    u = f"{BASE}/sources/gcc-final-14.3.0/series"
    srv.final[u] = "http://toolchains.bootlin.com/series"
    with pytest.raises(OSError, match="redirected"):
        BS.run(SUMMARY, dest, None, BASE)
    srv.final[u] = "https://evil.example/series"
    with pytest.raises(OSError, match="redirected"):
        BS.run(SUMMARY, str(tmp_path / "dest2"), None, BASE)


def test_missing_archive_missing_patch_and_missing_licence_are_errors(tmp_path, srv):
    g = f"{BASE}/sources/gcc-final-14.3.0/"
    srv.files[g] = index("0001-a.patch", "series")
    with pytest.raises(OSError, match="does not list the source archive"):
        BS.run(SUMMARY, str(tmp_path / "d1"), None, BASE)
    srv.files[g] = index("gcc-14.3.0.tar.xz", "series")
    with pytest.raises(OSError, match="lists patches the directory lacks"):
        BS.run(SUMMARY, str(tmp_path / "d2"), None, BASE)
    srv.files.update(good_files())
    srv.files[f"{BASE}/licenses/gcc-final-14.3.0/"] = index("COPYING")
    with pytest.raises(OSError, match="lacks licence files"):
        BS.run(SUMMARY, str(tmp_path / "d3"), None, BASE)


def test_cli_refuses_a_plain_http_base(tmp_path):
    (tmp_path / "s.csv").write_text(SUMMARY)
    assert BS.main(["--summary", str(tmp_path / "s.csv"), "--dest", str(tmp_path / "d"), "--base", "http://x/"]) == 2


# ---- Opus final review L1 (trailing garbage), L2 (redirect path), L3 (4 MiB cut) ------------------------------------------------------

import bz2  # noqa: E402
import gzip  # noqa: E402
import lzma  # noqa: E402


def _tar_bytes():
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w") as t:
        ti = tarfile.TarInfo("a/README")
        ti.size = 3
        t.addfile(ti, io.BytesIO(b"abc"))
    return raw.getvalue()


COMPRESSORS = {"xz": lzma.compress, "gz": gzip.compress, "bz2": bz2.compress}


def _fetch(tmp_path, srv, name, payload):
    url = f"{BASE}/sources/x/{name}"
    srv.files[url] = payload
    d = tmp_path / "d"
    d.mkdir(exist_ok=True)
    fd = os.open(d, os.O_RDONLY | os.O_DIRECTORY)
    try:
        return BS.fetch(url, fd, name), d
    finally:
        os.close(fd)


@pytest.mark.parametrize("kind", ["xz", "gz", "bz2"])
def test_a_clean_and_a_concatenated_compressed_archive_are_accepted(tmp_path, srv, kind):
    comp = COMPRESSORS[kind]
    info, _ = _fetch(tmp_path, srv, f"ok.tar.{kind}", comp(_tar_bytes()))
    assert "archive-read-to-end" in info["completeness"]
    # two valid streams back to back are a valid file for xz/gzip/bzip2 tools: still accepted
    info, _ = _fetch(tmp_path, srv, f"two.tar.{kind}", comp(_tar_bytes()) + comp(b""))
    assert info["size"] > 0


BAD_TAILS = {"xz": [b"TRAILING-GARBAGE", b"\0" * 3, b"\0" * 5, b"\0" * 4 + b"junk", b"\xfd7zXZ\x00junk"],       # xz padding must be a multiple of 4 nulls
             "gz": [b"TRAILING-GARBAGE", b"\0" * 4, b"\0" * 512, b"\xfd7zXZ\x00junk"],
             "bz2": [b"TRAILING-GARBAGE", b"\0" * 4, b"\0" * 512, b"\xfd7zXZ\x00junk"]}


@pytest.mark.parametrize("kind,tail", [(k, t) for k, ts in BAD_TAILS.items() for t in ts])
def test_trailing_bytes_after_the_last_stream_are_refused(tmp_path, srv, kind, tail):
    # python's lzma and bz2 readers used to ignore these (xz: garbage, bz2: garbage and zeros, gzip: zero padding)
    with pytest.raises(OSError, match="archive damaged or truncated"):
        _fetch(tmp_path, srv, f"bad.tar.{kind}", COMPRESSORS[kind](_tar_bytes()) + tail)
    assert not any(p.name.startswith("bad") for p in (tmp_path / "d").iterdir())      # nothing left behind


@pytest.mark.parametrize("kind", ["xz", "gz", "bz2"])
def test_a_truncated_stream_is_still_refused(tmp_path, srv, kind):
    comp = COMPRESSORS[kind](_tar_bytes() * 50)
    with pytest.raises(OSError, match="archive damaged or truncated"):
        _fetch(tmp_path, srv, f"cut.tar.{kind}", comp[:-6])


def test_garbage_after_an_xz_archive_is_refused_even_if_the_name_claims_gzip(tmp_path, srv):
    with pytest.raises(OSError, match="archive damaged or truncated"):
        _fetch(tmp_path, srv, "liar.tar.gz", lzma.compress(_tar_bytes()) + b"GARBAGE")


def test_a_redirect_to_another_path_or_port_of_the_same_host_is_refused(tmp_path, srv):
    dest, _ = sandbox(tmp_path)
    u = f"{BASE}/sources/gcc-final-14.3.0/series"
    for target in (f"{BASE}/sources/gcc-final-14.3.0/other", "https://toolchains.bootlin.com/elsewhere/series",
                   "https://toolchains.bootlin.com:8443" + u.split("toolchains.bootlin.com", 1)[1]):
        srv.final[u] = target
        with pytest.raises(OSError, match="redirected"):
            BS.run(SUMMARY, str(tmp_path / ("d" + str(abs(hash(target))))), None, BASE)
    srv.final[u] = u                                  # an unchanged URL (no redirect) is fine
    BS.run(SUMMARY, dest, None, BASE)


def test_an_index_or_series_over_4_mib_is_refused_not_truncated(srv):
    u = f"{BASE}/sources/big/"
    srv.files[u] = b"a" * BS.MAX_TEXT
    assert len(BS.read_text(u)) == BS.MAX_TEXT         # exactly the limit still passes
    srv.files[u] = b"a" * BS.MAX_TEXT + b"<a href='late-link'>"
    with pytest.raises(OSError, match="refused"):
        BS.read_text(u)


def test_an_oversized_series_file_makes_the_run_fail(tmp_path, srv):
    dest, _ = sandbox(tmp_path)
    srv.files[f"{BASE}/sources/gcc-final-14.3.0/series"] = b"0001-a.patch\n" + b"#" * (BS.MAX_TEXT + 1)
    with pytest.raises(OSError):
        BS.run(SUMMARY, dest, None, BASE)


# ---- xz STREAM PADDING (xz file format 2.2: null bytes, multiple of four, between and after streams) is valid and must not exclude a source ----

@pytest.mark.parametrize("pad", [4, 8, 512])
def test_valid_xz_stream_padding_is_accepted(tmp_path, srv, pad):
    comp = lzma.compress(_tar_bytes())
    info, _ = _fetch(tmp_path, srv, "pad-end.tar.xz", comp + b"\0" * pad)                               # after the last stream
    assert "archive-read-to-end" in info["completeness"]
    info, _ = _fetch(tmp_path, srv, "pad-mid.tar.xz", comp + b"\0" * pad + lzma.compress(b""))        # between two streams
    assert info["size"] > 0


def test_xz_padding_is_refused_where_the_format_does_not_allow_it(tmp_path, srv):
    comp = lzma.compress(_tar_bytes())
    with pytest.raises(OSError, match="archive damaged or truncated"):                                # before the first stream
        _fetch(tmp_path, srv, "lead.tar.xz", b"\0" * 4 + comp)
    with pytest.raises(OSError, match="archive damaged or truncated"):                                # padding between streams not a multiple of 4
        _fetch(tmp_path, srv, "mid.tar.xz", comp + b"\0" * 3 + lzma.compress(b""))
    with pytest.raises(OSError, match="archive damaged or truncated"):                                # padding, then garbage
        _fetch(tmp_path, srv, "gar.tar.xz", comp + b"\0" * 4 + b"x")


# ---- I1 / I2 / I5 (Opus final review, Info findings) ------------------------------------------------------------------------------------

def _open_fds():
    return len(os.listdir("/proc/self/fd"))


def test_run_closes_every_directory_descriptor(tmp_path, srv):
    dest, _ = sandbox(tmp_path)
    before = _open_fds()
    BS.run(SUMMARY, dest, None, BASE)
    assert _open_fds() == before
    srv.files[f"{BASE}/licenses/glibc-2.41-70-gabc/COPYING"] = b""                  # an error path closes them too
    with pytest.raises(OSError):
        BS.run(SUMMARY, str(tmp_path / "dest2"), None, BASE)
    assert _open_fds() == before


def test_a_file_that_appears_during_the_download_is_never_replaced(tmp_path, srv):
    url = f"{BASE}/sources/x/late.bin"
    d = tmp_path / "d"
    d.mkdir()
    target = d / "late.bin"
    payload = b"downloaded"
    srv.files[url] = payload

    class Racing(Server):
        def __call__(self, u):
            r = super().__call__(u)
            target.write_bytes(b"created by someone else after the existence check")    # the TOCTOU window
            return r
    racing = Racing(srv.files)
    BS._open, saved = racing, BS._open
    try:
        fd = os.open(d, os.O_RDONLY | os.O_DIRECTORY)
        try:
            with pytest.raises(OSError, match="appeared while downloading"):
                BS.fetch(url, fd, "late.bin", ("sha256", hashlib.sha256(payload).hexdigest()))
        finally:
            os.close(fd)
    finally:
        BS._open = saved
    assert target.read_bytes() == b"created by someone else after the existence check"
    assert sorted(p.name for p in d.iterdir()) == ["late.bin"]                           # temp file removed


def test_a_fetch_without_a_race_still_publishes_atomically_and_leaves_no_temp_file(tmp_path, srv):
    info, d = _fetch(tmp_path, srv, "ok.bin.txt", b"x" * 10)                              # Content-Length is the completeness evidence
    assert (d / "ok.bin.txt").read_bytes() == b"x" * 10 and sorted(p.name for p in d.iterdir()) == ["ok.bin.txt"]


@pytest.mark.parametrize("url", ["file:///etc/passwd", "http://toolchains.bootlin.com/x", "ftp://toolchains.bootlin.com/x", "gopher://h/x", "//h/x", "/etc/passwd"])
def test_only_https_urls_are_ever_opened(url, monkeypatch):
    called = []
    monkeypatch.setattr(BS, "_OPENER", type("O", (), {"open": lambda self, *a, **k: called.append(a)})())
    with pytest.raises(OSError, match="only https"):
        BS._open(url)
    assert called == []                                                                   # refused BEFORE the opener is used


def test_https_urls_reach_the_opener(monkeypatch):
    seen = []
    monkeypatch.setattr(BS, "_OPENER", type("O", (), {"open": lambda self, url, timeout=None: seen.append((url, timeout)) or "resp"})())
    assert BS._open("https://toolchains.bootlin.com/x") == "resp" and seen == [("https://toolchains.bootlin.com/x", 120)]


class _FakeHttps(urllib.request.BaseHandler):
    """Stands in for the network: answers every https request from `answers` and counts the requests (no socket is ever opened)."""
    handler_order = 100

    def __init__(self, answers):
        self.answers, self.requests = answers, []

    def https_open(self, req):
        self.requests.append(req.full_url)
        code, headers, body = self.answers[req.full_url]
        resp = urllib.response.addinfourl(io.BytesIO(body), email.message_from_string("".join(f"{k}: {v}\n" for k, v in headers.items())), req.full_url, code)
        resp.msg = "x"
        return resp


@pytest.mark.parametrize("code", [301, 302, 303, 307, 308])
@pytest.mark.parametrize("target", ["https://toolchains.bootlin.com/other", "http://toolchains.bootlin.com/x", "ftp://toolchains.bootlin.com/x", "https://evil.example/x"])
def test_a_redirect_is_refused_and_no_second_request_is_made(code, target, monkeypatch):
    url = "https://toolchains.bootlin.com/x"
    fake = _FakeHttps({url: (code, {"Location": target}, b""), target: (200, {}, b"must never be fetched")})
    monkeypatch.setattr(BS, "_OPENER", BS._build_opener(fake))
    with pytest.raises(urllib.error.HTTPError) as e:
        BS._open(url)
    assert e.value.code == code and fake.requests == [url]                                # exactly one request, the redirect target is never asked


def test_a_plain_https_answer_is_returned_unchanged_with_one_request(monkeypatch):
    url = "https://toolchains.bootlin.com/x"
    fake = _FakeHttps({url: (200, {"Content-Length": "2"}, b"ok")})
    monkeypatch.setattr(BS, "_OPENER", BS._build_opener(fake))
    with BS._open(url) as r:
        assert r.read() == b"ok" and r.geturl() == url and r.status == 200
        BS._check_https(url, r)
    assert fake.requests == [url]


def test_the_real_opener_has_no_redirect_following_and_no_other_schemes():
    names = {type(h).__name__ for h in BS._OPENER.handlers}
    assert "_NoRedirect" in names and "HTTPRedirectHandler" not in names
    assert not names & {"HTTPHandler", "FTPHandler", "FileHandler", "DataHandler"}


def test_a_redirect_surfaces_as_an_error_in_the_downloader(tmp_path, monkeypatch):
    url = "https://toolchains.bootlin.com/x"
    fake = _FakeHttps({url: (302, {"Location": "http://toolchains.bootlin.com/x"}, b"")})
    monkeypatch.setattr(BS, "_OPENER", BS._build_opener(fake))
    with pytest.raises(OSError):                                                          # HTTPError is an OSError
        BS._open(url)
    assert fake.requests == [url]
