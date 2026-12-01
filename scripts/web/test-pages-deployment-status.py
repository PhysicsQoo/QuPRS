"""Offline regression tests for exact-SHA GitHub Pages deployment admission."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest


ROOT = Path(__file__).resolve().parents[2]
PARSER = Path(__file__).with_name("pages-deployment-status.py")
spec = importlib.util.spec_from_file_location("pages_deployment_status", PARSER)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
SHA = "a" * 40
OTHER = "b" * 40


def run(status="completed", conclusion="success", *, sha=SHA,
        branch="gh-pages", name="pages build and deployment"):
    return {
        "name": name,
        "head_branch": branch,
        "head_sha": sha,
        "status": status,
        "conclusion": conclusion,
    }


class PagesDeploymentTests(unittest.TestCase):
    def assess(self, *runs):
        return module.deployment_status({"workflow_runs": list(runs)}, SHA)

    def test_no_matching_sha_never_passes(self):
        self.assertEqual(self.assess(run(sha=OTHER)), "absent")
        self.assertEqual(self.assess(run(branch="main")), "absent")
        self.assertEqual(self.assess(run(name="Documentation Stable Release")), "absent")
        self.assertEqual(self.assess(), "absent")

    def test_duplicate_cancelled_and_successful_runs(self):
        cancelled = run(conclusion="cancelled")
        success = run()
        self.assertEqual(self.assess(cancelled, success), "success")
        self.assertEqual(self.assess(success, cancelled), "success")
        self.assertEqual(self.assess(run(conclusion="failure"), success), "success")

    def test_cancelled_only_requires_fallback_not_promotion(self):
        self.assertEqual(self.assess(run(conclusion="cancelled")), "cancelled")
        self.assertEqual(self.assess(run(conclusion="cancelled"),
                                     run(conclusion="skipped")), "cancelled")

    def test_in_progress_and_failed_do_not_falsely_pass(self):
        self.assertEqual(self.assess(run(status="queued", conclusion=None)), "active")
        self.assertEqual(self.assess(run(status="in_progress", conclusion=None),
                                     run(conclusion="cancelled")), "active")
        self.assertEqual(self.assess(run(status="in_progress", conclusion=None),
                                     run(conclusion="failure")), "active")
        self.assertEqual(self.assess(run(conclusion="failure")), "failed")
        self.assertEqual(self.assess(run(conclusion="timed_out")), "failed")

    def test_rejects_malformed_or_ambiguous_evidence(self):
        for payload in ({}, {"workflow_runs": None},
                        {"workflow_runs": [None]},
                        {"workflow_runs": [run(conclusion="surprise")]}):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                module.deployment_status(payload, SHA)
        with self.assertRaises(ValueError):
            module.deployment_status({"workflow_runs": []}, "not-a-commit")

    def test_cli_prints_exact_status_and_rejects_invalid_json(self):
        command = [sys.executable, str(PARSER), "--sha", SHA]
        passed = subprocess.run(
            command, input=json.dumps({"workflow_runs": [
                run(conclusion="cancelled"), run()
            ]}), text=True, capture_output=True, check=True)
        self.assertEqual(passed.stdout.strip(), "success")
        failed = subprocess.run(command, input="{bad-json", text=True,
                                capture_output=True, check=False)
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn("Invalid Pages Actions response", failed.stderr)

    def wait_fixture(self, heads, payloads, trees, *, timeout=40, fallback_delay=0):
        tick = [0]
        requests = []
        heads = iter(heads)
        payloads = iter(payloads)
        def sleep(seconds):
            tick[0] += seconds
        def latest():
            return next(heads)
        def get_runs():
            return {"workflow_runs": next(payloads)}
        def request():
            requests.append(True)
        def invoke():
            return module.wait_for_deployment(
                SHA, trees.__getitem__, latest, get_runs, request,
                clock=lambda: tick[0], sleep=sleep,
                timeout=timeout, fallback_delay=fallback_delay)
        return invoke, requests

    def test_wait_accepts_sibling_revision_only_with_same_tree(self):
        invoke, requests = self.wait_fixture(
            [OTHER, OTHER], [[run(sha=OTHER)]], {SHA: "tree", OTHER: "tree"})
        self.assertEqual(invoke(), OTHER)
        self.assertEqual(requests, [])

    def test_wait_refuses_owned_tree_drift_even_after_success(self):
        invoke, _ = self.wait_fixture(
            [SHA, OTHER], [[run()]], {SHA: "tree", OTHER: "changed"})
        with self.assertRaisesRegex(RuntimeError, "changed"):
            invoke()

    def test_wait_requests_at_most_one_fallback(self):
        invoke, requests = self.wait_fixture(
            [SHA, SHA, SHA, SHA], [[], [run(conclusion="cancelled")], [run()]],
            {SHA: "tree"})
        self.assertEqual(invoke(), SHA)
        self.assertEqual(len(requests), 1)

    def test_wait_rejects_failure_and_timeout(self):
        invoke, _ = self.wait_fixture([SHA], [[run(conclusion="failure")]], {SHA: "tree"})
        with self.assertRaisesRegex(RuntimeError, "failed"):
            invoke()
        invoke, requests = self.wait_fixture([SHA, SHA], [[], []], {SHA: "tree"}, timeout=20)
        with self.assertRaisesRegex(RuntimeError, "deadline"):
            invoke()
        self.assertEqual(len(requests), 1)

    def test_dev_publisher_has_one_explicit_build_and_sha_readback(self):
        source = (ROOT / ".github/workflows/website-publish.yml").read_text()
        self.assertEqual(
            source.count('gh api --method POST "repos/$GITHUB_REPOSITORY/pages/builds"'),
            1, "Each dev target must request just one explicit Pages build",
        )
        for required in (
            "Reject obsolete source after concurrent dev merges",
            "group: quprs-gh-pages-publish",
            "Confirm the existing GitHub Pages branch source",
            "Request and verify real GitHub Pages publication",
            'test "$(tr -d',
            'cmp "$RUNNER_TEMP/public-homepage.html" pages/index.html',
            'sha256sum "$RUNNER_TEMP/public-asset"',
            'Pages dynamic run snapshot for this SHA (informational)',
            'Public exact-source/hash verification | PASS',
        ):
            self.assertIn(required, source)
        # Never treat a cancelled auto-generated sibling as authorization to
        # skip the exact-source and public asset checks.
        self.assertNotIn("|| echo 'verified'", source)

    def test_browser_dependency_cache_never_skips_real_science(self):
        browser = (ROOT / ".github/workflows/browser-workbench.yml").read_text()
        self.assertIn("uses: Swatinem/rust-cache@v2", browser)
        self.assertIn("workspaces: rust -> target", browser)
        self.assertIn("save-if: ${{ github.ref == 'refs/heads/dev' && inputs.source_sha == '' }}", browser)
        self.assertIn("Native adapter and transport tests", browser)
        self.assertIn("Build actual QuPRS core as WebAssembly", browser)
        self.assertIn("Build pinned original MPFR GPMC", browser)
        self.assertIn("Assemble exact tested binaries and sources", browser)
        self.assertNotIn("if: steps.rust-cache.outputs.cache-hit", browser)
        deploy = (ROOT / ".github/workflows/website-deploy.yml").read_text()
        self.assertIn("Summarize exactly selected dev publication lanes", deploy)
        self.assertIn("Reconcile unpublished site lanes from actual Pages checkpoints", deploy)
        for marker in ("--published-pages", "--latest-dev", "--dev-publication", "queue: max"):
            self.assertIn(marker, deploy)
        self.assertNotIn("Select changed site subsystems from the exact protected push", deploy)

    def test_publication_script_keeps_fail_closed_guards(self):
        source = (ROOT / "scripts/web/publish-stable-pages.sh").read_text()
        self.assertIn('wait_for_pages "$(git -C "$pages" rev-parse HEAD)"', source)
        self.assertIn('python3 "$deployment_policy" --sha "$1"', source)
        self.assertIn('trap \'rollback "$?"\' EXIT', source)
        self.assertNotIn("trap rollback ERR", source)
        self.assertIn('shopt -s inherit_errexit', source)
        self.assertNotIn("build_url=", source)
        self.assertIn("rollback()", source)
        self.assertIn('test "$(gh api "repos/$GITHUB_REPOSITORY/git/tags/$tag_object" --jq .verification.verified)" = true', source)
        self.assertIn('check_live "$PAGES_BASE/playground/$tag" "$source_sha"', source)


if __name__ == "__main__":
    unittest.main()
