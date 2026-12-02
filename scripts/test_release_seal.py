import copy
import tempfile
import unittest
import zipfile
from pathlib import Path

from release_evidence import DIMENSIONS, canonical, identity, sha
from release_seal import seal, verify_staged_delivery, verify_publisher_partition


class Fixture:
    def __init__(self, folder):
        self.folder = folder
        self.head, self.tree = "a"*40, "b"*40
        self.members = {kind: kind.encode() for kind in DIMENSIONS}
        self.members["package.whl"] = b"distribution"
        self.ident = {kind: {kind: sha(self.members[kind])} for kind in DIMENSIONS}
        self.ident["binary"]["package.whl"] = sha(self.members["package.whl"])
        self.witness = dict(schema=1, component="native", evidence_key=identity(self.ident),
                            head_sha=self.head, tree_sha=self.tree, checks={"test": "PASS", "license": "PASS"})
        self.members["witness.json"] = canonical(self.witness)
        self.policy = dict(schema=1, repository="owner/repo", head_sha=self.head, tree_sha=self.tree,
                           acquisitions={}, historical=None,
                           components={"native": dict(closure={kind: {kind: ["build", 7, kind]} for kind in DIMENSIONS},
                                                       checks=["test", "license"], fresh_witness=["build", 7, "witness.json"])},
                           assets={"package.whl": ["build", 7, "package.whl"]})
        self.policy["components"]["native"]["closure"]["binary"]["package.whl"] = ["build", 7, "package.whl"]
        self.refresh()

    def refresh(self):
        p = self.folder / "7.zip"
        with zipfile.ZipFile(p, "w") as z:
            for name, data in self.members.items():
                z.writestr(name, data)
        receipt = dict(schema=1, status="ACQUIRED_ONLY", repository="owner/repo", head_sha=self.head,
                       artifacts=[dict(id=7, zip_sha256=sha(p.read_bytes()))],
                       distribution_authorized=False, publication_authorized=False)
        (self.folder / "acquisition-receipt.json").write_bytes(canonical(receipt))
        self.policy["acquisitions"] = {"build": sha(canonical(receipt))}

    def run(self, prior=None, witnesses=None):
        return seal(self.policy, sha(canonical(self.policy)), {"build": self.folder}, prior, witnesses)

    def history(self):
        row = dict(self.witness, head_sha="c"*40, tree_sha="d"*40)
        raw = canonical(row)
        h = dict(schema=1, approval_sha256=sha(b"old approval"),
                 components={"native": dict(identity=copy.deepcopy(self.ident), witness_sha256=sha(raw), status="PASS")})
        self.policy["historical"] = dict(receipt_sha256=sha(canonical(h)), approval_sha256=h["approval_sha256"])
        self.policy["components"]["native"]["fresh_witness"] = None
        return h, {"native": raw}


class SealTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.f = Fixture(Path(self.tmp.name))

    def test_acquire_then_seal(self):
        from release_acquire import collect
        from test_release_acquire import FakeAPI

        f = self.f; api = FakeAPI()
        api.data = (f.folder / "7.zip").read_bytes()
        h = sha(api.data)
        api.policy["artifacts"][0]["zip_sha256"] = h
        api.artifact["digest"] = "sha256:" + h
        api.log = api.log.replace(api.h.encode(), h.encode())
        out = f.folder / "acquired"
        receipt = collect(api, api.policy, out)
        f.policy["acquisitions"] = {"build": sha(canonical(receipt))}
        row = f.policy["components"]["native"]
        for group in row["closure"].values():
            for ref in group.values(): ref[1] = 19
        row["fresh_witness"][1] = 19
        f.policy["assets"]["package.whl"][1] = 19
        pin = sha(canonical(f.policy))
        result = seal(f.policy, pin, {"build": out})
        self.assertEqual(result["assets"]["package.whl"]["sha256"], sha(b"distribution"))
        path = out / "19.zip"
        path.write_bytes(path.read_bytes() + b"tamper")
        with self.assertRaisesRegex(ValueError, "artifact bytes changed"):
            seal(f.policy, pin, {"build": out})

    def test_fresh_and_deterministic(self):
        f = self.f
        out = f.run()
        self.assertEqual(out, f.run())
        self.assertEqual(out["status"], "ADMISSION_SEALED")
        self.assertEqual(out["components"]["native"]["mode"], "FRESH")
        self.assertEqual(out["assets"]["package.whl"]["sha256"], sha(b"distribution"))
        self.assertFalse(out["distribution_authorized"] or out["publication_authorized"])

    def test_reuse_original_witness(self):
        f = self.f; h, w = f.history()
        out = f.run(h, w)
        self.assertEqual(out["components"]["native"]["mode"], "REUSE")
        self.assertEqual(out["components"]["native"]["witness"]["head_sha"], "c"*40)
        with self.assertRaises(ValueError): f.run(h, {"native": w["native"] + b" "})
        with self.assertRaises(ValueError): f.run(h)
        h["approval_sha256"] = sha(b"wrong")
        with self.assertRaises(ValueError): f.run(h, w)

    def test_each_dimension_drift_blocks_reuse(self):
        f = self.f; h, w = f.history()
        for kind in DIMENSIONS:
            with self.subTest(kind=kind):
                f.members[kind] += b"changed"; f.refresh()
                with self.assertRaises(ValueError): f.run(h, w)
                f.members[kind] = kind.encode(); f.refresh()

    def test_drift_fresh_evidence_allowed(self):
        f = self.f; h, _ = f.history()
        f.members["binary"] = b"changed"
        f.ident["binary"]["binary"] = sha(b"changed")
        f.witness["evidence_key"] = identity(f.ident)
        f.members["witness.json"] = canonical(f.witness)
        f.policy["components"]["native"]["fresh_witness"] = ["build", 7, "witness.json"]
        f.refresh()
        self.assertEqual(f.run(h)["components"]["native"]["mode"], "FRESH")

    def test_fresh_witness_wrong_source_key_checks(self):
        f = self.f
        for key, value in [("head_sha", "c"*40), ("tree_sha", "d"*40), ("evidence_key", sha(b"bad")),
                           ("checks", {"test": "PASS"}), ("checks", {"test": "PASS", "license": "FAIL"})]:
            with self.subTest(key=key, value=value):
                f.members["witness.json"] = canonical(dict(f.witness, **{key: value})); f.refresh()
                with self.assertRaises(ValueError): f.run()

    def test_policy_and_receipt_pins(self):
        f = self.f; pin = sha(canonical(f.policy))
        f.policy["tree_sha"] = "e"*40
        with self.assertRaises(ValueError): seal(f.policy, pin, {"build": f.folder})
        f.policy["tree_sha"] = f.tree
        path = f.folder / "acquisition-receipt.json"
        path.write_bytes(path.read_bytes().replace(b"ACQUIRED_ONLY", b"FAKE_RECEIPT"))
        with self.assertRaises(ValueError): f.run()

    def test_changed_zip_and_incomplete_closure(self):
        f = self.f; p = f.folder / "7.zip"; p.write_bytes(p.read_bytes() + b"x")
        with self.assertRaises(ValueError): f.run()
        f.refresh(); f.policy["components"]["native"]["closure"].pop("policy")
        with self.assertRaises(ValueError): f.run()

    def test_uncovered_asset_rejected(self):
        f = self.f
        f.members["extra.whl"] = b"not verified"
        f.policy["assets"]["extra.whl"] = ["build", 7, "extra.whl"]
        f.refresh()
        with self.assertRaisesRegex(ValueError, "distribution outside validated binary closure"):
            f.run()

    def test_asset_inventory_and_missing_member(self):
        f = self.f
        for name, ref in [("wrong.whl", ["build", 7, "package.whl"]), ("package.whl", ["build", 7, "missing"]),
                          ("package.whl", ["build", 8, "package.whl"])]:
            f.policy["assets"] = {name: ref}
            with self.assertRaises(ValueError): f.run()
        f.policy["assets"] = {}
        with self.assertRaises(ValueError): f.run()



class DeliverySealTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name); self.version = '0.18.2'
        self.wheels = [f'quprs-0.18.2-{p}.whl' for p in ('a','b','c','d')]
        files = {'python': self.wheels + ['quprs-0.18.2.tar.gz'],
                 'native': ['quprs-0.18.2.crate'],
                 'source': ['quprs-v0.18.2-'+n for n in ('source-only-candidate.tar.gz','source-delivery.zip','browser-delivery-candidate.zip')]}
        assets = {}
        for folder, names in files.items():
            (self.out/folder).mkdir()
            for name in names:
                b=name.encode(); (self.out/folder/name).write_bytes(b)
                assets[name] = dict(sha256=sha(b), bytes=len(b), member=['delivery', 7, name])
        for folder, names in {'native':['SHA256SUMS','rust-toolchain.txt'], 'source':['release-request.json','final-delivery-candidate.json']}.items():
            for name in names: (self.out/folder/name).write_text('auxiliary')
        self.receipt = dict(schema=1,status='ADMISSION_SEALED',repository='PhysicsQoo/QuPRS',head_sha='a'*40,tree_sha='b'*40,
                            policy_sha256=sha(b'policy'),assets=assets,components={'native':{'mode':'FRESH'}},distribution_authorized=False,publication_authorized=False)
        self.pin = dict(artifact_id=7,run_id=11,zip_sha256=sha(b'zip'),policy_sha256=self.receipt['policy_sha256'],sha256=sha(canonical(self.receipt)))
    def check(self):
        return verify_staged_delivery(self.receipt,self.pin,'PhysicsQoo/QuPRS','a'*40,'b'*40,self.version,self.out,self.wheels)
    def repin(self): self.pin['sha256']=sha(canonical(self.receipt))
    def test_positive(self):
        r=self.check(); self.assertEqual(r['assets'],9); self.assertFalse(r['publication_authorized'])
    def test_bad_pin(self):
        self.pin['sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'approved seal digest'): self.check()
    def test_wrong_tree(self):
        self.receipt['tree_sha']='c'*40;self.repin()
        with self.assertRaisesRegex(ValueError,'seal source'): self.check()
    def test_wrong_policy(self):
        self.receipt['policy_sha256']='0'*64;self.repin()
        with self.assertRaisesRegex(ValueError,'seal source'): self.check()
    def test_missing_asset(self):
        self.receipt['assets'].pop(self.wheels[0]);self.repin()
        with self.assertRaisesRegex(ValueError,'sealed delivery inventory'): self.check()
    def test_changed_file(self):
        p=self.out/'python'/self.wheels[0];p.write_bytes(b'x'*p.stat().st_size)
        with self.assertRaisesRegex(ValueError,'sealed asset digest'): self.check()
    def test_extra_file(self):
        (self.out/'python'/'extra.whl').write_bytes(b'extra')
        with self.assertRaisesRegex(ValueError,'staged delivery inventory'): self.check()
    def test_replay_candidate_rejected(self):
        self.receipt["status"]="ADMISSION_SEAL_CANDIDATE_ONLY";self.repin()
        with self.assertRaises(ValueError):self.check()
        with self.assertRaises(ValueError):self.check_handoff()
    def test_candidate_cannot_grant_authority(self):
        self.receipt['publication_authorized']=True;self.repin()
        with self.assertRaisesRegex(ValueError,'seal source'): self.check()
    def test_wrong_version(self):
        self.version='0.18.3'
        with self.assertRaisesRegex(ValueError,'sealed delivery inventory'): self.check()


    def check_handoff(self, partition='python'):
        return verify_publisher_partition(self.receipt,self.pin,'PhysicsQoo/QuPRS',self.version,self.out/partition,partition)
    def test_handoff_python(self):
        self.assertEqual(self.check_handoff(),5)
    def test_handoff_native(self):
        self.assertEqual(self.check_handoff('native'),1)
    def test_handoff_source(self):
        for n in ('admission-seal.json','source-guide-url.txt','source-delivery-url.txt'):
            (self.out/'source'/n).write_text('auxiliary')
        self.assertEqual(self.check_handoff('source'),3)
    def test_handoff_tamper(self):
        p=self.out/'python'/self.wheels[0];p.write_bytes(b'x'*p.stat().st_size)
        with self.assertRaisesRegex(ValueError,'publisher asset digest'):self.check_handoff()
    def test_handoff_extra(self):
        (self.out/'python'/'extra.whl').write_text('extra')
        with self.assertRaisesRegex(ValueError,'partition inventory'):self.check_handoff()
    def test_handoff_pin(self):
        self.pin['policy_sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'seal digest or policy'):self.check_handoff()
    def test_handoff_missing(self):
        (self.out/'native'/'SHA256SUMS').unlink()
        with self.assertRaisesRegex(ValueError,'partition inventory'):self.check_handoff('native')

if __name__ == "__main__":
    unittest.main()
