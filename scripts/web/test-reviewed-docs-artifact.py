"""Offline reviewed Docs archive and origin admission tests."""
import hashlib
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
import reviewed_docs_artifact as artifact


class ReplayTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / "artifact"
        self.folder.mkdir()
        self.m = dict(schema=1, tag="v0.18.1", source_sha="a"*40,
                      base_sha="b"*40, base_docs_tree="c"*40,
                      reviewed_docs_tree="d"*40, run_id=123, run_attempt=1)
        self.make_tar("docs/v0.18.1/index.html")
        for name, key in (("tag.txt", "tag"), ("source-sha.txt", "source_sha"), ("base-sha.txt", "base_sha")):
            (self.folder / name).write_text(self.m[key]+"\n")

    def make_tar(self, name, kind=tarfile.REGTYPE):
        with tarfile.open(self.folder / "docs.tar.gz", "w:gz") as t:
            member = tarfile.TarInfo(name)
            member.type = kind
            if kind == tarfile.REGTYPE:
                member.size = 2
                t.addfile(member, io.BytesIO(b"ok"))
            else:
                member.linkname = "../escape"
                t.addfile(member)
        self.m["archive_sha256"] = artifact.digest(self.folder / "docs.tar.gz")
        (self.folder / "review.json").write_text(json.dumps(self.m))

    def validate(self):
        return artifact.validate_manifest(self.folder, "v0.18.1", "a"*40)

    def test_manifest_and_unpack(self):
        self.assertEqual(self.validate(), self.m)
        artifact.unpack_docs(self.folder, self.root / "out")
        self.assertEqual((self.root / "out/docs/v0.18.1/index.html").read_bytes(), b"ok")

    def test_corrupt_archive(self):
        (self.folder / "docs.tar.gz").write_bytes(b"corrupt")
        with self.assertRaisesRegex(ValueError, "digest"):
            self.validate()

    def test_wrong_source(self):
        with self.assertRaisesRegex(ValueError, "source"):
            artifact.validate_manifest(self.folder, "v0.18.1", "f"*40)

    def test_marker_mismatch(self):
        (self.folder / "base-sha.txt").write_text("wrong")
        with self.assertRaisesRegex(ValueError, "marker"):
            self.validate()

    def test_traversal_rejected(self):
        self.make_tar("docs/../../escape")
        self.validate()
        with self.assertRaisesRegex(ValueError, "outside"):
            artifact.unpack_docs(self.folder, self.root / "out")
        self.assertFalse((self.root / "escape").exists())

    def test_symlink_rejected(self):
        self.make_tar("docs/link", tarfile.SYMTYPE)
        with self.assertRaisesRegex(ValueError, "Non-regular"):
            artifact.unpack_docs(self.folder, self.root / "out")

    def test_origin_and_negative_mutations(self):
        meta = dict(id=42, name="reviewed-stable-docs-v0.18.1-"+"a"*40,
                    expired=False, workflow_run={"id":123})
        run = dict(id=123, path=artifact.WORKFLOW, head_branch="main",
                   event="workflow_dispatch", status="completed")
        job = dict(name=artifact.BUILD_JOB, conclusion="success", run_id=123, run_attempt=1)
        artifact.validate_origin(meta, run, [job], self.m, 42)
        tag_run = dict(run, path=".github/workflows/python-publish.yml", event="push",
                       head_branch=self.m["tag"], head_sha=self.m["source_sha"])
        nested_job = dict(job, name="Publish and verify stable documentation and Browser / " + artifact.BUILD_JOB)
        artifact.validate_origin(meta, tag_run, [nested_job], self.m, 42)
        with self.assertRaises(ValueError):
            artifact.validate_origin(meta, dict(tag_run, head_sha="b"*40), [nested_job], self.m, 42)
        for changed_meta, changed_run, changed_job in (
            ({**meta, "id":43}, run, job),
            ({**meta, "expired":True}, run, job),
            (meta, {**run, "head_branch":"dev"}, job),
            (meta, {**run, "event":"pull_request"}, job),
            (meta, run, {**job, "conclusion":"failure"}),
            (meta, run, {**job, "run_attempt":2}),
        ):
            with self.subTest(meta=changed_meta, run=changed_run, job=changed_job):
                with self.assertRaises(ValueError):
                    artifact.validate_origin(changed_meta, changed_run, [changed_job], self.m, 42)


if __name__ == "__main__":
    unittest.main()
