import io
import tempfile
import unittest
import zipfile
from pathlib import Path

from release_candidate_policy import PLATFORMS, PYTHONS, REPOSITORY, acquire_candidate, transport_name
from release_evidence import canonical, load, sha
from release_package_matrix import verify_matrix
from test_release_candidate_policy import API


class MatrixTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name) / "acquired"
        self.api = API()
        self.ctx = dict(repository=REPOSITORY, run_id=11, run_attempt=1, revision="b"*40, tree="c"*40)
        for kind, platform, consumers in [("wheel", os, [(os, py) for py in PYTHONS]) for os in PLATFORMS] + [
                ("sdist", "shared", [(os, "3.12") for os in ("ubuntu-latest", "macos-15")])]:
            name = f"quprs-{platform}.whl" if kind == "wheel" else "quprs.tar.gz"
            data = name.encode()
            package = dict(name=name, bytes=len(data), sha256=sha(data))
            logical = "all-builds-dist-wheels-" + platform if kind == "wheel" else "all-builds-dist-sdist"
            raw = canonical(dict(schema=1, status="PACKAGE_BUILT", kind=kind, platform=platform, checkout=self.ctx, package=package)) + b"\n"
            aid = self.replace_api(logical, {name:data, "build-receipt.json":raw})
            for os, py in consumers:
                smoke = dict(schema=1, status="INSTALLED_SMOKE_PASS", kind=kind, platform=os, python_version=py,
                             artifact_id=aid, producer=self.ctx, consumer=self.ctx, package=package, build_receipt_sha256=sha(raw))
                self.replace_api(f"quprs-{kind}-smoke-{os}-{py}", {"package-smoke.json":canonical(smoke)})
        self.receipt = acquire_candidate(self.api, self.api.request, sha(canonical(self.api.request)), self.folder)
        self.request = dict(schema=1, head_sha="a"*40, revision=self.ctx["revision"], tree=self.ctx["tree"],
                            run_id=11, run_attempt=1, workflow_id=3, acquisition_sha256=sha(canonical(self.receipt)))

    def replace_api(self, logical, files):
        a = next(a for a in self.api.artifacts if a["name"] == transport_name(logical, 1))
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            for name, raw in files.items(): z.writestr(name, raw)
        raw = buf.getvalue(); old = a["digest"][7:]; new = sha(raw)
        self.api.zips[a["id"]] = raw; a["digest"] = "sha256:"+new
        for jid, log in self.api.logs.items(): self.api.logs[jid] = log.replace(old.encode(), new.encode())
        return a["id"]

    def check(self):
        return verify_matrix(self.folder, self.request, sha(canonical(self.request)))

    def repin(self):
        (self.folder/"acquisition-receipt.json").write_bytes(canonical(self.receipt))
        self.request["acquisition_sha256"] = sha(canonical(self.receipt))

    def edit_zip(self, logical, fn):
        row = next(r for r in self.receipt["artifacts"] if r["name"] == transport_name(logical, 1))
        p = self.folder / f"{row['id']}.zip"
        with zipfile.ZipFile(p) as z: files = {n:z.read(n) for n in z.namelist()}
        fn(files)
        with zipfile.ZipFile(p, "w") as z:
            for n, data in files.items(): z.writestr(n, data)
        row["zip_sha256"] = sha(p.read_bytes()); self.repin()

    def test_real_collector_handoff(self):
        r = self.check()
        self.assertEqual(r, self.check())
        self.assertEqual(len(r["assets"]), 5)
        self.assertEqual(sum(len(x["smoke"]) for x in r["assets"].values()), 18)
        self.assertNotEqual(r["head_sha"], r["revision"])
        self.assertFalse(r["publication_authorized"] or r["distribution_authorized"])

    def test_wrong_reviewed_tree(self):
        self.request["tree"] = "d"*40
        with self.assertRaisesRegex(ValueError, "build receipt mismatch"): self.check()

    def test_untrusted_request(self):
        with self.assertRaisesRegex(ValueError, "untrusted matrix request"):
            verify_matrix(self.folder, self.request, "0"*64)

    def test_missing_required_slot(self):
        self.receipt["artifacts"].pop(); self.repin()
        with self.assertRaisesRegex(ValueError, "required artifact inventory"): self.check()

    def test_forged_smoke_id(self):
        def edit(files):
            r = load(files["package-smoke.json"]); r["artifact_id"] += 1; files["package-smoke.json"] = canonical(r)
        self.edit_zip("quprs-wheel-smoke-ubuntu-latest-3.12", edit)
        with self.assertRaisesRegex(ValueError, "installed smoke receipt mismatch"): self.check()

    def test_package_bytes_changed_even_if_repin(self):
        self.edit_zip("all-builds-dist-sdist", lambda files: files.update({"quprs.tar.gz":b"changed"}))
        with self.assertRaisesRegex(ValueError, "build receipt mismatch"): self.check()

    def test_zip_tamper_without_repin(self):
        row = next(r for r in self.receipt["artifacts"] if r["name"] == transport_name("all-builds-dist-sdist", 1))
        p = self.folder/f"{row['id']}.zip"; p.write_bytes(p.read_bytes()+b"changed")
        with self.assertRaisesRegex(ValueError, "acquired ZIP changed"): self.check()

    def test_producer_job_mismatch(self):
        self.receipt["artifacts"][0]["job_id"] = 999; self.repin()
        with self.assertRaisesRegex(ValueError, "artifact producer mismatch"): self.check()

    def test_smoke_attempt_mismatch(self):
        def edit(files):
            r = load(files["package-smoke.json"]); r["consumer"]["run_attempt"] = 2; files["package-smoke.json"] = canonical(r)
        self.edit_zip("quprs-sdist-smoke-macos-15-3.12", edit)
        with self.assertRaisesRegex(ValueError, "installed smoke receipt mismatch"): self.check()

    def test_extra_zip_member(self):
        self.edit_zip("all-builds-dist-sdist", lambda files: files.update({"extra":b"extra"}))
        with self.assertRaisesRegex(ValueError, "package ZIP inventory"): self.check()


if __name__ == "__main__": unittest.main()
