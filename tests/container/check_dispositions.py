"""Report newly observed advisory IDs that need a human disposition."""

import argparse
import json
import re
from pathlib import Path


def observed_advisories(report):
    data = json.loads(report.read_bytes())
    if not isinstance(data.get("Results"), list) or not data["Results"]:
        raise ValueError("Expected a complete Trivy JSON report with Results")
    identifiers = set()
    for target in data["Results"]:
        for finding in target.get("Vulnerabilities", []):
            identifier = finding["VulnerabilityID"]
            if not isinstance(identifier, str) or not identifier.strip():
                raise ValueError("A vulnerability row lacks an advisory identifier")
            identifiers.add(identifier)
    return identifiers


def reviewed_advisories(matrix):
    reviewed = set()
    for line in matrix.read_text(encoding="utf-8").splitlines():
        # Only an advisory link in the first cell of a decision row counts.
        # Citations in prose and patch links in later cells cannot clear a gate.
        row = re.match(r"^\s*\|\s*\[([^\[\]\s]+)\]\(https?://[^\s|]+\)\s*\|", line)
        if row and "**Removed.**" not in line:
            reviewed.add(row[1])
    if not reviewed:
        raise ValueError("No current advisory decision rows found in the matrix")
    return reviewed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path, help="Unfiltered Trivy JSON report")
    parser.add_argument("matrix", type=Path, help="Markdown disposition matrix")
    args = parser.parse_args()
    observed = observed_advisories(args.report)
    missing = sorted(observed - reviewed_advisories(args.matrix))
    if missing:
        print("Advisories requiring review:", ", ".join(missing))
        return 1
    print(f"Found current disposition rows for all {len(observed)} observed advisory IDs.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
