"""Synthetic evidence contract tests: never treated as measured solver results."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from scripts.check_codspeed_fairness import CASES, SOLVERS, verify_api

SHA = "a" * 40


class FairnessEvidenceTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)
        self.rows = [
            dict(case_id=c, solver=s, backend="python", fairness_pilot=True,
                 solver_invoked=True, timeout_seconds=30,
                 scope="solver_inclusive_end_to_end_simulation",
                 requested_gpmc_digits=30, requested_rr_tolerance=1e-10,
                 requested_distance_tolerance=1e-8, requested_phase_tolerance=1e-8,
                 method="hybrid" if v=="positive" else "wmc_only",
                 source_sha256=["a"*64,"b"*64], strategy="proportional",
                 reverse=False, rawmocs_version="0.5.1", rawmocs_revision="fixture",
                 classification="EXPECTED_VERDICT",
                 verdict="equivalent" if v=="positive" else v)
            for c,v in CASES.items() for s in SOLVERS]
        prefix = "benchmarks/codspeed/test_rawmocs_matrix.py::test_rawmocs_solver_inclusive_matrix"
        self.measurements = [{"uri":f"{prefix}[{c}-{s}-python-fair-v1]"}
                             for c in CASES for s in SOLVERS]

    def write(self):
        raw = json.dumps({"benchmarks":self.measurements}).encode()
        (self.path/"solver-cpu.json").write_bytes(raw)
        (self.path/"manifest.json").write_text(json.dumps(dict(
            sha=SHA, fixture_revision_sha=SHA, family="solver-cpu", instrument="simulation",
            measurement_status="uploaded_by_codspeed_action",
            measurement_sha256=hashlib.sha256(raw).hexdigest())))
        (self.path/"rawmocs-matrix.jsonl").write_text(
            "\n".join(json.dumps(row) for row in self.rows))

    def test_complete_fixture(self):
        self.write()
        self.assertEqual(len(verify_api(self.path,SHA,"python")[0]),12)

    def test_missing_solver_rejected(self):
        self.rows.pop()
        self.write()
        with self.assertRaises(AssertionError):
            verify_api(self.path,SHA,"python")

    def test_timeout_rejected(self):
        self.rows[0]["verdict"]="Timeout"
        self.write()
        with self.assertRaises(AssertionError):
            verify_api(self.path,SHA,"python")

    def test_measurement_identity_rejected(self):
        self.measurements[0]["uri"]="unrelated"
        self.write()
        with self.assertRaises(AssertionError):
            verify_api(self.path,SHA,"python")

    def test_source_drift_rejected(self):
        self.rows[1]["source_sha256"]=["c"*64,"b"*64]
        self.write()
        with self.assertRaises(AssertionError):
            verify_api(self.path,SHA,"python")

    def test_precision_limit_not_EQ(self):
        row=next(r for r in self.rows if r["case_id"]=="vqe4" and r["solver"]=="ganak")
        row.update(classification="EXTERNAL_GANAK_PRINT_LIMITATION",
                   verdict="not_equivalent", printed_verdict="unknown",
                   precision_reason="ganak_point_estimate_resolution_limited",
                   print_resolution_distance=1e-7)
        self.write()
        verified,_=verify_api(self.path,SHA,"python")
        self.assertEqual(verified["vqe4","ganak"]["verdict"],"not_equivalent")
        row["print_resolution_distance"]=1e-9
        self.write()
        with self.assertRaises(AssertionError):
            verify_api(self.path,SHA,"python")

    def test_wrong_head_rejected(self):
        self.write()
        with self.assertRaises(AssertionError):
            verify_api(self.path,"b"*40,"python")
