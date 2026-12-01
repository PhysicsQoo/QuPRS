import copy
import io
import tempfile
import unittest
import zipfile
from pathlib import Path

from release_acquire import attempt_jobs, collect, select_jobs, upload_receipt
from release_evidence import sha


class FakeAPI:
    def __init__(self):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr("file", b"release bytes")
        self.data = b.getvalue()
        self.h = sha(self.data)
        self.policy = dict(repository="owner/repo", repository_id=7, run_id=11, run_attempt=2,
                           workflow_id=3, workflow_path=".github/workflows/release.yml", event="push",
                           head_sha="a"*40, required_jobs=["build", "verify"],
                           artifacts=[dict(id=19, name="wheel-attempt-2", zip_sha256=self.h,
                                           job="build", upload_step="Upload wheels")])
        r = dict(id=7, full_name="owner/repo")
        self.run = dict(id=11, run_attempt=2, workflow_id=3, event="push", head_sha="a"*40,
                        path=self.policy["workflow_path"], repository=r, head_repository=copy.deepcopy(r),
                        status="completed", conclusion="success")
        self.jobs = [dict(id=i, name=n, run_id=11, head_sha="a"*40, status="completed", conclusion="success",
                          run_attempt=2, started_at="2026-01-01T00:02:00Z", completed_at="2026-01-01T00:03:00Z",
                          steps=[dict(name="Upload wheels", status="completed", conclusion="success")])
                     for i, n in [(5, "build"), (6, "verify")]]
        self.first = [dict(j, id=j["id"]+20, run_attempt=1, conclusion="failure",
                           started_at="2026-01-01T00:00:00Z", completed_at="2026-01-01T00:01:00Z")
                      for j in self.jobs]
        self.artifact = dict(created_at="2026-01-01T00:02:30Z", id=19, name="wheel-attempt-2", expired=False, digest="sha256:"+self.h,
                             workflow_run=dict(id=11, head_sha="a"*40, repository_id=7, head_repository_id=7))
        self.log = (f"SHA256 digest of uploaded artifact zip is {self.h}\n"
                    "Artifact wheel-attempt-2.zip successfully finalized. Artifact ID is 19\n").encode()
        self.calls = []

    def json(self, path):
        self.calls.append(path)
        if "/jobs?" in path:
            jobs = self.first if "/attempts/1/" in path else self.jobs
            return dict(total_count=len(jobs), jobs=jobs)
        if path.endswith("/attempts/1"):
            return dict(self.run, run_attempt=1, conclusion="failure")
        if "/attempts/2" in path or path.endswith("/runs/11"):
            return self.run
        if path.endswith("/artifacts/19"):
            return self.artifact
        raise AssertionError(path)

    def get(self, path, output=None):
        self.calls.append(path)
        if path.endswith("/jobs/5/logs"):
            return self.log
        if path.endswith("/artifacts/19/zip"):
            output.write_bytes(self.data)
            return None
        raise AssertionError(path)


