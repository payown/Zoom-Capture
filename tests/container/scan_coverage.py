"""Fail qualification if the scanner loses sight of packages shipped in the image."""
import json
import re
import sys
from pathlib import Path


def package(name, version):
    return re.sub(r"[-_.]+", "-", name.lower()), version


def check_coverage(dpkg_status):
    evidence = Path("evidence")
    report = json.loads((evidence / "vulnerabilities.json").read_text())
    os_info = report["Metadata"]["OS"]
    if os_info["Family"] != "debian" or os_info["Name"].split(".")[0] != "13":
        raise ValueError(f"Unexpected image OS detection: {os_info}")
    debian = {package(name, version) for name, version, status in
              (line.split("\t") for line in dpkg_status.splitlines()) if status == "installed"}
    python = {package(*line.split("==")) for line in Path("requirements.txt").read_text().splitlines()
              if line.strip() and not line.startswith("#")}
    if not {"libc6", "libssl3t64", "dpkg"} <= {name for name, _ in debian}:
        raise ValueError("Incomplete installed Debian inventory")
    components = json.loads((evidence / "sbom.json").read_text())["components"]
    for expected, kind, purl in ((debian, "debian", "pkg:deb/debian/"), (python, "python-pkg", "pkg:pypi/")):
        # Trivy splits Debian versions into Epoch, Version and Release. Its ID retains the full dpkg version.
        packages = [p for result in report["Results"] if result["Type"] == kind for p in result.get("Packages", [])]
        if kind == "debian":
            scanned = {package(*p["ID"].rsplit("@", 1)) for p in packages}
        else:
            scanned = {package(p["Name"], p["Version"]) for p in packages}
        sbom = {package(p["name"], p["version"]) for p in components if p.get("purl", "").startswith(purl)}
        if expected - scanned or expected - sbom:
            raise ValueError(f"{kind} missing in scan: {sorted(expected - scanned)}, SBOM: {sorted(expected - sbom)}")
        print(f"Confirmed {len(expected)} {kind} package versions in scan and SBOM")


if __name__ == "__main__":
    check_coverage(Path(sys.argv[1]).read_text())
