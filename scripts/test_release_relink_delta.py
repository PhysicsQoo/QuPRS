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

    def test_assemble_direct_witness_anchor(self):
        from release_relink_delta import assemble_source_candidate, PLATFORMS, WITNESS, file_sha
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            native, crate, relink, dist = (root / n for n in ("native", "crate", "relink", "dist"))
            for directory in (native, crate, relink, dist):
                directory.mkdir()
            version, tree = "0.18.3", "b" * 40
            old_tree = "a" * 40
            compiler = "1.100.0"
            docs = {"COPYRIGHT.html": b"copyright", "COPYRIGHT-library.html": b"library copyright"}
            retained = {"external/source.tar": b"original external source",
                        **{"toolchain/rust-" + compiler + "/" + n: b for n, b in docs.items()}}
            old_files = {**retained, **{n: b"old" for n in REPLACED_SOURCE}}
            om = {"tree": old_tree, "status": "VERSIONED_SOURCE_ONLY_CANDIDATE_ONLY",
                  "sources": {n: sha(b) for n, b in old_files.items()},
                  "distribution_authorized": False, "toolchains": {compiler: "c" * 40}}
            old_source = root / "anchor.tar.gz"
            with tarfile.open(old_source, "w:gz") as tar:
                for n, b in {**old_files, "source-only-manifest.json": encode(om)}.items():
                    i = tarfile.TarInfo(n); i.size = len(b); tar.addfile(i, io.BytesIO(b))
            old_sha = file_sha(old_source)
            rust = native / "native.tar.gz"
            rust.write_bytes(b"current native source")
            rust_sha = file_sha(rust)
            nr = {"status": "RUST_SOURCE_CANDIDATE_ONLY", "tree": tree,
                  "distribution_authorized": False, "publication_authorized": False,
                  "revision": "d" * 40, "sdist": {"sha256": sha(b"sdist")},
                  "archive": {"name": rust.name, "sha256": rust_sha}}
            (native / "source-candidate.json").write_bytes(encode(nr))
            crate_file = crate / ("quprs-" + version + ".crate")
            crate_file.write_bytes(b"current crate")
            (crate / "crate-admission.json").write_bytes(encode({
                "status": "CRATE_ADMISSION_PASS", "tree": tree, "version": version,
                "distribution_authorized": False, "publication_authorized": False, "sha256": file_sha(crate_file)}))
            old_wheels, new_rows, old_request_wheels = {}, [], {}
            external = {"QuPRS/utils/wmc_tools/" + n: b"\x7fELF" + n.encode() for n in ("ganak", "gpmc")}
            external.update({"lib" + str(i): b"\x7fELF" + str(i).encode() for i in range(3)})
            ext = {n: sha(b) for n, b in external.items()}
            for platform in sorted(PLATFORMS):
                name = "quprs-" + platform + ".whl"
                old_name = "old-" + platform + ".whl"
                old_hash, raw_hash = sha(old_name.encode()), sha(name.encode())
                old_request_wheels[old_name] = {"platform": platform, "sha256": old_hash}
                old_wheels[old_name] = {"filename": old_name, "platform": platform, "sha256": old_hash,
                                        "original_sha256": old_hash,
                                        "native_members": {**ext, FIRST_PARTY_NATIVE: sha(b"old")}}
                prefix = "quprs.dist-info/"
                notices = {"third-party/rust-toolchain/" + compiler + "/" + n: b for n, b in docs.items()}
                review = {"tree": tree, "distribution_authorized": False, "rust_source_sha256": rust_sha,
                          "historical_final_wheel_sha256": old_hash, "original_wheel_sha256": raw_hash,
                          "external_exact_identity": ext, "rust_toolchain": {"version": compiler, "commit": "c" * 40},
                          "notice_files": {n: sha(b) for n, b in notices.items()}}
                with zipfile.ZipFile(dist / name, "w") as z:
                    for n, b in {**external, FIRST_PARTY_NATIVE: b"\x7fELFnew", prefix + "METADATA": b"metadata",
                                 prefix + "quprs-external-source-review.json": encode(review),
                                 **{prefix + "licenses/" + n: b for n, b in notices.items()}}.items():
                        z.writestr(n, b)
                new_rows.append({"platform": platform, "wheel": name, "versioned_wheel": raw_hash,
                                 "staged_wheel_sha256": file_sha(dist / name)})
            binding = {"status": "VERSIONED_ARTIFACT_BINDING_CANDIDATE_ONLY", "distribution_authorized": False,
                       "publication_authorized": False, "errors": [], "tree": tree, "revision": "e" * 40,
                       "build_revision": nr["revision"], "historical_source_only_sha256": old_sha,
                       "sdist_sha256": nr["sdist"]["sha256"], "rust_source_sha256": rust_sha, "wheels": new_rows}
            bp = root / "binding.json"
            bp.write_bytes(encode(binding))
            rr = {"status": "QUPRS_MODIFIED_MPFR_RELINK_WITNESS_PASS", "tree": tree, "source_sha256": rust_sha,
                  "distribution_authorized": False, "modified_wheel_distributed": False,
                  "original_wheel_sha256": next(x["versioned_wheel"] for x in new_rows if x["platform"] == "linux-x64")}
            (relink / "relink-witness.json").write_bytes(encode(rr))
            (relink / "original.log").write_bytes(b"QUPRS_RELINK_API_PASS")
            (relink / "modified.log").write_bytes(b"QUPRS_RELINK_API_PASS QUPRS_TEST_ONLY_MPFR_RELINK")
            (relink / "SHA256SUMS").write_text("".join(file_sha(relink / n) + "  " + n + "\n"
                for n in ("relink-witness.json", "original.log", "modified.log")))
            witness = {"tree": old_tree, "source_sha256": old_sha,
                       "status": "EXTERNAL_MODIFIED_MPFR_RELINK_WITNESS_PASS", "scope": "representative",
                       "distribution_authorized": False, "official_wheel_modified": False,
                       "rebuilt_executables_distributed": False,
                       "solver_observations": {n: {"marker": True, "original_count": ["1"], "modified_count": ["1"],
                           "original_sha256": ext["QuPRS/utils/wmc_tools/" + n]} for n in ("ganak", "gpmc")}}
            guide = io.BytesIO()
            with zipfile.ZipFile(guide, "w") as z:
                z.writestr(WITNESS, encode(witness))
            request = {"engineering_tree": old_tree, "source_archive": {"sha256": old_sha},
                       "sdist": {}, "wheels": old_request_wheels, "dev_revision": "f" * 40}
            delivery = {"status": "FINAL_DELIVERY_CANDIDATE_ONLY", "version": "0.18.0",
                        "engineering_tree": old_tree, "request_sha256": sha(encode(request)),
                        "distribution_authorized": False, "publication_authorized": False, "third_party_rebuilds": 0,
                        "sdist": {}, "wheels": old_wheels, "browser": {"sha256": sha(b"browser"), "source_revision": "f" * 40},
                        "delivery": {"source_url": "source", "source_sha256": old_sha, "guide_url": "guide",
                                     "guide_sha256": sha(guide.getvalue()), "external_relink_witness_sha256": sha(encode(witness))}}
            approval = {"version": "0.18.0", "request": {"sha256": sha(encode(request))},
                        "source_delivery_url": "source", "source_guide_url": "guide",
                        "delivery": {"sha256": sha(encode(delivery)), "guide_sha256": sha(guide.getvalue()),
                                     "browser_sha256": sha(b"browser"), "browser_source_revision": "f" * 40}}
            history = {"tag": "v0.18.0", "approval_raw": encode(approval), "request_raw": encode(request),
                       "delivery_raw": encode(delivery), "source": old_source, "guide": guide.getvalue()}
            args = (history, version, tree, bp, dist, native, crate, relink)
            one, two = root / "one", root / "two"
            manifest = assemble_source_candidate(*args, one)
            self.assertEqual(manifest, assemble_source_candidate(*args, two))
            filename = "quprs-v" + version + "-source-only-candidate.tar.gz"
            self.assertEqual(file_sha(one / filename), file_sha(two / filename))
            self.assertEqual(manifest["external_exact_identity"], 20)
            self.assertFalse(manifest["distribution_authorized"])
            self.assertEqual({n: manifest["sources"][n] for n in retained}, {n: sha(b) for n, b in retained.items()})
            changed = copy.deepcopy(binding)
            changed["wheels"][0]["staged_wheel_sha256"] = sha(b"changed")
            bp.write_bytes(encode(changed))
            rejected = root / "rejected"
            with self.assertRaisesRegex(ValueError, "current admitted wheel digest"):
                assemble_source_candidate(*args, rejected)
            self.assertFalse(rejected.exists())
            wheel = dist / binding["wheels"][0]["wheel"]
            with zipfile.ZipFile(wheel) as z:
                payload = {n: z.read(n) for n in z.namelist()}
            payload["lib0"] += b"changed external binary"
            with zipfile.ZipFile(wheel, "w") as z:
                for n, b in payload.items():
                    z.writestr(n, b)
            changed["wheels"][0]["staged_wheel_sha256"] = file_sha(wheel)
            bp.write_bytes(encode(changed))
            with self.assertRaisesRegex(ValueError, "external native member drift"):
                assemble_source_candidate(*args, rejected)
            self.assertFalse(rejected.exists())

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
