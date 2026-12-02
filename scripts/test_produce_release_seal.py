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
                     policy=refs({'reviewed-policy','release-request','final-delivery','license-review','source-review','relink-review','promotion-checkout'}|{f'junit-{os}-{py}' for os in PLATFORMS for py in PYTHONS}|{f'wheel-smoke-{os}-{py}' for os in PLATFORMS for py in PYTHONS}|{f'sdist-smoke-{os}' for os in ('ubuntu-latest','macos-15')}))
        self.p=dict(repository='PhysicsQoo/QuPRS',head_sha=self.head,tree_sha=self.tree,historical=None,acquisitions={'ready':h},components={'release':dict(closure=closure,checks=sorted(CHECKS),fresh_witness=['ready',1,'witness.json'])},assets=assets)
        self.request=dict(schema=1,version='0.18.2',policy=self.p,acquisition_policies={'ready':dict(repository='PhysicsQoo/QuPRS',head_sha=self.head)},ready_request=dict(revision=self.head,head_sha=self.head,tree=self.tree,acquisition_sha256=h),delivery=dict(version='0.18.2',distribution_authorized=False,publication_authorized=False))
    def check(self):return validate_review(self.request,sha(canonical(self.request)))
    def test_valid_review(self):self.assertEqual(self.check(),self.p)
    def test_assembly_identity_is_explicit(self):
        head="c"*40;path=".github/workflows/fixed-host-solver-validation.yml"
        self.request["acquisition_policies"]["assembly"]=dict(repository="PhysicsQoo/QuPRS",head_sha=head,workflow_path=path,event="push")
        self.p["acquisitions"]["assembly"]=sha(b"assembly receipt")
        with self.assertRaises(ValueError):self.check()
        self.p["acquisition_heads"]={"ready":self.head,"assembly":head}
        self.request["assembly"]={"assembly":dict(head_sha=head,tree_sha="d"*40,files={path:sha(b"workflow")})}
        self.check()
        for key,val in [("head_sha","e"*40),("files",{path:sha(b"workflow"),"rust/quprs/src/lib.rs":sha(b"code")})]:
            old=self.request["assembly"]["assembly"][key];self.request["assembly"]["assembly"][key]=val
            with self.subTest(key=key),self.assertRaises(ValueError):self.check()
            self.request["assembly"]["assembly"][key]=old
        self.request["acquisition_policies"]["assembly"]["event"]="pull_request"
        with self.assertRaises(ValueError):self.check()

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
    def test_missing_gpmc_archive_closure(self):
        self.p['components']['release']['closure']['source'].pop('gpmc-upstream-macos-15')
        with self.assertRaisesRegex(ValueError,'GPMC archive source closure incomplete'):self.check()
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


