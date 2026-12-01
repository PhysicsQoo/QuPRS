#!/usr/bin/env python3
"""Fail-closed routing fixtures for website-only and mixed changes."""
from __future__ import annotations

import importlib.util
from fnmatch import fnmatchcase
from pathlib import Path
import re
import subprocess
import tempfile
import os
import unittest

source = Path(__file__).with_name("website-impact.py")
spec = importlib.util.spec_from_file_location("website_impact", source)
assert spec is not None and spec.loader is not None
routing = importlib.util.module_from_spec(spec)
spec.loader.exec_module(routing)

def selected(*paths: str) -> set[str]:
    return {key for key, value in routing.classify(list(paths)).items() if value}

class WebsiteImpactTests(unittest.TestCase):
    def test_homepage_does_not_recompile_gpmc_or_rustdoc(self) -> None:
        self.assertEqual(selected("website/index.html"), {"homepage"})
        self.assertEqual(selected("scripts/site/test_homepage.py"), {"homepage"})

    def test_browser_runs_full_differential_only_for_browser_changes(self) -> None:
        self.assertEqual(selected("web/worker.js"), {"browser"})
        self.assertEqual(selected("rust/web/src/lib.rs"), {"browser"})
        self.assertEqual(selected("rust/quprs/src/lib.rs"), {"browser", "docs_reference"})

    def test_documentation_routes_are_separate(self) -> None:
        self.assertEqual(selected("docs/site/index.md"), {"docs_reference", "docs_version"})
        self.assertEqual(selected("mkdocs.yml"), {"docs_reference", "docs_version"})
        self.assertEqual(selected("scripts/check_rust_api_docs.py"), {"docs_reference"})
        self.assertEqual(selected("scripts/check_docs_examples.py"), {"docs_fast"})
        self.assertEqual(selected(".github/scripts/test-docs-workflow-coverage.cjs"), {"docs_fast"})
        self.assertEqual(selected("src/QuPRS/utils/solver_adapter.py"), {"docs_fast"})
        self.assertEqual(selected(".github/workflows/docs-check.yml"), {"docs_fast"})
        self.assertEqual(selected("scripts/docs_versioning.py"), {"docs_reference", "docs_version"})
        self.assertEqual(selected("scripts/rustdoc_version_selector.js"), {"docs_reference", "docs_version"})
        self.assertEqual(selected("scripts/build-rustdoc.sh"), {"docs_reference", "docs_version"})
        self.assertEqual(selected("scripts/rustdoc_quprs_head.html"), {"docs_reference", "docs_version"})
        self.assertEqual(selected("scripts/rustdoc_navigation.css"), {"docs_reference", "docs_version"})
        self.assertEqual(selected("docs/requirements-site.txt"), {"docs_reference", "docs_version"})

        self.assertEqual(selected("test/test_docs_rustdoc_versions.py"), {"docs_reference", "docs_version"})

    def test_shared_publication_stages_all_relevant_siblings(self) -> None:
        self.assertEqual(
            selected("scripts/site/stage-homepage.py"),
            {"homepage", "browser", "docs_version"},
        )
        self.assertEqual(
            selected("scripts/web/stage-pages.py"),
            {"homepage", "browser", "docs_version"},
        )
        for path in ("scripts/web/publish_owned_paths.py",
                     "scripts/web/test-publish-owned-paths.py",
                     "scripts/web/publish-stable-pages.sh"):
            self.assertEqual(selected(path), {"homepage", "browser", "docs_version"})

    def test_mixed_pr_unions_routing_without_duplicate_jobs(self) -> None:
        self.assertEqual(
            selected("website/index.html", "docs/site/index.md", "web/app.js"),
            {"homepage", "browser", "docs_reference", "docs_version"},
        )

    def test_independent_edits_route_to_exact_ci_and_dev_publish_jobs(self) -> None:
        """Exercise real event filters and job gates, not just classifier results."""
        root = Path(__file__).resolve().parents[2] / ".github" / "workflows"
        ci = (root / "website-ci.yml").read_text(encoding="utf-8")
        dev = (root / "website-deploy.yml").read_text(encoding="utf-8")

        def event_paths(workflow: str, event: str) -> list[str]:
            lines = workflow.splitlines()
            self.assertIn(f"  {event}:", lines)
            patterns = []
            in_paths = False
            for line in lines[lines.index(f"  {event}:") + 1:]:
                if line and not line.startswith(" "):
                    break
                if line.startswith("  ") and not line.startswith("    "):
                    break
                if line == "    paths:":
                    in_paths = True
                elif in_paths and line.startswith("      - '") and line.endswith("'"):
                    patterns.append(line[len("      - '"):-1])
                elif in_paths and line.startswith("    ") and not line.startswith("      "):
                    break
            self.assertTrue(patterns, f"Missing {event} path filters")
            return patterns

        def job_block(workflow: str, job: str) -> str:
            match = re.search(
                rf"(?ms)^  {re.escape(job)}:\n(.*?)(?=^  [a-z][a-z-]*:\n|\Z)",
                workflow,
            )
            self.assertIsNotNone(match, f"Missing job: {job}")
            assert match is not None
            return match.group(1)

        # The PR gate runs validation; dev push is the only auto-publisher.
        ci_lanes = {
            "homepage": ("homepage", "site-homepage.yml"),
            "browser": ("browser", "browser-workbench.yml"),
            "docs_fast": ("docs-fast", "docs-check.yml"),
            "docs_version": ("docs-version", "docs-versioning-poc.yml"),
            "docs_reference": ("docs-reference", "rust-api-docs.yml"),
        }
        dev_lanes = {
            "homepage": ("homepage", "website-publish.yml", "target: homepage"),
            "browser": ("playground", "website-publish.yml", "target: playground"),
            "docs_reference": ("docs-dev", "rust-api-docs.yml", ""),
        }
        for workflow, lanes in ((ci, ci_lanes), (dev, dev_lanes)):
            for route, (job, called, *markers) in lanes.items():
                with self.subTest(workflow="ci" if workflow == ci else "dev", lane=job):
                    block = job_block(workflow, job)
                    self.assertIn(
                        f"if: needs.impact.outputs.{route} == 'true'", block
                    )
                    self.assertIn(f"uses: ./.github/workflows/{called}", block)
                    for marker in markers:
                        if marker:
                            self.assertIn(marker, block)

        self.assertIn("--dev-publication", dev)
        self.assertNotIn("--dev-publication", ci)
        ci_paths = event_paths(ci, "pull_request")
        self.assertNotIn("\n    paths:", dev)
        self.assertIn("--published-pages", dev)
        self.assertIn("--latest-dev", dev)
        cases = (
            ("homepage HTML", "website/index.html", {"homepage"}, {"homepage"}, {"homepage"}),
            ("homepage validation", "scripts/site/test_homepage.py", {"homepage"}, {"homepage"}, set()),
            ("Playground frontend", "web/worker.js", {"browser"}, {"browser"}, {"playground"}),
            ("Shared Linux build dependencies", "scripts/install_linux_deps.sh", {"browser"}, {"browser"}, {"playground"}),
            ("Playground Rust adapter", "rust/web/src/lib.rs", {"browser"}, {"browser"}, {"playground"}),
            ("Docs content", "docs/site/index.md",
             {"docs_reference", "docs_version"}, {"docs-reference", "docs-version"}, {"docs-dev"}),
            ("Docs API", "scripts/check_rust_api_docs.py",
             {"docs_reference"}, {"docs-reference"}, {"docs-dev"}),
        )
        for label, path, expected_routes, expected_ci_jobs, expected_publishers in cases:
            with self.subTest(change=label, path=path):
                self.assertTrue(any(fnmatchcase(path, p) for p in ci_paths),
                                f"PR trigger misses {path}")
                routes = selected(path)
                dev_routes = {key for key, value in routing.classify_dev([path]).items() if value}
                self.assertEqual(routes, expected_routes)
                self.assertEqual(
                    {job for route, (job, _) in ci_lanes.items() if route in routes},
                    expected_ci_jobs,
                    f"Unexpected CI suite for independent {label} edit",
                )
                self.assertEqual(
                    {job for route, (job, _, _) in dev_lanes.items() if route in dev_routes},
                    expected_publishers,
                    f"Unexpected dev publisher for independent {label} edit",
                )

    def test_dev_validation_only_allowlist_keeps_pr_gate(self) -> None:
        for path in routing.DEV_VALIDATION_ONLY:
            with self.subTest(path=path):
                self.assertTrue(selected(path))
                self.assertFalse(any(routing.classify_dev([path]).values()))
        self.assertFalse(any(routing.classify_dev(list(routing.DEV_VALIDATION_ONLY)).values()))

    def test_dev_mixed_changes_and_shared_policy_cannot_be_filtered(self) -> None:
        for path in ("website/index.html", "web/worker.js",
                     "rust/quprs/src/lib.rs", "docs/site/index.md",
                     "scripts/web/publish_owned_paths.py",
                     "scripts/web/pages-deployment-status.py",
                     "scripts/web/verify_public_browser_assets.py",
                     ".github/workflows/website-publish.yml",
                     "scripts/site/website-impact.py",
                     "scripts/site/test_website_impact.py",
                     "scripts/web/test-unreviewed-new.py"):
            with self.subTest(path=path):
                expected = routing.classify([path])
                self.assertTrue(any(expected.values()))
                self.assertEqual(routing.classify_dev(
                    [path, *sorted(routing.DEV_VALIDATION_ONLY)]), expected)
        for paths in ([], ["../docs/site/index.md"],
                      ["scripts/site/website-impact.py", "/absolute"]):
            with self.subTest(paths=paths), self.assertRaises(ValueError):
                routing.classify_dev(paths)

    def test_rename_from_product_path_cannot_be_hidden_by_allowlist(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            def git(*args):
                return subprocess.check_output(["git", "-C", directory, *args],
                                               text=True, stderr=subprocess.STDOUT).strip()
            git("init")
            git("config", "user.email", "fixture@example.invalid")
            git("config", "user.name", "Fixture")
            root = Path(directory)
            (root / "web").mkdir()
            (root / "web/worker.js").write_text("product bytes", encoding="utf-8")
            git("add", ".")
            git("commit", "-m", "base")
            base = git("rev-parse", "HEAD")
            (root / "scripts/web").mkdir(parents=True)
            git("mv", "web/worker.js", "scripts/web/test-publish-owned-paths.py")
            git("commit", "-m", "rename into validation-only path")
            head = git("rev-parse", "HEAD")
            cwd = os.getcwd()
            try:
                os.chdir(directory)
                paths = routing.git_changed(base, head)
            finally:
                os.chdir(cwd)
            self.assertEqual(set(paths), {"web/worker.js", "scripts/web/test-publish-owned-paths.py"})
            self.assertTrue(routing.classify_dev(paths)["browser"])

    def test_ci_own_changes_force_full_gate(self) -> None:
        self.assertEqual(selected(".github/workflows/website-ci.yml"), set(routing.ROUTES))
        self.assertEqual(selected(".github/workflows/website-deploy.yml"), set(routing.ROUTES))
        self.assertEqual(selected(".github/workflows/website-publish.yml"), set(routing.ROUTES))
        self.assertEqual(selected("scripts/site/website-impact.py"), set(routing.ROUTES))

    def test_existing_pages_branch_publish_policy(self) -> None:
        # Keep publishing on the existing Pages branch without broadening
        # the configured github-pages Environment source restrictions.
        root = Path(__file__).resolve().parents[2]
        workflow = (root / ".github/workflows/website-publish.yml").read_text(
            encoding="utf-8"
        )
        self.assertNotIn("environment: site-publisher", workflow)
        self.assertNotIn("environment: github-pages", workflow)
        self.assertNotIn("QUPRS_SITE_PUBLISHER_READY", workflow)
        self.assertIn("GITHUB_EVENT_NAME", workflow)
        self.assertIn("workflow_dispatch", workflow)
        self.assertIn("refs/heads/dev", workflow)
        self.assertIn("refs/heads/main", workflow)
        self.assertIn("Automatic publication is allowed only from dev", workflow)
        self.assertIn("Untrusted website publication event", workflow)
        self.assertIn('gh api "repos/$GITHUB_REPOSITORY/git/ref/heads/$branch"', workflow)
        self.assertIn('if [[ "$latest" != "$GITHUB_SHA" ]]', workflow)
        adapter = (root / ".github/workflows/website-deploy.yml").read_text(encoding="utf-8")
        self.assertIn("  push:\n    branches: [dev]", adapter)
        self.assertIn("uses: ./.github/workflows/website-publish.yml", adapter)
        self.assertIn("uses: ./.github/workflows/rust-api-docs.yml", adapter)
        self.assertIn("target: playground", adapter)
        self.assertIn("target: homepage", adapter)
        self.assertIn("group: quprs-gh-pages-publish", workflow)
        self.assertIn("policy/scripts/web/publish_owned_paths.py --repo pages", workflow)
        self.assertIn('--path "$owned_path"', workflow)
        self.assertIn("owned_path=playground/dev", workflow)
        self.assertIn("owned_path=index.html", workflow)
        self.assertNotIn("git -C pages push origin HEAD:gh-pages", workflow)
        self.assertIn("bash policy/scripts/web/publish-stable-pages.sh", workflow)
        stable = (root / "scripts/web/publish-stable-pages.sh").read_text(encoding="utf-8")
        self.assertIn('--base "$base" --reviewed "$reviewed" --path playground', stable)
        self.assertIn('--base "$promotion_reviewed"', stable)
        self.assertIn('--reviewed "$before_alias" --path playground', stable)
        self.assertNotIn("push origin HEAD:gh-pages", stable)
        docs = (root / ".github/workflows/docs-release-publish.yml").read_text(encoding="utf-8")
        reference = (root / ".github/workflows/rust-api-docs.yml").read_text(encoding="utf-8")
        self.assertIn("policy/scripts/web/publish_owned_paths.py --repo pages", docs)
        self.assertIn("policy/scripts/web/publish_owned_paths.py --repo preview-branch", reference)
        self.assertIn("scripts/web/publish_owned_paths.py --repo .", reference)
        self.assertNotIn("git push origin gh-pages:gh-pages", reference)
        for source in (workflow, docs, reference):
            self.assertIn("group: quprs-gh-pages-publish", source)
            self.assertIn("cancel-in-progress: false", source)
        core = (root / "scripts/web/publish_owned_paths.py").read_text(encoding="utf-8")
        self.assertIn('candidate + ":refs/heads/gh-pages", check=False', core)
        self.assertNotIn('"--force"', core)
        self.assertNotIn('"--force-with-lease"', core)
        self.assertIn('gh api --method POST "repos/$GITHUB_REPOSITORY/pages/builds"', workflow)
        self.assertIn("source-sha.txt", workflow)
        self.assertIn("sha256sum", workflow)

    def test_rust_source_dev_rebuild_and_immutable_stable_contract(self) -> None:
        """A Rust code edit must rebuild the real WASM for dev, never overwrite stable."""
        root = Path(__file__).resolve().parents[2]
        workflows = root / ".github/workflows"
        publisher = (workflows / "website-deploy.yml").read_text(encoding="utf-8")
        builder = (workflows / "browser-workbench.yml").read_text(encoding="utf-8")
        shared = (workflows / "website-publish.yml").read_text(encoding="utf-8")
        release = (workflows / "docs-release-publish.yml").read_text(encoding="utf-8")
        # Every dev push reconciles prior publication gaps, but only changed
        # lane inputs should cause an actual browser build.
        self.assertNotIn("\n    paths:", publisher)
        for path in ("rust/quprs/src/lib.rs", "rust/web/src/lib.rs", "rust/Cargo.toml",
                     "rust/Cargo.lock", "web/worker.js", "scripts/web/build-counter.sh"):
            self.assertTrue(routing.classify_dev([path])["browser"])
        self.assertFalse(routing.classify_dev(["CHANGELOG.md"])["browser"])
        self.assertNotIn("\n  push:\n", builder,
                         "The publisher is the only dev-push Browser build owner")
        self.assertIn("  workflow_call:\n", builder)
        self.assertIn("branches: [dev]", publisher)
        self.assertIn("uses: ./.github/workflows/website-publish.yml", publisher)
        self.assertIn("target: playground", publisher)
        self.assertIn("cargo build --locked", builder)
        self.assertIn("--target wasm32-unknown-unknown -p quprs-web", builder)
        self.assertIn("wasm-bindgen rust/target/wasm32-unknown-unknown", builder)
        self.assertIn("bash scripts/web/build-counter.sh", builder)
        self.assertIn("Actual browser and native differential checks", builder)
        self.assertIn("source-sha.txt", builder)
        self.assertIn("test \"$(tr -d", shared)
        self.assertIn("scripts/web/stage-versioned-pages.py dev", shared.replace("source/", ""))
        self.assertIn("playground/dev", shared)
        self.assertIn("sha256sum", shared)
        self.assertIn("Publish immutable release and stable alias", shared)
        self.assertIn("signed", release.lower())
        self.assertIn("playground-stable", release)
        self.assertNotIn("environment: github-pages", publisher)
        self.assertNotIn("environment: github-pages", shared)

    def test_single_dev_push_owner_per_site_subsystem(self) -> None:
        """Read-only PR validators must not repeat protected dev publishing jobs."""
        root = Path(__file__).resolve().parents[2] / ".github" / "workflows"
        names = (
            "browser-workbench.yml", "site-homepage.yml",
            "docs-check.yml", "docs-examples.yml",
            "website-deploy.yml", "rust-api-docs.yml",
            "website-ci.yml",
        )
        sources = {name: (root / name).read_text(encoding="utf-8") for name in names}
        browser = sources["browser-workbench.yml"]
        homepage = sources["site-homepage.yml"]
        docs_fast = sources["docs-check.yml"]
        examples = sources["docs-examples.yml"]
        website = sources["website-ci.yml"]
        for name in ("browser-workbench.yml", "docs-check.yml", "docs-examples.yml"):
            self.assertNotIn("\n  push:\n", sources[name],
                             f"Duplicate post-merge dev validation: {name}")
        self.assertIn("  workflow_call:\n", browser)
        self.assertIn("  workflow_call:\n", docs_fast)
        self.assertIn("  pull_request:\n", examples)
        self.assertIn("  workflow_dispatch:\n", examples)
        self.assertIn("  workflow_call:\n", homepage)
        self.assertIn("    branches: [main]", homepage)
        self.assertNotIn("    branches: [dev, main]", homepage)
        adapter = sources["website-deploy.yml"]
        self.assertIn("  push:\n    branches: [dev]", adapter)
        self.assertIn("uses: ./.github/workflows/website-publish.yml", adapter)
        self.assertIn("uses: ./.github/workflows/rust-api-docs.yml", adapter)
        self.assertNotIn("\n  push:\n", sources["rust-api-docs.yml"])
        for workflow in ("site-homepage.yml", "browser-workbench.yml",
                         "docs-check.yml"):
            self.assertIn(f"uses: ./.github/workflows/{workflow}", website)

    def test_no_changes_or_unsafe_paths_do_not_bypass(self) -> None:
        for paths in ([], ["../docs/site/index.md"], ["/absolute"], ["docs\\site\\index.md"]):
            with self.subTest(paths=paths), self.assertRaises(ValueError):
                routing.classify(paths)

    def test_unrelated_code_is_not_treated_as_website(self) -> None:
        self.assertEqual(selected("CHANGELOG.md"), set())
        self.assertEqual(selected("test/test_quantum.py"), set())


class CheckpointTests(unittest.TestCase):
    def setUp(self):
        self.markers = dict.fromkeys(routing.DEV_LANES, 'A')
        self.diffs = {'A': ['website/index.html', 'web/worker.js', 'CHANGELOG.md'],
                      'B': ['web/worker.js', 'CHANGELOG.md'], 'C': []}
        self.public = dict(self.markers)
    def run_routes(self, latest='C'):
        return routing.checkpoint_routes('C', latest, self.markers, lambda base, head:self.diffs[base],
            lambda base, head:base in self.diffs, lambda lane:self.public[lane], routing.classify_dev)
    def test_unrelated_third_push_recovers_lost_siblings(self):
        routes,_=self.run_routes();self.assertEqual(routes,dict(homepage=True,browser=True,docs_reference=False))
    def test_one_lane_already_published(self):
        self.markers['homepage']='B';self.public['homepage']='B';routes,_=self.run_routes()
        self.assertEqual(routes,dict(homepage=False,browser=True,docs_reference=False))
    def test_all_current_no_build(self):
        self.markers=dict.fromkeys(routing.DEV_LANES,'C');self.public=dict(self.markers)
        self.assertFalse(any(self.run_routes()[0].values()))
    def test_public_readback_diverged(self):
        self.markers=dict.fromkeys(routing.DEV_LANES,'C');self.public=dict(self.markers);self.public['browser']='B'
        routes,reasons=self.run_routes();self.assertTrue(routes['browser']);self.assertEqual(reasons['browser'],'PUBLIC_READBACK_DIVERGED')
    def test_missing_checkpoint(self):
        self.markers['docs_reference']=None;self.assertTrue(self.run_routes()[0]['docs_reference'])
    def test_stale_queued_run(self):
        self.markers={};routes,reasons=self.run_routes('D');self.assertFalse(any(routes.values()));self.assertEqual(set(reasons.values()),{'SUPERSEDED'})
    def test_unknown_ancestor(self):
        self.markers['homepage']='X'
        with self.assertRaisesRegex(ValueError,'not an ancestor'):self.run_routes()
    def test_missing_lane(self):
        self.markers.pop('browser')
        with self.assertRaisesRegex(ValueError,'inventory'):self.run_routes()
    def test_exact_revision_marker(self):
        h='a'*40;self.assertEqual(routing.revision_marker('homepage',f'<meta name="quprs-source-revision" content="{h}">'),h)
        self.assertEqual(routing.revision_marker('browser',h+'\n'),h)
        with self.assertRaises(ValueError):routing.revision_marker('browser','bad')
        with self.assertRaises(ValueError):routing.revision_marker('homepage','<html>no marker</html>')

if __name__ == "__main__":
    unittest.main()
