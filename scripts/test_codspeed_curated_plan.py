"""Synthetic candidate receipt revalidation; no measurement or source certification."""
import copy
import unittest

from benchmarks.codspeed.curated_qualification import OPTIONS, QUALIFICATION_SCHEMA, SUITE, qualify
from benchmarks.codspeed.curated_plan import build_plan
from benchmarks.codspeed.suite_compat import suite_spec_digest


class CuratedPlanTest(unittest.TestCase):
    def setUp(self):
        self.sha, self.tree = "a"*40, "b"*40
        self.backend = "rust"
        self.case = dict(id="fixture", method="hybrid", strategy="proportional",
                         expected_verdict="equivalent_or_phase")
        self.suite = dict(suite_id=SUITE, state="candidate-not-promoted", candidates=[self.case])
        self.hashes = {"fixture": ["a"*64, "b"*64]}
        hashes = self.hashes["fixture"]
        self.rows = [dict(case_id="fixture", backend=self.backend, source_sha256=hashes,
                          method="hybrid", strategy="proportional", solver=s,
                          status="COMPLETED", verdict="equivalent", solver_invoked=True,
                          elapsed_seconds=1.0) for s in ("gpmc", "rawmocs")]
        self.record = dict(case_id="fixture", observations=self.rows)
        self.recompute()
        self.doc = dict(schema=QUALIFICATION_SCHEMA, sha=self.sha,
                        tree_sha=self.tree, suite_id=SUITE, suite_spec_sha256=suite_spec_digest(self.suite),
                        backend=self.backend, options=copy.deepcopy(OPTIONS),
                        status="QUALIFICATION_RECORDED_NOT_PROMOTED", performance_certified=False,
                        timeout_seconds=15, watchdog_seconds=24, screening_cap_seconds=5,
                        records=[self.record])

    def recompute(self):
        self.record["decision"] = qualify(self.case, self.backend, self.hashes["fixture"],
                                           self.rows, max_seconds=5)

    def plan(self):
        return build_plan(self.doc, self.suite, self.hashes,
                          sha=self.sha, tree=self.tree, backend=self.backend)

    def test_primary_pair(self):
        self.assertEqual([a["solver"] for a in self.plan()], ["gpmc", "rawmocs"])

    def test_solver_free_single(self):
        for r in self.rows:
            r["solver_invoked"] = False
        self.recompute()
        self.assertEqual([a["solver"] for a in self.plan()], ["gpmc"])

    def test_forged_decision(self):
        self.record["decision"]["arms"] = ["gpmc"]
        with self.assertRaises(ValueError):
            self.plan()

    def test_partial_receipt(self):
        self.doc["records"] = []
        with self.assertRaises(ValueError):
            self.plan()

    def test_wrong_head(self):
        self.doc["sha"] = "c"*40
        with self.assertRaises(ValueError):
            self.plan()

    def test_old_qualification_schema_rejected(self):
        self.doc["schema"] = "quprs-curated-e2e-qualification-v1"
        with self.assertRaises(ValueError):
            self.plan()

    def test_different_precision(self):
        self.doc["options"]["gpmc_precision_digits"] = 90
        with self.assertRaises(ValueError):
            self.plan()

    def test_no_admitted_cases(self):
        self.rows[0]["verdict"] = "Timeout"
        self.recompute()
        with self.assertRaises(ValueError):
            self.plan()
