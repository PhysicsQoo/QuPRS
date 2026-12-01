import io
import tarfile
import unittest
import zipfile

from release_candidate_policy import PLATFORMS, PYTHONS, transport_name
from release_evidence import canonical, load, sha
from release_native_chain import verify_native_chain
import test_release_package_matrix as fixture


def zipped(files):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n, data in files.items(): z.writestr(n, data)
    return b.getvalue()


def tarred(files):
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode="w:gz") as t:
        for n, data in files.items():
            i = tarfile.TarInfo(n); i.size = len(data); t.addfile(i, io.BytesIO(data))
    return b.getvalue()


class NativeChainTests(unittest.TestCase):
    def setUp(self):
        f = self.f = fixture.MatrixTests(); f.setUp(); self.addCleanup(f.doCleanups)
        self.tree = f.ctx["tree"]
        sname = "quprs-1.2.3.tar.gz"
        pin = sha(b"rawmocs crate")
        lock = ('[[package]]\nname="rawmocs"\nversion="0.5.1"\nsource="registry+https://github.com/rust-lang/crates.io-index"\nchecksum="' + pin + '"\n').encode()
        original = {"quprs-1.2.3/rust/Cargo.lock": lock, "quprs-1.2.3/src/a.py": b"code"}
        sdist = tarred(original)
        self.package("sdist", "shared", sname, sdist, [(os,"3.12") for os in ("ubuntu-latest","macos-15")])
        self.notice_name = "third-party/registry/rawmocs-0.5.1/LICENSE"
        self.notice_data = b"license text"
        r = dict(schema=1, status="RUST_SOURCE_CANDIDATE_ONLY", revision=f.ctx["revision"], tree=self.tree,
                 rustc="rustc 1.90.0", sdist=dict(name=sname,sha256=sha(sdist)), lock_sha256=sha(lock),
                 registry_count=1,rawmocs_version="0.5.1",distribution_authorized=False,publication_authorized=False,pending=[])
        source_files = {"native-source/" + n: data for n, data in original.items()}
        source_files.update({"native-source/"+sname:sdist,"native-source/source-candidate.json":canonical(r),
                             "native-source/rawmocs-release.json":canonical(dict(version="0.5.1", assets={"rawmocs-0.5.1.crate": {"sha256":pin}})),
                             "native-source/vendor/rawmocs-0.5.1/LICENSE":self.notice_data,
                             "native-source/vendor/rawmocs-0.5.1/.cargo-checksum.json":canonical(dict(package=pin, files={"LICENSE":sha(self.notice_data)}))})
        source = tarred(source_files)
        source_sha = sha(source); name="quprs-native-rust-source-candidate.tar.gz"
        r["archive"] = dict(name=name,sha256=source_sha)
        self.replace("quprs-native-rust-source-candidate",{name:source,"source-candidate.json":canonical(r)})
        manifest = dict(schema=1,status="REGISTRY_NOTICES_CANDIDATE_ONLY",tree=self.tree,source_archive_sha256=source_sha,
                        lock_sha256=r["lock_sha256"],rawmocs_version="0.5.1",notices={self.notice_name:sha(self.notice_data)},distribution_authorized=False)
        notice = zipped({"manifest.json":canonical(manifest), self.notice_name:self.notice_data}); notice_sha=sha(notice)
        self.replace("quprs-registry-notice-payload",{"notices.zip":notice})
        for os in PLATFORMS:
            name=f"quprs-{os}.whl"; native={"QuPRS/_pathsum_rust.so":b"\x7fELFnative", "QuPRS/solver":b"\x7fELFsolver"}
            prov=dict(tree=self.tree,source_archive_sha256=source_sha,notice_payload_sha256=notice_sha,original_wheel_sha256=sha(b"unrepacked"),rawmocs_version="0.5.1")
            prefix="quprs-1.2.3.dist-info/"
            wheel=zipped({**native,prefix+"quprs-registry-source.json":canonical(prov),prefix+"licenses/"+self.notice_name:self.notice_data})
            self.package("wheel",os,name,wheel,[(os,py) for py in PYTHONS])
            hashes={n:sha(b) for n,b in native.items()}
            repack=dict(schema=1,status="REGISTRY_NOTICE_REPACK_PASS",tree=self.tree,wheel=name,original_sha256=prov["original_wheel_sha256"],sha256=sha(wheel),source_archive_sha256=source_sha,notice_payload_sha256=notice_sha,registry_notices=1,native_members=hashes,distribution_authorized=False)
            linkage=dict(schema=1,status="LINKAGE_INVENTORY_ONLY",runner=os,arch="x86_64",wheels=[dict(wheel=name,sha256=sha(wheel),native=[dict(member=n,sha256=h,format="ELF",dynamic_linkage="NEEDED") for n,h in hashes.items()])])
            self.replace("quprs-wheel-linkage-"+os,{"native-linkage.json":canonical(linkage),"registry-notice-receipt.json":canonical(repack)})
        crate=b"crate"; self.replace("quprs-crate-admission",{"quprs-1.2.3.crate":crate,"crate-admission.json":canonical(dict(status="CRATE_ADMISSION_PASS",version="1.2.3",tree=self.tree,revision=f.ctx["revision"],rust_toolchain="1.90.0",sha256=sha(crate)))})

    def replace(self, logical, files):
        def edit(old): old.clear(); old.update(files)
        self.f.edit_zip(logical,edit)

    def package(self,kind,platform,name,data,consumers):
        f=self.f; logical="all-builds-dist-wheels-"+platform if kind=="wheel" else "all-builds-dist-sdist"
        package=dict(name=name,bytes=len(data),sha256=sha(data)); build=canonical(dict(schema=1,status="PACKAGE_BUILT",kind=kind,platform=platform,checkout=f.ctx,package=package))
        aid=next(r["id"] for r in f.receipt["artifacts"] if r["name"]==transport_name(logical,1))
        self.replace(logical,{name:data,"build-receipt.json":build})
        for os,py in consumers:
            smoke=dict(schema=1,status="INSTALLED_SMOKE_PASS",kind=kind,platform=os,python_version=py,artifact_id=aid,producer=f.ctx,consumer=f.ctx,package=package,build_receipt_sha256=sha(build))
            self.replace(f"quprs-{kind}-smoke-{os}-{py}",{"package-smoke.json":canonical(smoke)})

    def check(self): return verify_native_chain(self.f.folder,self.f.request,sha(canonical(self.f.request)))

    def mutate(self,logical,member,key,value):
        def edit(files):
            r=load(files[member]); r[key]=value; files[member]=canonical(r)
        self.f.edit_zip(logical,edit)

    def test_chain(self):
        out=self.check(); self.assertEqual(out,self.check()); self.assertEqual(len(out["wheels"]),4)
        self.assertEqual(out["notice"]["count"],1); self.assertFalse(out["publication_authorized"])

    def test_source_wrong_tree(self):
        self.mutate("quprs-native-rust-source-candidate","source-candidate.json","tree","d"*40)
        with self.assertRaisesRegex(ValueError,"source receipt identity"): self.check()

    def test_notice_bytes_changed(self):
        def edit(files):
            with zipfile.ZipFile(io.BytesIO(files["notices.zip"])) as z: rows={n:z.read(n) for n in z.namelist()}
            rows[self.notice_name]=b"forged license"; files["notices.zip"]=zipped(rows)
        self.f.edit_zip("quprs-registry-notice-payload",edit)
        with self.assertRaisesRegex(ValueError,"notice payload bytes mismatch"): self.check()

    def test_linkage_claim_wrong_bytes(self):
        def edit(files):
            r=load(files["native-linkage.json"]); r["wheels"][0]["native"][0]["sha256"]=sha(b"wrong"); files["native-linkage.json"]=canonical(r)
        self.f.edit_zip("quprs-wheel-linkage-ubuntu-latest",edit)
        with self.assertRaisesRegex(ValueError,"native linkage inventory mismatch"): self.check()

    def test_repack_claim_wrong_source(self):
        self.mutate("quprs-wheel-linkage-ubuntu-latest","registry-notice-receipt.json","source_archive_sha256",sha(b"wrong"))
        with self.assertRaisesRegex(ValueError,"registry repack receipt mismatch"): self.check()

    def test_wrong_crate_version(self):
        self.mutate("quprs-crate-admission","crate-admission.json","version","9.9.9")
        with self.assertRaisesRegex(ValueError,"stable crate/sdist version mismatch"): self.check()

    def test_crate_changed(self):
        self.f.edit_zip("quprs-crate-admission",lambda files: files.update({"quprs-1.2.3.crate":b"wrong"}))
        with self.assertRaisesRegex(ValueError,"crate receipt mismatch"): self.check()


if __name__ == "__main__": unittest.main()
