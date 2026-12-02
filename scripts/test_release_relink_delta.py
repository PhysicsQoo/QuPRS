import copy
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
import zipfile

from release_delivery import sha
from release_relink_delta import (PROOF, RECIPE, ROUTE_FILES, REPLACED_SOURCE, FIRST_PARTY_NATIVE,
                                  source_inventory, source_delta, external_members, check_witness,
                                  recipe_delta, check_delta_pin, encode)


class RelinkDeltaTests(unittest.TestCase):
    def setUp(self):
        self.old = {"tree": "old", "sources": {**{n: sha(n.encode()) for n in REPLACED_SOURCE},
                    "external/a": sha(b"a"), "provenance/recipe-receipt.json": sha(b"recipe")}}
        self.raw = encode(self.old)
        self.new = {"tree": "new", "historical_source_tree": "old", "historical_source_only_sha256": sha(b"source"),
                    "sources": {**self.old["sources"], "provenance/v100-source-only-manifest.json": sha(self.raw),
                        "provenance/v101-crate-admission.json": sha(b"crate"),
                        "provenance/v101-relink-witness.json": sha(b"relink")}}

    def test_source_delta(self):
        result = source_delta(self.old, self.raw, self.new, "1.0.0", "1.0.1", sha(b"source"))
        self.assertEqual(set(result), {"external/a", "provenance/recipe-receipt.json"})
        for field in ("external/a", "provenance/recipe-receipt.json", "provenance/v100-source-only-manifest.json"):
            n = copy.deepcopy(self.new)
            n["sources"][field] = sha(b"changed")
            with self.subTest(field=field), self.assertRaises(ValueError):
                source_delta(self.old, self.raw, n, "1.0.0", "1.0.1", sha(b"source"))
        for field in ("external/extra", "new/hidden-source"):
            n = copy.deepcopy(self.new)
            n["sources"][field] = sha(b"extra")
            with self.subTest(field=field), self.assertRaises(ValueError):
                source_delta(self.old, self.raw, n, "1.0.0", "1.0.1", sha(b"source"))

    def test_source_archive(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "source.tar.gz"
            m = {"tree": "old", "distribution_authorized": False,
                 "status": "VERSIONED_SOURCE_ONLY_CANDIDATE_ONLY", "sources": {"external/a": sha(b"a")}}
            for name, data, valid in [("external/a", b"a", True), ("external/a", b"changed", False),
                                       ("../external/a", b"a", False)]:
                with tarfile.open(p, "w:gz") as t:
                    for n, b in [(name, data), ("source-only-manifest.json", encode(m))]:
                        i = tarfile.TarInfo(n); i.size = len(b); t.addfile(i, io.BytesIO(b))
                if valid:
                    self.assertEqual(source_inventory(p, sha(p.read_bytes()), "old")[0], m)
                else:
                    with self.assertRaises(ValueError):
                        source_inventory(p, sha(p.read_bytes()), "old")

    def test_native_and_witness(self):
        n = {FIRST_PARTY_NATIVE: sha(b"first"), **{"QuPRS/utils/wmc_tools/" + x: sha(x.encode())
              for x in ("ganak", "gpmc")}, **{x: sha(x.encode()) for x in ("lib1", "lib2", "lib3")}}
        ext = external_members(n)
        self.assertEqual(len(ext), 5)
        w = {"tree": "old", "source_sha256": sha(b"source"),
             "status": "EXTERNAL_MODIFIED_MPFR_RELINK_WITNESS_PASS", "scope": "representative",
             "distribution_authorized": False, "official_wheel_modified": False,
             "rebuilt_executables_distributed": False, "solver_observations":
                 {x: {"marker": True, "original_count": ["1"], "modified_count": ["1"],
                      "original_sha256": sha(x.encode())} for x in ("ganak", "gpmc")}}
        self.assertEqual(check_witness(encode(w), "old", sha(b"source"), {"linux-x64": ext}), w)
        for key, value in [("marker", False), ("modified_count", ["0"]), ("original_sha256", sha(b"wrong"))]:
            bad = copy.deepcopy(w)
            bad["solver_observations"]["ganak"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                check_witness(encode(bad), "old", sha(b"source"), {"linux-x64": ext})
        with self.assertRaises(ValueError):
            external_members({**n, "extra": sha(b"extra")})
        with self.assertRaises(ValueError):
            check_witness(encode(w), "new", sha(b"source"), {"linux-x64": ext})

    def test_recipe_delta(self):
        a = {"source_archive": {"sha256": "oldsha"}, "engineering_tree": "oldtree"}
        b = {"source_archive": {"sha256": "newsha"}, "engineering_tree": "newtree"}
        old = {**{n: b"unchanged" for n in ROUTE_FILES}, RECIPE: b'oldsha oldtree len(m["sources"])==134'}
        new = {**old, RECIPE: b'newsha newtree len(m["sources"])==143'}
        self.assertEqual(recipe_delta(old, new, a, b, 134, 143), sha(new[RECIPE]))
        for n in (*ROUTE_FILES, RECIPE):
            changed = {**new, n: new[n] + b"tampered"}
            with self.subTest(n=n), self.assertRaises(ValueError):
                recipe_delta(old, changed, a, b, 134, 143)

    def test_candidate_delta_replay_not_approval(self):
        p={"status":"EXTERNAL_RELINK_DELTA_CANDIDATE_ONLY","distribution_authorized":False,"publication_authorized":False}
        raw=encode(p);a={"distribution_authorized":False,"publication_authorized":False,"delivery":{"external_relink_delta_sha256":sha(raw)}}
        d={"delivery":{"external_relink_delta_sha256":sha(raw)}}
        self.assertEqual(check_delta_pin(a,d,{PROOF:raw},review_only=True),(raw,p))
        with self.assertRaises(ValueError):check_delta_pin(a,d,{PROOF:raw})
        with self.assertRaises(ValueError):check_delta_pin({**a,"publication_authorized":True},d,{PROOF:raw},review_only=True)
        with self.assertRaises(ValueError):check_delta_pin(a,d,{PROOF:raw+b" "},review_only=True)

    def test_explicit_delta_approval(self):
        p = {"status": "EXTERNAL_RELINK_DELTA_CANDIDATE_ONLY", "distribution_authorized": False,
             "publication_authorized": False}
        raw = encode(p)
        a = {"distribution_authorized": True, "publication_authorized": True, "relink_review": "PASS",
             "delivery": {"external_relink_delta_sha256": sha(raw)}}
        d = {"delivery": {"external_relink_delta_sha256": sha(raw)}}
        self.assertEqual(check_delta_pin(a, d, {PROOF: raw}), (raw, p))
        for k in ("distribution_authorized", "publication_authorized", "relink_review"):
            with self.subTest(k=k), self.assertRaises(ValueError):
                check_delta_pin({**a, k: False}, d, {PROOF: raw})
        with self.assertRaises(ValueError):
            check_delta_pin(a, d, {PROOF: raw + b" "})
        with self.assertRaises(ValueError):
            check_delta_pin(a, {"delivery": {"external_relink_delta_sha256": sha(b"wrong")}}, {PROOF: raw})


if __name__ == "__main__":
    unittest.main()
