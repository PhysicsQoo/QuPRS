import copy
import unittest
from produce_release_seal import CHECKS, PLATFORMS, PYTHONS, RECIPE, validate_review, verify_toolchain_record
from release_evidence import canonical, sha


class ProducerTests(unittest.TestCase):
    def setUp(self):
        self.head='a'*40; self.tree='b'*40; h=sha(b'receipt')
        names=[f'quprs-0.18.2-{n}.whl' for n in PLATFORMS]+['quprs-0.18.2.tar.gz','quprs-0.18.2.crate']+[f'quprs-v0.18.2-{n}' for n in ('source-only-candidate.tar.gz','source-delivery.zip','browser-delivery-candidate.zip')]
        def refs(names):return {n:['ready',i+1,n] for i,n in enumerate(sorted(names))}
        assets=refs(names)
        closure=dict(binary=assets,source=refs({'sdist','native-source','registry-notices','corresponding-source','relink-witness','gpmc-upstream-macos-15','gpmc-upstream-macos-15-intel'}),recipe=refs(RECIPE),
                     toolchain=refs({f'wheel-{os}' for os in PLATFORMS}|{f'source-{os}-{py}' for os in PLATFORMS for py in PYTHONS}|{f'wheel-{os}-environment' for os in PLATFORMS}|{'sdist','sdist-environment','crate','browser-core','browser-counter','browser-rawmocs','gpmc','ganak'}),
                     policy=refs({'reviewed-policy','release-request','final-delivery','license-review','source-review','relink-review'}|{f'junit-{os}-{py}' for os in PLATFORMS for py in PYTHONS}|{f'wheel-smoke-{os}-{py}' for os in PLATFORMS for py in PYTHONS}|{f'sdist-smoke-{os}' for os in ('ubuntu-latest','macos-15')}))
        self.p=dict(repository='PhysicsQoo/QuPRS',head_sha=self.head,tree_sha=self.tree,historical=None,acquisitions={'ready':h},components={'release':dict(closure=closure,checks=sorted(CHECKS),fresh_witness=['ready',1,'witness.json'])},assets=assets)
        self.request=dict(schema=1,version='0.18.2',policy=self.p,acquisition_policies={'ready':dict(repository='PhysicsQoo/QuPRS',head_sha=self.head)},ready_request=dict(revision=self.head,head_sha=self.head,tree=self.tree,acquisition_sha256=h),delivery=dict(version='0.18.2',distribution_authorized=False,publication_authorized=False))
    def check(self):return validate_review(self.request,sha(canonical(self.request)))
    def test_valid_review(self):self.assertEqual(self.check(),self.p)
    def test_wrong_pin(self):
        with self.assertRaisesRegex(ValueError,'independent review request pin'):validate_review(self.request,'0'*64)
    def test_missing_closure(self):
        for dim,key in [('source','native-source'),('recipe','scripts/ci_native_matrix_fingerprint.py'),('toolchain','wheel-ubuntu-latest'),('policy','junit-ubuntu-latest-3.12')]:
            with self.subTest(dim=dim):
                closure=self.p['components']['release']['closure'][dim];saved=closure.pop(key)
                with self.assertRaisesRegex(ValueError,'closure incomplete'):self.check()
                closure[key]=saved
    def test_tracked_recipe_not_hypothetical_uv_lock(self):
        self.assertNotIn('uv.lock', RECIPE)
        self.assertIn('pyproject.toml', RECIPE)
        self.assertIn('rust/quprs/Cargo.lock', RECIPE)
        self.assertIn('scripts/release_candidate_policy.py', RECIPE)
        self.check()
    def test_historical_not_fresh(self):
        self.p['historical']={'receipt_sha256':'a'*64}
        with self.assertRaisesRegex(ValueError,'fresh engineering'):self.check()
    def test_wrong_checkout(self):
        self.request['ready_request']['revision']='c'*40
        with self.assertRaisesRegex(ValueError,'fresh engineering'):self.check()
    def test_self_authorization(self):
        self.request['delivery']['publication_authorized']=True
        with self.assertRaisesRegex(ValueError,'candidate authority'):self.check()
    def test_missing_check(self):
        self.p['components']['release']['checks'].remove('license')
        with self.assertRaisesRegex(ValueError,'required fresh reviewed checks'):self.check()
    def test_duplicate_capture(self):
        t=self.p['components']['release']['closure']['toolchain'];t['gpmc']=t['ganak']
        with self.assertRaisesRegex(ValueError,'duplicate toolchain capture'):self.check()
    def test_capture_bound(self):
        b={'wheel.whl':sha(b'wheel')};r=dict(schema=1,status='TOOLCHAIN_CAPTURED_ONLY',component='wheel-ubuntu-latest',revision=self.head,tree=self.tree,binary_sha256=b,tools={'rustc':sha(b'rust')})
        verify_toolchain_record(r,'wheel-ubuntu-latest',self.head,self.tree,b)
        for field,value in [('binary_sha256',{'wheel.whl':'0'*64}),('component','wrong'),('tools',{}),('tree','c'*40)]:
            bad=copy.deepcopy(r);bad[field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):verify_toolchain_record(bad,'wheel-ubuntu-latest',self.head,self.tree,b)

if __name__=='__main__':unittest.main()
