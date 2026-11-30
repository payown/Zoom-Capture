"""Check public PyPI release metadata and OSV publication dates, without installing packages."""
import concurrent.futures
import contextlib
import io
import json
import tempfile
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from dependency_history import dependency_inventory

EVIDENCE = Path(__file__).resolve().parents[1] / "evidence"
CUTOFF = "2026-12-01T08:00:00"  # Midnight following November 30 in Los Angeles.


def get_json(url):
    request = urllib.request.Request(url, headers={"User-Agent": "Zoom-Capture-public-dependency-audit/1"})
    with urllib.request.urlopen(request, timeout=12) as response:
        return json.load(response)


def read_pins(path):
    return sorted(line.strip() for line in path.read_text().splitlines() if "==" in line)


def get_release(pin):
    package, version = pin.split("==")
    url = f"https://pypi.org/pypi/{package}/{version}/json"
    try:
        content = get_json(url)
        records = []
        for item in content["vulnerabilities"]:
            if not item.get("withdrawn"):
                records.append({k: item.get(k) for k in ("id", "aliases", "fixed_in", "link")})
        return {"source": url, "records": records}
    except Exception as exc:
        return {"source": url, "error": type(exc).__name__}


def osv_metadata(identifier):
    try:
        record = get_json("https://api.osv.dev/v1/vulns/" + identifier)
        return {"published": record["published"], "withdrawn": record.get("withdrawn"),
                "aliases": record.get("aliases", [])}
    except Exception as exc:
        return {"error": type(exc).__name__}


def collapse(records, info):
    result = []
    unverified_dates = []
    later = []
    for record in records:
        meta = info[record["id"]]
        if meta.get("withdrawn"):
            continue
        if "error" in meta:
            unverified_dates.append(record["id"])
            continue
        if meta["published"][:19] >= CUTOFF:
            later.append(record["id"])
            continue
        identifiers = {record["id"], *(record["aliases"] or []), *meta["aliases"]}
        fixes = set(record["fixed_in"] or [])
        merged = []
        for existing, versions in result:
            if existing & identifiers:
                identifiers.update(existing)
                fixes.update(versions)
            else:
                merged.append((existing, versions))
        result = [*merged, (identifiers, fixes)]
    return {"advisories": [{"identifiers": sorted(ids), "fixed_in": sorted(fixes)}
                            for ids, fixes in result], "unverified_dates": unverified_dates,
            "later_records": later}


def main():
    with tempfile.TemporaryDirectory() as temporary:
        host_pins = Path(temporary) / "host.txt"
        with contextlib.redirect_stdout(io.StringIO()):
            dependency_inventory(host_pins)
        host = read_pins(host_pins)
    fresh = read_pins(EVIDENCE / "fresh-environment.txt")
    pins = sorted(set(host + fresh))
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        releases = dict(zip(pins, pool.map(get_release, pins)))
        if all("error" in release for release in releases.values()):
            print(f"No PyPI metadata available for {len(pins)} public pins")
            return 2
        ids = sorted({r["id"] for item in releases.values() for r in item.get("records", [])})
        info = dict(zip(ids, pool.map(osv_metadata, ids)))
    for release in releases.values():
        if "records" in release:
            release.update(collapse(release.pop("records"), info))
    environments = {}
    for name, install in (("host", host), ("fresh", fresh)):
        matched = {pin: len(releases[pin].get("advisories", [])) for pin in install}
        environments[name] = {"pins": install, "packages": len(install),
                              "metadata_failures": [p for p in install if "error" in releases[p]],
                              "unverified_dates": sum(len(releases[p].get("unverified_dates", [])) for p in install),
                              "affected_packages": sum(bool(n) for n in matched.values()),
                              "package_advisory_matches": sum(matched.values())}
    output = {"effective_audit_date": "2026-11-30 America/Los_Angeles",
              "observed_utc": datetime.now(timezone.utc).isoformat(),
              "method": "Version-level PyPI records excluding withdrawn and OSV publications after audit day. Alias-linked records combined per package. Affected-version matches do not establish application reachability.",
              "environments": environments, "releases": releases}
    (EVIDENCE / "dependency-advisories.json").write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({name: {k: v for k, v in values.items() if k != "pins"}
                      for name, values in environments.items()}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
