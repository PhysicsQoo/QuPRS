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
        preflight = artifact.split("\n  verify_release_ref:\n", 1)[1].split("\n  platform_wheels:", 1)[0]
        self.assertIn("run: python3 scripts/release_version.py --kind python", preflight)
        self.assertNotIn("uses: ./.github/workflows/release-artifact-ci.yml", publisher)
        self.assertRegex(artifact, r"(?m)^  workflow_dispatch:$")
        self.assertNotRegex(publisher, r"(?m)^  pull_request:$")
        self.assertNotRegex(artifact, r"(?m)^  (?:pull_request|pull_request_target|push):$")

    def test_github_release_requires_signed_versioned_tag(self):
        source = PUBLISH.read_text()
        self.assertIn("scripts/prepare_admitted_release.py --publish-github-release", source)
        self.assertIn('test "$GITHUB_REF_NAME" = "$(python3 scripts/release_version.py --kind tag)"', source)
        self.assertNotIn("recover_github_release:", source)
        admission = (ROOT / "scripts" / "prepare_admitted_release.py").read_text()
        self.assertIn('version_key(tag[1:])', admission)
        self.assertIn('["--prerelease","--latest=false"] if prerelease else ["--latest"]', admission)
        self.assertIn("needs.verify_release_ref.outputs.prerelease == 'false'", source)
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
        workflow=(ROOT / ".github" / "workflows" / "docker-build.yml").read_text()
        self.assertIn('if [[ "$RELEASE_TAG" != *-* ]]; then tags+=(latest); fi', workflow)
        self.assertEqual(workflow.count('for tag in "${tags[@]}"; do'), 2)
        self.assertNotIn('pip install --no-cache-dir --find-links=/wheels QuPRS', docker)
        self.assertNotIn('pip install --no-cache-dir --find-links=/wheels "QuPRS[dev]"', docker)

    def test_python_registry_reconciliation_uses_normalized_cargo_version(self):
        source = RECONCILE.read_text()
        self.assertIn("python_version = python_from_cargo(args.version)", source)
        self.assertIn("local_inventory(args.dist_dir, python_version)", source)
        self.assertIn("registry_inventory(python_version)", source)


if __name__ == "__main__":
    unittest.main()
