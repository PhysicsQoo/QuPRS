"""Source checks for safe, separately versioned pre-release publication."""
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
PUBLISH = ROOT / ".github" / "workflows" / "python-publish.yml"
ARTIFACT = ROOT / ".github" / "workflows" / "release-artifact-ci.yml"
RECONCILE = ROOT / "scripts" / "reconcile_pypi_artifacts.py"


class PrereleasePolicyTests(unittest.TestCase):
    def test_both_artifact_workflows_normalize_python_package_versions(self):
        publisher = PUBLISH.read_text()
        artifact = ARTIFACT.read_text()
        # The tag publisher retains its version check; the shared read-only
        # builder invokes the same normalization through the verified CLI.
        self.assertIn("from release_version import python_from_cargo", publisher)
        self.assertIn("python_from_cargo(workspace_version)", publisher)
        self.assertIn("scripts/release_version.py --kind python", publisher)
        preflight = artifact.split("\n  verify_release_ref:\n", 1)[1].split("\n  platform_wheels:", 1)[0]
        self.assertIn("run: python3 scripts/release_version.py --kind python", preflight)
        self.assertRegex(publisher, r"(?ms)^  candidate_artifacts:\n(?:(?!^  \w+:).)*?^    uses: \./\.github/workflows/release-artifact-ci\.yml$")
        self.assertNotRegex(publisher, r"(?m)^  pull_request:$")
        self.assertRegex(artifact, r"(?m)^  pull_request:\n    branches: \[dev\]$")

    def test_github_prerelease_is_not_latest(self):
        source = PUBLISH.read_text()
        # The normal signed-tag lane accepts stable tags only. Historical
        # recovery still classifies prereleases and never promotes them.
        self.assertIn("scripts/prepare_admitted_release.py --publish-github-release", source)
        self.assertIn("prerelease: ${{ contains(inputs.recover_tag, '-') }}", source)
        self.assertIn("make_latest: ${{ contains(inputs.recover_tag, '-') && 'false' || 'true' }}", source)
        admission = (ROOT / "scripts" / "prepare_admitted_release.py").read_text()
        self.assertIn('re.fullmatch(r"v\\d+\\.\\d+\\.\\d+",tag)', admission)
        self.assertIn("needs: [verify_release_ref, rust_preflight, publish, publish_crates_io, docker_release, pages_release]", source)

    def test_docker_installs_exact_locally_built_wheel(self):
        docker = (ROOT / "Dockerfile").read_text()
        tester, final = docker.split("FROM tester AS final", 1)
        self.assertEqual(docker.count('set -- /wheels/quprs-*.whl;'), 1)
        self.assertIn('test "$#" -eq 1;', tester)
        self.assertIn('COPY --from=builder /wheels /wheels', tester)
        self.assertIn('pip install --no-cache-dir "$1"', tester)
        self.assertIn('source=scripts/release_artifact_smoke.py', tester)
        self.assertIn('source=src/QuPRS/_version.py', tester)
        self.assertNotIn('pip install --no-cache-dir "${1}[dev]"', docker)
        self.assertNotIn('pytest /app/test', docker)
        self.assertNotIn('pip install', final)
        self.assertNotIn('pip install --no-cache-dir --find-links=/wheels QuPRS', docker)
        self.assertNotIn('pip install --no-cache-dir --find-links=/wheels "QuPRS[dev]"', docker)

    def test_python_registry_reconciliation_uses_normalized_cargo_version(self):
        source = RECONCILE.read_text()
        self.assertIn("python_version = python_from_cargo(args.version)", source)
        self.assertIn("local_inventory(args.dist_dir, python_version)", source)
        self.assertIn("registry_inventory(python_version)", source)


if __name__ == "__main__":
    unittest.main()
