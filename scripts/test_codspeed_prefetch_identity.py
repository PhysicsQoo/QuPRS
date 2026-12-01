"""Offline contracts for same-run immutable prefetch identity."""
import unittest
from scripts.codspeed_prefetch_identity import names, verify


class PrefetchIdentityTest(unittest.TestCase):
    def test_current_attempt(self):
        self.assertEqual(verify(*names("123", "3"), "123", "3"), "3")

    def test_prior_successful_attempt(self):
        self.assertEqual(verify(*names("123", "1"), "123", "3"), "1")

    def test_cross_run_rejected(self):
        with self.assertRaises(ValueError):
            verify(*names("123", "1"), "124", "3")

    def test_mixed_attempt_rejected(self):
        with self.assertRaises(ValueError):
            verify(names("123", "1")[0], names("123", "2")[1], "123", "3")

    def test_future_attempt_rejected(self):
        with self.assertRaises(ValueError):
            verify(*names("123", "4"), "123", "3")

    def test_invalid_and_missing_names_rejected(self):
        for cli in ("", "*", "quprs-codspeed-cli-linux-x64"):
            with self.subTest(cli=cli), self.assertRaises(ValueError):
                verify(cli, "", "123", "3")

    def test_invalid_run_identity_rejected(self):
        for value in ("", "0", "-1", "01", "1\n2"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                names(value, "1")
