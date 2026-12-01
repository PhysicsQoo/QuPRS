"""Offline qualification policy contracts (synthetic observations only)."""
import unittest
from benchmarks.codspeed.curated_qualification import qualify


class QualificationTest(unittest.TestCase):
    def setUp(self):
        self.case = dict(id="fixture", method="hybrid", strategy="proportional")
        self.hashes = ["a"*64, "b"*64]
        self.oracle = dict(source_sha256=self.hashes, status="NUMERICAL_SOURCE_SANITY_PASS")
        self.rows = [dict(case_id="fixture", backend="rust", source_sha256=self.hashes,
                          method="hybrid", strategy="proportional", solver=s,
                          status="COMPLETED", verdict="equivalent", solver_invoked=True,
                          precision_reason=None, elapsed_seconds=1.0)
                     for s in ("gpmc", "rawmocs")]

    def decision(self):
        return qualify(self.case, "rust", self.hashes, self.rows, self.oracle, max_seconds=5)

    def test_wmc_pair(self):
        self.assertEqual(self.decision()["arms"], ["gpmc", "rawmocs"])

    def test_solver_free_one_arm(self):
        for row in self.rows:
            row["solver_invoked"] = False
        self.assertEqual(self.decision()["route"], "SOLVER_FREE_HYBRID")
        self.assertEqual(self.decision()["arms"], ["gpmc"])

    def test_analytic_not_mislabeled_rr(self):
        for row in self.rows:
            row.update(solver_invoked=False, precision_reason="analytic_unweighted_tautology")
        self.assertEqual(self.decision()["route"], "ANALYTIC_WMC")
        self.assertEqual(self.decision()["arms"], ["gpmc"])

    def test_route_drift(self):
        self.rows[1]["solver_invoked"] = False
        self.assertEqual(self.decision()["status"], "HOLD_ROUTE_DRIFT")

    def test_verdict_drift(self):
        self.rows[1]["verdict"] = "equivalent*"
        self.assertEqual(self.decision()["status"], "HOLD_VERDICT_DRIFT")

    def test_censored_primary_not_selected(self):
        self.rows[1]["verdict"] = "Timeout"
        self.assertEqual(self.decision()["status"], "HOLD_RESOURCE_OR_UNKNOWN")
        self.assertEqual(self.decision()["arms"], [])

    def test_process_error_not_selected(self):
        self.rows[1]["status"] = "PROCESS_ERROR"
        self.assertEqual(self.decision()["status"], "HOLD_EXECUTION")

    def test_wrong_verdict_not_selected(self):
        self.rows[0]["verdict"] = "not_equivalent"
        self.assertEqual(self.decision()["status"], "HOLD_VERDICT")

    def test_missing_oracle(self):
        self.oracle["status"] = "INDEPENDENT_ORACLE_REQUIRED"
        self.assertEqual(self.decision()["status"], "HOLD_INDEPENDENT_SOURCE")

    def test_over_budget(self):
        self.rows[1]["elapsed_seconds"] = 6
        self.assertEqual(self.decision()["status"], "HOLD_COST")

    def test_source_mismatch(self):
        self.rows[1]["source_sha256"] = ["c"*64, "b"*64]
        with self.assertRaises(ValueError):
            self.decision()

    def test_oracle_source_mismatch(self):
        self.oracle["source_sha256"] = ["c"*64, "b"*64]
        with self.assertRaises(ValueError):
            self.decision()

    def test_missing_invocation(self):
        self.rows[0]["solver_invoked"] = None
        with self.assertRaises(ValueError):
            self.decision()

    def test_duplicate_solver(self):
        self.rows[1]["solver"] = "gpmc"
        with self.assertRaises(ValueError):
            self.decision()

    def test_nonfinite_cost(self):
        self.rows[0]["elapsed_seconds"] = float("nan")
        with self.assertRaises(ValueError):
            self.decision()
