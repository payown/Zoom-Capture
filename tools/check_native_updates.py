"""Compare official upstream release and advisory records with the last native review.

Run with standard Python 3. Exit nonzero on a change or an incomplete lookup.
After inspecting a change, record the disposition before updating its reviewed
value below. These are review markers, not image pins or evidence of a patch.
"""

import hashlib
import json
import re
import sys
from datetime import date
from urllib.request import Request, urlopen


def versions_matching(pattern, document):
    values = re.findall(pattern, document, re.MULTILINE)
    if not values:
        raise ValueError("release data missing")
    return max(values, key=lambda value: tuple(int(part) for part in value.split(".")))


def advisory_date(document):
    dates = re.findall(r'/secadv/(\d{4})(\d{2})(\d{2})\.txt\b', document)
    if not dates:
        raise ValueError("dated advisory links missing")
    return max(date(int(year), int(month), int(day)) for year, month, day in dates).isoformat()


def expat_version(document):
    release = json.loads(document)
    tag = re.fullmatch(r"R_(\d+)_(\d+)_(\d+)", release["tag_name"])
    if not tag or release["draft"] or release["prerelease"]:
        raise ValueError("stable Expat release tag missing")
    return ".".join(tag.groups())


def advisory_ids(document):
    # Hash only the sorted vendor CVE identifiers. Page formatting can change freely.
    ids = sorted(set(re.findall(r"\bCVE-\d{4}-\d{4,}\b", document)))
    if not ids:
        raise ValueError("advisory identifiers missing")
    digest = hashlib.sha256("\n".join(ids).encode("ascii")).hexdigest()
    return f"{len(ids)} CVEs, sha256 {digest}"


def fetch(url):
    request = Request(url, headers={"User-Agent": "Zoom-Capture-native-review"})
    with urlopen(request, timeout=25) as response:
        return response.read().decode("utf-8")


def main():
    # Security pages can be revised under an existing CVE. Continue to review
    # the actual vendor descriptions and branch fixes in SECURITY-MAINTENANCE.md.
    checks = [
        ("OpenSSL advisory", "https://openssl-library.org/news/timeline/", advisory_date, "2026-12-01"),
        ("OpenSSL 3.5 release", "https://openssl-library.org/source/",
         lambda doc: versions_matching(r"openssl-(3\.5\.\d+)\.tar\.gz\b", doc), "3.5.10"),
        ("OpenSSL 4.0 release", "https://openssl-library.org/source/",
         lambda doc: versions_matching(r"openssl-(4\.0\.\d+)\.tar\.gz\b", doc), "4.0.4"),
        ("FFmpeg release", "https://ffmpeg.org/download.html",
         lambda doc: versions_matching(r"/releases/ffmpeg-(\d+\.\d+(?:\.\d+)?)\.tar\.xz\b", doc), "9.1"),
        ("FFmpeg 9.1 release", "https://ffmpeg.org/download.html",
         lambda doc: versions_matching(r"/releases/ffmpeg-(9\.1(?:\.\d+)?)\.tar\.xz\b", doc), "9.1"),
        ("SQLite amalgamation", "https://sqlite.org/download.html",
         lambda doc: versions_matching(r"^PRODUCT,([\d.]+),\d{4}/sqlite-amalgamation-\d+\.zip,", doc),
         "3.54.1"),
        ("SQLite 3.54 release", "https://sqlite.org/chronology.html",
         lambda doc: versions_matching(r"\b(3\.54\.\d+(?:\.\d+)?)\b", doc), "3.54.1"),
        ("Expat release (CPython embeds 2.9.0)", "https://api.github.com/repos/libexpat/libexpat/releases/latest",
         expat_version, "2.11.0"),
        ("FFmpeg advisory index", "https://ffmpeg.org/security.html", advisory_ids,
         "518 CVEs, sha256 bb7e0d4408f24dbb8d86f820fa6914be9ea79ebe9b40ec8cbbc93d74bf35b8e7"),
        ("SQLite advisory index", "https://sqlite.org/cves.html", advisory_ids,
         "65 CVEs, sha256 9e52dfac615d8e519ede465e3aa761b1b6e5953af67636e2c4d4b5b4bc111c95"),
    ]
    documents = {}
    failed = False
    for label, url, extract, reviewed in checks:
        try:
            if url not in documents:
                documents[url] = fetch(url)
            current = extract(documents[url])
        except (OSError, ValueError, KeyError, TypeError) as error:
            print(f"INCOMPLETE {label} ({type(error).__name__}). Inspect {url} and retry.")
            failed = True
            continue
        if current != reviewed:
            print(f"REVIEW {label}. Previously {reviewed}, now {current}. Inspect {url}")
            failed = True
        else:
            print(f"Reviewed {label} = {current} ({url})")
    return int(failed)


if __name__ == "__main__":
    sys.exit(main())
