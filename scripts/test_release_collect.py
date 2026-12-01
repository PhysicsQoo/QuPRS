import copy
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest
import zipfile

from release_collect import approval, checked_zip, compare_external, git_blob, native_members, open_zip, source_members
from release_evidence import sha


def zipbytes(rows):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for n, v in rows:
            z.writestr(n, v)
    return b.getvalue()


class CollectTests(unittest.TestCase):
    def test_artifact_and_producer(self):
        data = zipbytes([("x", b"data")])
        pin = {"artifact_id": 1, "run_id": 2, "zip_sha256": sha(data)}
        art = {"id": 1, "expired": False, "digest": "sha256:" + sha(data), "workflow_run": {"id": 2, "head_sha": "abc", "repository_id": 7, "head_repository_id": 7}}
        run = {"id": 2, "head_sha": "abc", "path": "workflow.yml", "repository": {"full_name": "owner/repo"}, "head_repository": {"full_name": "owner/repo"}, "status": "completed", "conclusion": "success"}
        producer = {"head_sha": "abc", "path": "workflow.yml", "repository_id": 7}
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.zip"; p.write_bytes(data)
            with checked_zip(p, pin, art, run, "owner/repo", producer) as z:
                self.assertEqual(z.read("x"), b"data")
            for target, key, value in [(art, "expired", True), (art, "digest", "sha256:" + sha(b"bad")), (run, "head_sha", "other"), (run, "path", "wrong"), (run, "conclusion", "cancelled"), (run, "head_repository", {"full_name": "fork/repo"}), (producer, "repository_id", 8)]:
                with self.subTest(key=key):
                    old = target[key]; target[key] = value
                    with self.assertRaises(ValueError): checked_zip(p, pin, art, run, "owner/repo", producer)
                    target[key] = old
            p.write_bytes(data+b"tamper")
            with self.assertRaises(ValueError): checked_zip(p, pin, art, run, "owner/repo", producer)

    def test_zip_paths_and_duplicates(self):
        for rows in [(('x', b'a'), ('x', b'b')), (('../x', b'a'),), (('/x', b'a'),), (('.git/x', b'a'),)]:
            with self.assertRaises(ValueError): open_zip(io.BytesIO(zipbytes(rows)))

    def test_signed_approval(self):
        h = sha(b"asset")
        a = {"version": "1.2.3", "distribution_authorized": True, "publication_authorized": True,
             "license_review": "PASS", "corresponding_source_review": "PASS", "relink_review": "PASS", "review_reference": "owner review",
             "request": {"sha256": h}, "delivery": {"sha256": h, "guide_sha256": h, "browser_sha256": h}}
        data = json.dumps(a).encode()
        blob = {"commit": "c", "path": "releases/stable-request.json", "sha": git_blob(data)}
        ref = {"ref": "refs/tags/v1.2.3", "object": {"type": "tag", "sha": "t"}}
        tag = {"tag": "v1.2.3", "sha": "t", "object": {"type": "commit", "sha": "c"}, "verification": {"verified": True, "reason": "valid"}}
        ancestry = {"status": "identical", "behind_by": 0}
        release = {"tag_name": "v1.2.3", "draft": False, "prerelease": False, "assets": [{"name": n, "digest": "sha256:"+h} for n in ("release-request.json", "final-delivery-candidate.json", "quprs-v1.2.3-source-delivery.zip", "quprs-v1.2.3-browser-delivery-candidate.zip")]}
        def check(): return approval(data, blob, ref, tag, ancestry, release, "v1.2.3", "c", "t")
        self.assertEqual(check(), a)
        for target, key, value in [(blob, "sha", "bad"), (tag, "verification", {"verified": False, "reason": "invalid"}), (ancestry, "behind_by", 1), (release, "draft", True), (release["assets"][0], "digest", "sha256:"+sha(b"wrong"))]:
            old = target[key]; target[key] = value
            with self.subTest(key=key), self.assertRaises(ValueError): check()
            target[key] = old
        a["distribution_authorized"] = False; data = json.dumps(a).encode(); blob["sha"] = git_blob(data)
        with self.assertRaises(ValueError): check()

    def test_source_members(self):
        m = {"sources": {"external/a": sha(b"a")}}
        def archive(value):
            b = io.BytesIO()
            with tarfile.open(fileobj=b, mode="w:gz") as t:
                for n, x in [("external/a", value), ("source-only-manifest.json", json.dumps(m).encode())]:
                    i = tarfile.TarInfo(n); i.size = len(x); t.addfile(i, io.BytesIO(x))
            return b.getvalue()
        data = archive(b"a")
        self.assertEqual(source_members(data, m, sha(data)), m["sources"])
        bad = archive(b"b")
        with self.assertRaises(ValueError): source_members(bad, m, sha(bad))

    def test_external_delta_not_authority(self):
        old = zipbytes([("solver", b"\x7fELFa"), ("_pathsum_rust.so", b"\x7fELFx")])
        new = zipbytes([("solver", b"\x7fELFa"), ("_pathsum_rust.so", b"\x7fELFy")])
        s = {"external/a": sha(b"a")}
        out = compare_external(old, new, native_members(old), native_members(new), s, s, list(s))
        self.assertTrue(out["binary_equal"] and out["source_equal"])
        self.assertFalse(out["publication_authorized"])
        changed = zipbytes([("solver", b"\x7fELFb")])
        self.assertFalse(compare_external(old, changed, native_members(old), native_members(changed), s, s, list(s))["binary_equal"])
        with self.assertRaises(ValueError): compare_external(old, changed, native_members(old), native_members(new), s, s, list(s))
        with self.assertRaises(ValueError): compare_external(old, new, native_members(old), native_members(new), s, {}, list(s))
        self.assertFalse(compare_external(old, new, native_members(old), native_members(new), s, {"external/a": sha(b"b")}, list(s))["source_equal"])


if __name__ == "__main__":
    unittest.main()
