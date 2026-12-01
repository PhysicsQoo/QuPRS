"""Synthetic export contract tests; not measured performance evidence."""
import json
import unittest

from benchmarks.codspeed.curated_export import audit_export, sha, uri


class CuratedExportTest(unittest.TestCase):
    def setUp(self):
        self.head, self.tree = "a"*40, "b"*40
        self.plans = {b: [dict(case_id="fixture", backend=b, solver=s,
                              source_sha256=["c"*64, "d"*64], method="hybrid",
                              strategy="proportional", route="WMC_INVOKED",
                              verdict="equivalent", timeout=15)
                          for s in ("gpmc", "rawmocs")] for b in ("python", "rust")}
        self.hashes = {"python": "e"*64, "rust": "f"*64}
        self.outcomes = [dict(a, uri=uri(a), source_sha=self.head,
                              qualification_receipt_sha256=self.hashes[a["backend"]],
                              solver_invoked=True, observed_verdict=a["verdict"],
                              observed_route=a["route"], performance_certified=False)
                         for arms in self.plans.values() for a in arms]
        self.measured = [{"uri": r["uri"]} for r in self.outcomes]
        self.manifest = dict(sha=self.head, tree_sha=self.tree, fixture_revision_sha=self.head,
                             family="curated-cpu", suite_id="quprs-curated-e2e-simulation-v1",
                             instrument="simulation", simulation_track_subprocess=True,
                             measurement_status="uploaded_by_codspeed_action")
        self.run_id = "fixture-run"
        self.costs = {r["uri"]: {"setup": 1, "call": 20, "teardown": 1} for r in self.measured}
        self.encode()

    def encode(self):
        self.raw = json.dumps({"benchmarks": self.measured, "quprs_ci_elapsed": {
            "schema": "quprs-ci-case-elapsed-v1", "cases": self.costs}}).encode()
        self.manifest["measurement_sha256"] = sha(self.raw)

    def audit(self):
        return audit_export(self.plans, self.hashes, self.raw, self.outcomes, self.manifest,
                            head=self.head, tree=self.tree, run_id=self.run_id)

    def test_complete(self):
        self.assertEqual(self.audit()["backend_counts"], {"python": 2, "rust": 2})
        self.assertFalse(self.audit()["performance_certified"])

    def test_missing_original_uri(self):
        self.measured.pop()
        self.encode()
        with self.assertRaises(ValueError):
            self.audit()

    def test_duplicate_original_uri(self):
        self.measured.append(self.measured[0])
        self.encode()
        with self.assertRaises(ValueError):
            self.audit()

    def test_wrong_export_bytes(self):
        self.raw += b" "
        with self.assertRaises(ValueError):
            self.audit()

    def test_missing_actual_outcome(self):
        self.outcomes.pop()
        with self.assertRaises(ValueError):
            self.audit()

    def test_wrong_receipt(self):
        self.outcomes[0]["qualification_receipt_sha256"] = "0"*64
        with self.assertRaises(ValueError):
            self.audit()

    def test_wrong_route(self):
        self.outcomes[0]["solver_invoked"] = False
        with self.assertRaises(ValueError):
            self.audit()

    def test_wrong_verdict(self):
        self.outcomes[0]["observed_verdict"] = "Timeout"
        with self.assertRaises(ValueError):
            self.audit()

    def test_missing_upload_id(self):
        self.run_id = ""
        with self.assertRaises(ValueError):
            self.audit()

    def test_wrong_instrument(self):
        self.manifest["instrument"] = "walltime"
        with self.assertRaises(ValueError):
            self.audit()

    def test_missing_backend(self):
        self.plans.pop("python")
        with self.assertRaises(ValueError):
            self.audit()

    def test_scheduling_cost_not_cpu_metric(self):
        result = self.audit()
        self.assertEqual(set(result["case_scheduling_cost_us"].values()), {22})
        self.assertEqual(result["numeric_cpu_metrics_location"], "CodSpeed service")

    def test_missing_cost_row(self):
        self.costs.pop(next(iter(self.costs)))
        self.encode()
        with self.assertRaises(ValueError):
            self.audit()

    def test_negative_cost(self):
        self.costs[next(iter(self.costs))]["call"] = -1
        self.encode()
        with self.assertRaises(ValueError):
            self.audit()

    def test_identity_only_scope(self):
        doc = json.loads(self.raw)
        doc["evidence_kind"] = "identity_only_no_local_cpu_metrics"
        for row in doc["benchmarks"]:
            row.update(measurement_provenance="pytest_passed_case_identity_only",
                       metric_location="CodSpeed service")
        self.raw = json.dumps(doc).encode()
        self.manifest["measurement_sha256"] = sha(self.raw)
        self.assertEqual(self.audit()["export_scope"], "identity_only")
        doc["benchmarks"][0]["metric_location"] = "local"
        self.raw = json.dumps(doc).encode()
        self.manifest["measurement_sha256"] = sha(self.raw)
        with self.assertRaises(ValueError):
            self.audit()
