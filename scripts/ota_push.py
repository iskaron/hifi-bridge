#!/usr/bin/env python3
"""Operator-side client for a software update through the device's EXISTING owner WebUI (docs/FIRST_FLASH_AND_OTA.de.md).

No new interface on the device and nothing installed there: it logs in like the owner's browser, over HTTPS verified against the
device CA. Every step that changes the device is its own command; nothing happens without being asked. Python stdlib only.

    ota_push.py --url https://hifi-bridge.local --ca device-ca.crt --password-file FILE status
    ota_push.py ... push BUNDLE.raucb [--sha256 HEX]     upload; the device verifies the signature (changes nothing that boots)
    ota_push.py ... install --expect-version V           write the verified bundle into the other slot
    ota_push.py ... restart --expect-version V           restart, wait, and check that the NEW version was confirmed healthy
    ota_push.py ... discard                              drop a verified bundle

The owner password is read from FILE (mode 0600, created by the owner) or typed at a prompt. It is never taken from the command line
or the environment and never printed. Exit: 0 ok, 1 refused or failed, 2 usage, 3 rolled back to the previous version.
"""
from __future__ import annotations

import argparse
import getpass
import hashlib
import http.client
import json
import os
import re
import ssl
import stat
import sys
import time
import urllib.parse

PAGE = "/settings/update"
BOUNDARY = "hifiBridgeOtaPush7f3a"


class Failed(Exception):
    pass


class NamedHTTPSConnection(http.client.HTTPSConnection):
    """Connect to an address, verify the certificate for ``server_name`` (when .local does not resolve on this computer)."""

    def __init__(self, host, port=None, server_name=None, **kw):
        super().__init__(host, port, **kw)
        self.server_name, self.tls_context = server_name, kw["context"]

    def connect(self):
        http.client.HTTPConnection.connect(self)
        self.sock = self.tls_context.wrap_socket(self.sock, server_hostname=self.server_name or self.host)


