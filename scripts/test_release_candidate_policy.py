import copy
import io
import tempfile
import unittest
import zipfile
from pathlib import Path

from release_candidate_policy import (REPOSITORY, REPOSITORY_ID, WORKFLOW, acquire_candidate,
                                      artifact_pages, compile_policy, required_inventory, transport_name, verify_source_slot, verify_resolved_dependencies)
from release_evidence import canonical, sha


class API:
    def __init__(self):
        self.request = dict(schema=1, run_id=11, run_attempt=1, workflow_id=3,
                            head_sha="a"*40, event="pull_request")
        r = dict(id=REPOSITORY_ID, full_name=REPOSITORY)
        self.run = dict(id=11, run_attempt=1, workflow_id=3, event="pull_request", head_sha="a"*40,
                        path=WORKFLOW, repository=r, head_repository=copy.deepcopy(r),
                        status="completed", conclusion="success")
        names, artifacts = required_inventory()
        self.jobs = [dict(id=i+1, name=n, run_id=11, run_attempt=1, head_sha="a"*40,
                          started_at="2026-01-01T00:00:00Z", completed_at="2026-01-01T00:01:00Z",
                          status="completed", conclusion="success", steps=[]) for i,n in enumerate(names)]
        by_name = {j["name"]: j for j in self.jobs}
        self.artifacts, self.zips, self.logs = [], {}, {}
        for i,(n,(job,step)) in enumerate(artifacts.items(), 100):
            n = transport_name(n, 1)
            b = io.BytesIO()
            with zipfile.ZipFile(b, "w") as z: z.writestr("payload", n.encode())
            data = b.getvalue(); digest = sha(data)
            self.zips[i] = data
            j = by_name[job]; j["steps"].append(dict(name=step, status="completed", conclusion="success"))
            self.logs[j["id"]] = self.logs.get(j["id"], b"") + (
                f"SHA256 digest of uploaded artifact zip is {digest}\nArtifact {n}.zip successfully finalized. Artifact ID {i}\n").encode()
            self.artifacts.append(dict(id=i, name=n, expired=False, digest="sha256:"+digest,
                                       created_at="2026-01-01T00:00:30Z", workflow_run=dict(id=11, head_sha="a"*40,
                                       repository_id=REPOSITORY_ID, head_repository_id=REPOSITORY_ID)))

    def json(self, endpoint):
        if "/jobs?" in endpoint: return dict(total_count=len(self.jobs), jobs=self.jobs)
        if "/artifacts?" in endpoint: return dict(total_count=len(self.artifacts), artifacts=self.artifacts)
        if endpoint.endswith("/runs/11") or endpoint.endswith("/attempts/1"): return self.run
        if "/artifacts/" in endpoint:
            return next(a for a in self.artifacts if a["id"] == int(endpoint.rsplit("/",1)[1]))
        raise AssertionError(endpoint)

    def get(self, endpoint, output=None):
        kind, id, action = endpoint.rsplit("/",3)[1:]
        if kind == "jobs" and action == "logs": return self.logs[int(id)]
        if kind == "artifacts" and action == "zip": output.write_bytes(self.zips[int(id)]); return None
        raise AssertionError(endpoint)

    def compile(self): return compile_policy(self, self.request, sha(canonical(self.request)))


