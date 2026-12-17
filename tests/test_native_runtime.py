"""Vendor branch boundaries for the archive journal and release preflight."""

import unittest

from runtime_check import journal_mode, review_items


class NativeRuntimeTests(unittest.TestCase):
    def test_resolver_option_in_file_or_environment(self):
        from container_runtime import resolver_disables_aaaa

        self.assertTrue(resolver_disables_aaaa("nameserver 127.0.0.11\noptions ndots:0 no-aaaa", ""))
        self.assertTrue(resolver_disables_aaaa("", "rotate no-aaaa"))
        self.assertFalse(resolver_disables_aaaa("options rotate # no-aaaa\n; options no-aaaa", ""))

    def test_wal_fix_on_named_backports_and_later_releases(self):
        for version in [(3, 44, 5), (3, 45, 0), (3, 49, 1), (3, 50, 6), (3, 51, 2)]:
            with self.subTest(version=version):
                self.assertEqual(journal_mode(version), "delete")
        for version in [(3, 44, 6), (3, 50, 7), (3, 51, 3), (3, 54, 1), (3, 55, 0)]:
            with self.subTest(version=version):
                self.assertEqual(journal_mode(version), "wal")

    def test_review_flags_the_actual_dynamic_and_embedded_libraries_separately(self):
        versions = dict(
            python="3.13.18",
            python_tls="OpenSSL 3.5.10",
            cryptography_openssl="OpenSSL 4.0.4",
            ffmpeg="ffmpeg version 9.1",
        )
        self.assertEqual(review_items(versions), [])
        self.assertEqual(review_items(versions | {"python_tls": "OpenSSL 3.5.9"}), ["python_tls"])
        self.assertIn("python", review_items(versions | {"python": "3.13.18rc1"}))
        for name, value in dict(
            python="3.13.3",
            python_tls="OpenSSL 3.0.16",
            cryptography_openssl="OpenSSL 4.0.3",
            ffmpeg="unavailable",
        ).items():
            with self.subTest(name=name):
                self.assertEqual(review_items(versions | {name: value}), [name])
