"""Focused tests for automatic location of reviewed crate bytes."""
import copy
import hashlib
import tempfile
import zipfile
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import prepare_admitted_release as admission


class CratePinTests(unittest.TestCase):
    def setUp(self):
        self.a={"crate":{"sha256":"a"*64,"rust_toolchain":"1.100.0"}}
        self.r={"producer_run":10,"revision":"b"*40}
        self.producer={
            "id":10,"head_sha":"b"*40,
            "path":".github/workflows/release-ready-main.yml",
            "event":"pull_request","head_branch":"dev","repository":{"id":123},
            "pull_requests":[{"head":{"ref":"dev","sha":"b"*40,"repo":{"id":123}},
                              "base":{"ref":"main","repo":{"id":123}}}],
        }
        self.jobs={"total_count":1,"jobs":[{"name":"Release-Ready / Required",
                   "status":"completed","conclusion":"success","run_id":10}]}
        self.artifacts={"total_count":1,"artifacts":[{"name":"quprs-native-crate-candidate",
                        "id":20,"expired":False,"digest":"sha256:"+"c"*64}]}

    def resolve(self):
        with patch.object(admission,"api",side_effect=[self.jobs,self.artifacts]):
            return admission.resolve_crate_pin(self.a,self.r,self.producer)

    def test_auto_keeps_reviewed_identity(self):
        self.assertEqual(self.resolve(),{**self.a["crate"],"artifact_id":20,
                        "run_id":10,"zip_sha256":"c"*64})

    def test_legacy_explicit_pin(self):
        self.a["crate"].update(artifact_id=21,run_id=11,zip_sha256="d"*64)
        with patch.object(admission,"successful_run") as run, patch.object(admission,"api") as api:
            self.assertEqual(admission.resolve_crate_pin(self.a,self.r,self.producer),self.a["crate"])
            run.assert_called_once_with(11)
            api.assert_not_called()

    def test_partial_pin_rejected(self):
        self.a["crate"]["artifact_id"]=20
        with self.assertRaises(ValueError):
            self.resolve()

    def test_wrong_producer_rejected(self):
        original=copy.deepcopy(self.producer)
        for field,value in (("id",11),("head_sha","c"*40),("path","other.yml"),
                            ("event","workflow_dispatch"),("head_branch","feature"),
                            ("pull_requests",[])):
            with self.subTest(field=field):
                self.producer=copy.deepcopy(original)
                self.producer[field]=value
                with self.assertRaises(ValueError):
                    self.resolve()

    def test_wrong_pr_rejected(self):
        for side,key,value in (("base","ref","dev"),("head","sha","c"*40),
                               ("head","repo",{"id":456}),("base","repo",{"id":456})):
            with self.subTest(side=side,key=key):
                original=copy.deepcopy(self.producer)
                self.producer["pull_requests"][0][side][key]=value
                with self.assertRaises(ValueError):
                    self.resolve()
                self.producer=original

    def test_bad_required_job_rejected(self):
        for field,value in (("name","Other"),("status","in_progress"),
                            ("conclusion","skipped"),("run_id",11)):
            with self.subTest(field=field):
                original=copy.deepcopy(self.jobs)
                self.jobs["jobs"][0][field]=value
                with self.assertRaises(ValueError):
                    self.resolve()
                self.jobs=original

    def test_missing_or_ambiguous_artifact_rejected(self):
        original=copy.deepcopy(self.artifacts)
        for count in (0,2):
            with self.subTest(count=count):
                self.artifacts={"total_count":count,"artifacts":original["artifacts"]*count}
                with self.assertRaises(ValueError):
                    self.resolve()

    def test_invalid_metadata_rejected(self):
        for field,value in (("expired",True),("id",0),("digest",None),
                            ("digest","sha256:invalid"),("name","wrong")):
            with self.subTest(field=field):
                original=copy.deepcopy(self.artifacts)
                self.artifacts["artifacts"][0][field]=value
                with self.assertRaises(ValueError):
                    self.resolve()
                self.artifacts=original


class DirectPackageTests(unittest.TestCase):
    def setUp(self):
        self.a={"version":"0.18.3"}
        self.r={"wheels":{},"sdist":{"name":"quprs-0.18.3.tar.gz","sha256":hashlib.sha256(b"sdist").hexdigest()}}
        self.files={"all-builds-dist-sdist":(self.r["sdist"]["name"],b"sdist")}
        for platform,os in admission.WHEEL_OS.items():
            name=f"quprs-0.18.3-cp311-abi3-{platform}.whl"
            data=platform.encode()
            self.r["wheels"][name]={"platform":platform,"sha256":hashlib.sha256(data).hexdigest()}
            self.files["all-builds-dist-wheels-"+os]=(name,data)

    def stage(self,mutate=None):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            out=root/"out"
            out.mkdir()
            for label,(name,data) in self.files.items():
                with zipfile.ZipFile(root/(label+".zip"),"w") as z:
                    z.writestr(name,data)
                    if mutate=="extra":
                        z.writestr("unexpected",b"extra")
            with patch.object(admission,"resolve_artifact_pin",side_effect=lambda run,label: {"label":label}) as resolve, patch.object(
                    admission,"archive",side_effect=lambda pin,root,label: zipfile.ZipFile(root/(label+".zip"))):
                admission.stage_direct_python(self.a,self.r,10,out,root)
                self.assertEqual(resolve.call_count,5)
                return {p.name:p.read_bytes() for p in out.iterdir()}

    def test_direct_five_exact_packages(self):
        self.assertEqual(self.stage(),dict(self.files.values()))

    def test_wrong_wheel_bytes(self):
        name=next(iter(self.r["wheels"]))
        self.r["wheels"][name]["sha256"]="0"*64
        with self.assertRaisesRegex(ValueError,"reviewed package SHA256"):
            self.stage()

    def test_missing_platform(self):
        self.r["wheels"].pop(next(iter(self.r["wheels"])))
        with self.assertRaisesRegex(ValueError,"wheel inventory"):
            self.stage()

    def test_extra_archive_member(self):
        with self.assertRaisesRegex(ValueError,"package archive inventory"):
            self.stage("extra")


if __name__=="__main__":
    unittest.main()
