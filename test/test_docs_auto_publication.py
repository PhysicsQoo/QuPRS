"""Offline guards for automatic, source-verified stable documentation publishing."""
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github/workflows/docs-release-publish.yml"


class StableDocumentationAutomationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = WORKFLOW.read_text(encoding="utf-8")

    def test_automatic_release_and_no_completed_backfill_trigger(self):
        src = self.source
        self.assertRegex(src, r"(?m)^  workflow_call:$")
        self.assertNotRegex(src, r"(?m)^  workflow_run:$")
        self.assertNotRegex(src, r"(?m)^  push:\n")
        self.assertIn("  workflow_dispatch:\n", src)
        self.assertIn('test "$GITHUB_REF" = "refs/tags/$tag"', src)
        self.assertIn('test "$GITHUB_WORKFLOW_REF" = "$GITHUB_REPOSITORY/.github/workflows/python-publish.yml@refs/tags/$tag"', src)

    def test_signed_release_identity_and_original_tag_source(self):
        src = self.source
        self.assertIn('python3 scripts/docs_versioning.py check-release "$tag"', src)
        self.assertIn('test "$tag_type" = tag', src)
        self.assertIn(".verification.verified", src)
        self.assertIn('"$tag_sha" != "$GITHUB_SHA"', src)
        self.assertIn('gh release view "$tag" --json isDraft,isPrerelease', src)
        self.assertIn('test "$release_state" = \'[false,false]\'', src)
        self.assertIn('gh api "repos/$GITHUB_REPOSITORY/actions/runs?head_sha=$tag_sha&per_page=100"', src)
        self.assertIn('and .conclusion == "success"', src)
        self.assertIn('RELEASE_TAG: ${{ needs.admission.outputs.release_tag }}', src)

    def test_publishing_is_automatic_only_on_main(self):
        src = self.source
        publish = src.split("\n  publish:\n", 1)[1]
        head = publish.split("\n    steps:", 1)[0]
        self.assertIn("needs: [admission, build]", head)
        self.assertIn("needs.admission.outputs.should_publish == 'true'", head)
        self.assertIn("github.ref == 'refs/heads/main'", head)
        self.assertIn("inputs.publish == true", head)
        self.assertIn("github.event_name == 'push' && github.ref == format('refs/tags/{0}', inputs.tag)", head)
        self.assertNotIn("refs/heads/dev", head)
        self.assertIn("if: ${{ needs.admission.outputs.should_publish == 'true' }}", src)
        self.assertIn("github.event_name == 'push' && github.sha || 'main'", src)

    def test_existing_docs_skip_republishing(self):
        src = self.source
        self.assertIn("docs/$tag/source-sha.txt", src)
        self.assertIn('test "$existing_sha" = "$tag_sha"', src)
        self.assertIn('index("stable") != null', src)
        self.assertIn('echo "should_publish=false" >> "$GITHUB_OUTPUT"', src)
        self.assertIn('echo "should_publish=true" >> "$GITHUB_OUTPUT"', src)
        self.assertIn('group: quprs-docs-stable-release', src)
        self.assertIn("cancel-in-progress: false", src)

    def test_explicit_replay_has_no_build_fallback(self):
        src = self.source
        self.assertIn("replay_artifact_id:", src)
        self.assertIn("steps.replay.outputs.reviewed_docs_tree || steps.pages.outputs.reviewed_docs_tree", src)
        for name in ("Resolve and admit immutable release source",
                     "Generate Rustdoc from the same release SHA",
                     "Stage versioned docs without publishing"):
            self.assertIn("      - name: " + name + "\n        if: ${{ inputs.replay_artifact_id == '' }}", src)
        self.assertIn("reviewed_docs_artifact.py replay", src)
        self.assertIn("reviewed_docs_artifact.py unpack", src)
        self.assertIn("--label docs", src)
        self.assertIn("inputs.publish && inputs.replay_artifact_id == ''", src)

    def test_negative_mutations_are_rejected(self):
        source = self.source
        def safe(s):
            return (
                'test "$GITHUB_WORKFLOW_REF" = "$GITHUB_REPOSITORY/.github/workflows/python-publish.yml@refs/tags/$tag"' in s
                and 'test "$tag_type" = tag' in s
                and "--jq '.verification.verified' | grep -qx true" in s.split("\n  publish:\n", 1)[0]
                and '--jq .verification.verified)" = true' in s.split("\n  publish:\n", 1)[1]
                and 'test "$(sha256sum reviewed/docs.tar.gz | cut -d \' \' -f1)" = "$ARCHIVE_SHA256"' in s
                and 'test "$(git -C pages rev-parse "$staged_tree:docs")" = "$REVIEWED_DOCS_TREE"' in s
                and '--path docs)' in s
                and 'test "$existing_sha" = "$tag_sha"' in s
                and "needs: [admission, build]" in s
                and "inputs.publish == true" in s
                and 'echo "existing_verified=true" >> "$GITHUB_OUTPUT"' in s
            )
        self.assertTrue(safe(source))
        for old, replacement in (
            ('test "$GITHUB_WORKFLOW_REF" = "$GITHUB_REPOSITORY/.github/workflows/python-publish.yml@refs/tags/$tag"', "true"),
            ('test "$tag_type" = tag', 'echo unverified-tag'),
            ('.verification.verified', '.message'),
            ('--jq .verification.verified)', '--jq .message)'),
            ('= "$ARCHIVE_SHA256"', '= "$SOURCE_SHA"'),
            ('"$staged_tree:docs"', '"HEAD:docs"'),
            ('--path docs)', '--path playground)'),
            ('test "$existing_sha" = "$tag_sha"', 'echo ignore-existing-source'),
            ("needs: [admission, build]", "needs: build"),
            ("inputs.publish == true", "true"),
            ('echo "existing_verified=true" >> "$GITHUB_OUTPUT"', 'echo unchecked'),
        ):
            with self.subTest(mutation=old):
                self.assertFalse(safe(source.replace(old, replacement, 1)))


if __name__ == "__main__":
    unittest.main()
