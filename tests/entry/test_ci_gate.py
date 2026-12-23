"""Tests of the CI gate in .github/workflows/ci.yml: the `changes` classification (REAL git repositories, the real `run` script extracted
from the workflow) and the `ci-success` aggregation (the real script, fed with scripted `needs` results, including the negative cases).
Nothing of GitHub runs here: event payload fields are passed as the environment variables the workflow maps them to. Needs git."""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

from conftest import ROOT

CI = ROOT / ".github/workflows/ci.yml"
ZERO = "0" * 40
EXPECTED_NEEDS = {            # the pre-existing dependencies, unchanged (integration & co. wait for unit)
    "static": [], "unit": [], "os-and-flashtool": [], "app": [], "app-android": [], "security": [], "demo": [],
    **{j: ["unit"] for j in ("integration", "pipewire", "hwkit", "mdns", "network", "ota", "flashtool", "python314", "syslog", "coverage",
                             "homeassistant", "browser")}}

needs_git = pytest.mark.skipif(shutil.which("git") is None, reason="git is not installed in this environment (nothing was tested)")


def workflow() -> dict:
    doc = yaml.safe_load(CI.read_text())
    doc["on"] = doc.pop(True, doc.get("on"))
    return doc


def script(job: str, step: int) -> str:
    return workflow()["jobs"][job]["steps"][step]["run"]


# ---------------------------------------------------------------- structure

def test_triggers_have_no_path_filters_and_cover_every_push_and_pull_request():
    on = workflow()["on"]
    assert on["push"] == {"branches": ["develop", "main"]}
    assert on["pull_request"] is None and "workflow_dispatch" in on
    assert "paths" not in str(on) and "paths-ignore" not in str(on)


def test_every_test_job_is_gated_by_changes_and_keeps_its_old_dependencies():
    jobs = workflow()["jobs"]
    assert set(jobs) == set(EXPECTED_NEEDS) | {"changes", "ci-success"}
    for name, deps in EXPECTED_NEEDS.items():
        need = jobs[name]["needs"]
        assert sorted(need if isinstance(need, list) else [need]) == sorted(["changes", *deps]), name
        assert jobs[name]["if"] == "needs.changes.outputs.mode == 'code'", name


def test_ci_success_waits_for_everything_and_runs_always():
    jobs = workflow()["jobs"]
    job = jobs["ci-success"]
    assert job["if"] == "always()" and job["name"] == "ci-success"
    assert sorted(job["needs"]) == sorted(set(jobs) - {"ci-success"})        # a new job must be added to the gate
    assert "needs" not in jobs["changes"] and "if" not in jobs["changes"]    # the classifier itself always runs


def test_no_expression_is_interpolated_into_a_shell_script_and_no_new_action_appears():
    for name, job in workflow()["jobs"].items():
        for st in job["steps"]:
            assert "${{" not in st.get("run", ""), f"{name}: expression inside run"
    uses = {st["uses"].split("@")[0] for j in workflow()["jobs"].values() for st in j["steps"] if "uses" in st}
    assert uses == {"actions/checkout", "actions/upload-artifact"}
    assert workflow()["permissions"] == {"contents": "read"}


# ---------------------------------------------------------------- classification (real git)

def git(cwd: Path, *args: str) -> str:
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@example.invalid", "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_SYSTEM": "/dev/null"}
    return subprocess.run(["git", *args], cwd=cwd, env=env, check=True, capture_output=True, text=True).stdout.strip()


def commit(repo: Path, files: dict, remove=(), msg="c") -> str:
    for rel in remove:
        git(repo, "rm", "-q", "--", rel)
    for rel, text in files.items():
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(text)
        git(repo, "add", "--", rel)
    git(repo, "commit", "-q", "--allow-empty", "-m", msg)
    return git(repo, "rev-parse", "HEAD")


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    git(r, "init", "-q", "-b", "main")
    commit(r, {"README.md": "x", "src/a.py": "1", "docs/a.txt": "1", "docs/keep.md": "1"}, msg="base")
    return r


