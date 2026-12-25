"""os/tools/generator_gate.py (UNIT, real git repositories in tmp): which generator commits may package an image built from an earlier source commit
(Opus review F5/F8: rename/delete paths, nested docs paths, symlinks, ancestor and commit-id checks)."""
import os
import subprocess
import sys

import pytest

from oshelpers import REPO

sys.path.insert(0, os.path.join(REPO, "os", "tools"))
import generator_gate as GG  # noqa: E402

ENV = dict(os.environ, GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_NOSYSTEM="1", GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@example.invalid",
           GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")


def git(repo, *a):
    return subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True, text=True, env=ENV).stdout.strip()


def write(repo, rel, data="x\n", mode=None):
    p = repo / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(data)
    if mode:
        p.chmod(mode)


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    for f in ("bridge/btbridge/a.py", "os/br2-external/configs/d", "scripts/os_source_bundle.sh", "docs/IMAGE_LICENSING.md",
              "os/tools/bootlin_sources.py", "tests/os/test_source_bundle_tools.py", "scripts/os_build.sh"):
        write(r, f)
    git(r, "add", "-A")
    git(r, "commit", "-qm", "source")
    return r


def commit(repo, msg="gen"):
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", msg, "--allow-empty")
    return git(repo, "rev-parse", "HEAD")


def gate(repo, src, gen):
    return GG.check(str(repo), src, gen)


def test_packaging_only_changes_pass(repo):
    src = git(repo, "rev-parse", "HEAD")
    write(repo, "scripts/os_source_bundle.sh", "new\n")
    write(repo, "docs/NEW.md", "n\n")
    write(repo, "os/tools/generator_gate.py", "g\n")
    write(repo, "os/tools/toolchain_select.py", "t\n")
    write(repo, "tests/os/test_bootlin_sources.py", "t\n")
    (repo / "os/tools/bootlin_sources.py").unlink()                    # a deleted allowed file is fine, too
    assert gate(repo, src, commit(repo)) == []


def test_same_commit_needs_no_gate(repo):
    src = git(repo, "rev-parse", "HEAD")
    assert gate(repo, src, src) == []


@pytest.mark.parametrize("path", ["bridge/btbridge/a.py", "os/br2-external/configs/d", "scripts/os_build.sh", "docs/sub/x.md", "docs/x.md.py",
                                  "docs/.hidden", "os/tools/other.py", "tests/os/test_other.py", "tests/os/test_source_bundle/x.py", "Makefile", ".gitmodules"])
def test_a_modified_or_added_file_outside_the_whitelist_is_refused(repo, path):
    src = git(repo, "rev-parse", "HEAD")
    write(repo, path, "changed\n")
    p = gate(repo, src, commit(repo))
    assert p and path in p[0]


def test_a_deleted_file_outside_the_whitelist_is_refused(repo):
    src = git(repo, "rev-parse", "HEAD")
    (repo / "bridge/btbridge/a.py").unlink()
    p = gate(repo, src, commit(repo))
    assert p and "bridge/btbridge/a.py" in p[0] and p[0].startswith("D")


def test_a_rename_out_of_the_whitelist_is_refused_on_the_destination_path(repo):
    src = git(repo, "rev-parse", "HEAD")
    git(repo, "mv", "scripts/os_source_bundle.sh", "bridge/btbridge/moved.sh")
    p = gate(repo, src, commit(repo))
    assert any("bridge/btbridge/moved.sh" in x for x in p)


def test_a_rename_into_the_whitelist_is_refused_on_the_source_path(repo):
    src = git(repo, "rev-parse", "HEAD")
    git(repo, "mv", "bridge/btbridge/a.py", "docs/SNEAKY.md")        # identical content: git itself would call it a rename
    p = gate(repo, src, commit(repo))
    assert any("bridge/btbridge/a.py" in x for x in p) and not any("docs/SNEAKY.md" in x for x in p)


def test_a_symlink_in_an_allowed_place_is_refused(repo):
    src = git(repo, "rev-parse", "HEAD")
    os.symlink("../bridge/btbridge/a.py", repo / "docs" / "LINK.md")
    p = gate(repo, src, commit(repo))
    assert p and "120000" in p[0]


def test_an_allowed_file_turned_into_a_symlink_or_gitlink_is_refused(repo):
    src = git(repo, "rev-parse", "HEAD")
    (repo / "docs/IMAGE_LICENSING.md").unlink()
    os.symlink("/etc/passwd", repo / "docs" / "IMAGE_LICENSING.md")
    assert gate(repo, src, commit(repo))
    src2 = git(repo, "rev-parse", "HEAD")
    (repo / "docs/IMAGE_LICENSING.md").unlink()
    write(repo, "docs/IMAGE_LICENSING.md", "regular again\n")
    git(repo, "add", "-A")
    git(repo, "update-index", "--add", "--cacheinfo", f"160000,{src},os/tools/sbom_check.py")
    git(repo, "commit", "-qm", "gitlink")
    p = gate(repo, src2, git(repo, "rev-parse", "HEAD"))
    assert any("160000" in x for x in p)


def test_a_mode_change_of_an_allowed_file_to_executable_is_a_regular_change(repo):
    src = git(repo, "rev-parse", "HEAD")
    (repo / "docs/IMAGE_LICENSING.md").chmod(0o755)
    assert gate(repo, src, commit(repo)) == []


def test_a_source_commit_that_is_not_an_ancestor_is_refused(repo):
    base = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-q", "-b", "other")
    write(repo, "docs/OTHER.md")
    other = commit(repo)
    git(repo, "checkout", "-q", "main")
    write(repo, "docs/MAIN.md")
    gen = commit(repo)
    assert base != other
    assert "not an ancestor" in gate(repo, other, gen)[0]
    assert gate(repo, gen, base)[0].startswith("the source commit is not an ancestor")      # also the wrong direction


@pytest.mark.parametrize("bad", ["", "abc1234", "HEAD", "main", "A" * 40, "g" * 40, "0" * 40, "../x", "-n"])
def test_bad_or_unknown_commit_ids_are_refused(repo, bad):
    gen = git(repo, "rev-parse", "HEAD")
    assert gate(repo, bad, gen) and gate(repo, gen, bad)


def test_cli_exit_codes(repo, capsys):
    src = git(repo, "rev-parse", "HEAD")
    write(repo, "docs/N.md")
    ok = commit(repo)
    assert GG.main(["--repo", str(repo), "--commit", src, "--generator", ok]) == 0
    write(repo, "bridge/btbridge/a.py", "evil\n")
    bad = commit(repo)
    assert GG.main(["--repo", str(repo), "--commit", src, "--generator", bad]) == 2
    assert "not a packaging file" in capsys.readouterr().err
