"""Confirm three production regression tests detect deliberately weakened in-memory test doubles."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT)]


def main():
    controls = (
        (
            "scoped ownership",
            "archive_store.ArchiveStore._identity_key",
            "0" * 64,
            "test_archive.ArchiveTests.test_distinct_scoped_ids_and_segments_with_equal_size",
            "1 != 3",
        ),
        (
            "audio validation",
            "file_manager.FileManager.validate_m4a",
            True,
            "test_archive_integrity.IntegrityTests.test_decoder_checks_the_second_audio_track",
            "FileValidationError not raised",
        ),
        (
            "durable catch-up",
            "discovery_state.DiscoveryState.gap_ranges",
            [],
            "test_discovery_round2.DiscoveryChecks.test_failed_oldest_sweep_day_retries_after_horizon",
            "0 != 1",
        ),
    )
    for name, method, replacement, test, message in controls:
        suite = unittest.defaultTestLoader.loadTestsFromName(test)
        result = unittest.TestResult()
        with patch(method, return_value=replacement):
            suite.run(result)
        if (
            result.testsRun != 1
            or result.errors
            or result.skipped
            or len(result.failures) != 1
            or message not in result.failures[0][1]
        ):
            raise SystemExit(
                f"{name}: the positive regression did not detect the weakened control as expected."
            )
        print(f"{name}: positive regression failed at the expected assertion.")


if __name__ == "__main__":
    main()