def classify(repo: Path, tmp_path: Path, **env) -> str:
    out = tmp_path / "out"
    out.write_text("")
    summary = tmp_path / "sum"
    full = {"PATH": os.environ["PATH"], "GITHUB_OUTPUT": str(out), "GITHUB_STEP_SUMMARY": str(summary), "EVENT": "", "PR_BASE": "",
            "PR_HEAD": "", "PUSH_BEFORE": "", "PUSH_AFTER": "", "GIT_CONFIG_GLOBAL": "/dev/null", **env}
    done = subprocess.run(["bash", "-c", script("changes", 1)], cwd=repo, env=full, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    lines = [ln for ln in out.read_text().splitlines() if ln]
    assert len(lines) == 1 and lines[0] in ("mode=docs", "mode=code"), lines
    return lines[0][5:]


def pr(repo, tmp_path, base, head):
    return classify(repo, tmp_path, EVENT="pull_request", PR_BASE=base, PR_HEAD=head)


def push(repo, tmp_path, before, after):
    return classify(repo, tmp_path, EVENT="push", PUSH_BEFORE=before, PUSH_AFTER=after)


@needs_git
@pytest.mark.parametrize("files,mode", [
    ({"README.md": "y"}, "docs"),
    ({"docs/new/deep/x.png": "y", "reports/screenshots/a.png": "y", "measurements/m.json": "y"}, "docs"),
    ({"src/sub/NOTES.md": "y", ".github/ISSUE.md": "y"}, "docs"),
    ({"README.md": "y", "src/a.py": "2"}, "code"),                       # one code path among docs is enough
    ({".github/workflows/ci.yml": "y"}, "code"),
    ({"docsx/a.py": "y"}, "code"),                                       # look-alike prefixes are not docs
    ({"mydocs/a.txt": "y"}, "code"),
    ({"reports2/a.txt": "y"}, "code"),
    ({"README.MD": "y"}, "code"),                                        # case-sensitive like the former filter
    ({"notes.markdown": "y"}, "code"),
    ({"docs/a b ü.md": "y", "docs/line\nbreak.txt": "y"}, "docs"),       # odd names are read NUL-safely
    ({"src/a b ü.py": "y"}, "code"),
])
def test_pull_request_classification(repo, tmp_path, files, mode):
    base = git(repo, "rev-parse", "HEAD")
    head = commit(repo, files)
    assert pr(repo, tmp_path, base, head) == mode


@needs_git
def test_a_large_documentation_change_is_not_limited_by_any_list_size(repo, tmp_path):
    base = git(repo, "rev-parse", "HEAD")
    head = commit(repo, {f"docs/many/{i}.md": "x" for i in range(450)})
    assert pr(repo, tmp_path, base, head) == "docs"
    head2 = commit(repo, {f"docs/many/{i}.md": "y" for i in range(450)} | {"src/z.py": "1"})
    assert pr(repo, tmp_path, base, head2) == "code"


@needs_git
def test_renames_count_both_sides(repo, tmp_path):
    base = git(repo, "rev-parse", "HEAD")
    git(repo, "mv", "src/a.py", "docs/a.md")                             # code -> documentation path: the old side is code
    git(repo, "commit", "-q", "-m", "mv")
    assert pr(repo, tmp_path, base, git(repo, "rev-parse", "HEAD")) == "code"
    base2 = git(repo, "rev-parse", "HEAD")
    git(repo, "mv", "docs/a.md", "src/b.py")                             # documentation -> code path: the new side is code
    git(repo, "commit", "-q", "-m", "mv2")
    assert pr(repo, tmp_path, base2, git(repo, "rev-parse", "HEAD")) == "code"
    base3 = git(repo, "rev-parse", "HEAD")
    (repo / "reports").mkdir()
    git(repo, "mv", "docs/keep.md", "reports/keep.md")                   # documentation -> documentation stays docs
    git(repo, "commit", "-q", "-m", "mv3")
    assert pr(repo, tmp_path, base3, git(repo, "rev-parse", "HEAD")) == "docs"


@needs_git
def test_pull_request_uses_the_merge_base_not_the_moved_base_branch(repo, tmp_path):
    fork_point = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-q", "-b", "topic")
    head = commit(repo, {"docs/topic.md": "y"})
    git(repo, "checkout", "-q", "main")
    moved_base = commit(repo, {"src/other_work.py": "code that landed on the base after the branch point"})
    assert fork_point != moved_base
    assert pr(repo, tmp_path, moved_base, head) == "docs"                # the base's own code change is not part of the PR


@needs_git
def test_pull_request_with_unknown_commits_runs_everything(repo, tmp_path):
    head = commit(repo, {"README.md": "y"})
    for base, h in ((ZERO, head), ("f" * 40, head), (head, "e" * 40), ("", head), ("not-a-sha; echo x", head)):
        assert pr(repo, tmp_path, base, h) == "code", (base, h)


@needs_git
def test_push_before_after(repo, tmp_path):
    before = git(repo, "rev-parse", "HEAD")
    docs = commit(repo, {"docs/x.md": "y"})
    assert push(repo, tmp_path, before, docs) == "docs"
    code = commit(repo, {"src/x.py": "y"})
    assert push(repo, tmp_path, before, code) == "code"                  # the range covers both commits
    assert push(repo, tmp_path, docs, code) == "code"
    only_docs_after_code = commit(repo, {"docs/y.md": "y"})
    assert push(repo, tmp_path, code, only_docs_after_code) == "docs"


@needs_git
def test_push_with_unknown_range_or_no_change_runs_everything(repo, tmp_path):
    head = git(repo, "rev-parse", "HEAD")
    nxt = commit(repo, {"README.md": "y"})
    assert push(repo, tmp_path, ZERO, nxt) == "code"                     # new branch
    assert push(repo, tmp_path, "d" * 40, nxt) == "code"                 # force push: old commit not in the clone
    assert push(repo, tmp_path, head, head) == "code"                    # empty diff
    assert push(repo, tmp_path, nxt, commit(repo, {}, msg="empty")) == "code"   # empty commit
    assert push(repo, tmp_path, "", nxt) == "code"


@needs_git
def test_manual_and_unexpected_events_run_everything(repo, tmp_path):
    head = commit(repo, {"README.md": "y"})
    assert classify(repo, tmp_path, EVENT="workflow_dispatch", PUSH_BEFORE=ZERO, PUSH_AFTER=head) == "code"
    assert classify(repo, tmp_path, EVENT="schedule") == "code"
    assert classify(repo, tmp_path, EVENT="") == "code"


@needs_git
def test_the_classifier_never_prints_changed_paths(repo, tmp_path):
    base = git(repo, "rev-parse", "HEAD")
    head = commit(repo, {"docs/::set-output name=x::evil.md": "y", "src/::error::boom.py": "y"})
    out = tmp_path / "out"
    out.write_text("")
    env = {"PATH": os.environ["PATH"], "GITHUB_OUTPUT": str(out), "GITHUB_STEP_SUMMARY": str(tmp_path / "s"), "EVENT": "pull_request",
           "PR_BASE": base, "PR_HEAD": head, "PUSH_BEFORE": "", "PUSH_AFTER": "", "GIT_CONFIG_GLOBAL": "/dev/null"}
    done = subprocess.run(["bash", "-c", script("changes", 1)], cwd=repo, env=env, capture_output=True, text=True)
    assert "evil" not in done.stdout + done.stderr + (tmp_path / "s").read_text() and "boom" not in done.stdout + done.stderr


# ---------------------------------------------------------------- aggregation

JOBS = [n for n in workflow()["jobs"] if n not in ("changes", "ci-success")]


def needs(mode="code", changes="success", **overrides) -> dict:
    default = {"code": "success", "docs": "skipped"}.get(mode, "success")
    out = {"changes": {"result": changes, "outputs": {"mode": mode} if mode else {}}}
    out.update({j: {"result": overrides.get(j.replace("-", "_"), default), "outputs": {}} for j in JOBS})
    return out


def aggregate(payload: dict):
    step = workflow()["jobs"]["ci-success"]["steps"][0]
    return subprocess.run(["bash", "-c", step["run"]], env={"PATH": os.environ["PATH"], "NEEDS_JSON": json.dumps(payload)}, capture_output=True, text=True)


def test_aggregation_is_green_for_all_success_on_code_and_all_skipped_on_docs():
    assert len(JOBS) == 19
    assert aggregate(needs("code")).returncode == 0
    assert aggregate(needs("docs")).returncode == 0


@pytest.mark.parametrize("bad", ["failure", "cancelled", "skipped"])
def test_one_job_without_success_fails_a_code_run(bad):
    for job in JOBS:
        done = aggregate(needs("code", **{job.replace("-", "_"): bad}))
        assert done.returncode != 0 and job in done.stdout, (job, bad)


@pytest.mark.parametrize("bad", ["success", "failure", "cancelled"])
def test_one_job_that_ran_fails_a_documentation_run(bad):
    for job in JOBS:
        done = aggregate(needs("docs", **{job.replace("-", "_"): bad}))
        assert done.returncode != 0 and job in done.stdout, (job, bad)


@pytest.mark.parametrize("changes", ["failure", "cancelled", "skipped", None])
def test_a_classification_that_did_not_succeed_fails(changes):
    for mode in ("code", "docs"):
        assert aggregate(needs(mode, changes=changes)).returncode != 0


@pytest.mark.parametrize("mode", ["", None, "all", "CODE", "docs ", "success"])
def test_an_unknown_or_missing_mode_fails(mode):
    assert aggregate(needs(mode)).returncode != 0


def test_missing_detection_or_no_test_jobs_fails():
    payload = needs("code")
    del payload["changes"]
    assert aggregate(payload).returncode != 0
    assert aggregate({"changes": {"result": "success", "outputs": {"mode": "code"}}}).returncode != 0
    assert aggregate({}).returncode != 0


def test_every_failure_is_reported_not_only_the_first():
    done = aggregate(needs("code", unit="failure", app="cancelled", demo="skipped"))
    assert done.returncode != 0 and all(n in done.stdout for n in ("unit", "app", "demo"))
