import copy
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from prepare_admitted_release import resolve_crate_pin, resolve_artifact_pin, stage_sdist
from release_delivery import sha, seal_delivery_wheel, check_wheel, verify_record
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



class CrateProducerTests(unittest.TestCase):
    def test_exact_release_ready_crate_location(self):
        revision="a"*40
        request={"producer_run":42,"revision":revision}
        approval={"crate":{"sha256":"b"*64,"rust_toolchain":"1.100.0"}}
        branch={"ref":"dev","sha":revision,"repo":{"id":7}}
        producer={"id":42,"path":".github/workflows/release-ready-main.yml",
                  "event":"pull_request","head_branch":"dev","head_sha":revision,
                  "repository":{"id":7},"pull_requests":[{"head":branch,
                  "base":{"ref":"main","repo":{"id":7}}}]}
        jobs={"total_count":1,"jobs":[{"name":"Release-Ready / Required",
              "status":"completed","conclusion":"success","run_id":42}]}
        artifacts={"total_count":1,"artifacts":[{"name":"quprs-native-crate-candidate",
                   "expired":False,"id":17,"digest":"sha256:"+"c"*64}]}
        with patch("prepare_admitted_release.api",side_effect=[jobs,artifacts]):
            self.assertEqual(resolve_crate_pin(approval,request,producer),
                             {**approval["crate"],"artifact_id":17,"run_id":42,"zip_sha256":"c"*64})
        for bad in ({**producer,"path":".github/workflows/python-publish.yml"},
                    {**producer,"head_sha":"d"*40},{**producer,"pull_requests":[]}):
            with self.assertRaises(ValueError):
                resolve_crate_pin(approval,request,bad)
        for j,a in (({"total_count":2,"jobs":jobs["jobs"]},artifacts),
                    ({"total_count":1,"jobs":[{**jobs["jobs"][0],"conclusion":"failure"}]},artifacts),
                    (jobs,{"total_count":0,"artifacts":[]}),
                    (jobs,{"total_count":2,"artifacts":artifacts["artifacts"]*2}),
                    (jobs,{"total_count":1,"artifacts":[{**artifacts["artifacts"][0],"expired":True}]}),
                    (jobs,{"total_count":1,"artifacts":[{**artifacts["artifacts"][0],"digest":"invalid"}]})):
            with patch("prepare_admitted_release.api",side_effect=[j,a]), self.assertRaises(ValueError):
                resolve_crate_pin(approval,request,producer)
        with self.assertRaises(ValueError):
            resolve_crate_pin({"crate":{**approval["crate"],"artifact_id":17}},request,producer)
        legacy={**approval["crate"],"artifact_id":17,"run_id":43,"zip_sha256":"c"*64}
        with patch("prepare_admitted_release.successful_run") as verified:
            self.assertEqual(resolve_crate_pin({"crate":legacy},request,producer),legacy)
            verified.assert_called_once_with(43)


class SdistProducerTests(unittest.TestCase):
    def test_unique_sdist_location_and_exact_bytes(self):
        name="all-builds-dist-sdist"
        item={"name":name,"expired":False,"id":18,"digest":"sha256:"+"d"*64}
        result={"total_count":1,"artifacts":[item]}
        with patch("prepare_admitted_release.api",return_value=result) as api:
            pin=resolve_artifact_pin(42,name)
            self.assertEqual(pin,{"artifact_id":18,"run_id":42,"zip_sha256":"d"*64})
            api.assert_called_once_with("actions/runs/42/artifacts?name=all-builds-dist-sdist&per_page=100")
        for bad in ({**item,"name":"quprs-native-crate-candidate"},{**item,"expired":True}):
            with patch("prepare_admitted_release.api",return_value={"total_count":1,"artifacts":[bad]}),self.assertRaises(ValueError):
                resolve_artifact_pin(42,name)
        filename="quprs-1.0.0.tar.gz"
        payload=b"reviewed sdist"
        a={"version":"1.0.0"}
        r={"sdist":{"name":filename,"sha256":sha(payload)}}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for entries,valid in (([(filename,payload)],True),
                                  ([(filename,b"changed")],False),
                                  ([(filename,payload),("extra",b"x")],False)):
                raw=io.BytesIO()
                with zipfile.ZipFile(raw,"w") as z:
                    for key,value in entries:
                        z.writestr(key,value)
                with patch("prepare_admitted_release.archive",return_value=zipfile.ZipFile(raw)):
                    if valid:
                        stage_sdist(a,r,pin,root,root)
                        self.assertEqual((root/filename).read_bytes(),payload)
                    else:
                        with self.assertRaises(ValueError):
                            stage_sdist(a,r,pin,root,root)


class WheelDeliveryTests(unittest.TestCase):
    def test_notice_only_seal(self):
        import base64
        import csv
        import hashlib

        prefix="quprs-1.0.0.dist-info/"
        record=prefix+"RECORD"
        native="QuPRS/_pathsum_rust.abi3.so"
        entries={prefix+"METADATA":b"Name: quprs\nVersion: 1.0.0\nLicense-File: NOTICE.md\n\nDescription\n",
                 prefix+"licenses/NOTICE.md":b"Original notice\n",
                 native:b"\x7fELFnative bytes"}
        rows=io.StringIO(newline="")
        writer=csv.writer(rows,lineterminator="\n")
        for name,data in sorted(entries.items()):
            writer.writerow([name,"sha256="+base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip("="),len(data)])
        writer.writerow([record,"",""])
        entries[record]=rows.getvalue().encode()
        raw=io.BytesIO()
        with zipfile.ZipFile(raw,"w") as z:
            for name,data in entries.items():
                info=zipfile.ZipInfo(name)
                info.create_system=3
                info.external_attr=(0o100755 if name==native else 0o100644)<<16
                z.writestr(info,data)
        original=raw.getvalue()
        name="quprs-1.0.0-cp311-abi3-manylinux_x86_64.whl"
        row={"sha256":sha(original),"platform":"linux-x64"}
        delivery={"source_url":"https://example.invalid/source","guide_url":"https://example.invalid/guide",
                  "source_sha256":"a"*64}
        notice=("\n## Corresponding source and relinking\n"+"\n".join(delivery.values())).encode()
        modified,result=seal_delivery_wheel(original,name,row,delivery,notice)
        self.assertEqual(result["native_members"],{native:sha(entries[native])})
        self.assertEqual(set(result["changed_files"]),{record,prefix+"METADATA",prefix+"licenses/NOTICE.md"})
        self.assertEqual(seal_delivery_wheel(original,name,row,delivery,notice),(modified,result))
        check_wheel(original,modified,result,delivery)
        with self.assertRaises(ValueError):
            seal_delivery_wheel(original,name,{**row,"sha256":"0"*64},delivery,notice)
        with self.assertRaises(ValueError):
            seal_delivery_wheel(original,name,row,{**delivery,"source_url":"http://example.invalid/source"},notice)
        with self.assertRaises(ValueError):
            seal_delivery_wheel(original,name,row,delivery,b"missing pointers")
        with self.assertRaises(ValueError):
            seal_delivery_wheel(modified,name,{**row,"sha256":sha(modified)},delivery,notice)


if __name__ == "__main__":
    unittest.main()