class SolverChainTests(unittest.TestCase):
    def setUp(self):
        from pathlib import Path
        self.root=Path(__file__).resolve().parents[1]
        from release_solver_chain import TARGETS, ganak_pins
        self.os='ubuntu-latest'
        pins=self.root/'src/QuPRS/utils'
        self.ganak=ganak_pins(pins/'ganak-release.txt')[TARGETS[self.os]][2]
        self.env=dict(details=dict(target='x86_64-unknown-linux-gnu',gpmc_route='local-pinned-source'),
                      tools={'CMAKE_CXX_COMPILER':dict(version='GCC',executable_sha256=sha(b'compiler'))},
                      input_sha256={'gpmc':sha(b'input'),'ganak':self.ganak,
                                     **{n+'-pin':sha((pins/(n+'-release.txt')).read_bytes()) for n in ('gpmc','ganak')}})
        self.native={'QuPRS/utils/wmc_tools/gpmc':sha(b'output'),'QuPRS/utils/wmc_tools/ganak':self.ganak,
                     **{f'quprs.libs/{n}-abc.so':sha(n.encode()) for n in ('libgmp','libgmpxx','libmpfr')}}
        self.linkage={'wheels':[{'native':[dict(member='QuPRS/utils/wmc_tools/gpmc',sha256=sha(b'output'),
            dynamic_linkage='$ORIGIN/../../../quprs.libs '+ ' '.join(n.split('/')[-1] for n in self.native if n.startswith('quprs.libs/')))]}]}
        self.log=b'GPMC manylinux native source build verified v1.0.2 source SHA\nauditwheel repair -w /tmp/repaired /tmp/input.whl\n'
    def check(self, archive=None):
        from release_solver_chain import verify_inputs
        return verify_inputs(self.os,self.env,self.native,self.linkage,self.log,self.root,archive)
    def test_linux_actual_route(self):
        out=self.check()
        self.assertEqual(out['gpmc']['repair'],'auditwheel')
        self.assertNotEqual(out['gpmc']['input_sha256'],out['gpmc']['output_sha256'])
        self.assertEqual(out['ganak']['input_sha256'],out['ganak']['output_sha256'])
    def test_ganak_changed(self):
        self.native['QuPRS/utils/wmc_tools/ganak']=sha(b'wrong')
        with self.assertRaisesRegex(ValueError,'Ganak upstream/input/output mismatch'):self.check()
    def test_missing_repair_log(self):
        self.log=b'GPMC manylinux native source build verified v1.0.2 source SHA'
        with self.assertRaisesRegex(ValueError,'build/repair observation'):self.check()
    def test_missing_loader_linkage(self):
        self.linkage['wheels'][0]['native'][0]['dynamic_linkage']='not bundled'
        with self.assertRaisesRegex(ValueError,'bundled linkage'):self.check()
    def test_wrong_route(self):
        self.env['details']['gpmc_route']='upstream-release'
        with self.assertRaisesRegex(ValueError,'Linux route mismatch'):self.check()
    def test_pin_drift(self):
        self.env['input_sha256']['gpmc-pin']='0'*64
        with self.assertRaisesRegex(ValueError,'pin bytes mismatch'):self.check()
    def test_missing_compiler(self):
        self.env['tools']={}
        with self.assertRaisesRegex(ValueError,'configured CXX missing'):self.check()
    def test_mac_requires_verified_original_archive(self):
        from unittest.mock import patch
        from release_solver_chain import TARGETS, ganak_pins
        self.os='macos-15'
        self.ganak=ganak_pins(self.root/'src/QuPRS/utils/ganak-release.txt')[TARGETS[self.os]][2]
        self.env['details'].update(target='aarch64-apple-darwin',gpmc_route='upstream-release')
        self.env['input_sha256']['ganak']=self.ganak
        self.native={'QuPRS/utils/wmc_tools/gpmc':sha(b'output'),'QuPRS/utils/wmc_tools/ganak':self.ganak,
                     **{'QuPRS/.dylibs/'+n:sha(n.encode()) for n in ('libmpfr.6.dylib','libgmpxx.4.dylib','libgmp.10.dylib')}}
        self.linkage['wheels'][0]['native'][0]['dynamic_linkage']=' '.join('@loader_path/../../.dylibs/'+n.split('/')[-1] for n in self.native if '/.dylibs/' in n)
        self.log=b'+ delocate-wheel --require-archs arm64 -w /tmp/repair -v input.whl\nModifying install name in QuPRS/utils/wmc_tools/gpmc\n'
        with self.assertRaisesRegex(ValueError,'upstream archive required'):self.check()
        with patch('release_solver_chain.verify_archive',return_value=(b'input',sha(b'input'))) as verify:
            self.assertEqual(self.check(b'original')['gpmc']['repair'],'delocate-wheel')
            self.assertEqual(verify.call_count,1)
        with patch('release_solver_chain.verify_archive',return_value=(b'other',sha(b'other'))):
            with self.assertRaisesRegex(ValueError,'upstream executable mismatch'):self.check(b'original')
    def test_reviewed_historical_record_matches_pin(self):
        from release_solver_chain import verify_historical_review, TARGETS, ganak_pins
        from release_evidence import load
        pins=ganak_pins(self.root/'src/QuPRS/utils/ganak-release.txt')
        facts={os:{'ganak':dict(archive=pins[t][0],archive_sha256=pins[t][1])} for os,t in TARGETS.items()}
        row=load((self.root/'releases/upstream-ganak-toolchain.json').read_bytes())
        self.assertTrue(verify_historical_review(row,'ganak',facts))
        row['platforms']['ubuntu-latest']['archive_sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'reviewed platform mismatch'):verify_historical_review(row,'ganak',facts)


class PromotionCheckoutTests(unittest.TestCase):
    def setUp(self):
        from pathlib import Path
        import tempfile, subprocess
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.git=lambda *a: subprocess.check_output(['git','-C',str(self.root),*a],stderr=subprocess.STDOUT).decode().strip()
        self.git('init','-b','main');self.git('config','user.name','Fixture');self.git('config','user.email','fixture@example.invalid')
        (self.root/'file').write_text('base');self.git('add','file');self.git('commit','-m','base')
        self.base=self.git('rev-parse','HEAD');self.git('checkout','-b','dev')
        (self.root/'file').write_text('head');self.git('commit','-am','head')
        self.head=self.git('rev-parse','HEAD');self.git('checkout','main')
        self.git('merge','--no-ff','dev','-m','test merge');self.merge=self.git('rev-parse','HEAD')
    def check(self, **kwargs):
        from verify_release_checkout import verify_checkout
        fields=dict(root=self.root,event='pull_request',event_sha=self.merge,head=self.head,base=self.base,head_ref='dev',head_repo='PhysicsQoo/QuPRS')
        fields.update(kwargs);return verify_checkout(**fields)
    def test_exact_promotion(self):self.assertEqual(self.check(),self.head)
    def test_wrong_repo(self):
        with self.assertRaisesRegex(ValueError,'same-repo dev'):self.check(head_repo='fork/repo')
    def test_wrong_checkout(self):
        with self.assertRaisesRegex(ValueError,'event checkout mismatch'):self.check(event_sha=self.head)
    def test_wrong_merge_parents(self):
        with self.assertRaisesRegex(ValueError,'parents mismatch'):self.check(base=self.head)
    def test_diverged_base(self):
        self.git('checkout','-b','other',self.base);(self.root/'other').write_text('other');self.git('add','other');self.git('commit','-m','other')
        other=self.git('rev-parse','HEAD');self.git('checkout','main')
        with self.assertRaisesRegex(ValueError,'not ancestor'):self.check(base=other)
    def test_manual_exact(self):
        self.git('checkout','dev')
        self.assertEqual(self.check(event='workflow_dispatch',event_sha=self.head,base=''),self.head)
    def test_merge_tree_changed(self):
        (self.root/'file').write_text('changed');self.git('commit','-am','extra')
        with self.assertRaisesRegex(ValueError,'merge tree differs'):self.check(event_sha=self.git('rev-parse','HEAD'))
    def test_retain_exact_tracked_bytes(self):
        from unittest.mock import patch
        from verify_release_checkout import retain_recipe
        (self.root/'file').write_text('dirty')
        out=self.root/'output'
        with patch('verify_release_checkout.RECIPE',{'file'}):
            retain_recipe(self.root,self.head,out)
            self.assertEqual((out/'file').read_bytes(),b'head')
            with self.assertRaises(FileExistsError):retain_recipe(self.root,self.head,out)


class ExactDevBrowserSealTests(unittest.TestCase):
    def setUp(self):
        from seal_reviewed_replay import BROWSER_DEV_JOBS, BROWSER_DEV_PREFIX
        self.head="a"*40
        self.policy=dict(repository="PhysicsQoo/QuPRS",repository_id=1000013052,
                         head_sha=self.head,workflow_path=".github/workflows/website-deploy.yml",
                         workflow_id=425159997,event="push",run_attempt=1,run_id=123,
                         required_jobs=sorted({BROWSER_DEV_PREFIX+j for j,_ in BROWSER_DEV_JOBS.values()}),
                         artifacts=[dict(id=i,name=n,zip_sha256="b"*64,job=BROWSER_DEV_PREFIX+j,upload_step=s)
                                    for i,(n,(j,s)) in enumerate(BROWSER_DEV_JOBS.items(),1)])
    def test_exact_dev_browser(self):
        from seal_reviewed_replay import exact_dev_browser
        self.assertTrue(exact_dev_browser(self.policy,self.head))
    def test_legacy_branch_stays_legacy(self):
        from seal_reviewed_replay import exact_dev_browser
        self.assertFalse(exact_dev_browser(self.policy,"c"*40))
    def test_wrong_route_rejected(self):
        from seal_reviewed_replay import exact_dev_browser
        for field,value in (("workflow_id",1),("workflow_path",".github/workflows/other.yml"),
                            ("event","pull_request"),("run_attempt",2),("repository_id",1),("repository","fork/QuPRS")):
            with self.subTest(field=field):
                p=copy.deepcopy(self.policy);p[field]=value
                with self.assertRaises(ValueError):exact_dev_browser(p,self.head)
    def test_missing_extra_duplicate_artifacts_rejected(self):
        from seal_reviewed_replay import exact_dev_browser
        for rows in (self.policy["artifacts"][:-1],self.policy["artifacts"]+[self.policy["artifacts"][0]],
                     self.policy["artifacts"][:-1]+[self.policy["artifacts"][0]]):
            p=copy.deepcopy(self.policy);p["artifacts"]=rows
            with self.assertRaises(ValueError):exact_dev_browser(p,self.head)
    def test_artifact_wrong_job_step_digest_rejected(self):
        from seal_reviewed_replay import exact_dev_browser
        for field,value in (("job","other"),("upload_step","other"),("zip_sha256","bad")):
            p=copy.deepcopy(self.policy);p["artifacts"][0][field]=value
            with self.assertRaises(ValueError):exact_dev_browser(p,self.head)
    def test_exact_dev_run_identity(self):
        from unittest.mock import patch
        from seal_reviewed_replay import verify_exact_dev_browser_run
        row=dict(id=123,workflow_id=425159997,path=".github/workflows/website-deploy.yml",
                 event="push",run_attempt=1,head_branch="dev",
                 repository={"id":1000013052},head_repository={"id":1000013052})
        with patch("seal_reviewed_replay.successful_run",return_value=row) as f:
            verify_exact_dev_browser_run(self.policy,self.head)
            f.assert_called_once_with(123,self.head)
        for field,value in (("head_branch","main"),("workflow_id",1),("event","pull_request"),("run_attempt",2),
                            ("head_repository",{"id":1})):
            with self.subTest(field=field),patch("seal_reviewed_replay.successful_run",return_value={**row,field:value}):
                with self.assertRaises(ValueError):verify_exact_dev_browser_run(self.policy,self.head)


if __name__=='__main__':unittest.main()