class PolicyTests(unittest.TestCase):
    def test_inventory_and_acquisition(self):
        api = API(); p = api.compile()
        self.assertEqual(len(p["required_jobs"]), 44)
        self.assertEqual(len(p["artifacts"]), 47)
        with tempfile.TemporaryDirectory() as tmp:
            r = acquire_candidate(api, api.request, sha(canonical(api.request)), Path(tmp)/"out")
            self.assertEqual(len(r["artifacts"]), 47)
            self.assertFalse(r["publication_authorized"] or r["distribution_authorized"])

    def test_wrong_attempt_suffix_rejected(self):
        _, inventory = required_inventory()
        for logical in inventory:
            with self.subTest(logical=logical):
                api = API()
                artifact = next(a for a in api.artifacts if a["name"] == transport_name(logical, 1))
                artifact["name"] = transport_name(logical, 2)
                with self.assertRaisesRegex(ValueError, "missing or ambiguous current artifact"):
                    api.compile()

    def test_every_required_slot_is_attempt_scoped(self):
        _, inventory = required_inventory()
        self.assertEqual(len(inventory), 47)
        first = {transport_name(name, 1) for name in inventory}
        second = {transport_name(name, 2) for name in inventory}
        self.assertEqual(len(first), 47)
        self.assertTrue(first.isdisjoint(second))
        for invalid in (0, -1, True, "2"):
            with self.assertRaises(ValueError): transport_name("quprs-crate-admission", invalid)

    def test_request_tamper_and_shrunk_inventory(self):
        api = API(); pin = sha(canonical(api.request)); api.request["run_id"] = 12
        with self.assertRaisesRegex(ValueError, "untrusted run request"): compile_policy(api, api.request, pin)
        api = API(); api.request["required_jobs"] = []
        with self.assertRaisesRegex(ValueError, "run request schema"): api.compile()

    def test_missing_or_failed_matrix_job(self):
        for kind in ("missing", "failed", "skipped", "duplicate", "wrong_source"):
            with self.subTest(kind=kind):
                api = API(); job = next(j for j in api.jobs if j["name"].endswith("py3.14)"))
                if kind == "missing": api.jobs.remove(job)
                if kind in ("failed", "skipped"): job["conclusion"] = kind
                if kind == "duplicate": api.jobs.append(dict(job, id=999))
                if kind == "wrong_source": job["head_sha"] = "b"*40
                with self.assertRaises(ValueError): api.compile()

    def test_artifact_metadata_rejected(self):
        for kind in ("missing", "expired", "foreign", "ambiguous", "wrong_digest", "stale"):
            with self.subTest(kind=kind):
                api = API(); a = api.artifacts[0]
                if kind == "missing": api.artifacts.remove(a)
                if kind == "expired": a["expired"] = True
                if kind == "foreign": a["workflow_run"]["head_repository_id"] = 1
                if kind == "ambiguous": api.artifacts.append(dict(a, id=999))
                if kind == "wrong_digest": a["digest"] = "none"
                if kind == "stale": a["created_at"] = "2025-12-31T23:59:30Z"
                with self.assertRaises(ValueError): api.compile()

    def test_ignore_stale_artifact_not_current(self):
        api = API(); p = api.compile()
        api.artifacts.append(dict(api.artifacts[0], id=999, created_at="2025-12-31T23:59:30Z"))
        self.assertEqual(api.compile(), p)

    def test_wrong_workflow_event_or_repo(self):
        for key, value in [("path", "wrong.yml"), ("workflow_id", 4), ("event", "push"), ("head_repository", {"id":1,"full_name":"fork/repo"})]:
            api = API(); api.run[key] = value
            with self.assertRaises(ValueError): api.compile()

    def test_pagination(self):
        class Pages:
            def json(self, endpoint):
                page = int(endpoint.rsplit("=",1)[1])
                return dict(total_count=101, artifacts=[dict(id=i) for i in (range(1,101) if page==1 else [101])])
        self.assertEqual(len(artifact_pages(Pages(), "run")), 101)
        api = API(); api.artifacts.append(api.artifacts[0])
        with self.assertRaises(ValueError): api.compile()



