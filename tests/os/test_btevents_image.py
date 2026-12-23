"""UNIT (fake root file system built from the REAL unit files of the repository): the link-event collector's privilege boundaries
(docs/BT_LINK_DIAGNOSTICS.md) are checked in the image: capabilities, sockets, groups, user, journal access."""
import os
import shutil
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, "os", "tools"))
import image_check  # noqa: E402

OVERLAY = os.path.join(ROOT, "os/br2-external/board/hifi-bridge/overlay/usr/lib/systemd/system")
BRIDGE_UNIT = os.path.join(ROOT, "packaging/systemd/hifi-bridge.service")
UNITS = "usr/lib/systemd/system"


def build(tmp_path, collector_edit=None, bridge_edit=None, groups=None, passwd=None, enabled=True, files=True):
    d = tmp_path / UNITS
    d.mkdir(parents=True)
    coll = open(os.path.join(OVERLAY, "hifi-btevents.service")).read()
    bridge = open(BRIDGE_UNIT).read()
    (d / "hifi-btevents.service").write_text(collector_edit(coll) if collector_edit else coll)
    (d / "hifi-bridge.service").write_text(bridge_edit(bridge) if bridge_edit else bridge)
    if files:
        c = tmp_path / "usr/lib/hifi-bridge/btbridge/diag"
        c.mkdir(parents=True)
        (c / "collector.py").write_text("")
    (tmp_path / "etc/systemd/system/multi-user.target.wants").mkdir(parents=True)
    if enabled:
        os.symlink(f"/{UNITS}/hifi-btevents.service", tmp_path / "etc/systemd/system/multi-user.target.wants/hifi-btevents.service")
    (tmp_path / "etc/passwd").write_text(passwd or "root:x:0:0:root:/root:/bin/sh\nhifi-bridge:x:990:990::/var/lib/hifi-bridge:/bin/false\n"
                                         "hifi-btevents:x:992:993::/:/bin/false\n")
    (tmp_path / "etc/shadow").write_text("root:*:1::::::\nhifi-bridge:*:1::::::\nhifi-btevents:*:1::::::\n")
    (tmp_path / "etc/group").write_text(groups or "systemd-journal:x:190:hifi-btevents\nhifi-btlog:x:993:hifi-bridge\nhifi-bridge:x:990:\n")
    r = image_check.Report()
    image_check.check_btevents(r, str(tmp_path))
    return {c["id"]: c["status"] == "PASS" for c in r.checks}


def test_the_real_units_pass(tmp_path):
    res = build(tmp_path)
    assert res and all(res.values()), [k for k, v in res.items() if not v]


@pytest.mark.parametrize("edit,failing", [
    (lambda t: t.replace("CapabilityBoundingSet=CAP_NET_ADMIN", "CapabilityBoundingSet=CAP_NET_ADMIN CAP_NET_RAW"), "btevents.capabilities"),
    (lambda t: t.replace("AmbientCapabilities=CAP_NET_ADMIN\n", ""), "btevents.capabilities"),
    (lambda t: t.replace("RestrictAddressFamilies=AF_BLUETOOTH AF_UNIX", "RestrictAddressFamilies=AF_BLUETOOTH AF_UNIX AF_INET"), "btevents.no-network"),
    (lambda t: t.replace("IPAddressDeny=any\n", ""), "btevents.no-network"),
    (lambda t: t.replace("User=hifi-btevents", "User=root"), "btevents.not-root"),
    (lambda t: t.replace("NoNewPrivileges=yes", "NoNewPrivileges=no"), "btevents.not-root"),
    (lambda t: t.replace("SupplementaryGroups=systemd-journal\n", ""), "btevents.only-collector-reads-journal"),
])
def test_loosened_collector_unit_is_caught(tmp_path, edit, failing):
    res = build(tmp_path, collector_edit=edit)
    assert res[failing] is False


@pytest.mark.parametrize("edit,failing", [
    (lambda t: t.replace("RestrictAddressFamilies=AF_UNIX", "RestrictAddressFamilies=AF_UNIX AF_BLUETOOTH"), "btevents.bridge-has-no-bluetooth-socket"),
    (lambda t: t.replace("CapabilityBoundingSet=CAP_NET_BIND_SERVICE", "CapabilityBoundingSet=CAP_NET_BIND_SERVICE CAP_NET_ADMIN"),
     "btevents.bridge-has-no-bluetooth-socket"),
    (lambda t: t.replace("SupplementaryGroups=bluetooth audio pipewire hifi-btlog", "SupplementaryGroups=bluetooth audio pipewire hifi-btlog systemd-journal"),
     "btevents.only-collector-reads-journal"),
    (lambda t: t.replace(" hifi-btlog", ""), "btevents.bridge-reads-state"),
])
def test_a_bridge_unit_with_too_much_or_too_little_is_caught(tmp_path, edit, failing):
    assert build(tmp_path, bridge_edit=edit)[failing] is False


def test_every_key_of_the_collector_unit_is_in_the_section_systemd_reads_it_from():
    """The image check found StartLimit* under [Service] (systemd ignores it there). Keys of the unit must sit in their own section."""
    unit_keys = {"Description", "Documentation", "After", "Wants", "Requires", "StartLimitIntervalSec", "StartLimitBurst"}
    section, wrong = None, []
    for line in open(os.path.join(OVERLAY, "hifi-btevents.service")).read().splitlines():
        line = line.strip()
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
        elif line and not line.startswith("#") and "=" in line:
            key = line.split("=", 1)[0]
            if (key in unit_keys) != (section == "Unit"):
                wrong.append((section, key))
    assert wrong == [], wrong


def test_bridge_unit_in_the_repository_has_no_bluetooth_socket_or_caps():
    text = open(BRIDGE_UNIT).read()
    assert "AF_BLUETOOTH" not in text and "CAP_NET_ADMIN" not in text and "systemd-journal" not in text


def test_user_and_group_mistakes_are_caught(tmp_path):
    assert build(tmp_path / "a", groups="systemd-journal:x:190:hifi-btevents,hifi-bridge\nhifi-btlog:x:993:hifi-bridge\n")["btevents.groups"] is False
    assert build(tmp_path / "b", groups="systemd-journal:x:190:hifi-btevents\nhifi-btlog:x:993:\n")["btevents.groups"] is False
    assert build(tmp_path / "c", passwd="root:x:0:0::/:/bin/sh\nhifi-btevents:x:992:993::/:/bin/sh\n")["btevents.user"] is False
    assert build(tmp_path / "d", passwd="root:x:0:0::/:/bin/sh\n")["btevents.user"] is False


def test_missing_files_or_not_enabled_are_caught(tmp_path):
    assert build(tmp_path / "a", files=False)["btevents.unit-present"] is False
    assert build(tmp_path / "b", enabled=False)["btevents.enabled"] is False


def test_post_build_enables_the_collector_and_users_table_has_it():
    pb = open(os.path.join(ROOT, "os/br2-external/board/hifi-bridge/post-build.sh")).read()
    mk = open(os.path.join(ROOT, "os/br2-external/package/hifi-bridge/hifi-bridge.mk")).read()
    assert "hifi-netd.service hifi-btevents.service" in pb
    assert "hifi-btevents 992 hifi-btlog 993 * - /bin/false systemd-journal" in mk and "- - hifi-btlog 993" in mk
    assert "bluetooth,audio,pipewire,hifi-btlog" in mk
