"""UNIT (temporary directories, simulated phone, fake LMS, fake RAUC): the bridge creates only allow-listed files in its persistent data
directory (/var/lib/hifi-bridge = /data/hifi-bridge on the image). The allow-list is `bridge_files` in os/storage.json (DECISIONS #121,
docs/PERSISTENCE.md section 3.1); a new persistent file must be added there - with the reason why it has to survive a reboot."""
import fnmatch
import json
import os
import stat

import pytest
from fakes import FakeLms
from fakes_ota import FakeRaucClient

from btbridge import bootfiles, provisioning as P, storage
from btbridge.ota import backup
from btbridge.ota.manager import UpdateManager
from btbridge.service import ApplianceService
from btbridge.webui.apptokens import FILE_NAME as TOKENS, AppTokens
from btkit.sim_a2dp import SimulatedA2dpSource

REPO = os.path.join(os.path.dirname(__file__), "..", "..")
PATTERNS = [p[0] for p in json.load(open(os.path.join(REPO, "os", "storage.json")))["bridge_files"]["patterns"]]
DOC = {"format": P.FORMAT, "created_by": "test", "setup_code": "ABCD-EFGH-JKMN", "device_name": "Wohnzimmer",
       "trust_key": P.encode_trust_key(bytes(range(32))), "country": "DE",
       "hotspot": {"ssid": "Hi-Fi Bridge 4F2A", "psk": "correct horse battery"}, "wifi": {"ssid": "Home", "psk": "wifi-secret-123"}}


def allowed(rel: str) -> bool:
    parts = rel.split("/")
    return any(len(parts) == len(pat.split("/")) and all(fnmatch.fnmatchcase(a, b) for a, b in zip(parts, pat.split("/")))
               for pat in PATTERNS)


def every_path(root):
    for dp, dns, fns in os.walk(root):
        for n in dns + fns:
            yield os.path.relpath(os.path.join(dp, n), root)


def test_the_matcher_is_strict():
    assert allowed("settings.json") and allowed("certs/ca.key") and allowed("ota/snapshots/A/settings.json")
    assert not allowed("faults.jsonl") and not allowed("ca.key") and not allowed("ota/snapshots/A/x/y") and not allowed("logs/x.log")


def test_a_full_lifecycle_creates_only_allow_listed_files(tmp_path):
    data, boot, run = tmp_path / "data", tmp_path / "boot", tmp_path / "run"
    boot.mkdir()
    run.mkdir()
    (boot / P.FILE_NAME).write_bytes(P.render(DOC))
    bootfiles.run(str(data), str(boot), iterations=1000, log=lambda m: None)          # provisioning, CA, setup state, status file
    lms = FakeLms()
    lms.add("00:04:20:00:00:01")
    sim = SimulatedA2dpSource()
    svc = ApplianceService(str(data), source=sim, stream_port=0, advertise_host="bridge", lms_factory=lambda url: lms, echo=None,
                           auth_iterations=1000, run_dir=str(run), discover=lambda timeout: [])
    svc.start()
    try:
        svc.store.update({"device_name": "Küche"})
        svc.logs.fault("thermal", "warning: 75 C")
        svc.journal.record("00:04:20:00:00:01", "http://bridge:8090/s/t/1.flac")
        # app access: the owner's first password, then a token that is used and revoked, and one that stays
        password = "throw-away unit test password"
        svc.auth.complete_setup("test", DOC["setup_code"], password)
        svc.store.update({"setup_complete": True})
        revoked, record = svc.auth.app_tokens.create("Phone", ["status", "control", "manage"])
        assert svc.auth.app_tokens.check(revoked) is not None
        assert svc.auth.app_tokens.revoke(record["id"]) and svc.auth.app_tokens.check(revoked) is None
        kept, _ = svc.auth.app_tokens.create("Widget", ["status", "control"])
        assert stat.S_IMODE((data / TOKENS).stat().st_mode) == 0o600
        stored = json.loads((data / TOKENS).read_text())["tokens"]
        hashes = [t["hash"] for t in stored.values()]
        assert len(hashes) == 1 and kept.split(".")[2] not in (data / TOKENS).read_text()
        for exported in (backup.export(svc.store), backup.export(svc.store, include_secrets=True, passphrase="unit test passphrase")):
            doc = backup.parse(exported)
            clear = exported.decode() + (json.dumps(backup.decrypt(doc, "unit test passphrase")) if doc.get("secrets") else "")
            assert TOKENS not in clear and hashes[0] not in clear and kept.split(".")[2] not in clear
        rauc = FakeRaucClient()
        rauc.polls_until_done = 10 ** 9                                               # stays "installing": the bundle is still in use
        m = UpdateManager(str(data), rauc, trust={"mode": "own", "certificates": [], "official_source": None}, version="0.3.0",
                          log=lambda s: None, free=lambda p: 10 ** 12, reboot=lambda: None)
        path = m.begin_upload(12)
        open(path, "wb").write(b"bundle-bytes")
        rauc.bundles[m.bundle_path] = {"compatible": rauc.compatible, "version": "0.4.0"}
        m.finish_upload("hifi-bridge.raucb")
        m.install()                                                                   # pre-update snapshot + state
        files = sorted(every_path(data))
        snapshot = [f for f in files if f.startswith("ota/snapshots/")]
        assert any(f.endswith("secrets.json") for f in snapshot) and not [f for f in snapshot if TOKENS in f]
        assert not any(hashes[0].encode() in (data / f).read_bytes() for f in snapshot if (data / f).is_file())
    finally:
        svc.stop()
    assert "settings.json" in files and TOKENS in files and "ota/bundle.raucb" in files
    assert any(f.startswith("ota/snapshots/") for f in files)
    assert [f for f in files if not allowed(f)] == []
    assert not (data / "faults.jsonl").exists() and (run / "faults.jsonl").exists()


def test_temporary_files_of_the_token_store_are_private_and_do_not_survive(tmp_path, monkeypatch):
    """``api_tokens.json`` is written atomically: the temporary file is as private as the target, a failed write removes it, and one
    left by a power cut is removed at the next boot (it is never read, so it is not on the allow-list)."""
    tokens = AppTokens(str(tmp_path))
    tokens.create("first", ["status"])
    before = (tmp_path / TOKENS).read_bytes()
    seen = []

    def interrupted(src, dst):
        seen.append((os.path.basename(src), stat.S_IMODE(os.stat(src).st_mode)))
        raise OSError("interrupted")

    with monkeypatch.context() as m:
        m.setattr(os, "replace", interrupted)
        with pytest.raises(OSError):
            tokens.create("second", ["status"])
    name, mode = seen[0]
    assert name.startswith(f".{TOKENS}.tmp-") and mode == 0o600
    assert os.listdir(tmp_path) == [TOKENS] and (tmp_path / TOKENS).read_bytes() == before
    (tmp_path / name).write_bytes(before)                                              # what a power cut leaves
    assert storage.boot_cleanup(str(tmp_path), log=lambda s: None) == [name]
    assert os.listdir(tmp_path) == [TOKENS]
