"""Synthetic evidence contract tests: never treated as measured solver results."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from scripts.check_codspeed_fairness import CASES, PAIRS, verify_api

SHA = "a" * 40


class FairnessEvidenceTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)
        pin=json.loads((Path(__file__).resolve().parent/"web/rawmocs-release.json").read_text())
        name=f"rawmocs-{pin['version']}-cp312-cp312-manylinux_2_28_x86_64.whl"
        self.wheel_sha=pin["assets"][name]["sha256"]
        self.receipt=dict(sha=SHA,version=pin["version"],revision=pin["revision"],name=name,
                          wheel_sha256=self.wheel_sha,native_sha256="a"*64,distribution="official-wheel")
        self.rows = [
            dict(case_id=c, solver=s, backend="python", fairness_pilot=True,
                 solver_invoked=True, timeout_seconds=30,
                 scope="solver_inclusive_end_to_end_simulation",
                 requested_gpmc_digits=30, requested_rr_tolerance=1e-10,
                 requested_distance_tolerance=1e-8, requested_phase_tolerance=1e-8,
                 method="hybrid" if CASES[c]=="positive" else "wmc_only",
                 source_sha256=["a"*64,"b"*64], strategy="proportional",
                 reverse=False, rawmocs_version=pin["version"], rawmocs_revision=pin["revision"],
                 rawmocs_wheel_sha256=self.wheel_sha if s=="rawmocs" else None,
                 classification="EXPECTED_VERDICT", completed_solve_sample=True,
                 scheduling_elapsed_us=1000000,
                 verdict="equivalent" if CASES[c]=="positive" else CASES[c])
            for c,s in sorted(PAIRS)]
        prefix = "benchmarks/codspeed/test_rawmocs_matrix.py::test_rawmocs_solver_inclusive_matrix"
        self.measurements = [{"uri":f"{prefix}[{c}-{s}-python-" +
                              ("fair-v3-wheel]" if s=="rawmocs" else "fair-v2]")}
                             for c,s in sorted(PAIRS)]

    def write(self):
        (self.path/"rawmocs-wheel-receipt.json").write_text(json.dumps(self.receipt))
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
        self.assertEqual(len(verify_api(self.path,SHA,"python")[0]),10)

    def test_missing_solver_rejected(self):
        self.rows.pop()
        self.write()
        with self.assertRaises(AssertionError):
            verify_api(self.path,SHA,"python")

    def test_unclassified_timeout_rejected(self):
        self.rows[0]["verdict"]="Timeout"
        self.write()
        with self.assertRaises(AssertionError):
            verify_api(self.path,SHA,"python")

    def test_explicit_resource_and_unknown_outcomes(self):
        for verdict, classification, invoked in (
            ("Timeout", "RESOURCE_LIMITED", True),
            ("MemoryOut", "RESOURCE_LIMITED", None),
            ("Timeout", "RESOURCE_LIMITED", False),
            ("unknown", "INCONCLUSIVE", True),
        ):
            self.rows[0].update(verdict=verdict, classification=classification,
                                completed_solve_sample=False, solver_invoked=invoked)
            self.write()
            self.assertEqual(len(verify_api(self.path,SHA,"python")[0]),10)
        self.rows[0]["completed_solve_sample"]=True
        self.write()
        with self.assertRaises(AssertionError):
            verify_api(self.path,SHA,"python")

    def test_decisive_without_solver_invocation_rejected(self):
        self.rows[0]["solver_invoked"]=False
        self.write()
        with self.assertRaises(AssertionError):
            verify_api(self.path,SHA,"python")

    def test_wrong_decisive_and_execution_error_still_rejected(self):
        row = next(r for r in self.rows if r["case_id"]=="vqe4")
        for verdict in ("not_equivalent", "solver_error", "WMC output format error"):
            row.update(verdict=verdict, classification="RESOURCE_LIMITED", completed_solve_sample=False)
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

    def test_unrequested_ganak_hybrid_rejected(self):
        row = dict(next(r for r in self.rows if r["case_id"]=="grover2" and r["solver"]=="gpmc"))
        row["solver"] = "ganak"
        self.rows.append(row)
        self.write()
        with self.assertRaises(AssertionError):
            verify_api(self.path,SHA,"python")

    def test_wrong_official_wheel_rejected(self):
        self.receipt["wheel_sha256"]="0"*64
        self.write()
        with self.assertRaises(AssertionError):
            verify_api(self.path,SHA,"python")

    def test_wrong_head_rejected(self):
        self.write()
        with self.assertRaises(AssertionError):
            verify_api(self.path,"b"*40,"python")
