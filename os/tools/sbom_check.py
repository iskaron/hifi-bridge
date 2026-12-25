#!/usr/bin/env python3
"""Structural check of the CycloneDX SBOM that Buildroot produced for a build and its coverage of legal-info/manifest.csv (stdlib only).

    sbom_check.py --sbom sbom.cdx.json --manifest legal-info/manifest.csv [--project NAME --version V] [--report FILE]

Passes (exit 0) if: valid JSON; bomFormat CycloneDX, specVersion 1.x; metadata.component present (with NAME/V if given); components non-empty, each with a
unique bom-ref and a name; every dependency reference (ref and dependsOn) names a known component; and EVERY package row of manifest.csv
(PACKAGE, VERSION) is a component of the SBOM with that name and version. It does not validate against the CycloneDX JSON schema (no schema file is
available offline) and does not judge the licence or vulnerability data inside. Prints counts; exit 1 with the reasons otherwise."""
import argparse
import csv
import json
import sys


def check(sbom, rows, project=None, version=None):
    problems = []
    if not isinstance(sbom, dict):
        return ["the SBOM is not a JSON object"], {}
    if sbom.get("bomFormat") != "CycloneDX":
        problems.append(f"bomFormat is {sbom.get('bomFormat')!r}, not CycloneDX")
    if not str(sbom.get("specVersion", "")).startswith("1."):
        problems.append(f"specVersion is {sbom.get('specVersion')!r}")
    mc = (sbom.get("metadata") or {}).get("component")
    if not isinstance(mc, dict) or not mc.get("name"):
        problems.append("metadata.component is missing")
        mc = {}
    else:
        if project and mc.get("name") != project:
            problems.append(f"metadata.component.name is {mc.get('name')!r}, expected {project!r}")
        if version and mc.get("version") != version:
            problems.append(f"metadata.component.version is {mc.get('version')!r}, expected {version!r}")
    comps = sbom.get("components")
    if not isinstance(comps, list) or not comps:
        return problems + ["components is empty or missing"], {}
    refs = {mc.get("bom-ref")} if mc.get("bom-ref") else set()
    seen = set()
    for c in comps:
        # version is optional in CycloneDX and Buildroot omits it for virtual/skeleton components; manifest.csv packages are matched by name AND version
        if not isinstance(c, dict) or not c.get("name") or not c.get("bom-ref"):
            problems.append(f"component without name/bom-ref: {str(c)[:80]}")
            continue
        if c["bom-ref"] in seen:
            problems.append(f"duplicate bom-ref {c['bom-ref']}")
        seen.add(c["bom-ref"])
    refs |= seen
    for d in sbom.get("dependencies") or []:
        for r in [d.get("ref")] + list(d.get("dependsOn") or []):
            if r not in refs:
                problems.append(f"dependency refers to unknown component {r!r}")
    have = {(c.get("name"), c.get("version")) for c in comps if isinstance(c, dict)}
    missing = [(r["PACKAGE"], r["VERSION"]) for r in rows if (r["PACKAGE"], r["VERSION"]) not in have]
    if missing:
        problems.append(f"{len(missing)} of {len(rows)} manifest.csv packages are not in the SBOM: {missing[:8]}")
    return problems, {"components": len(comps), "manifest_packages": len(rows), "manifest_packages_in_sbom": len(rows) - len(missing),
                      "specVersion": sbom.get("specVersion"), "metadata_component": f"{mc.get('name')} {mc.get('version')}"}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    for k in ("sbom", "manifest"):
        ap.add_argument("--" + k, required=True)
    for k in ("project", "version", "report"):
        ap.add_argument("--" + k)
    a = ap.parse_args(argv)
    try:
        with open(a.sbom) as f:
            sbom = json.load(f)
        with open(a.manifest, newline="", errors="replace") as f:
            rows = list(csv.DictReader(f))
    except (OSError, ValueError) as e:
        print(f"sbom_check: {e}", file=sys.stderr)
        return 1
    if not rows or "PACKAGE" not in rows[0] or "VERSION" not in rows[0]:
        print("sbom_check: manifest.csv has no PACKAGE/VERSION rows", file=sys.stderr)
        return 1
    problems, info = check(sbom, rows, a.project, a.version)
    for p in problems[:40]:
        print("sbom_check: " + p, file=sys.stderr)
    if problems:
        return 1
    print(f"sbom_check: CycloneDX {info['specVersion']}, {info['components']} components, all {info['manifest_packages']} manifest.csv packages covered "
          f"({info['metadata_component']})")
    if a.report:
        with open(a.report, "x") as f:
            json.dump(info, f, indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
