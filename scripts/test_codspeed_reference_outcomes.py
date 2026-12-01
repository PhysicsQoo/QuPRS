"""Offline reference outcomes; no solver execution or performance claims."""
import unittest
from benchmarks.codspeed.reference_outcomes import classify, validate_row


class ReferenceOutcomeTest(unittest.TestCase):
    def call(self, verdict, solver="ganak", case="hh1_eq", expected="equivalent",
             invoked=True, reference_scope=True):
        return classify(case, solver, expected, verdict, invoked,
                        reference_scope=reference_scope)

    def test_expected(self):
        self.assertEqual(self.call("equivalent"), ("EXPECTED_VERDICT", True))

    def test_timeout(self):
        self.assertEqual(self.call("Timeout"), ("REFERENCE_TIMEOUT", False))

    def test_unknown(self):
        self.assertEqual(self.call("unknown"), ("REFERENCE_UNKNOWN", False))

    def test_primary_not_censored(self):
        for solver in ("gpmc", "rawmocs"):
            for verdict in ("Timeout", "unknown"):
                with self.subTest(solver=solver, verdict=verdict), self.assertRaises(ValueError):
                    self.call(verdict, solver=solver)

    def test_wrong_decisive_result(self):
        with self.assertRaises(ValueError):
            self.call("not_equivalent")

    def test_memory_or_execution_failure_not_censored(self):
        for verdict in ("MemoryOut", "Error", "solver_failure"):
            with self.subTest(verdict=verdict), self.assertRaises(ValueError):
                self.call(verdict)

    def test_no_invocation(self):
        for invoked in (False, None, 1):
            with self.subTest(invoked=invoked), self.assertRaises(ValueError):
                self.call("Timeout", invoked=invoked)

    def test_outside_scope(self):
        with self.assertRaises(ValueError):
            self.call("unknown", case="grover4", expected="positive")
        with self.assertRaises(ValueError):
            self.call("unknown", reference_scope=False)

    def test_forged_comparable(self):
        row = dict(case_id="hh1_eq", solver="ganak", verdict="Timeout",
                   solver_invoked=True, classification="REFERENCE_TIMEOUT",
                   performance_comparable=True)
        with self.assertRaises(ValueError):
            validate_row(row, "equivalent", reference_scope=True)
        row["performance_comparable"] = False
        self.assertFalse(validate_row(row, "equivalent", reference_scope=True))
        row["classification"] = "EXPECTED_VERDICT"
        with self.assertRaises(ValueError):
            validate_row(row, "equivalent", reference_scope=True)
