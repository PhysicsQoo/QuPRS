"""Focused tests for automatic location of reviewed crate bytes."""
import copy
import hashlib
import io
import csv
import base64
import tempfile
import zipfile
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import prepare_admitted_release as admission
import release_delivery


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


class SdistTests(unittest.TestCase):
    def test_exact_sdist_and_extra_member_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            out=root/"out"
            out.mkdir()
            name="quprs-0.18.3.tar.gz"
            data=b"sdist"
            request={"sdist":{"name":name,"sha256":hashlib.sha256(data).hexdigest()}}
            for extra in (False,True):
                with zipfile.ZipFile(root/"sdist.zip","w") as z:
                    z.writestr(name,data)
                    if extra:
                        z.writestr("unexpected",b"extra")
                with patch.object(admission,"archive",side_effect=lambda *args:zipfile.ZipFile(root/"sdist.zip")):
                    if extra:
                        with self.assertRaisesRegex(ValueError,"sdist archive inventory"):
                            admission.stage_sdist({"version":"0.18.3"},request,{},out,root)
                    else:
                        admission.stage_sdist({"version":"0.18.3"},request,{},out,root)
                        self.assertEqual((out/name).read_bytes(),data)


class DeliveryWheelTests(unittest.TestCase):
    def setUp(self):
        prefix="quprs-0.18.3.dist-info/"
        self.members={prefix+"METADATA":b"Metadata-Version: 2.4\nName: quprs\nVersion: 0.18.3\nLicense-File: NOTICE.md\n\nDescription\n",
                      prefix+"licenses/NOTICE.md":b"Original notice\n",
                      "QuPRS/_pathsum_rust.so":b"\x7fELFsynthetic"}
        self.record=prefix+"RECORD"
        self.name="quprs-0.18.3-cp311-abi3-linux_x86_64.whl"
        self.delivery={"source_url":"https://example.invalid/source.tar.gz",
                       "guide_url":"https://example.invalid/guide.zip","source_sha256":"a"*64}
        self.notice=("\n## Corresponding source and relinking\n"+"\n".join(self.delivery.values())).encode()

    def wheel(self):
        out=io.BytesIO()
        lines=io.StringIO(newline="")
        writer=csv.writer(lines,lineterminator="\n")
        for name,data in sorted(self.members.items()):
            writer.writerow((name,"sha256="+base64.urlsafe_b64encode(hashlib.sha256(data).digest()).decode().rstrip("="),len(data)))
        writer.writerow((self.record,"",""))
        with zipfile.ZipFile(out,"w") as z:
            for name,data in self.members.items():
                z.writestr(name,data)
            z.writestr(self.record,lines.getvalue())
        return out.getvalue()

    def seal(self,original=None,notice=None):
        original=self.wheel() if original is None else original
        row={"platform":"linux-x64","sha256":hashlib.sha256(original).hexdigest()}
        return release_delivery.seal_delivery_wheel(original,self.name,row,self.delivery,self.notice if notice is None else notice)

    def test_exact_metadata_only_candidate(self):
        original=self.wheel()
        modified,row=self.seal(original)
        release_delivery.check_wheel(original,modified,row,self.delivery)
        self.assertEqual(len(row["changed_files"]),3)
        self.assertEqual(row["native_members"],{"QuPRS/_pathsum_rust.so":hashlib.sha256(b"\x7fELFsynthetic").hexdigest()})
        self.assertEqual(self.seal(original)[0],modified)

    def test_duplicate_pointers_rejected(self):
        modified,_=self.seal()
        with self.assertRaisesRegex(ValueError,"duplicate delivery pointers"):
            self.seal(modified)

    def test_missing_source_pointer_rejected(self):
        with self.assertRaisesRegex(ValueError,"notice source pointers"):
            self.seal(notice=b"missing")

    def test_wrong_bound_hash_rejected(self):
        with self.assertRaisesRegex(ValueError,"bound wheel digest"):
            release_delivery.seal_delivery_wheel(self.wheel(),self.name,{"platform":"linux-x64","sha256":"0"*64},self.delivery,self.notice)


if __name__=="__main__":
    unittest.main()
