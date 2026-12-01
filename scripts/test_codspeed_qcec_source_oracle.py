"""Offline QCEC receipt policy tests; no QCEC execution."""
import unittest
from benchmarks.codspeed.qcec_source_oracle import (
    CONFIG, CORE_VERSION, DEADLINE, QCEC_VERSION, classify, validate_evidence,
)


class QcecSourceTest(unittest.TestCase):
    def setUp(self):
        self.hashes = ["a"*64, "b"*64]
        self.result = dict(equivalence="equivalent",
                           checkers=[dict(checker="decision_diagram_alternating")])
        self.row = dict(source_sha256=self.hashes, qubits=[16, 16],
                        qcec_version=QCEC_VERSION, mqt_core_version=CORE_VERSION,
                        qcec_configuration=CONFIG.copy(), deadline_seconds=DEADLINE,
                        full_unitary_gate_only=True, certified_epsilon_distance=False,
                        qcec_result=self.result)

    def test_decisive(self):
        self.assertEqual(classify(self.result), "QCEC_SOURCE_SANITY_PASS")
        validate_evidence(self.row, self.hashes)

    def test_global_phase(self):
        self.result["equivalence"] = "equivalent_up_to_global_phase"
        validate_evidence(self.row, self.hashes)

    def test_not_equivalent(self):
        self.result["equivalence"] = "not_equivalent"
        self.assertEqual(classify(self.result), "SOURCE_SANITY_FAIL")
        with self.assertRaises(ValueError):
            validate_evidence(self.row, self.hashes)

    def test_probable_or_partial_not_admitted(self):
        for verdict in ("probably_equivalent", "equivalent_up_to_phase", "no_information"):
            self.result["equivalence"] = verdict
            with self.subTest(verdict=verdict), self.assertRaises(ValueError):
                validate_evidence(self.row, self.hashes)

    def test_unexpected_checker(self):
        self.result["checkers"] = [dict(checker="simulation")]
        with self.assertRaises(ValueError):
            validate_evidence(self.row, self.hashes)

    def test_no_checker(self):
        self.result["checkers"] = []
        with self.assertRaises(ValueError):
            validate_evidence(self.row, self.hashes)

    def test_changed_settings(self):
        self.row["qcec_configuration"]["check_partial_equivalence"] = True
        with self.assertRaises(ValueError):
            validate_evidence(self.row, self.hashes)

    def test_wrong_version(self):
        self.row["qcec_version"] = "other"
        with self.assertRaises(ValueError):
            validate_evidence(self.row, self.hashes)

    def test_no_epsilon_claim(self):
        self.row["certified_epsilon_distance"] = True
        with self.assertRaises(ValueError):
            validate_evidence(self.row, self.hashes)

    def test_wrong_source(self):
        with self.assertRaises(ValueError):
            validate_evidence(self.row, ["c"*64, "b"*64])
