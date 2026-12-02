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


class DeferredWheelMatrixTests(unittest.TestCase):
    def fixture(self):
        prefix = "Installed artifacts / Platform wheels (macos-15-intel) / "
        builder = prefix + "Build wheels on macos-15-intel"
        names = [prefix + f"Wheel smoke (macos-15-intel, py3.{py})" for py in (11, 12, 13, 14)]
        placeholder = prefix + "Wheel smoke (${{ inputs.os }}, py${{ matrix.python-version }})"
        p = dict(repository="PhysicsQoo/QuPRS", workflow_path=".github/workflows/release-ready-main.yml",
                 run_id=11, run_attempt=2, head_sha="a"*40, required_jobs=[builder] + names)
        def job(i, name, attempt, conclusion, start, end):
            return dict(id=i, name=name, run_id=11, run_attempt=attempt, head_sha="a"*40,
                        status="completed", conclusion=conclusion, steps=[],
                        started_at=f"2026-01-01T00:{start}:00Z", completed_at=f"2026-01-01T00:{end}:00Z")
        first = [job(1, builder, 1, "failure", "00", "01"),
                 job(2, placeholder, 1, "skipped", "02", "02")]
        second = [job(3, builder, 2, "success", "03", "04")] + [
            job(i+4, name, 2, "success", "05", "06") for i, name in enumerate(names)]
        return p, first, second, names

    def test_actual_shape_recovers_without_synthetic_producers(self):
        p, first, second, names = self.fixture()
        result = select_jobs(p, [first, second])
        self.assertEqual([result[n]["id"] for n in names], [4, 5, 6, 7])
        self.assertTrue(all(result[n]["run_attempt"] == 2 for n in names))

    def test_recovery_stays_fail_closed(self):
        for kind in ("missing_latest", "duplicate_latest", "missing_placeholder",
                     "foreign_placeholder", "duplicate_placeholder", "not_skipped",
                     "placeholder_steps", "wrong_head", "wrong_attempt", "wrong_run",
                     "missing_builder", "successful_old_builder", "partial_expansion",
                     "overlap", "missing_policy_slot", "unrelated_workflow",
                     "unrelated_repository", "failed_recovered_builder", "early_placeholder",
                     "early_recovered_smoke", "reused_placeholder_id", "coexisting_placeholder"):
            with self.subTest(kind=kind):
                p, first, second, names = self.fixture()
                if kind == "missing_latest": second.pop()
                if kind == "duplicate_latest": second.append(dict(second[-1], id=99))
                if kind == "missing_placeholder": first.pop()
                if kind == "foreign_placeholder": first[1]["name"] = "other / " + first[1]["name"]
                if kind == "duplicate_placeholder": first.append(dict(first[1], id=99))
                if kind == "not_skipped": first[1]["conclusion"] = "success"
                if kind == "placeholder_steps": first[1]["steps"] = [{"name": "executed"}]
                if kind == "wrong_head": first[1]["head_sha"] = "b"*40
                if kind == "wrong_attempt": first[1]["run_attempt"] = 2
                if kind == "wrong_run": first[1]["run_id"] = 12
                if kind == "missing_builder": first.pop(0)
                if kind == "successful_old_builder": first[0]["conclusion"] = "success"
                if kind == "partial_expansion": first.append(dict(second[1], id=99, run_attempt=1))
                if kind == "overlap": second[1]["started_at"] = first[1]["completed_at"]
                if kind == "missing_policy_slot": p["required_jobs"].remove(names[-1])
                if kind == "unrelated_workflow": p["workflow_path"] = ".github/workflows/other.yml"
                if kind == "unrelated_repository": p["repository"] = "other/repo"
                if kind == "failed_recovered_builder": second[0]["conclusion"] = "failure"
                if kind == "early_placeholder":
                    first[1]["started_at"] = first[1]["completed_at"] = first[0]["started_at"]
                if kind == "early_recovered_smoke": second[1]["started_at"] = second[0]["started_at"]
                if kind == "reused_placeholder_id": second[1]["id"] = first[1]["id"]
                if kind == "coexisting_placeholder": second.append(dict(first[1], id=99, run_attempt=2))
                with self.assertRaises(ValueError):
                    select_jobs(p, [first, second])

    def test_cannot_lose_a_previously_concrete_job(self):
        p, first, second, names = self.fixture()
        prior = dict(second[1], id=98, run_attempt=1,
                     started_at="2026-01-01T00:00:00Z", completed_at="2026-01-01T00:01:00Z")
        p["run_attempt"] = 3
        third = [dict(j, id=j["id"]+100, run_attempt=3,
                      started_at="2026-01-01T00:07:00Z", completed_at="2026-01-01T00:08:00Z")
                 for j in second]
        with self.assertRaises(ValueError):
            select_jobs(p, [[first[0], prior], first, third])


if __name__ == "__main__":
    unittest.main()