class SourceReplayTests(unittest.TestCase):
    def setUp(self):
        self.tree='b'*40;self.revision='a'*40;self.contract=sha(b'policy')
        self.xml=b'<testsuites><testsuite tests="2" skipped="1" failures="0" errors="0"><testcase name="pass"/><testcase name="skip"><skipped/></testcase></testsuite></testsuites>'
        self.env=dict(runner_os='Linux',runner_arch='X64',python='3.12.1',image_os='ubuntu24',image_version='20261201.1',rustc_sha256=sha(b'rust'),pip_sha256=sha(b'pip'),native_libs={'gmp':'6','mpfr':'4'})
        self.witness=dict(schema=1,slot='3.12|ubuntu-latest',job_step_status='success',complete=True,reuse_decision='NOT_CERTIFIED',source=dict(tree=self.tree,contract_sha256=self.contract,submodule_sha256=sha(b''),command_contract='native-16-python-4-rust-source-v3'),environment=self.env)
        self.report=dict(provenance=dict(github_sha=self.revision,runner_os='Linux',runner_arch='X64',python='3.12.1',runner_image='ubuntu24',runner_image_version='20261201.1'),status='COMPLETE',expected=32,observed=32,counts={'PASS':32},ganak_distribution='PASS',problems=[])
    def check(self,audit=None):return verify_source_slot(self.xml,self.report,self.witness,'ubuntu-latest','3.12',self.tree,self.revision,self.contract,audit or (lambda raw:self.report))
    def test_positive(self):self.assertEqual(self.check()['tests'],2)
    def fresh(self):
        return verify_source_slot(self.xml,self.report,self.witness,'ubuntu-latest','3.12',self.tree,self.revision,self.contract,lambda raw:self.report,require_resolved_dependencies=True)
    def inventory(self):
        rows=[dict(name=n,version='1.0') for n in ('maturin','pip','pytest','quprs')]
        self.env.update(resolved_python_packages=rows,resolved_python_packages_sha256=sha(canonical(rows)))
        self.report['provenance']['checkout_sha']=self.revision
    def test_fresh_dependency_evidence(self):
        self.inventory()
        self.assertEqual(self.fresh()['tests'],2)
    def test_historical_dependency_evidence_not_fresh(self):
        self.assertEqual(self.check()['tests'],2)
        with self.assertRaisesRegex(ValueError,'dependency inventory'):self.fresh()
    def test_main_pr_checkout_provenance(self):
        self.inventory();self.report['provenance']['github_sha']='c'*40
        self.assertEqual(self.fresh()['tests'],2)
        self.report['provenance']['checkout_sha']='d'*40
        with self.assertRaisesRegex(ValueError,'checkout provenance mismatch'):self.fresh()
    def test_wrong_event_provenance(self):
        self.inventory()
        with self.assertRaisesRegex(ValueError,'event SHA mismatch'):
            verify_source_slot(self.xml,self.report,self.witness,'ubuntu-latest','3.12',self.tree,self.revision,self.contract,lambda raw:self.report,require_resolved_dependencies=True,expected_event_sha='c'*40)
    def test_fresh_missing_checkout_provenance(self):
        self.inventory();self.report['provenance'].pop('checkout_sha')
        with self.assertRaisesRegex(ValueError,'checkout provenance mismatch'):self.fresh()
    def test_dependency_digest_drift(self):
        self.inventory();self.env['resolved_python_packages'][0]['version']='2.0'
        with self.assertRaisesRegex(ValueError,'digest mismatch'):self.fresh()
    def test_dependency_noncanonical(self):
        self.inventory();self.env['resolved_python_packages'].reverse()
        self.env['resolved_python_packages_sha256']=sha(canonical(self.env['resolved_python_packages']))
        with self.assertRaisesRegex(ValueError,'noncanonical'):self.fresh()
    def test_dependency_duplicate(self):
        self.inventory();self.env['resolved_python_packages'].append(dict(name='quprs',version='2.0'))
        self.env['resolved_python_packages_sha256']=sha(canonical(self.env['resolved_python_packages']))
        with self.assertRaisesRegex(ValueError,'noncanonical'):self.fresh()
    def test_dependency_required_package(self):
        self.inventory();self.env['resolved_python_packages'].pop()
        self.env['resolved_python_packages_sha256']=sha(canonical(self.env['resolved_python_packages']))
        with self.assertRaisesRegex(ValueError,'required packages'):self.fresh()
    def test_dependency_version_mismatch(self):
        self.inventory()
        with self.assertRaisesRegex(ValueError,'installed source version mismatch'):verify_resolved_dependencies(self.env,'0.18.2')
        verify_resolved_dependencies(self.env,'1.0')
    def test_editable_path_omitted(self):
        from ci_native_matrix_fingerprint import resolved_packages
        self.assertEqual(resolved_packages('[{"name":"QuPRS","version":"0.18.2","editable_project_location":"/private/path"}]'),[dict(name='quprs',version='0.18.2')])
    def test_dependency_url_not_inventory(self):
        from ci_native_matrix_fingerprint import resolved_packages
        self.assertEqual(resolved_packages('[{"name":"QuPRS","version":"https://example.invalid/token"}]'),[])
        self.assertEqual(resolved_packages('[{"name":"My_Pkg","version":"1.2.3"}]'),[dict(name='my-pkg',version='1.2.3')])
    def test_incomplete_not_reusable(self):
        self.report['status']='INCONCLUSIVE_RESOURCE'
        with self.assertRaisesRegex(ValueError,'not reusable'):self.check()
    def test_fresh_resource_inconclusive_is_not_failure_or_pass(self):
        self.report['status']='INCONCLUSIVE_RESOURCE'
        self.report['counts']={'PASS':31,'INCONCLUSIVE_RESOURCE':1,'FAIL':0,'ERROR':0,'SKIP':0}
        result=verify_source_slot(self.xml,self.report,self.witness,'ubuntu-latest','3.12',self.tree,self.revision,self.contract,lambda raw:self.report,require_complete_science=False)
        self.assertEqual(result['science_status'],'INCONCLUSIVE_RESOURCE')
        self.assertEqual(result['science_counts']['PASS'],31)
        with self.assertRaisesRegex(ValueError,'not reusable'):self.check()

    def test_wrong_tree(self):
        self.witness['source']['tree']='c'*40
        with self.assertRaisesRegex(ValueError,'contract mismatch'):self.check()
    def test_wrong_environment(self):
        self.env['python']='3.13.1'
        with self.assertRaisesRegex(ValueError,'environment mismatch'):self.check()
    def test_mismatched_report(self):
        with self.assertRaisesRegex(ValueError,'differs from JUnit'):self.check(lambda raw:dict(self.report,status='BLOCKED'))
    def test_failed_junit(self):
        self.xml=self.xml.replace(b'<testcase name="pass"/>',b'<testcase name="pass"><failure/></testcase>')
        with self.assertRaisesRegex(ValueError,'JUnit result mismatch'):self.check()
    def test_wrong_provenance(self):
        self.report['provenance']['github_sha']='d'*40
        with self.assertRaisesRegex(ValueError,'provenance mismatch'):self.check()

if __name__ == "__main__": unittest.main()