class Device:
    def __init__(self, url: str, ca: str | None, timeout: float = 30.0, server_name: str | None = None):
        self.server_name = server_name
        u = urllib.parse.urlsplit(url)
        local = u.hostname in ("127.0.0.1", "::1", "localhost")
        if u.scheme != "https" and not (u.scheme == "http" and local):
            raise Failed("use https:// (the password would otherwise cross the network in clear text)")
        self.tls = None
        if u.scheme == "https":
            if not ca:
                raise Failed("--ca is required: the device's CA certificate, checked against the fingerprint in hifi-status.txt")
            self.tls = ssl.create_default_context(cafile=ca)
        self.host, self.port, self.timeout = u.hostname, u.port, timeout
        self.cookies: dict[str, str] = {}

    def request(self, method: str, path: str, body=None, headers: dict | None = None, length: int | None = None):
        conn = (NamedHTTPSConnection(self.host, self.port, self.server_name, timeout=self.timeout, context=self.tls) if self.tls
                else http.client.HTTPConnection(self.host, self.port, timeout=self.timeout))
        try:
            h = dict(headers or {})
            if self.cookies:
                h["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
            if length is not None:
                h["Content-Length"] = str(length)
            conn.request(method, path, body=body, headers=h)
            r = conn.getresponse()
            data = r.read(2 << 20).decode("utf-8", "replace")
            for name, value in r.getheaders():
                if name.lower() == "set-cookie":
                    k, _, v = value.split(";", 1)[0].partition("=")
                    self.cookies[k] = v
            return r.status, data, r.getheader("Location")
        finally:
            conn.close()

    def message(self) -> str:
        """The WebUI's one-time message of the last action (why something was refused)."""
        return urllib.parse.unquote(self.cookies.pop("bab_flash", ""))[2:]

    def login(self, password: str) -> None:
        status, _, where = self.request("POST", "/login", urllib.parse.urlencode({"password": password}),
                                        {"Content-Type": "application/x-www-form-urlencoded"})
        if status != 303 or where != "/":
            raise Failed(f"login refused: {self.message() or status}")
        self.message()

    def json(self, path: str) -> dict:
        status, data, _ = self.request("GET", path)
        if status != 200:
            raise Failed(f"{path}: HTTP {status} (not logged in, or the setup is not finished)")
        return json.loads(data)

    def update(self) -> dict:
        u = self.json("/api/update")
        if not u.get("managed"):
            raise Failed("this device has no update service")
        if "version" not in u:
            raise Failed("the device's software is too old for this client: use the web page")
        return u

    def csrf(self) -> str:
        status, data, _ = self.request("GET", PAGE)
        m = re.search(r'name="csrf" value="([^"]+)"', data)
        if status != 200 or not m:
            raise Failed(f"cannot read the update page (HTTP {status}; is the setup finished?)")
        return m.group(1)

    def action(self, name: str) -> None:
        self.request("POST", f"{PAGE}/{name}", urllib.parse.urlencode({"csrf": self.csrf()}),
                     {"Content-Type": "application/x-www-form-urlencoded"})

    def upload(self, path: str) -> str:
        token = self.csrf()
        name = re.sub(r"[^A-Za-z0-9._+~-]", "_", os.path.basename(path))
        head = (f'--{BOUNDARY}\r\nContent-Disposition: form-data; name="bundle"; filename="{name}"\r\n'
                f'Content-Type: application/octet-stream\r\n\r\n').encode()
        tail = f"\r\n--{BOUNDARY}--\r\n".encode()

        def body():
            yield head
            with open(path, "rb") as fh:
                yield from iter(lambda: fh.read(1 << 18), b"")
            yield tail

        status, data, _ = self.request("POST", f"{PAGE}/upload?csrf={urllib.parse.quote(token)}", body(),
                                       {"Content-Type": f"multipart/form-data; boundary={BOUNDARY}", "X-Requested-With": "XMLHttpRequest"},
                                       len(head) + os.path.getsize(path) + len(tail))
        msg = self.message()
        if status != 200 or '"ok": true' not in data:
            raise Failed(f"upload refused: {msg or status}")
        return msg


def read_password(path: str | None) -> str:
    if path is None:
        if not sys.stdin.isatty():
            raise Failed("no terminal: give --password-file (mode 0600)")
        return getpass.getpass("Owner password of the device: ")
    if stat.S_IMODE(os.stat(path).st_mode) & 0o077:
        raise Failed(f"{path} is readable by others: chmod 600 it first")
    with open(path, encoding="utf-8") as fh:
        return fh.readline().rstrip("\r\n")


def wait_for(fn, timeout: float, interval: float):
    end = time.monotonic() + timeout
    while True:
        try:
            r = fn()
        except (OSError, http.client.HTTPException, ValueError, Failed):
            r = None                                          # restarting
        if r is not None or time.monotonic() >= end:
            return r
        time.sleep(interval)


def run(a, out=print) -> int:
    dev = Device(a.url, a.ca, server_name=a.server_name)
    password = read_password(a.password_file)
    dev.login(password)
    u = dev.update()
    if a.cmd == "status":
        s = dev.json("/api/status")
        out(f"version {u['version']} · update phase {u['phase']} · verified bundle {u['staged_version'] or '-'} · "
            f"last result {u['result'] or '-'} · attention: {', '.join(s.get('degraded') or []) or 'none'}")
        return 0
    if a.cmd == "discard":
        dev.action("discard")
        msg = dev.message()
        if dev.update()["phase"] != "idle":
            raise Failed(f"not discarded: {msg}")
        out("discarded")
        return 0
    if a.cmd == "push":
        if a.sha256:
            h = hashlib.sha256()
            with open(a.bundle, "rb") as fh:
                for block in iter(lambda: fh.read(1 << 20), b""):
                    h.update(block)
            if h.hexdigest() != a.sha256.lower():
                raise Failed("the file does not have the given SHA-256: not uploaded")
        dev.upload(a.bundle)
        u = dev.update()
        if u["phase"] != "staged":
            raise Failed(f"the device did not accept the bundle (phase {u['phase']}, error {u.get('error')})")
        out(f"verified by the device: version {u['staged_version']} (running: {u['version']}). Nothing is installed yet.")
        return 0
    if a.cmd == "install":
        if u["phase"] != "staged" or u["staged_version"] != a.expect_version:
            raise Failed(f"no verified bundle of version {a.expect_version} (phase {u['phase']}, bundle {u['staged_version']})")
        dev.action("install")
        msg = dev.message()

        def ended():
            v = dev.update()
            return None if v["phase"] == "installing" else v
        v = wait_for(ended, a.timeout, a.interval)
        if v is None or v["phase"] != "installed":
            why = f"error {v['error']}, details on the update page" if v and v.get("error") else "timeout" if v is None else msg
            raise Failed(f"installation did not finish: {why}")
        out(f"installed into the other slot. The device runs {v['version']} until it restarts "
            f"(a power cycle also starts the new version).")
        return 0
    # restart
    if u["phase"] not in ("installed", "switching"):
        raise Failed(f"nothing is waiting for a restart (phase {u['phase']})")
    dev.action("reboot")
    msg = dev.message()
    if dev.update()["phase"] in ("installed", "switching"):
        raise Failed(f"the device did not accept the restart: {msg}")
    out("restarting ... (up to several minutes; a failed health check rolls back by itself)")

    def confirmed():
        d = Device(a.url, a.ca, timeout=10, server_name=a.server_name)
        d.login(password)
        v = d.update()
        return v if v["phase"] == "idle" else None
    v = wait_for(confirmed, a.timeout, a.interval)
    if v is None:
        raise Failed("the device was not confirmed in time: check it on its web page; do not cut power for 10 minutes")
    if v["version"] == a.expect_version and v["result"] in ("updated", "switched"):
        out(f"OK: version {v['version']} is running and passed its health check.")
        return 0
    out(f"NOT updated: the device runs {v['version']} (result: {v['result']}).")
    return 3


def main(argv=None, out=print) -> int:
    ap = argparse.ArgumentParser(description="Update a Hi-Fi Bridge through its owner web page.")
    ap.add_argument("--url", required=True)
    ap.add_argument("--ca", help="the device CA certificate (PEM), verified against the fingerprint in hifi-status.txt")
    ap.add_argument("--server-name", help="certificate name to verify when --url is an IP address, e.g. hifi-bridge.local")
    ap.add_argument("--password-file")
    ap.add_argument("--timeout", type=float, default=900.0)
    ap.add_argument("--interval", type=float, default=5.0)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status")
    p = sub.add_parser("push"); p.add_argument("bundle"); p.add_argument("--sha256")
    p = sub.add_parser("install"); p.add_argument("--expect-version", required=True)
    p = sub.add_parser("restart"); p.add_argument("--expect-version", required=True)
    sub.add_parser("discard")
    a = ap.parse_args(argv)
    try:
        return run(a, out)
    except (Failed, OSError, ssl.SSLError, http.client.HTTPException, ValueError) as e:
        print(f"ota_push: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
