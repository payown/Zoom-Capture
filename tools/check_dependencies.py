"""Read-only release advisory check for exact public Python package pins."""
import concurrent.futures
import json
import re
import sys
import urllib.request
from pathlib import Path

PINS = Path(__file__).resolve().parents[1] / "requirements.txt"


def check(pin):
    match = re.fullmatch(r"([A-Za-z0-9._-]+)==([A-Za-z0-9.]+)", pin)
    if not match:
        raise ValueError("Expected an exact public package version.")
    package, version = match.groups()
    url = f"https://pypi.org/pypi/{package}/{version}/json"
    with urllib.request.urlopen(url, timeout=20) as response:
        release = json.load(response)
    return pin, sorted(v["id"] for v in release["vulnerabilities"] if not v.get("withdrawn"))


if __name__ == "__main__":
    pins = [p for p in PINS.read_text().splitlines() if p and not p.startswith("#")]
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as threads:
        results = dict(threads.map(check, pins))
    for pin, matches in sorted(results.items()):
        print(pin, ", ".join(matches) or "clear")
    print(f"{len(results)} exact releases checked")
    sys.exit(int(any(results.values())))
