"""Native inventory contract; synthetic evidence, not timing data."""
import unittest

from benchmarks.codspeed.case_registry import RAWMOCS_MATRIX_SHORT
from benchmarks.codspeed.native_measurement_scope import E2E_SCOPE, labels, validate_inventory


class NativeMeasurementScopeTest(unittest.TestCase):
    def test_routine_e2e_only(self):
        actual = labels(extended=False, fairness=False)
        self.assertEqual(len(actual), 8)
        self.assertTrue(all(x.startswith("e2e-") and "ganak" not in x for x in actual))

    def test_fairness_reference_only(self):
        actual = labels(extended=False, fairness=True)
        self.assertEqual(len(actual), 10)
        self.assertEqual([x for x in actual if "ganak" in x],
                         ["e2e-hh1_eq-ganak-fair-v3", "e2e-t1_neq-ganak-fair-v3"])

    def test_manual_diagnostics(self):
        actual = labels(extended=True, fairness=False)
        self.assertEqual(len(actual), 22)
        self.assertEqual(sum(x.startswith("count-") for x in actual), 10)

    def test_conflicting_modes(self):
        with self.assertRaises(ValueError):
            labels(extended=True, fairness=True)

    def report(self):
        return dict(measurement_scope=E2E_SCOPE, completed_output_count=8,
                    measurement_labels=labels(extended=False, fairness=False),
                    ganak_timed_controls=[], ganak_e2e_measurement="EXCLUDED_REFERENCE_SCOPE",
                    cases={c[0]: {"verdicts": dict(gpmc="equivalent" if c[-1]=="positive" else c[-1],
                                                   rawmocs="equivalent" if c[-1]=="positive" else c[-1])}
                           for c in RAWMOCS_MATRIX_SHORT})

    def test_current_receipt(self):
        self.assertEqual(len(validate_inventory(self.report(), extended=False, fairness=False)), 8)

    def test_historical_count_rejected(self):
        report = self.report()
        report["completed_output_count"] = 14
        with self.assertRaises(ValueError):
            validate_inventory(report, extended=False, fairness=False)

    def test_missing_label_rejected(self):
        report = self.report()
        report["measurement_labels"].pop()
        with self.assertRaises(ValueError):
            validate_inventory(report, extended=False, fairness=False)

    def test_wrong_primary_verdict_rejected(self):
        report = self.report()
        report["cases"]["t1_neq"]["verdicts"]["rawmocs"] = "equivalent"
        with self.assertRaises(ValueError):
            validate_inventory(report, extended=False, fairness=False)

    def test_diagnostic_contamination_rejected(self):
        report = self.report()
        report["cases"]["vqe4"]["counts"] = {}
        with self.assertRaises(ValueError):
            validate_inventory(report, extended=False, fairness=False)

    def test_unrequested_reference_rejected(self):
        report = self.report()
        report["cases"]["hh1_eq"]["verdicts"]["ganak"] = "equivalent"
        with self.assertRaises(ValueError):
            validate_inventory(report, extended=False, fairness=False)

    def test_fairness_missing_reference_rejected(self):
        report = self.report()
        report.update(completed_output_count=10, ganak_timed_controls=["hh1_eq", "t1_neq"],
                      measurement_labels=labels(extended=False, fairness=True))
        with self.assertRaises(ValueError):
            validate_inventory(report, extended=False, fairness=True)
        for name in ("hh1_eq", "t1_neq"):
            report["cases"][name]["verdicts"]["ganak"] = "unknown"
        self.assertEqual(len(validate_inventory(report, extended=False, fairness=True)), 10)