class AcquisitionTests(unittest.TestCase):
    def run_collect(self, api, fail=False):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "result"
            if fail:
                with self.assertRaises(ValueError):
                    collect(api, api.policy, out)
                self.assertFalse((out / "acquisition-receipt.json").exists())
                return
            r = collect(api, api.policy, out)
            self.assertTrue((out / "acquisition-receipt.json").is_file())
            self.assertEqual((out / "19.zip").read_bytes(), api.data)
            self.assertEqual(r["required_jobs"], {"build": 5, "verify": 6})
            self.assertFalse(r["publication_authorized"] or r["distribution_authorized"])
            with self.assertRaises(FileExistsError):
                collect(api, api.policy, out)
            self.assertIn("repos/owner/repo/actions/runs/11/attempts/2/jobs?per_page=100&page=1", api.calls)

    def test_acquire(self):
        self.run_collect(FakeAPI())

    def test_run_drift(self):
        for k, v in [("run_attempt", 1), ("workflow_id", 4), ("head_sha", "b"*40),
                     ("event", "pull_request"), ("conclusion", "failure")]:
            with self.subTest(k=k):
                api = FakeAPI(); api.run[k] = v; self.run_collect(api, True)

    def test_missing_failed_duplicate_job(self):
        for kind in ("missing", "failed", "duplicate", "wrong_head", "upload_failed"):
            with self.subTest(kind=kind):
                api = FakeAPI()
                if kind == "missing": api.jobs.pop()
                if kind == "failed": api.jobs[1]["conclusion"] = "failure"
                if kind == "duplicate": api.jobs.append(dict(api.jobs[0], id=8))
                if kind == "wrong_head": api.jobs[0]["head_sha"] = "b"*40
                if kind == "upload_failed": api.jobs[0]["steps"][0]["conclusion"] = "failure"
                self.run_collect(api, True)

    def test_wrong_artifact_or_bytes(self):
        for kind in ("name", "digest", "expired", "bytes", "repo", "timestamp"):
            with self.subTest(kind=kind):
                api = FakeAPI()
                if kind == "name": api.artifact["name"] = "other"
                if kind == "digest": api.artifact["digest"] = "sha256:"+"b"*64
                if kind == "expired": api.artifact["expired"] = True
                if kind == "bytes": api.data += b"tamper"
                if kind == "repo": api.artifact["workflow_run"]["head_repository_id"] = 8
                if kind == "timestamp": api.artifact["created_at"] = "2026-01-01T00:00:30Z"
                self.run_collect(api, True)

    def test_upload_transaction(self):
        api = FakeAPI(); a = api.policy["artifacts"][0]
        upload_receipt(api.log, a)
        upload_receipt(api.log.replace(b"Artifact ID is ", b"Artifact ID "), a)
        for log in (api.log.replace(b"19", b"20"), api.log.replace(api.h.encode(), b"0"*64),
                    api.log + api.log, api.log.splitlines()[1],
                    api.log.splitlines()[0] + b"\nArtifact other.zip successfully finalized. Artifact ID is 20\n" + api.log.splitlines()[1]):
            with self.subTest(log=log), self.assertRaises(ValueError): upload_receipt(log, a)

    def test_pagination(self):
        class API:
            def json(self, path):
                page = int(path.rsplit("=", 1)[1])
                return dict(total_count=101, jobs=[dict(id=i) for i in (range(1, 101) if page == 1 else [101])])
        self.assertEqual(len(attempt_jobs(API(), "run")), 101)
        api = FakeAPI(); api.jobs = [dict(id=1), dict(id=1)]
        with self.assertRaises(ValueError): attempt_jobs(api, "run")

    def test_carried_job_keeps_original_id(self):
        api = FakeAPI()
        old = api.first[0]
        old["conclusion"] = "success"
        api.jobs[0] = dict(old, id=5, run_attempt=2)
        selected = select_jobs(api.policy, [api.first, api.jobs])
        self.assertEqual(selected["build"]["id"], 25)
        self.assertEqual(selected["verify"]["run_attempt"], 2)
        api.artifact["created_at"] = "2026-01-01T00:00:30Z"
        original_get = api.get
        api.get = lambda path, output=None: api.log if path.endswith("/jobs/25/logs") else original_get(path, output)
        with tempfile.TemporaryDirectory() as d:
            receipt = collect(api, api.policy, Path(d)/"result")
            self.assertEqual(receipt["artifacts"][0]["producer_attempt"], 1)
            self.assertEqual(receipt["artifacts"][0]["job_id"], 25)
            self.assertNotIn("repos/owner/repo/actions/jobs/5/logs", api.calls)

    def test_latest_execution_only(self):
        for kind in ("failed_rerun", "changed_conclusion", "overlap", "reused_id", "wrong_attempt", "missing_attempt"):
            with self.subTest(kind=kind):
                api = FakeAPI(); old = api.first[0]; old["conclusion"] = "success"
                if kind == "failed_rerun": api.jobs[0]["conclusion"] = "failure"
                if kind == "changed_conclusion": api.jobs[0] = dict(old, id=5, run_attempt=2, conclusion="failure")
                if kind == "overlap": api.jobs[0]["started_at"] = old["completed_at"]
                if kind == "reused_id": api.jobs[0]["id"] = old["id"]
                if kind == "wrong_attempt": api.jobs[0]["run_attempt"] = 1
                if kind == "missing_attempt": api.first.pop(0)
                self.run_collect(api, True)

    def test_rerun_during_acquisition_rejected(self):
        api = FakeAPI(); get = api.get
        def changed(path, output=None):
            result = get(path, output)
            if output is not None: api.run["run_attempt"] = 3
            return result
        api.get = changed
        self.run_collect(api, True)

    def test_invalid_repository(self):
        for name in ("../repo", "owner/..", "owner/repo/other"):
            api = FakeAPI(); api.policy["repository"] = name
            self.run_collect(api, True)
            self.assertEqual(api.calls, [])

    def test_duplicate_policy(self):
        api = FakeAPI(); api.policy["artifacts"].append(api.policy["artifacts"][0])
        self.run_collect(api, True)


if __name__ == "__main__":
    unittest.main()
