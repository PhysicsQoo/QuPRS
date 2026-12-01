"""Explicit candidate source identity: qualification is not promotion."""
import hashlib
import tempfile
import unittest
from pathlib import Path

from benchmarks.codspeed.suite_compat import (
    candidate_source_hashes, load_catalog, SuiteCompatibilityError,
)


def blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()


class CuratedSourceIdentityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "benchmarks").mkdir()
        self.left, self.right = b"left fixture", b"right fixture"
        (self.root / "benchmarks/l.qasm").write_bytes(self.left)
        (self.root / "benchmarks/r.qasm").write_bytes(self.right)
        self.case = dict(id="fixture", pair_paths=["benchmarks/r.qasm", "benchmarks/l.qasm"],
                         pair_git_blob_sha1=[blob(self.right), blob(self.left)])
        self.suite = {"candidates": [self.case]}

    def test_pair_order_and_sha256(self):
        self.assertEqual(candidate_source_hashes(self.suite, self.root)["fixture"],
                         [hashlib.sha256(self.right).hexdigest(), hashlib.sha256(self.left).hexdigest()])

    def test_drift(self):
        (self.root / "benchmarks/l.qasm").write_bytes(b"modified")
        with self.assertRaises(SuiteCompatibilityError):
            candidate_source_hashes(self.suite, self.root)

    def test_missing_pin(self):
        self.case.pop("pair_git_blob_sha1")
        with self.assertRaises(SuiteCompatibilityError):
            candidate_source_hashes(self.suite, self.root)

    def test_duplicate_case(self):
        self.suite["candidates"].append(self.case.copy())
        with self.assertRaises(SuiteCompatibilityError):
            candidate_source_hashes(self.suite, self.root)

    def test_escape(self):
        outside = self.root / "outside.qasm"
        outside.write_bytes(self.left)
        self.case["pair_paths"][1] = "benchmarks/../outside.qasm"
        with self.assertRaises(SuiteCompatibilityError):
            candidate_source_hashes(self.suite, self.root)

    def test_registered_candidate_not_promoted(self):
        suite = next(s for s in load_catalog()["suites"]
                     if s["suite_id"] == "quprs-curated-e2e-simulation-v1")
        self.assertEqual(suite["state"], "candidate-not-promoted")
        self.assertEqual(len(suite["candidates"]), 14)
        self.assertTrue(all(c["evidence"] == "QUALIFICATION_REQUIRED" for c in suite["candidates"]))
        self.assertEqual(suite["primary_solvers"], ["gpmc", "rawmocs"])
        self.assertEqual(suite["reference_controls"], ["t1_neq", "hh1_eq"])
