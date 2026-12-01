import copy
import unittest

from release_evidence import DIMENSIONS, canonical, identity, load, plan, sha


def fixture():
    value = {d: {d + "/member": sha(d.encode())} for d in DIMENSIONS}
    candidate = {"schema": 1, "components": {"solver": copy.deepcopy(value)}}
    historical = {"schema": 1, "approval_sha256": sha(b"approval"), "components": {
        "solver": {"identity": value, "witness_sha256": sha(b"witness"), "status": "PASS"}}}
    return candidate, historical, sha(canonical(historical))


class EvidencePlanTests(unittest.TestCase):
    def test_exact_reuse_without_authority(self):
        c, h, p = fixture()
        out = plan(c, h, p)
        self.assertEqual(out["components"]["solver"]["status"], "REUSE")
        self.assertEqual(out["components"]["solver"]["historical_witness_sha256"], sha(b"witness"))
        self.assertFalse(out["distribution_authorized"])
        self.assertFalse(out["publication_authorized"])

    def test_each_dimension_drift(self):
        for d in DIMENSIONS:
            with self.subTest(d=d):
                c, h, p = fixture()
                c["components"]["solver"][d][d + "/member"] = sha(b"different")
                row = plan(c, h, p)["components"]["solver"]
                self.assertEqual(row["status"], "REVALIDATE")
                self.assertEqual(row["changed_dimensions"], [d])
                self.assertIsNone(row["historical_witness_sha256"])

    def test_member_inventory_drift(self):
        c, h, p = fixture()
        c["components"]["solver"]["source"]["new"] = sha(b"new")
        self.assertEqual(plan(c, h, p)["components"]["solver"]["status"], "REVALIDATE")

    def test_no_prior(self):
        c, _, _ = fixture()
        self.assertEqual(plan(c, None, None)["components"]["solver"]["status"], "BLOCKED")

    def test_unmatched_component(self):
        c, h, p = fixture()
        c["components"]["new"] = copy.deepcopy(c["components"]["solver"])
        self.assertEqual(plan(c, h, p)["components"]["new"]["status"], "BLOCKED")

    def test_tampered_history(self):
        for field in ("approval_sha256", "witness_sha256", "status"):
            with self.subTest(field=field):
                c, h, p = fixture()
                if field == "approval_sha256":
                    h[field] = sha(b"other approval")
                else:
                    h["components"]["solver"][field] = "FAIL" if field == "status" else sha(b"other witness")
                with self.assertRaises(ValueError):
                    plan(c, h, p)

    def test_unapproved_history_even_with_matching_pin(self):
        c, h, _ = fixture()
        h["components"]["solver"]["status"] = "FAIL"
        with self.assertRaises(ValueError):
            plan(c, h, sha(canonical(h)))

    def test_missing_and_wrong_pin(self):
        c, h, p = fixture()
        for historical, pin in ((h, None), (h, sha(b"wrong")), (None, p)):
            with self.assertRaises(ValueError):
                plan(c, historical, pin)

    def test_incomplete_identity(self):
        for mode in ("missing", "empty", "invalid", "extra"):
            c, h, p = fixture()
            v = c["components"]["solver"]
            if mode == "missing": del v["policy"]
            if mode == "empty": v["source"] = {}
            if mode == "invalid": v["binary"] = {"x": "not-a-digest"}
            if mode == "extra": v["unknown"] = {"x": sha(b"x")}
            with self.assertRaises(ValueError):
                plan(c, h, p)

    def test_duplicate_key_rejected(self):
        with self.assertRaises(ValueError):
            load('{"components":{"solver":1,"solver":2}}')

    def test_key_determinism(self):
        c, _, _ = fixture()
        v = c["components"]["solver"]
        self.assertEqual(identity(v), identity(dict(reversed(list(v.items())))))


if __name__ == "__main__":
    unittest.main()
