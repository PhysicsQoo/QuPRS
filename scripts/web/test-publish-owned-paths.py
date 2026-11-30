#!/usr/bin/env python3
"""Offline real Git regression tests; never touches public Pages."""
import importlib.util
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "publisher", Path(__file__).with_name("publish_owned_paths.py"))
publisher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(publisher)


class PublicationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.remote = root / "remote.git"
        self.writer = root / "writer"
        self.other = root / "other"
        subprocess.run(["git", "init", "--bare", str(self.remote)],
                       check=True, capture_output=True)
        self.writer.mkdir()
        self.git(self.writer, "init", "-b", "gh-pages")
        self.git(self.writer, "remote", "add", "origin", str(self.remote))
        self.configure(self.writer)
        self.write(self.writer, "docs/old", "old")
        self.write(self.writer, "playground/index", "playground")
        self.write(self.writer, "index.html", "home")
        self.base = self.commit(self.writer)
        self.git(self.writer, "push", "origin", "HEAD:gh-pages")
        subprocess.run(["git", "clone", "-b", "gh-pages", str(self.remote),
                        str(self.other)], check=True, capture_output=True)
        self.configure(self.other)

    def git(self, repo, *args):
        return publisher.out(repo, *args)

    def configure(self, repo):
        self.git(repo, "config", "user.name", "Test")
        self.git(repo, "config", "user.email", "test@example.invalid")

    def write(self, repo, path, content):
        file = repo / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(content)

    def commit(self, repo):
        self.git(repo, "add", "-A")
        self.git(repo, "commit", "-m", "fixture")
        return self.git(repo, "rev-parse", "HEAD")

    def remote_edit(self, path, content):
        self.write(self.other, path, content)
        self.commit(self.other)
        self.git(self.other, "push", "origin", "HEAD:gh-pages")

    def reviewed_docs(self):
        (self.writer / "docs/old").unlink()
        self.write(self.writer, "docs/versions.json", "reviewed")
        return self.commit(self.writer)

    def test_docs_preserve_concurrent_playground_and_replay(self):
        reviewed = self.reviewed_docs()
        self.remote_edit("playground/index", "new")
        published = publisher.publish(self.writer, self.base, reviewed, ["docs"])
        self.assertEqual(self.git(self.writer, "show", published + ":playground/index"), "new")
        self.assertEqual(self.git(self.writer, "show", published + ":docs/versions.json"), "reviewed")
        self.assertEqual(self.git(self.writer, "ls-tree", published, "docs/old"), "")
        self.assertEqual(publisher.publish(self.writer, self.base, reviewed, ["docs"]), published)

    def test_playground_preserves_concurrent_docs(self):
        self.write(self.writer, "playground/index", "reviewed")
        reviewed = self.commit(self.writer)
        self.remote_edit("docs/old", "new")
        published = publisher.publish(self.writer, self.base, reviewed, ["playground"])
        self.assertEqual(self.git(self.writer, "show", published + ":docs/old"), "new")

    def test_same_target_conflict(self):
        reviewed = self.reviewed_docs()
        self.remote_edit("docs/extra", "concurrent")
        with self.assertRaisesRegex(RuntimeError, "Owned paths changed"):
            publisher.publish(self.writer, self.base, reviewed, ["docs"])

    def test_outside_scope_rejected(self):
        self.write(self.writer, "index.html", "bad")
        reviewed = self.commit(self.writer)
        with self.assertRaisesRegex(RuntimeError, "escape owned paths"):
            publisher.publish(self.writer, self.base, reviewed, ["docs"])

    def test_retry_after_real_push_race(self):
        reviewed = self.reviewed_docs()
        original = publisher.git
        pushed = False

        def race(repo, *args, **kwargs):
            nonlocal pushed
            if args[0] == "push" and not pushed:
                pushed = True
                self.remote_edit("playground/index", "raced")
            return original(repo, *args, **kwargs)

        with patch.object(publisher, "git", side_effect=race):
            published = publisher.publish(self.writer, self.base, reviewed, ["docs"])
        self.assertTrue(pushed)
        self.assertEqual(self.git(self.writer, "show", published + ":playground/index"), "raced")

    def test_retry_budget(self):
        reviewed = self.reviewed_docs()
        original = publisher.git

        def reject(repo, *args, **kwargs):
            if args[0] == "push":
                return subprocess.CompletedProcess(args, 1, b"", b"rejected")
            return original(repo, *args, **kwargs)

        with patch.object(publisher, "git", side_effect=reject):
            with self.assertRaisesRegex(RuntimeError, "budget exhausted"):
                publisher.publish(self.writer, self.base, reviewed, ["docs"], attempts=2)

    def test_nested_and_file_paths(self):
        self.write(self.writer, "playground/dev/index", "dev")
        self.write(self.writer, "index.html", "updated")
        reviewed = self.commit(self.writer)
        self.remote_edit("playground/index", "stable")
        published = publisher.publish(self.writer, self.base, reviewed,
                                      ["playground/dev", "index.html"])
        self.assertEqual(self.git(self.writer, "show", published + ":playground/index"), "stable")
        self.assertEqual(self.git(self.writer, "show", published + ":playground/dev/index"), "dev")

    def test_rollback_preserves_sibling_change(self):
        self.write(self.writer, "playground/index", "promoted")
        reviewed = self.commit(self.writer)
        published = publisher.publish(self.writer, self.base, reviewed, ["playground"])
        self.git(self.other, "pull", "--ff-only")
        self.remote_edit("docs/old", "later docs")
        rolled = publisher.publish(self.writer, reviewed, self.base, ["playground"])
        self.assertNotEqual(rolled, published)
        self.assertEqual(self.git(self.writer, "show", rolled + ":playground/index"), "playground")
        self.assertEqual(self.git(self.writer, "show", rolled + ":docs/old"), "later docs")

    def test_rollback_refuses_newer_owned_tree(self):
        self.write(self.writer, "playground/index", "promoted")
        reviewed = self.commit(self.writer)
        publisher.publish(self.writer, self.base, reviewed, ["playground"])
        self.git(self.other, "pull", "--ff-only")
        self.remote_edit("playground/index", "newer release")
        with self.assertRaisesRegex(RuntimeError, "Owned paths changed"):
            publisher.publish(self.writer, reviewed, self.base, ["playground"])

    def test_preview_isolation(self):
        self.write(self.writer, "pr-preview/pr-1/index.html", "reviewed")
        reviewed = self.commit(self.writer)
        self.remote_edit("pr-preview/pr-2/index.html", "other preview")
        published = publisher.publish(self.writer, self.base, reviewed, ["pr-preview/pr-1"])
        self.assertEqual(self.git(self.writer, "show", published + ":pr-preview/pr-2/index.html"), "other preview")


if __name__ == "__main__":
    unittest.main()
